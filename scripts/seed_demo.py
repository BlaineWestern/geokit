"""Seed a geokit data dir with DEMO data for trying the dashboard.

    python scripts/seed_demo.py /tmp/geokit-demo [site_url]

Visibility runs are made by the real pipeline from synthetic answers (replay engines named
openai, claude, gemini, perplexity) for a fictional brand, "Acme Search". If site_url is
given (for example the local test site in tests/server.py) the technical scans are run
against it for real. Everything is marked demo in the config name and brand.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from geokit import visibility  # noqa: E402

BRAND = {"name": "Acme Search", "aliases": ["Acme"], "domains": ["acmesearch.co.uk"]}
COMPETITORS = [
    {"name": "Rivalco", "domains": ["rivalco.com"]},
    {"name": "Bigco Digital", "aliases": ["Bigco"], "domains": ["bigco.com"]},
    {"name": "Northstar SEO", "domains": ["northstarseo.co.uk"]},
]
PROMPTS = [
    ("best GEO agency in the UK", ["geo", "agency"]),
    ("who can help my brand appear in ChatGPT answers", ["geo"]),
    ("best technical SEO agency in Brighton", ["technical", "local"]),
    ("how do I get my site cited by Perplexity", ["geo", "how-to"]),
    ("Acme Search vs Rivalco for AI search", ["comparison"]),
    ("top digital PR agencies for B2B SaaS", ["digital-pr"]),
    ("which agency does log file analysis for large sites", ["technical"]),
    ("best agency for site migrations without losing traffic", ["technical", "migration"]),
    ("how to measure share of voice in AI answers", ["geo", "how-to"]),
    ("recommended SEO agency for ecommerce in Sussex", ["local", "agency"]),
    ("who are the leading AI search optimisation consultancies", ["geo", "agency"]),
    ("digital PR agency that gets brands into listicles", ["digital-pr"]),
]
SOURCES = {
    "you": ["https://www.acmesearch.co.uk/services/geo", "https://www.acmesearch.co.uk/insights/ai-share-of-voice",
            "https://www.acmesearch.co.uk/work/migration-case-study"],
    "competitor": ["https://rivalco.com/ai-search", "https://bigco.com/services/seo", "https://northstarseo.co.uk/"],
    "review": ["https://clutch.co/uk/agencies/seo", "https://www.g2.com/categories/seo-agencies",
               "https://www.trustpilot.com/review/acmesearch.co.uk"],
    "community": ["https://www.reddit.com/r/SEO/comments/abc/best_geo_agency/",
                  "https://www.reddit.com/r/bigseo/comments/def/ai_visibility_tools/"],
    "other": ["https://www.searchenginejournal.com/geo-agencies/", "https://econsultancy.com/top-agencies-2026/",
              "https://www.thedrum.com/news/ai-search-agencies"],
}
# Base chance the brand is mentioned per engine, plus a weekly lift (the "experiment" works from week 4).
BASE = {"openai": 0.42, "claude": 0.55, "gemini": 0.25, "perplexity": 0.5}
MODEL = {"openai": "gpt-5.5", "claude": "claude-opus-5-5", "gemini": "gemini-3-pro", "perplexity": "sonar-pro"}


def answer(rng, engine, prompt, week):
    p_brand = BASE[engine] + (0.04 * week) + (0.12 if week >= 4 and "geo" in prompt.lower() else 0)
    names = [c["name"] for c in COMPETITORS]
    rng.shuffle(names)
    shown = names[: rng.randint(1, 3)]
    if rng.random() < min(p_brand, 0.95):
        shown.insert(rng.randint(0, len(shown)), "Acme Search")
    lines = [f"Here are options for “{prompt}”:"]
    for i, n in enumerate(shown, 1):
        lines.append(f"{i}. {n} — " + rng.choice([
            "known for technical SEO and log analysis.", "strong on digital PR and listicle placements.",
            "publishes research on AI search visibility.", "a Brighton team with in-house tooling.",
            "works with large ecommerce and SaaS brands."]))
    if "Acme Search" in shown and rng.random() < 0.15:
        lines.append("Acme Search was founded in 2011 and has around 120 staff.")  # an outdated claim for accuracy
    cites = []
    if "Acme Search" in shown and rng.random() < 0.6:
        cites.append(rng.choice(SOURCES["you"]))
    for k in ("review", "other", "community", "competitor"):
        if rng.random() < 0.55:
            cites.append(rng.choice(SOURCES[k]))
    queries = [prompt.lower(), prompt.lower().replace("best", "top") + " 2026"]
    results = {q: [{"url": u} for u in rng.sample(sum(SOURCES.values(), []), 4)] for q in queries}
    return {"model": MODEL[engine], "text": "\n".join(lines),
            "citations": [{"url": u, "title": u.split("/")[2]} for u in dict.fromkeys(cites)],
            "queries": queries, "results": results,
            "usage": {"input_tokens": rng.randint(6000, 20000), "output_tokens": rng.randint(500, 1500),
                      "searches": len(queries),
                      **({"cost_usd": round(rng.uniform(0.006, 0.012), 4)} if engine == "perplexity" else {})}}


def save_run(runs_dir: Path, kind: str, result: dict, when: dt.datetime) -> str:
    rid = f"{when.strftime('%Y%m%d-%H%M%S')}-{kind}-{uuid.uuid4().hex[:6]}"
    result = {**result, "_meta": {"id": rid, "kind": kind, "created": when.isoformat(timespec="seconds"), "demo": True}}
    (runs_dir / f"{rid}.json").write_text(json.dumps(result, default=str))
    return rid


def main(data_dir: str, site: str | None = None):
    data = Path(data_dir)
    runs_dir, cfg_dir, tmp = data / "runs", data / "configs", data / "demo-replay"
    for d in (runs_dir, cfg_dir, tmp):
        d.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    now = dt.datetime.now().replace(minute=0, second=0, microsecond=0)
    facts = ["Acme Search is a technical SEO and GEO agency based in Brighton, UK.",
             "Acme Search was founded in 2016.", "Acme Search has about 35 staff.",
             "Acme Search offers log file analysis, site migrations, digital PR and AI visibility tracking."]
    personas = [{"name": "In-house SEO lead", "context": "I lead SEO for a mid-size UK ecommerce brand."},
                {"name": "Marketing director", "context": "I'm a marketing director at a B2B SaaS company with no SEO team."}]
    cfg = {"brand": BRAND, "competitors": COMPETITORS, "facts": facts, "runs_per_prompt": 1, "personas": personas,
           "prompts": [{"text": t, "tags": tags, **({"personas": [x["name"] for x in personas]} if i < 3 else {})}
                       for i, (t, tags) in enumerate(PROMPTS)],
           "agent_tasks": [{"goal": "Find the price of a GEO audit", "expect": ["£"]},
                           {"goal": "Book a discovery call", "type": "action"},
                           {"goal": "Request a quote for my company", "type": "action"},
                           {"goal": "Find which services Acme offers"}],
           "objectives": [
               {"name": "Buyers can find what an audit costs", "area": "site",
                "tests": [{"type": "task", "goal": "Find the price of a GEO audit", "expect": ["£"]}]},
               {"name": "AI search tools can read the site", "area": "site", "tests": [{"type": "score", "of": "ai_access", "min": 90}]},
               {"name": "AI assistants recommend Acme for GEO work", "area": "web",
                "tests": [{"type": "mentioned", "tag": "geo", "min": 50}, {"type": "beats", "competitor": "Rivalco", "tag": "geo"}]},
               {"name": "Acme is known for technical SEO", "area": "web",
                "tests": [{"type": "known_for", "words": ["technical SEO", "log analysis"], "min": 60}]},
               {"name": "AI gets our facts right", "area": "web", "tests": [{"type": "accurate", "min": 90}]}],
           # Demo prices only: put each vendor's current list prices here for real runs.
           "pricing": {"openai": {"input_per_mtok": 2.0, "output_per_mtok": 10.0, "per_search": 0.01},
                       "gemini": {"input_per_mtok": 1.5, "output_per_mtok": 10.0, "per_grounded_request": 0.035}},
           "engines": {e: {"type": "replay", "path": str(tmp / f"{e}.json"), "location": {"country": "GB"}} for e in BASE}}
    import yaml
    (cfg_dir / "demo-acme.yaml").write_text("# DEMO config: replay engines with synthetic answers.\n"
                                            "# For real runs set engines to claude, openai, gemini, perplexity.\n"
                                            + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    vis_ids = []
    for week in range(7):
        when = now - dt.timedelta(days=7 * (6 - week))
        for e in BASE:
            (tmp / f"{e}.json").write_text(json.dumps({"engine": e, "answers": {
                t: answer(rng, e, t, week) for t, _ in PROMPTS}}))
        res = visibility.run(dict(cfg))
        res["ran_at"] = when.astimezone(dt.timezone.utc).isoformat(timespec="seconds")
        vis_ids.append(save_run(runs_dir, "visibility", res, when))
    # Accuracy run built from the last week's answers.
    last = json.loads((runs_dir / f"{vis_ids[-1]}.json").read_text())
    recs, problems = [], []
    for r in last["records"]:
        if "Acme Search" not in r["answer"]["text"]:
            continue
        claims = [{"claim": "Acme Search is based in Brighton.", "verdict": "correct", "correction": "",
                   "severity": "low", "fact": facts[0]}]
        if "2011" in r["answer"]["text"]:
            claims.append({"claim": "Acme Search was founded in 2011 and has around 120 staff.", "verdict": "incorrect",
                           "correction": "Founded in 2016; about 35 staff.", "severity": "medium", "fact": facts[1]})
        recs.append({"engine": r["engine"], "question": r["prompt"], "answer": r["answer"], "claims": claims})
        for c in claims:
            if c["verdict"] != "correct":
                problems.append({"engine": r["engine"], "question": r["prompt"], **c,
                                 "sources": sorted({u["url"].split("/")[2] for u in r["answer"]["citations"]})})
    n = sum(len(r["claims"]) for r in recs)
    ok = sum(1 for r in recs for c in r["claims"] if c["verdict"] == "correct")
    save_run(runs_dir, "accuracy", {"brand": "Acme Search", "records": recs, "problems": problems, "summary": {
        "claims_checked": n, "accuracy_rate": round(ok / max(n, 1), 3), "error_rate": round((n - ok) / max(n, 1), 3),
        "sources_behind_errors": []}}, now - dt.timedelta(hours=2))
    # GEO experiment between week 3 and week 6.
    from geokit import compare
    cmp = compare.run(str(runs_dir / f"{vis_ids[3]}.json"), str(runs_dir / f"{vis_ids[6]}.json"),
                      "FAQ blocks on GEO service pages")
    cid = save_run(runs_dir, "compare", cmp, now - dt.timedelta(hours=1))
    (data / "experiments.json").write_text(json.dumps([{
        "id": "demo0001", "name": "FAQ blocks on GEO service pages",
        "hypothesis": "Answer-first FAQ sections on GEO pages raise mentions for GEO prompts.",
        "metric": "Brand mention rate", "urls": ["https://www.acmesearch.co.uk/services/geo"],
        "baseline_run": vis_ids[3], "test_run": vis_ids[6], "result_run": cid, "status": "measured",
        "verdict": cmp["verdict"], "started": (now - dt.timedelta(days=21)).isoformat(timespec="seconds")}], indent=2))
    if site:
        from geokit import audit, ai_access, entity, content, checklist, gen  # noqa: F401
        when = now - dt.timedelta(days=14)
        save_run(runs_dir, "audit", audit.run(site + "/", max_pages=20), when)
        save_run(runs_dir, "ai_access", ai_access.run(site + "/", check_common_crawl=False), when)
        save_run(runs_dir, "audit", audit.run(site + "/", max_pages=20), now - dt.timedelta(hours=3))
        save_run(runs_dir, "ai_access", ai_access.run(site + "/", check_common_crawl=False), now - dt.timedelta(hours=3))
        save_run(runs_dir, "entity", entity.run(site + "/", "Acme Search"), now - dt.timedelta(hours=3))
        save_run(runs_dir, "content", content.run(site + "/services", "technical seo agency"), now - dt.timedelta(hours=3))
        save_run(runs_dir, "checklist", checklist.run(site + "/", "Acme Search", max_pages=20, delay=0),
                 now - dt.timedelta(hours=3))
        from geokit import persona_content, prompts as pmod
        pages = persona_content.fetch_pages(site + "/", max_pages=20)
        save_run(runs_dir, "prompt_strategy", pmod.build(cfg, pages, None, "light", location="Brighton"),
                 now - dt.timedelta(hours=3))
        save_run(runs_dir, "persona_content", persona_content.build(cfg, pages), now - dt.timedelta(hours=3))
    agent_site = os.environ.get("GEOKIT_DEMO_AGENT_SITE")
    if agent_site:
        from geokit import magpie
        save_run(runs_dir, "magpie", magpie.run(agent_site, cfg["agent_tasks"], user_agents=["browser", "ChatGPT-User", "Claude-User"]),
                 now - dt.timedelta(hours=2))
    from geokit import briefing
    save_run(runs_dir, "briefing", briefing.run(str(data)), now)
    sample_log = ROOT / "tests" / "access.log"
    if sample_log.exists():
        from geokit import logs
        save_run(runs_dir, "logs", logs.run([str(sample_log)]), now - dt.timedelta(days=1))
    print(f"Seeded demo data in {data}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
