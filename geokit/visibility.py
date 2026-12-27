"""AI visibility tracking.

Runs a prompt set through AI answer engines with web search on, then measures
for the brand and each competitor:
  - mention rate and average position in the answer
  - citation rate (answers citing the brand's own domain) and cited pages
  - share of voice across all tracked names
  - the fan-out queries engines ran, and where the brand ranks in their results
    (Reciprocal Rank Fusion score, k=60)
  - which third-party domains AI engines cite most (targets for digital PR)
  - optional: sentiment and recommendation, judged by Claude
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import yaml

from . import costs
from . import engines as eng

RRF_K = 60


def load_config(path: str) -> dict:
    with open(path) as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("competitors", [])
    cfg["prompts"] = [p if isinstance(p, dict) else {"text": p} for p in cfg.get("prompts") or []]
    return cfg


def domain_of(url_or_domain: str) -> str:
    d = urlparse(url_or_domain).hostname if "://" in url_or_domain else url_or_domain
    d = (d or "").lower().strip()
    return d[4:] if d.startswith("www.") else d


def entities(cfg) -> list[dict]:
    out = []
    for i, e in enumerate([cfg["brand"]] + cfg["competitors"]):
        names = [e["name"]] + list(e.get("aliases", []))
        out.append({
            "name": e["name"], "is_brand": i == 0,
            "patterns": [re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])", re.I) for n in names],
            "domains": [domain_of(d) for d in e.get("domains", [])],
        })
    return out


def _matches_domain(url_domain: str, domains: list[str]) -> bool:
    return any(url_domain == d or url_domain.endswith("." + d) for d in domains)


def analyse_answer(ans: eng.Answer, ents: list[dict]) -> dict:
    text = ans.text or ""
    first = {}
    for e in ents:
        idx = [m.start() for p in e["patterns"] for m in [p.search(text)] if m]
        if idx:
            first[e["name"]] = min(idx)
    order = sorted(first, key=first.get)
    cited_domains = [domain_of(c.get("domain") or c["url"]) for c in ans.citations if c.get("url")]
    per = {}
    for e in ents:
        cited_urls = [c["url"] for c, d in zip(ans.citations, cited_domains) if _matches_domain(d, e["domains"])]
        ranks = []
        for q, results in (ans.results or {}).items():
            for i, r in enumerate(results, start=1):
                if _matches_domain(domain_of(r.get("url", "")), e["domains"]):
                    ranks.append({"query": q, "rank": i})
                    break
        per[e["name"]] = {
            "mentioned": e["name"] in first,
            "position": order.index(e["name"]) + 1 if e["name"] in first else None,
            "cited": bool(cited_urls),
            "cited_urls": sorted(set(cited_urls)),
            "fanout_ranks": ranks,
            "rrf": round(sum(1 / (RRF_K + r["rank"]) for r in ranks), 4),
        }
    return {"entities": per, "cited_domains": cited_domains, "names_in_order": order}


SENTIMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative", "not_mentioned"]},
        "recommended": {"type": "boolean"},
        "description": {"type": "string"},
        "claims": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["sentiment", "recommended", "description", "claims"],
    "additionalProperties": False,
}


def judge(ans: eng.Answer, brand: str, model: str | None = None) -> dict:
    from . import claude
    prompt = (
        f"Below is an AI assistant's answer to the question: \"{ans.prompt}\".\n\n"
        f"<answer>\n{ans.text}\n</answer>\n\n"
        f"How does the answer treat the brand \"{brand}\"? Give the sentiment toward it, whether the answer "
        f"recommends it, a one-sentence description of how it is portrayed, and list each factual claim made "
        f"about it (empty list if it is not mentioned)."
    )
    return claude.judge_json(prompt, SENTIMENT_SCHEMA, model=model or claude.DEFAULT_MODEL)


def persona_list(cfg: dict) -> list[dict]:
    """personas: [{name, context}] where context is written in the first person, e.g.
    "I run marketing at a 200-person ecommerce company in Manchester." It is put before the prompt."""
    out = []
    for x in cfg.get("personas") or []:
        if isinstance(x, dict) and x.get("name") and x.get("context"):
            out.append({"name": str(x["name"]), "context": str(x["context"])})
    return out


def prompt_personas(p: dict, personas: dict) -> list:
    """Which personas ask this prompt. A prompt lists them under `personas:`, or `all`.
    Prompts that list none are asked once, as written (persona None)."""
    want = p.get("personas") if isinstance(p, dict) else None
    if want == "all" or want == ["all"]:
        return list(personas) or [None]
    picked = [w for w in (want or []) if w in personas]
    return picked or [None]


def run(cfg: dict, engine_names: list[str] | None = None, runs: int | None = None, use_judge: bool = False,
        workers: int = 4, progress=None) -> dict:
    ents = entities(cfg)
    brand = cfg["brand"]["name"]
    eng_cfg = cfg.get("engines") or {"claude": {}}
    if not cfg["prompts"]:
        raise ValueError("This brand has no prompts yet, so there is nothing to ask the AI models. Add some in Brands & prompts.")
    names = engine_names or list(eng_cfg)
    runs = runs or cfg.get("runs_per_prompt", 1)
    personas = {x["name"]: x for x in persona_list(cfg)}
    jobs = []
    for name in names:
        engine = eng.build(name, eng_cfg.get(name))
        for p in cfg["prompts"]:
            for who in prompt_personas(p, personas):
                for r in range(runs):
                    jobs.append((engine, p, r, who))

    def do(job):
        engine, p, r, who = job
        ask = f"{personas[who]['context'].strip()}\n\n{p['text']}" if who else p["text"]
        ans = engine.ask(ask)
        rec = {"engine": engine.name, "run": r, "prompt": p["text"], "tags": p.get("tags", []),
               "answer": ans.to_dict()}
        if who:
            rec["persona"] = who
        loc = (getattr(engine, "opts", None) or {}).get("location") or {}
        if loc.get("country"):
            rec["country"] = str(loc["country"]).upper()
        if not ans.error:
            rec["analysis"] = analyse_answer(ans, ents)
            if use_judge and ans.text:
                try:
                    rec["judge"] = judge(ans, brand)
                except Exception as e:  # noqa: BLE001
                    rec["judge_error"] = str(e)
        if progress:
            progress(engine.name, p["text"], ans.error)
        return rec

    with ThreadPoolExecutor(max_workers=workers) as ex:
        records = list(ex.map(do, jobs))
    return {"brand": brand, "ran_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "entities": [{"name": e["name"], "is_brand": e["is_brand"], "domains": e["domains"]} for e in ents],
            "records": records, "summary": summarise(records, ents),
            "cost": costs.summarise(records, cfg.get("pricing"))}


def summarise(records: list[dict], ents: list[dict]) -> dict:
    ok = [r for r in records if "analysis" in r]
    by_engine = defaultdict(list)
    for r in ok:
        by_engine[r["engine"]].append(r)
        by_engine["all"].append(r)

    def block(rs):
        n = len(rs) or 1
        rows = []
        total_mentions = sum(1 for r in rs for e in r["analysis"]["entities"].values() if e["mentioned"])
        for e in ents:
            vals = [r["analysis"]["entities"][e["name"]] for r in rs]
            pos = [v["position"] for v in vals if v["position"]]
            ranks = [x["rank"] for v in vals for x in v["fanout_ranks"]]
            mentions = sum(v["mentioned"] for v in vals)
            rows.append({
                "name": e["name"], "is_brand": e["is_brand"],
                "mention_rate": round(mentions / n, 3),
                "avg_position": round(sum(pos) / len(pos), 2) if pos else None,
                "citation_rate": round(sum(v["cited"] for v in vals) / n, 3),
                "share_of_voice": round(mentions / total_mentions, 3) if total_mentions else 0.0,
                "rrf_total": round(sum(v["rrf"] for v in vals), 4),
                "avg_fanout_rank": round(sum(ranks) / len(ranks), 1) if ranks else None,
            })
        rows.sort(key=lambda x: (-x["mention_rate"], -x["citation_rate"]))
        return {"answers": len(rs), "entities": rows}

    domains = Counter(d for r in ok for d in set(r["analysis"]["cited_domains"]))
    brand = next(e for e in ents if e["is_brand"])
    own_pages = Counter(u for r in ok for u in r["analysis"]["entities"][brand["name"]]["cited_urls"])
    queries = Counter(q.lower() for r in ok for q in r["answer"]["queries"])
    missed = [r["prompt"] for r in ok if not r["analysis"]["entities"][brand["name"]]["mentioned"]]
    competitor_wins = Counter()
    for r in ok:
        ent = r["analysis"]["entities"]
        if not ent[brand["name"]]["mentioned"]:
            for name, v in ent.items():
                if v["mentioned"] and name != brand["name"]:
                    competitor_wins[name] += 1
    tags = defaultdict(list)
    for r in ok:
        for t in r.get("tags") or ["untagged"]:
            tags[t].append(r)
    sentiment = Counter(r["judge"]["sentiment"] for r in ok if r.get("judge"))
    return {
        "by_engine": {k: block(v) for k, v in by_engine.items()},
        "by_tag": {t: block(v) for t, v in tags.items()},
        "top_cited_domains": domains.most_common(30),
        "brand_pages_cited": own_pages.most_common(20),
        "top_fanout_queries": queries.most_common(30),
        "prompts_brand_missing": sorted(set(missed)),
        "competitors_winning_when_brand_missing": competitor_wins.most_common(),
        "sentiment": dict(sentiment),
        "errors": [{"engine": r["engine"], "prompt": r["prompt"], "error": r["answer"]["error"]}
                   for r in records if r["answer"].get("error")],
    }


def save(result: dict, out_dir: str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = result["ran_at"].replace(":", "").replace("-", "")[:15]
    path = out / f"visibility-{stamp}.json"
    path.write_text(json.dumps(result, indent=2))
    # Append a one-line summary for trend charts.
    brand_all = next((e for e in result["summary"]["by_engine"].get("all", {}).get("entities", []) if e["is_brand"]), None)
    with open(out / "visibility-history.jsonl", "a") as f:
        f.write(json.dumps({"ran_at": result["ran_at"], "brand": result["brand"], "all": brand_all,
                            "by_engine": {k: next((e for e in v["entities"] if e["is_brand"]), None)
                                          for k, v in result["summary"]["by_engine"].items()}}) + "\n")
    return path
