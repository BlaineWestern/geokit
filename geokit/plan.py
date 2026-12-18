"""The whole loop in one command: pull Google data, rank pages, brief the top ones.

    geokit plan --site sc-domain:example.com --property 123456789 --top 5

Writes to --out-dir: search-console.json, ga4.json (if a property is set),
opportunities.json, one brief-<n>.json + .md per page, and plan.json tying them together.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import analytics, brief, google, opportunities, search_console


def run(site: str, prop: str | None = None, days: int = 28, top: int = 5, brand_terms: list[str] | None = None,
        visibility_runs: list[dict] | None = None, use_serp: bool = True, llm: bool = False, model: str | None = None,
        out_dir: str | None = "geokit-out/plan", progress=None, client: google.Client | None = None,
        end: str | None = None) -> dict:
    say = progress or (lambda *a: None)
    c = client or google.Client()
    out = Path(out_dir) if out_dir else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    snap = search_console.pull(site, days=days, end=end, client=c, progress=lambda s: say("search console", s))
    ga4 = None
    if prop:
        try:
            ga4 = analytics.pull(prop, days=days, end=end, client=c, progress=lambda s: say("GA4", s))
        except google.GoogleError as e:
            snap.setdefault("errors", []).append(f"GA4: {e}")
    opp = opportunities.analyse(snap, ga4, brand_terms)
    picks = [x for x in opp["rewrite_first"] if x["kind"] in ("rewrite copy", "rewrite snippet")][:top]
    briefs, full = [], []
    for i, x in enumerate(picks, 1):
        say("brief", f"{i}/{len(picks)}", x["path"])
        b = brief.build(x["page"], snap, None, visibility_runs, use_serp, None, llm, model, ga4)
        full.append(b)
        item = {"url": x["page"], "kind": x["kind"], "reasons": x["reasons"], "primary_query": (b.get("target") or {}).get("primary_query"),
                "score": (b.get("page_score") or {}).get("score"), "potential_clicks": x.get("potential_clicks"),
                "top_fixes": [f["fix"] for f in (b.get("page_score") or {}).get("fixes", [])[:3]], "error": b.get("error")}
        if out:
            p = out / f"brief-{i}.json"
            p.write_text(json.dumps(b, indent=2, default=str))
            (out / f"brief-{i}.md").write_text(brief.to_markdown(b))
            item["json"], item["markdown"] = str(p), str(p.with_suffix(".md"))
        briefs.append(item)
    res = {"kind": "rewrite_plan", "site": site, "property": prop, "created": dt.datetime.now().isoformat(timespec="seconds"),
           "period": [snap["start"], snap["end"]], "search": search_console.summary(snap),
           "ai_traffic": {k: ga4.get(k) for k in ("ai_sessions", "ai_share", "ai_conversions", "total_sessions")} if ga4 else None,
           "opportunities": opp["summary"], "rewrite_first": opp["rewrite_first"], "briefs": briefs, "errors": snap.get("errors", [])}
    if out:
        for name, obj in (("search-console.json", snap), ("opportunities.json", opp), ("ga4.json", ga4)):
            if obj is not None:
                (out / name).write_text(json.dumps(obj, indent=2, default=str))
        res["plan_path"] = str(out / "plan.json")
        (out / "plan.json").write_text(json.dumps(res, indent=2, default=str))
    res["_snapshot"], res["_opportunities"], res["_ga4"], res["_briefs"] = snap, opp, ga4, full
    return res
