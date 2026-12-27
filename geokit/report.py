"""Combine geokit JSON outputs into one self-contained HTML report."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape


def kind(d: dict) -> str:
    if "objectives" in d and "pages" in d:
        return "objectives"
    if "social_pages" in d:
        return "social"
    if d.get("kind") == "rewrite_plan":
        return "rewrite_plan"
    if d.get("source") == "search_console_api" and "page_queries" in d:
        return "search_console"
    if "rewrite_first" in d and "striking" in d:
        return "opportunities"
    if "page_score" in d and "recommendations" in d:
        return "brief"
    if "verdict" in d and "window" in d and "before" in d:
        return "impact"
    if "site_checks" in d and "results" in d and "agent" in d:
        return "magpie"
    if "config_prompts" in d and "tier" in d:
        return "prompt_strategy"
    if "prompts_checked" in d and "rows" in d:
        return "persona_content"
    if "publications" in d and "items" in d and "followed_links" in d.get("summary", {}):
        return "coverage"
    if "headline" in d and "sections" in d and "markdown" in d:
        return "briefing"
    if "checklist" in d and "by_section" in d.get("summary", {}):
        return "checklist"
    if "suggested_prompts" in d and "groups" in d:
        return "gsc"
    if "targets" in d and "by_type" in d:
        return "pr_targets"
    if "verdict" in d and "rows" in d and "baseline" in d:
        return "compare"
    if "ai_sessions" in d and "assistants" in d:
        return "referrals"
    if "passing_field_cwv" in d:
        return "cwv"
    if "raw_to_rendered_words" in d:
        return "render"
    if "problem_counts" in d and "results" in d:
        return "redirects"
    if "health_score" in d.get("summary", {}):
        return "audit"
    if "probes" in d and "robots" in d:
        return "ai_access"
    if "wikidata" in d and "profiles" in d:
        return "entity"
    if "structure_score" in d:
        return "content"
    if "records" in d and "by_engine" in d.get("summary", {}):
        return "visibility"
    if "problems" in d and "accuracy_rate" in d.get("summary", {}):
        return "accuracy"
    if "hits_by_bot" in d:
        return "logs"
    return "unknown"


def pct(x):
    return "–" if x is None else f"{x * 100:.0f}%"


def build(inputs: list[str], out: str, title: str | None = None, branding: dict | None = None,
          filters: str | None = None) -> Path:
    sections = {}
    for p in inputs:
        d = json.loads(Path(p).read_text())
        sections.setdefault(kind(d), []).append(d)
    env = Environment(loader=PackageLoader("geokit", "templates"), autoescape=select_autoescape(["html"]))
    env.filters["pct"] = pct
    html = env.get_template("report.html").render(
        title=title or "Technical SEO and AI search report",
        generated=dt.datetime.now().strftime("%d %b %Y, %H:%M"), s=sections, b=branding or {}, filters=filters)
    path = Path(out)
    path.write_text(html)
    return path


def to_pdf(html_path: str, pdf_path: str) -> Path:
    """Print the HTML report to PDF with Playwright (Chromium). Set GEOKIT_CHROME to use an existing browser."""
    import os
    from playwright.sync_api import sync_playwright
    from .render import browser_kw
    kw = browser_kw()
    with sync_playwright() as pw:
        b = pw.chromium.launch(**kw)
        page = b.new_page()
        page.goto(Path(html_path).resolve().as_uri())
        page.pdf(path=pdf_path, format="A4", print_background=True,
                 margin={"top": "16mm", "bottom": "16mm", "left": "12mm", "right": "12mm"})
        b.close()
    return Path(pdf_path)
