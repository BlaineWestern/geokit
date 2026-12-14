"""AiPR target list: which third-party pages do AI engines cite, and which of
them mention your competitors but not you?

Takes one or more `geokit visibility` results, gathers every cited URL that is
not your own or a competitor's site, groups them by domain and type (listicles,
reviews, forums, news, directories, Wikipedia, video), and ranks them by how
often AI engines cite them. With --fetch it reads each page and flags the ones
that name competitors but not you: the warmest outreach targets. With --brief,
Claude drafts a pitch angle per target that wraps the brand in the context of
the prompts you want to win (Reboot's "context wrapping").
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from .http import Http
from .visibility import domain_of

TYPES = [
    ("forum", re.compile(r"reddit\.com|quora\.com|forum|community\.|stackexchange|mumsnet|discord", re.I)),
    ("review", re.compile(r"trustpilot|g2\.com|capterra|clutch\.co|tripadvisor|reviews\.io|feefo|glassdoor|sortlist|designrush|goodfirms|themanifest", re.I)),
    ("video", re.compile(r"youtube\.com|youtu\.be|tiktok\.com|vimeo", re.I)),
    ("wiki", re.compile(r"wikipedia\.org|wikidata\.org", re.I)),
    ("directory", re.compile(r"yell\.com|yelp\.|companieshouse|company-information|crunchbase|linkedin\.com|bcorporation", re.I)),
]
LISTICLE = re.compile(r"\b(best|top\s*\d+|\d+\s*(best|top)|vs\.?|versus|alternatives?|compared|ranking|leading)\b", re.I)

BRIEF_SCHEMA = {
    "type": "object",
    "properties": {"briefs": {"type": "array", "items": {"type": "object", "properties": {
        "domain": {"type": "string"}, "angle": {"type": "string"}, "context_wrap": {"type": "string"},
        "asset": {"type": "string"}}, "required": ["domain", "angle", "context_wrap", "asset"],
        "additionalProperties": False}}},
    "required": ["briefs"], "additionalProperties": False,
}


def classify(url: str, title: str) -> str:
    for name, rx in TYPES:
        if rx.search(url):
            return name
    if LISTICLE.search(title or "") or LISTICLE.search(url.replace("-", " ")):
        return "listicle"
    return "publication"


def run(result_paths: list[str], fetch: bool = False, brief: bool = False, limit: int = 60) -> dict:
    results = [json.loads(Path(p).read_text()) for p in result_paths]
    brand = results[0]["brand"]
    own, rivals = set(), set()
    for e in results[0].get("entities", []):
        (own if e["is_brand"] else rivals).update(e["domains"])
    ents = [e["name"] for e in results[0].get("entities", [])] or \
        (list((results[0]["records"][0].get("analysis") or {}).get("entities", {}).keys()) if results[0]["records"] else [])
    targets = defaultdict(lambda: {"urls": defaultdict(lambda: {"count": 0, "title": "", "prompts": set()}),
                                   "citations": 0, "prompts": set(), "engines": set(), "named_in_answer": defaultdict(int)})
    for res in results:
        for rec in res["records"]:
            an = rec.get("analysis")
            if not an:
                continue
            for name, e in an["entities"].items():
                for u in e["cited_urls"]:
                    (own if name == brand else rivals).add(domain_of(u))
            named = [n for n, e in an["entities"].items() if e["mentioned"]]
            for c in rec["answer"]["citations"]:
                url = c.get("url") or ""
                d = domain_of(c.get("domain") or url)
                if not d:
                    continue
                t = targets[d]
                t["citations"] += 1
                t["prompts"].add(rec["prompt"])
                t["engines"].add(rec["engine"])
                for n in named:
                    t["named_in_answer"][n] += 1
                u = t["urls"][url]
                u["count"] += 1
                u["title"] = u["title"] or c.get("title", "")
                u["prompts"].add(rec["prompt"])
    rows = []
    for d, t in targets.items():
        if any(d == x or d.endswith("." + x) for x in own | rivals):
            continue
        top_url, info = max(t["urls"].items(), key=lambda kv: kv[1]["count"])
        rows.append({
            "domain": d, "citations": t["citations"], "type": classify(top_url, info["title"]),
            "prompts": sorted(t["prompts"]), "engines": sorted(t["engines"]),
            "urls": [{"url": u, "title": i["title"], "count": i["count"]} for u, i in
                     sorted(t["urls"].items(), key=lambda kv: -kv[1]["count"])[:5]],
            "brand_named_in_answers": t["named_in_answer"].get(brand, 0),
        })
    rows.sort(key=lambda r: -r["citations"])
    rows = rows[:limit]

    if fetch:
        http = Http()
        pats = {n: re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])", re.I) for n in ents}
        for r in rows:
            f = http.browser_get(r["urls"][0]["url"])
            if not f.ok:
                r["page_check"] = {"status": f.status}
                continue
            found = [n for n, p in pats.items() if p.search(f.text or "")]
            r["page_check"] = {"status": f.status, "names_on_page": found, "brand_on_page": brand in found,
                               "competitors_on_page": [n for n in found if n != brand]}
            r["priority"] = ("high" if not r["page_check"]["brand_on_page"] and r["page_check"]["competitors_on_page"]
                             else "medium" if not r["page_check"]["brand_on_page"] else "low")

    out = {"brand": brand, "sources": result_paths, "targets": rows,
           "by_type": {k: sum(1 for r in rows if r["type"] == k) for k in
                       ["listicle", "publication", "review", "forum", "directory", "wiki", "video"]}}
    if brief and rows:
        from . import claude
        top = rows[:15]
        prompt = (
            f"You are planning AI-focused digital PR (AiPR) for the brand \"{brand}\". AI engines cite the sites below "
            "when answering the prompts listed with each. For each site, suggest a pitch angle, one sentence of "
            "'context wrap' (how a mention of the brand should be phrased so it ties the brand to those prompts), and "
            "the asset to offer (data study, expert quote, guest article, product for review, listicle inclusion). "
            "Be specific and realistic.\n\n" +
            "\n".join(f"- {r['domain']} ({r['type']}; cited {r['citations']}x) for prompts: {'; '.join(r['prompts'][:4])}"
                      for r in top))
        try:
            out["briefs"] = claude.judge_json(prompt, BRIEF_SCHEMA, effort="medium")["briefs"]
        except Exception as e:  # noqa: BLE001
            out["brief_error"] = str(e)
    return out
