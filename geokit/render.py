"""JavaScript rendering check: what does a browser see that a non-JS crawler doesn't?

Fetches the raw HTML (what most AI crawlers read) and the rendered DOM (what
Googlebot and users see, via a headless Chrome) and compares words, links,
headings, title, canonical, robots and structured data.

Needs Playwright: pip install playwright && playwright install chromium
(or set GEOKIT_CHROME to an existing Chrome/Chromium binary).
"""
from __future__ import annotations

import os

from .http import Http
from .page import parse


def rendered_html(url: str, wait_ms: int = 2000) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise RuntimeError("Install Playwright: pip install playwright && playwright install chromium") from e
    with sync_playwright() as pw:
        kw = {"executable_path": os.environ["GEOKIT_CHROME"]} if os.environ.get("GEOKIT_CHROME") else {}
        b = pw.chromium.launch(**kw)
        pg = b.new_page()
        pg.goto(url, wait_until="networkidle", timeout=60000)
        pg.wait_for_timeout(wait_ms)
        html = pg.content()
        b.close()
    return html


def run(url: str) -> dict:
    raw = Http().browser_get(url)
    a = parse(raw.final_url, raw.text or "")
    b = parse(raw.final_url, rendered_html(url))

    def snap(s):
        return {"title": s.title, "canonical": s.canonical, "meta_robots": s.meta_robots, "h1": s.h1,
                "word_count": s.word_count, "internal_links": len(s.internal_links),
                "external_links": len(s.external_links), "headings": len(s.headings), "schema_types": s.schema_types}

    ra, rb = snap(a), snap(b)
    diffs = []
    for k in ("title", "canonical", "meta_robots", "h1", "schema_types"):
        if ra[k] != rb[k]:
            diffs.append({"field": k, "raw": ra[k], "rendered": rb[k]})
    ratio = round(ra["word_count"] / rb["word_count"], 2) if rb["word_count"] else 1.0
    new_links = sorted(set(b.internal_links) - set(a.internal_links))
    verdict = "ok"
    if ratio < 0.5:
        verdict = "js_dependent"
    elif diffs or ratio < 0.8 or len(new_links) > 10:
        verdict = "partial"
    return {"url": url, "raw": ra, "rendered": rb, "raw_to_rendered_words": ratio, "differences": diffs,
            "links_only_after_js": new_links[:50], "verdict": verdict,
            "advice": {"ok": "Content is in the HTML. AI crawlers see what users see.",
                       "partial": "Some content, links or tags only appear after JavaScript runs. Server-render them.",
                       "js_dependent": "Most content needs JavaScript. AI crawlers likely see an almost empty page. "
                                       "Use server-side rendering or static generation."}[verdict]}
