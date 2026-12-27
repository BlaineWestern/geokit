"""Persona-led content check: does the site answer each audience's questions?

Propellernet's "AI Persona-Led Content" tests how well content answers each
audience's questions in AI, then recommends rewrites or new pages. geokit does
the same from the brand config:

1. For every tracked prompt (and each persona that asks it), find the page on
   the site that answers it best, by BM25 over the crawled page text.
2. Score that page on what makes a passage easy for AI to lift and cite:
   relevance, a direct answer near the top, question-style headings, lists or
   tables, a named author and date, and words that speak to the persona.
3. Say what to do: create a page, add a direct answer, restructure, or speak
   to the persona. With --visibility, also show whether AI already cites that
   page for the prompt.
4. Optional (paid): Claude drafts the opening answer to add.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from bs4 import BeautifulSoup

from .http import Http
from .page import parse

STOP = set("a an the of to in on for and or with my your our we i is are be can do how what where when who which "
           "best top it as at by from that this me you need should does any good about into get".split())


def toks(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP and len(w) > 1]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.avg = sum(len(d) for d in docs) / max(1, len(docs))
        df = Counter(w for d in docs for w in set(d))
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, q: list[str]) -> list[float]:
        out = []
        for d, tf in zip(self.docs, self.tf):
            s = 0.0
            for w in q:
                f = tf.get(w, 0)
                if f:
                    s += self.idf.get(w, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append(s)
        return out


def page_text(html: str) -> tuple[str, list[str]]:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript", "nav", "footer", "header", "template", "svg"]):
        t.decompose()
    body = soup.find("main") or soup.find("article") or soup.body or soup
    text = re.sub(r"\s+", " ", body.get_text(" ", strip=True))
    heads = [h.get_text(" ", strip=True) for h in body.find_all(["h2", "h3"])]
    return text, heads


THIN_WORDS = 150


def score_page(prompt: str, persona: dict | None, page: dict, rel: float,
               brand_terms: set[str] = frozenset()) -> tuple[int, list[dict], list[str]]:
    """0-100 answerability score, the checks behind it, and recommendations.
    The brand's own name doesn't count as covering the question: every page of the site says it."""
    q = set(toks(prompt)) - set(brand_terms) or set(toks(prompt))
    text, heads, sig = page["text"], page["headings"], page["signals"]
    first = toks(" ".join(text.split()[:120]))
    early = len(q & set(first)) / len(q) if q else 0
    coverage = len(q & set(toks(text))) / len(q) if q else 0
    qheads = [h for h in heads if h.strip().endswith("?") or re.match(r"^(how|what|why|which|who|when|can|is|does)\b", h, re.I)]
    matching_head = any(len(q & set(toks(h))) >= max(1, len(q) // 2) for h in heads)
    structure = (sig.get("lists", 0) > 0) + (sig.get("tables", 0) > 0) + (len(qheads) > 0)
    trust = bool(sig.get("author")) + bool(sig.get("date_modified") or sig.get("date_published"))
    pw = set(toks(persona["context"])) - {"lead", "work", "team", "company", "run"} if persona else set()
    persona_fit = len(pw & set(toks(text))) / len(pw) if pw else None
    n_words = len(text.split())
    checks = [
        {"check": "Covers the question's key terms", "value": round(coverage, 2), "ok": coverage >= 0.7},
        {"check": f"Enough text to answer ({THIN_WORDS}+ words)", "value": n_words, "ok": n_words >= THIN_WORDS},
        {"check": "Answers near the top (first 120 words)", "value": round(early, 2), "ok": early >= 0.5},
        {"check": "A heading matches the question", "value": matching_head, "ok": matching_head},
        {"check": "Lists, tables or question headings", "value": structure, "ok": structure >= 2},
        {"check": "Named author and date", "value": trust, "ok": trust == 2},
    ]
    if persona_fit is not None:
        checks.append({"check": f"Speaks to {persona['name']}", "value": round(persona_fit, 2), "ok": persona_fit >= 0.3})
    score = 30 * min(1, coverage) + 25 * min(1, early * 1.5) + 15 * matching_head + 15 * structure / 3 + 5 * trust / 2
    score += 10 * (persona_fit if persona_fit is not None else 1)
    if coverage < 0.5:
        score = min(score, 25)
    if n_words < THIN_WORDS:
        score = min(score, 35)
    recs = []
    if coverage < 0.5 or rel <= 0:
        recs.append("No page really covers this. Create one built around this question.")
    else:
        if n_words < THIN_WORDS:
            recs.append(f"The page has only {n_words} words: too little for an AI answer to quote. Add a real answer.")
        if not matching_head:
            recs.append(f"Add an H2 phrased like the question: \"{prompt[:1].upper() + prompt[1:]}?\"")
        if early < 0.5:
            recs.append("Put a direct 2–3 sentence answer at the top of the page or under that heading.")
        if structure < 2:
            recs.append("Break the answer into a list or comparison table that can be quoted on its own.")
        if trust < 2:
            recs.append("Show a named author with credentials and a last-updated date.")
        if persona_fit is not None and persona_fit < 0.3:
            recs.append(f"Speak to {persona['name']}: mention their situation ({persona['context'][:80]}) and give an example for them.")
    return round(min(100, score)), checks, recs


def build(cfg: dict, pages: list[dict], visibility_runs: list[dict] | None = None,
          use_claude: bool = False) -> dict:
    """pages: [{url, title, text, headings, signals}]"""
    personas = {p["name"]: p for p in cfg.get("personas") or [] if isinstance(p, dict) and p.get("name")}
    docs = [toks(p["title"] + " " + " ".join(p["headings"]) + " " + p["text"]) for p in pages]
    bm = BM25(docs) if docs else None
    cited = Counter()
    for run in visibility_runs or []:
        for r in run.get("records", []):
            for u in r.get("analysis", {}).get("entities", {}).get(cfg["brand"]["name"], {}).get("cited_urls", []):
                cited[(r["prompt"], u.rstrip("/"))] += 1
    brand_terms = set(toks(" ".join([cfg["brand"]["name"]] + list(cfg["brand"].get("aliases", []))
                                    + [d.split(".")[0].removeprefix("www") for d in cfg["brand"].get("domains", [])])))
    rows = []
    for p in cfg.get("prompts", []):
        text = p["text"] if isinstance(p, dict) else str(p)
        want = p.get("personas") if isinstance(p, dict) else None
        who = list(personas) if want in ("all", ["all"]) else [w for w in (want or []) if w in personas]
        for name in who or [None]:
            persona = personas.get(name) if name else None
            q = toks(text + " " + (persona["context"] if persona else ""))
            qt = [t for t in toks(text) if t not in brand_terms] or toks(text)
            sc = bm.scores(qt) if bm else []
            best = max(range(len(sc)), key=lambda i: sc[i]) if sc else None
            if best is None or sc[best] <= 0:
                rows.append({"prompt": text, "persona": name, "page": None, "score": 0, "relevance": 0,
                             "checks": [], "recommendations": ["No page covers this. Create one built around this question."],
                             "ai_cites_page": 0})
                continue
            pg = pages[best]
            s, checks, recs = score_page(text, persona, pg, sc[best], brand_terms)
            alt = sorted(range(len(sc)), key=lambda i: -sc[i])[1:3]
            rows.append({"prompt": text, "persona": name, "page": pg["url"], "title": pg["title"], "score": s,
                         "relevance": round(sc[best], 2), "checks": checks, "recommendations": recs,
                         "other_pages": [pages[i]["url"] for i in alt if sc[i] > 0],
                         "ai_cites_page": cited.get((text, pg["url"].rstrip("/")), 0), "_q": q})
    if use_claude:
        for r in sorted([r for r in rows if r["page"] and r["score"] < 60], key=lambda r: r["score"])[:10]:
            r["draft_answer"] = _draft(cfg["brand"]["name"], r, next(p for p in pages if p["url"] == r["page"]),
                                       personas.get(r["persona"]) if r["persona"] else None)
    for r in rows:
        r.pop("_q", None)
    gaps = [r for r in rows if not r["page"] or r["score"] < 40]
    by_persona = {}
    for r in rows:
        k = r["persona"] or "general"
        b = by_persona.setdefault(k, {"prompts": 0, "avg_score": 0, "gaps": 0})
        b["prompts"] += 1
        b["avg_score"] += r["score"]
        b["gaps"] += 1 if (not r["page"] or r["score"] < 40) else 0
    for b in by_persona.values():
        b["avg_score"] = round(b["avg_score"] / b["prompts"])
    rows.sort(key=lambda r: r["score"])
    return {"brand": cfg["brand"]["name"], "pages_checked": len(pages), "prompts_checked": len(rows),
            "summary": {"avg_score": round(sum(r["score"] for r in rows) / len(rows)) if rows else None,
                        "gaps": len(gaps),
                        "new_pages_needed": sum(1 for r in rows if not r["page"] or r["relevance"] <= 0
                                                or any(x.startswith("No page") for x in r["recommendations"])),
                        "by_persona": by_persona},
            "rows": rows}


def _draft(brand: str, row: dict, page: dict, persona: dict | None) -> str:
    from . import claude
    schema = {"type": "object", "properties": {"heading": {"type": "string"}, "answer": {"type": "string"}},
              "required": ["heading", "answer"], "additionalProperties": False}
    who = f" The reader: {persona['context']}" if persona else ""
    prompt = (f"Write the opening answer {brand} should add to the page \"{page['title']}\" ({page['url']}) so it "
              f"directly answers: \"{row['prompt']}\".{who}\nUse only facts in the page text below; where a fact is "
              f"missing, write [add: ...]. Give an H2 phrased like the question and a 2-4 sentence answer.\n\n"
              f"<page>\n{page['text'][:6000]}\n</page>")
    try:
        d = claude.judge_json(prompt, schema, effort="medium")
        return f"## {d['heading']}\n\n{d['answer']}"
    except Exception as e:  # noqa: BLE001
        return f"(Draft failed: {e})"


def fetch_pages(site_url: str, max_pages: int = 60, progress=None) -> list[dict]:
    from . import audit
    http = Http()
    cr = audit.crawl(site_url, max_pages=max_pages, http=http, progress=progress)
    out, seen = [], set()
    for url, rec in cr["pages"].items():
        if not rec.get("signals"):
            continue
        f = http.get(url)
        if not (f.ok and f.text):
            continue
        if audit.page_identity(f.final_url) in seen:
            continue
        seen.add(audit.page_identity(f.final_url))
        text, heads = page_text(f.text)
        sig = parse(f.final_url, f.text).to_dict()
        out.append({"url": f.final_url, "title": sig.get("title") or "", "text": text, "headings": heads, "signals": sig})
    return out


def run(cfg_path: str, site_url: str, visibility_paths: list[str] | None = None, use_claude: bool = False,
        max_pages: int = 60, progress=None) -> dict:
    import json
    from . import visibility
    cfg = visibility.load_config(cfg_path)
    runs = [json.load(open(p)) for p in visibility_paths or []]
    res = build(cfg, fetch_pages(site_url, max_pages, progress), runs, use_claude)
    res["site"] = site_url
    return res
