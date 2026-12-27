"""Live GA4 data through the Google Analytics Data API (runReport).

    geokit ga4-pull 123456789 --days 28

Pulls sessions, users, engaged sessions, key events and revenue by session source and
landing page, then counts what came from AI assistants (ChatGPT, Perplexity, Gemini,
Copilot, Claude and others). The result has the same shape as `geokit referrals` on a
CSV export, plus AI sessions by landing page, a daily trend and the previous period.
"""
from __future__ import annotations

import datetime as dt
import re

from . import google, referrals

METRICS = ["sessions", "totalUsers", "engagedSessions", "keyEvents", "totalRevenue"]
KEYS = {"sessions": "sessions", "totalUsers": "users", "engagedSessions": "engaged", "keyEvents": "conversions",
        "totalRevenue": "revenue"}


def run_report(client: google.Client, prop: str, body: dict, max_rows: int = 250000) -> list[dict]:
    """runReport with paging. Rows come back as {dimension: value, metric: number}."""
    url = f"{google.endpoints()['ga4']}/properties/{google.normalise_property(prop)}:runReport"
    out, offset = [], 0
    dims = [d["name"] for d in body.get("dimensions", [])]
    mets = [m["name"] for m in body.get("metrics", [])]
    while len(out) < max_rows:
        b = {**body, "limit": min(100000, max_rows - len(out)), "offset": offset}
        d = client.call("POST", url, b, label="GA4 runReport")
        rows = d.get("rows") or []
        for r in rows:
            row = {n: v.get("value") for n, v in zip(dims, r.get("dimensionValues", []))}
            for n, v in zip(mets, r.get("metricValues", [])):
                try:
                    row[n] = float(v.get("value") or 0)
                except ValueError:
                    row[n] = 0.0
            out.append(row)
        total = int(d.get("rowCount") or 0)
        offset += len(rows)
        if not rows or offset >= total:
            break
    return out


def _report(client, prop, start, end, dims, filt=None, max_rows=250000):
    body = {"dateRanges": [{"startDate": start, "endDate": end}], "dimensions": [{"name": d} for d in dims],
            "metrics": [{"name": m} for m in METRICS], "keepEmptyRows": False}
    if filt:
        body["dimensionFilter"] = filt
    return run_report(client, prop, body, max_rows)


def _ai_filter():
    return {"filter": {"fieldName": "sessionSource",
                       "stringFilter": {"matchType": "PARTIAL_REGEXP", "value": referrals.GA4_REGEX, "caseSensitive": False}}}


def _as_rows(rows, source_key="sessionSource"):
    return [{"source": r.get(source_key) or "", **{KEYS[m]: r.get(m, 0.0) for m in METRICS}} for r in rows]


def landing_path(u: str | None) -> str:
    u = (u or "").strip()
    if u.startswith(("http://", "https://")):
        from urllib.parse import urlparse
        u = urlparse(u).path or "/"
    u = u.split("?")[0].split("#")[0]
    return u if u.startswith("/") else "/" + u if u and u != "(not set)" else (u or "")


def pull(prop: str, days: int = 28, end: str | None = None, compare: bool = True, client: google.Client | None = None,
         progress=None) -> dict:
    c = client or google.Client()
    say = progress or (lambda *a: None)
    prop = google.normalise_property(prop)
    start, end_ = google.date_range(days, end, lag=1)
    say("sources")
    by_source = _report(c, prop, start, end_, ["sessionSource", "sessionMedium"])
    res = referrals.summarise(_as_rows(by_source), source=f"GA4 property {prop}")
    say("AI landing pages")
    ai_pages = _report(c, prop, start, end_, ["sessionSource", "landingPage"], _ai_filter(), 50000)
    pages: dict[str, dict] = {}
    for r in ai_pages:
        a = referrals.match(r.get("sessionSource"))
        if not a:
            continue
        p = pages.setdefault(landing_path(r.get("landingPage")), {"page": landing_path(r.get("landingPage")),
                                                                   "by_assistant": {}, **{KEYS[m]: 0.0 for m in METRICS}})
        for m in METRICS:
            p[KEYS[m]] += r.get(m, 0.0)
        p["by_assistant"][a] = p["by_assistant"].get(a, 0) + int(r.get("sessions", 0))
    say("all landing pages")
    all_pages = _report(c, prop, start, end_, ["landingPage"], None, 50000)
    landing = [{"page": landing_path(r.get("landingPage")), **{KEYS[m]: round(r.get(m, 0.0), 2) for m in METRICS}}
               for r in all_pages]
    for p in landing:
        p["conversion_rate"] = round(p["conversions"] / p["sessions"], 4) if p["sessions"] else 0.0
    say("daily")
    daily_rows = _report(c, prop, start, end_, ["date", "sessionSource"], _ai_filter(), 20000)
    daily: dict[str, dict] = {}
    for r in daily_rows:
        d = r.get("date") or ""
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}" if re.fullmatch(r"\d{8}", d) else d
        x = daily.setdefault(d, {"date": d, "sessions": 0, "conversions": 0})
        x["sessions"] += int(r.get("sessions", 0))
        x["conversions"] += r.get("keyEvents", 0.0)
    res.update(property=prop, start=start, end=end_, days=days, live=True,
               pulled=dt.datetime.now().isoformat(timespec="seconds"),
               ai_landing_pages=sorted(({**p, **{k: round(v, 2) for k, v in p.items() if isinstance(v, float)}}
                                        for p in pages.values()), key=lambda p: -p["sessions"])[:200],
               landing_pages=sorted(landing, key=lambda p: -p["sessions"])[:2000],
               daily=sorted(daily.values(), key=lambda x: x["date"]))
    if compare:
        ps, pe = google.previous_range(start, end_)
        say("previous period")
        prev = referrals.summarise(_as_rows(_report(c, prop, ps, pe, ["sessionSource", "sessionMedium"])))
        res["previous"] = {"start": ps, "end": pe, "ai_sessions": prev["ai_sessions"], "total_sessions": prev["total_sessions"],
                           "ai_share": prev["ai_share"], "ai_conversions": prev["ai_conversions"],
                           "assistants": [{"assistant": a["assistant"], "sessions": a.get("sessions", 0)} for a in prev["assistants"]]}
        res["ai_sessions_change"] = res["ai_sessions"] - prev["ai_sessions"]
    res["api_calls"] = c.calls
    return res


def page_daily(prop: str, path: str, start: str, end: str, client: google.Client | None = None) -> list[dict]:
    """Daily sessions and key events for one landing page (any source)."""
    c = client or google.Client()
    filt = {"filter": {"fieldName": "landingPage", "stringFilter": {"matchType": "EXACT", "value": landing_path(path)}}}
    rows = _report(c, prop, start, end, ["date"], filt, 2000)
    out = []
    for r in rows:
        d = r.get("date") or ""
        out.append({"date": f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else d,
                    "sessions": int(r.get("sessions", 0)), "conversions": r.get("keyEvents", 0.0)})
    return sorted(out, key=lambda x: x["date"])
