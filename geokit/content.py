"""On-page GEO check: how "liftable" is a page for AI answers on a target query?

Without an API key it scores the page's structure: answer-first intro, question
headings, lists and tables, author and dates, schema, depth and passage size.

With Claude (--fanout) it also predicts the sub-queries an AI engine would run
for the target query (or uses ones you captured with `geokit visibility`) and
grades whether the page answers each one, so you get a content gap list.
"""
from __future__ import annotations

import re

from .http import Http
from .page import parse

FANOUT_SCHEMA = {
    "type": "object",
    "properties": {
        "subqueries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "coverage": {"type": "string", "enum": ["answered", "partial", "missing"]},
                    "evidence": {"type": "string"},
                    "fix": {"type": "string"},
                },
                "required": ["query", "coverage", "evidence", "fix"],
                "additionalProperties": False,
            },
        },
        "answer_first": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": ["subqueries", "answer_first", "summary"],
    "additionalProperties": False,
}


def structure_score(sig) -> tuple[int, list[dict]]:
    checks = [
        ("Has a single clear H1", len(sig.h1) == 1, 10),
        ("At least 300 words in the HTML", sig.word_count >= 300, 10),
        ("Question-style subheadings (3+)", sig.question_headings >= 3, 10),
        ("Uses lists", sig.lists >= 1, 8),
        ("Uses a table (comparisons, specs, prices)", sig.tables >= 1, 7),
        ("Structured data present", bool(sig.schema_types), 10),
        ("FAQ or Q&A structure", sig.faq_like, 5),
        ("Named author", bool(sig.author), 10),
        ("Published or updated date in schema", bool(sig.date_published or sig.date_modified), 10),
        ("Meta description present", bool(sig.meta_description), 5),
        ("Good heading depth (H2s present)", any(l == 2 for l, _ in sig.headings), 10),
        ("Readable without JavaScript", not sig.has_noscript_shell and sig.word_count > 100, 5),
    ]
    score = sum(w for _, ok, w in checks if ok)
    return score, [{"check": n, "pass": ok, "weight": w} for n, ok, w in checks]


def visible_text(html: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript", "template", "svg", "nav", "footer"]):
        t.decompose()
    lines = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th"]):
        txt = " ".join(el.get_text(" ").split())
        if txt:
            prefix = "#" * int(el.name[1]) + " " if re.match(r"h\d", el.name) else ""
            lines.append(prefix + txt)
    return "\n".join(lines)


def run(url: str, query: str | None = None, fanout: bool = False, subqueries: list[str] | None = None) -> dict:
    http = Http()
    f = http.browser_get(url)
    if not f.ok:
        return {"url": url, "error": f.error or f"HTTP {f.status}"}
    sig = parse(f.final_url, f.text)
    score, checks = structure_score(sig)
    out = {"url": url, "query": query, "structure_score": score, "checks": checks,
           "word_count": sig.word_count, "schema_types": sig.schema_types,
           "headings": sig.headings[:40]}
    if fanout:
        if not query:
            raise ValueError("--fanout needs --query")
        from . import claude
        text = visible_text(f.text)
        given = ""
        if subqueries:
            given = ("Use exactly these sub-queries, which AI engines were seen running:\n"
                     + "\n".join(f"- {q}" for q in subqueries) + "\n\n")
        prompt = (
            f"An AI search engine is answering the query: \"{query}\". Engines expand a query into several "
            f"sub-queries (fan-out) and pull passages from pages that answer them.\n\n{given}"
            + ("" if subqueries else "First list the 8 to 12 sub-queries an engine would most likely run. ")
            + "Then, for each sub-query, judge whether the page below answers it (answered, partial, missing), "
            "quote or describe the evidence briefly, and give a concrete fix. Also say whether the page gives a "
            "direct answer to the main query in its opening paragraph (answer_first), and summarise the biggest "
            f"gaps in two sentences.\n\n<page url=\"{f.final_url}\">\n{text}\n</page>"
        )
        res = claude.judge_json(prompt, FANOUT_SCHEMA, effort="medium")
        cov = [s["coverage"] for s in res["subqueries"]]
        res["coverage_rate"] = round((cov.count("answered") + 0.5 * cov.count("partial")) / max(len(cov), 1), 3)
        out["fanout"] = res
    return out
