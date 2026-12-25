"""Search Console prompt mining (Reboot Online's GSC method, automated).

Reads a Search Console "Queries" export (CSV) and sorts queries into the
prompt-like groups AI answers serve: questions, how-to, what-is, comparisons,
long-tail (5+ words) and very long (8+ words). Reports clicks and impressions
per group, the content action each group calls for, and a ready-made prompt
set for `geokit visibility`.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict

GROUPS = {
    "question": re.compile(r"^(who|what|when|where|why|how|which|does|do|can|could|is|are|should|will|would)\b", re.I),
    "how_to": re.compile(r"^(how to|how do|how does|how can|how much|how many|how long)\b", re.I),
    "what_is": re.compile(r"^(what is|what are|what's|whats|what does)\b", re.I),
    "comparison": re.compile(r"\b(best|top|vs|versus|compared? to|comparison|alternative|alternatives|review|reviews)\b", re.I),
    "long_tail": None,   # 5+ words
    "very_long": None,   # 8+ words, the most prompt-like
}

ACTIONS = {
    "question": "Add an FAQ block with direct, one-paragraph answers and FAQPage schema.",
    "how_to": "Add step-by-step sections (numbered lists, HowTo schema where it fits) and process detail.",
    "what_is": "Open pages with a plain one-to-two sentence definition before going deeper.",
    "comparison": "Build decision-stage content: comparison tables, pros and cons, 'best X for Y' pages, and get listed in third-party 'best X' lists.",
    "long_tail": "Add supporting sections that answer specific sub-questions (these look like AI fan-out queries).",
    "very_long": "These read like prompts typed into AI tools. Use them as tracked prompts and write sections that answer each one.",
}

COLS = {
    "query": ["top queries", "query", "queries", "search query", "keys"],
    "clicks": ["clicks", "url clicks"],
    "impressions": ["impressions"],
    "ctr": ["ctr", "url ctr"],
    "position": ["position", "average position", "avg. position"],
}


def _num(v):
    v = (v or "").strip().replace(",", "").replace("%", "")
    try:
        return float(v)
    except ValueError:
        return 0.0


def read(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rdr = csv.DictReader(f)
        lower = {h.lower().strip(): h for h in rdr.fieldnames or []}
        pick = {k: next((lower[c] for c in cands if c in lower), None) for k, cands in COLS.items()}
        if not pick["query"]:
            raise ValueError(f"No query column found. Columns: {rdr.fieldnames}")
        rows = []
        for r in rdr:
            q = (r.get(pick["query"]) or "").strip()
            if q:
                rows.append({"query": q, "clicks": _num(r.get(pick["clicks"])) if pick["clicks"] else 0,
                             "impressions": _num(r.get(pick["impressions"])) if pick["impressions"] else 0,
                             "position": _num(r.get(pick["position"])) if pick["position"] else None})
        return rows


def classify(q: str) -> list[str]:
    words = len(q.split())
    out = [g for g, rx in GROUPS.items() if rx and rx.search(q)]
    if words >= 5:
        out.append("long_tail")
    if words >= 8:
        out.append("very_long")
    return out


def run(path: str, brand_terms: list[str] | None = None, prompt_count: int = 25) -> dict:
    return analyse(read(path), path, brand_terms, prompt_count)


def analyse(rows: list[dict], source: str, brand_terms: list[str] | None = None, prompt_count: int = 25) -> dict:
    """Mine query rows ({query, clicks, impressions, position}) from a CSV or the live API."""
    brand_rx = re.compile("|".join(re.escape(b) for b in brand_terms), re.I) if brand_terms else None
    tot_c = sum(r["clicks"] for r in rows) or 1
    tot_i = sum(r["impressions"] for r in rows) or 1
    groups = defaultdict(list)
    for r in rows:
        r["groups"] = classify(r["query"])
        r["branded"] = bool(brand_rx and brand_rx.search(r["query"]))
        for g in r["groups"]:
            groups[g].append(r)
    summary = []
    for g in GROUPS:
        rs = groups.get(g, [])
        c, i = sum(r["clicks"] for r in rs), sum(r["impressions"] for r in rs)
        summary.append({
            "group": g, "queries": len(rs), "clicks": int(c), "impressions": int(i),
            "click_share": round(c / tot_c, 3), "impression_share": round(i / tot_i, 3),
            "ctr": round(c / i, 4) if i else 0.0, "action": ACTIONS[g],
            "top": sorted(rs, key=lambda r: -r["impressions"])[:15],
        })
    # Candidate prompts: non-branded question, comparison or very long queries with the most impressions.
    cands = [r for r in rows if not r["branded"] and
             set(r["groups"]) & {"question", "comparison", "very_long", "how_to", "what_is"}]
    cands.sort(key=lambda r: -r["impressions"])
    prompts = []
    for r in cands[:prompt_count]:
        tag = next((g for g in ("comparison", "how_to", "what_is", "question", "very_long") if g in r["groups"]), "gsc")
        prompts.append({"text": r["query"], "tags": ["gsc", tag]})
    # High impressions, low CTR: likely answered on the results page (AI Overviews or snippets).
    zero_click = sorted([r for r in rows if r["impressions"] >= 100 and r["clicks"] / max(r["impressions"], 1) < 0.01],
                        key=lambda r: -r["impressions"])[:25]
    return {"source": source, "total_queries": len(rows), "total_clicks": int(tot_c), "total_impressions": int(tot_i),
            "groups": summary, "suggested_prompts": prompts, "low_ctr_queries": zero_click}
