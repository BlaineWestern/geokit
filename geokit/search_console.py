"""Live Search Console data through the Search Analytics, URL Inspection and Sitemaps APIs.

    geokit gsc-pull sc-domain:example.com --days 28

One pull saves a snapshot with everything the copy tools need:

- totals, daily clicks/impressions/position, devices and countries
- page, query and page+query rows for this period and the one before it
- branded vs non-branded totals (Search Console's own classification, from Feb 2026)
- performance in Google's AI features (AI Overviews / AI Mode: scope=generativeAi, from May 2026)
- index status for the top pages (URL Inspection, optional, 2,000 a day per site)
- submitted sitemaps and their errors

Nothing here uses AI tokens.
"""
from __future__ import annotations

import datetime as dt
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import google

MAX_ROWS = 25000


def _site_q(site: str) -> str:
    return urllib.parse.quote(site, safe="")


def query(client: google.Client, site: str, start: str, end: str, dimensions: list[str] | None = None,
          type_: str = "web", scope: str | None = None, filters: list[dict] | None = None,
          data_state: str = "final", max_rows: int = 50000, aggregation: str | None = None) -> list[dict]:
    """Search Analytics rows, paged 25,000 at a time. Each row: {<dimension>: value, clicks, impressions, ctr, position}."""
    dims = dimensions or []
    url = f"{google.endpoints()['gsc']}/sites/{_site_q(site)}/searchAnalytics/query"
    out, start_row = [], 0
    while len(out) < max_rows:
        body = {"startDate": start, "endDate": end, "dimensions": dims, "type": type_, "dataState": data_state,
                "rowLimit": min(MAX_ROWS, max_rows - len(out)), "startRow": start_row}
        if scope:
            body["scope"] = scope
        if aggregation:
            body["aggregationType"] = aggregation
        if filters:
            body["dimensionFilterGroups"] = [{"groupType": "and", "filters": filters}]
        d = client.call("POST", url, body, label=f"Search Console {'/'.join(dims) or 'totals'}")
        rows = d.get("rows") or []
        for r in rows:
            row = {k: v for k, v in zip(dims, r.get("keys") or [])}
            row.update(clicks=int(r.get("clicks", 0)), impressions=int(r.get("impressions", 0)),
                       ctr=round(float(r.get("ctr", 0)), 4))
            if "position" in r:
                row["position"] = round(float(r["position"]), 2)
            out.append(row)
        if len(rows) < body["rowLimit"]:
            break
        start_row += len(rows)
    return out


def _totals(rows: list[dict]) -> dict:
    if not rows:
        return {"clicks": 0, "impressions": 0, "ctr": 0.0, "position": None}
    r = rows[0]
    return {k: r.get(k) for k in ("clicks", "impressions", "ctr", "position")}


def inspect(client: google.Client, site: str, urls: list[str], workers: int = 4) -> list[dict]:
    """URL Inspection: is each page indexed, which canonical Google chose, when it was last crawled."""
    ep = google.endpoints()["inspect"]

    def one(u):
        try:
            d = client.call("POST", ep, {"inspectionUrl": u, "siteUrl": site, "languageCode": "en-GB"},
                            label="URL Inspection")
        except google.GoogleError as e:
            return {"url": u, "error": str(e)}
        ir = (d.get("inspectionResult") or {})
        ix = ir.get("indexStatusResult") or {}
        rich = (ir.get("richResultsResult") or {})
        mob = (ir.get("mobileUsabilityResult") or {})
        canon_g, canon_u = ix.get("googleCanonical"), ix.get("userCanonical")
        return {"url": u, "verdict": ix.get("verdict"), "coverage": ix.get("coverageState"),
                "indexing": ix.get("indexingState"), "robots": ix.get("robotsTxtState"),
                "fetch": ix.get("pageFetchState"), "last_crawl": ix.get("lastCrawlTime"),
                "crawled_as": ix.get("crawledAs"), "google_canonical": canon_g, "user_canonical": canon_u,
                "canonical_mismatch": bool(canon_g and canon_u and canon_g.rstrip("/") != canon_u.rstrip("/")),
                "rich_results": [x.get("richResultType") for x in rich.get("detectedItems", [])],
                "rich_verdict": rich.get("verdict"), "mobile": mob.get("verdict"), "link": ir.get("inspectionResultLink")}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        return list(ex.map(one, urls))


def sitemaps(client: google.Client, site: str) -> list[dict]:
    d = client.call("GET", f"{google.endpoints()['gsc']}/sites/{_site_q(site)}/sitemaps", label="Sitemaps")
    out = []
    for s in d.get("sitemap", []):
        sub = sum(int(c.get("submitted", 0) or 0) for c in s.get("contents", []))
        out.append({"path": s.get("path"), "last_downloaded": s.get("lastDownloaded"), "pending": s.get("isPending"),
                    "errors": int(s.get("errors", 0) or 0), "warnings": int(s.get("warnings", 0) or 0), "submitted": sub})
    return out


def pull(site: str, days: int = 28, end: str | None = None, compare: bool = True, inspect_top: int = 0,
         generative_ai: bool = True, branded: bool = True, max_rows: int = 50000, client: google.Client | None = None,
         progress=None) -> dict:
    """Everything the opportunity, brief and impact tools need, in one snapshot."""
    c = client or google.Client()
    say = progress or (lambda *a: None)
    start, end_ = google.date_range(days, end)
    pstart, pend = google.previous_range(start, end_)
    errors: list[str] = []

    def safe(label, fn, default):
        try:
            say(label)
            return fn()
        except google.NotConnected:
            raise
        except google.GoogleError as e:
            errors.append(f"{label}: {e}")
            return default

    q = lambda *a, **k: query(c, site, *a, **k)
    out = {"site": site, "source": "search_console_api", "start": start, "end": end_, "days": days,
           "pulled": dt.datetime.now().isoformat(timespec="seconds")}
    out["totals"] = _totals(q(start, end_))
    out["daily"] = safe("daily", lambda: q(start, end_, ["date"]), [])
    out["pages"] = safe("pages", lambda: q(start, end_, ["page"], max_rows=max_rows), [])
    out["queries"] = safe("queries", lambda: q(start, end_, ["query"], max_rows=max_rows), [])
    out["page_queries"] = safe("page+query", lambda: q(start, end_, ["page", "query"], max_rows=max_rows), [])
    out["devices"] = safe("devices", lambda: q(start, end_, ["device"]), [])
    out["countries"] = safe("countries", lambda: q(start, end_, ["country"], max_rows=50), [])
    out["search_appearance"] = safe("search appearance", lambda: q(start, end_, ["searchAppearance"]), [])
    if compare:
        out["previous"] = {"start": pstart, "end": pend, "totals": _totals(q(pstart, pend)),
                           "pages": safe("previous pages", lambda: q(pstart, pend, ["page"], max_rows=max_rows), []),
                           "queries": safe("previous queries", lambda: q(pstart, pend, ["query"], max_rows=max_rows), [])}
    if branded:
        out["branded"] = {}
        for label in ("BRANDED", "NON_BRANDED"):
            f = [{"dimension": "brandedClassification", "operator": "equals", "expression": label}]
            t = safe(f"{label.lower()} totals", lambda: q(start, end_, filters=f), None)
            if t is not None:
                out["branded"][label.lower()] = _totals(t)
    if generative_ai:
        ai = {}
        ai["totals"] = safe("AI features totals", lambda: _totals(q(start, end_, scope="generativeAi")), None)
        if ai["totals"] is not None:
            ai["pages"] = safe("AI features pages", lambda: q(start, end_, ["page"], scope="generativeAi", max_rows=5000), [])
            ai["queries"] = safe("AI features queries", lambda: q(start, end_, ["query"], scope="generativeAi", max_rows=5000), [])
            ai["daily"] = safe("AI features daily", lambda: q(start, end_, ["date"], scope="generativeAi"), [])
            out["generative_ai"] = ai
    out["sitemaps"] = safe("sitemaps", lambda: sitemaps(c, site), [])
    if inspect_top:
        top = [p["page"] for p in sorted(out["pages"], key=lambda p: -p["impressions"])[:inspect_top]]
        say(f"inspecting {len(top)} URLs")
        out["inspections"] = inspect(c, site, top)
    out["errors"] = errors
    out["api_calls"] = c.calls
    return out


def page_daily(site: str, page: str, start: str, end: str, client: google.Client | None = None,
               with_queries: bool = True) -> dict:
    """Daily clicks, impressions and position for one URL, plus the URL's queries, for before/after checks."""
    c = client or google.Client()
    f = [{"dimension": "page", "operator": "equals", "expression": page}]
    out = {"daily": query(c, site, start, end, ["date"], filters=f),
           "site_daily": query(c, site, start, end, ["date"])}
    if with_queries:
        out["queries"] = query(c, site, start, end, ["query"], filters=f, max_rows=5000)
    return out


def to_mining_rows(snapshot: dict) -> list[dict]:
    """Query rows in the shape gsc.analyse() reads, so prompt mining works on live data too."""
    return [{"query": r["query"], "clicks": r["clicks"], "impressions": r["impressions"], "position": r.get("position")}
            for r in snapshot.get("queries", [])]


def summary(snapshot: dict) -> dict:
    t, p = snapshot.get("totals") or {}, (snapshot.get("previous") or {}).get("totals") or {}
    ch = lambda k: (t.get(k) or 0) - (p.get(k) or 0) if p else None
    ai = (snapshot.get("generative_ai") or {}).get("totals") or {}
    return {"clicks": t.get("clicks"), "impressions": t.get("impressions"), "ctr": t.get("ctr"), "position": t.get("position"),
            "clicks_change": ch("clicks"), "impressions_change": ch("impressions"),
            "ai_impressions": ai.get("impressions"), "ai_clicks": ai.get("clicks"),
            "pages": len(snapshot.get("pages", [])), "queries": len(snapshot.get("queries", []))}
