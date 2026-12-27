"""Before and after: did a rewrite move Google clicks, impressions and position?

    geokit impact https://example.com/page --changed 2026-11-20 --days 28

Compares the same number of days before and after the change date (the change day itself
is left out), using Search Console's daily data for the URL and for the whole site:

- Raw change in clicks, impressions, CTR and impression-weighted position.
- Against the site trend: the page's expected clicks if it had moved with the rest of the
  site (seasonality, core updates), and the lift over that.
- A permutation test on the page's daily share of site clicks, so a lucky week isn't
  called a win. p < 0.05 is reported as a clear change.
- Query by query: positions and clicks before and after, queries gained and lost.
- With GA4: sessions and key events on the landing page before and after.
"""
from __future__ import annotations

import datetime as dt
import random
import statistics

from . import google


def windows(changed: str, days: int, today: dt.date | None = None, lag: int = 3) -> dict:
    c = dt.date.fromisoformat(changed)
    last = (today or dt.date.today()) - dt.timedelta(days=lag)
    after_days = max(0, min(days, (last - c).days))
    n = after_days
    return {"changed": changed, "days": n, "requested_days": days,
            "before": [(c - dt.timedelta(days=n)).isoformat(), (c - dt.timedelta(days=1)).isoformat()],
            "after": [(c + dt.timedelta(days=1)).isoformat(), (c + dt.timedelta(days=n)).isoformat()]}


def _sum(rows):
    c = sum(r.get("clicks", 0) for r in rows)
    i = sum(r.get("impressions", 0) for r in rows)
    pos_w = sum((r.get("position") or 0) * r.get("impressions", 0) for r in rows if r.get("position") is not None)
    return {"clicks": c, "impressions": i, "ctr": round(c / i, 4) if i else 0.0,
            "position": round(pos_w / i, 2) if i and pos_w else None, "days": len(rows)}


def _pct(a, b):
    return round((a - b) / b, 3) if b else None


def permutation_p(before: list[float], after: list[float], n: int = 4000, seed: int = 7) -> float | None:
    """Two-sided permutation test on the difference in means."""
    if len(before) < 3 or len(after) < 3:
        return None
    obs = abs(statistics.fmean(after) - statistics.fmean(before))
    pool = before + after
    k = len(before)
    rng = random.Random(seed)
    hits = 0
    for _ in range(n):
        rng.shuffle(pool)
        if abs(statistics.fmean(pool[k:]) - statistics.fmean(pool[:k])) >= obs - 1e-12:
            hits += 1
    return round((hits + 1) / (n + 1), 4)


def _by_date(rows):
    return {r["date"]: r for r in rows}


def analyse(page_daily: list[dict], site_daily: list[dict], win: dict, queries_before: list[dict] | None = None,
            queries_after: list[dict] | None = None, ga4_daily: list[dict] | None = None, url: str | None = None) -> dict:
    b0, b1 = win["before"]
    a0, a1 = win["after"]
    inb = lambda r: b0 <= r["date"] <= b1
    ina = lambda r: a0 <= r["date"] <= a1
    pb, pa = [r for r in page_daily if inb(r)], [r for r in page_daily if ina(r)]
    sb, sa = [r for r in site_daily if inb(r)], [r for r in site_daily if ina(r)]
    before, after = _sum(pb), _sum(pa)
    site_b, site_a = _sum(sb), _sum(sa)
    out = {"url": url, "window": win, "before": before, "after": after,
           "change": {"clicks": after["clicks"] - before["clicks"], "clicks_pct": _pct(after["clicks"], before["clicks"]),
                      "impressions": after["impressions"] - before["impressions"],
                      "impressions_pct": _pct(after["impressions"], before["impressions"]),
                      "ctr": round(after["ctr"] - before["ctr"], 4),
                      "position": round(after["position"] - before["position"], 2) if after["position"] and before["position"] else None},
           "site": {"before": site_b, "after": site_a, "clicks_pct": _pct(site_a["clicks"], site_b["clicks"])}}
    # against the site trend (rest of site = site minus this page)
    rest_b = site_b["clicks"] - before["clicks"]
    rest_a = site_a["clicks"] - after["clicks"]
    if rest_b > 0 and before["clicks"] > 0:
        expected = before["clicks"] * rest_a / rest_b
        out["expected_clicks"] = round(expected, 1)
        out["lift_vs_trend"] = round(after["clicks"] / expected - 1, 3) if expected else None
    # significance on daily share of site clicks
    sbd, sad = _by_date(sb), _by_date(sa)
    share = lambda rows, site: [r["clicks"] / site[r["date"]]["clicks"] for r in rows if site.get(r["date"], {}).get("clicks")]
    pbd = {r["date"]: r for r in pb}
    pad = {r["date"]: r for r in pa}
    # days with no page row had zero clicks
    full_b = [pbd.get(d, {"date": d, "clicks": 0}) for d in sbd]
    full_a = [pad.get(d, {"date": d, "clicks": 0}) for d in sad]
    sh_b, sh_a = share(full_b, sbd), share(full_a, sad)
    p_clicks = permutation_p([r["clicks"] for r in full_b], [r["clicks"] for r in full_a])
    p_share = permutation_p(sh_b, sh_a)
    pos_b = [r["position"] for r in pb if r.get("position")]
    pos_a = [r["position"] for r in pa if r.get("position")]
    p_pos = permutation_p(pos_b, pos_a)
    out["significance"] = {"clicks_p": p_clicks, "clicks_share_p": p_share, "position_p": p_pos,
                           "share_before": round(statistics.fmean(sh_b), 4) if sh_b else None,
                           "share_after": round(statistics.fmean(sh_a), 4) if sh_a else None}
    # query by query
    if queries_before is not None and queries_after is not None:
        qb = {r["query"]: r for r in queries_before}
        qa = {r["query"]: r for r in queries_after}
        rows = []
        for q in set(qb) | set(qa):
            x, y = qb.get(q), qa.get(q)
            rows.append({"query": q, "clicks_before": x["clicks"] if x else 0, "clicks_after": y["clicks"] if y else 0,
                         "impressions_before": x["impressions"] if x else 0, "impressions_after": y["impressions"] if y else 0,
                         "position_before": x.get("position") if x else None, "position_after": y.get("position") if y else None,
                         "status": "new" if not x else "lost" if not y else "kept"})
        for r in rows:
            r["position_change"] = (round(r["position_after"] - r["position_before"], 2)
                                    if r["position_after"] is not None and r["position_before"] is not None else None)
        rows.sort(key=lambda r: -(r["impressions_before"] + r["impressions_after"]))
        out["queries"] = rows[:60]
        kept = [r for r in rows if r["status"] == "kept" and r["position_change"] is not None]
        out["query_summary"] = {"improved": sum(1 for r in kept if r["position_change"] <= -1),
                                "worse": sum(1 for r in kept if r["position_change"] >= 1),
                                "new": sum(1 for r in rows if r["status"] == "new"),
                                "lost": sum(1 for r in rows if r["status"] == "lost")}
    if ga4_daily is not None:
        gb = [r for r in ga4_daily if inb(r)]
        ga = [r for r in ga4_daily if ina(r)]
        s = lambda rows, k: round(sum(r.get(k, 0) for r in rows), 1)
        out["ga4"] = {"sessions_before": s(gb, "sessions"), "sessions_after": s(ga, "sessions"),
                      "conversions_before": s(gb, "conversions"), "conversions_after": s(ga, "conversions"),
                      "sessions_pct": _pct(s(ga, "sessions"), s(gb, "sessions"))}
    out["verdict"], out["explain"] = verdict(out)
    return out


def verdict(r: dict) -> tuple[str, str]:
    w = r["window"]
    if w["days"] < 7:
        return "too early", (f"Only {w['days']} days of settled data since {w['changed']}. Search Console needs about 3 days "
                             "to settle; check again once 2-4 weeks have passed.")
    if r["before"]["clicks"] + r["after"]["clicks"] < 20:
        return "not enough data", "Fewer than 20 clicks across both periods, so any change is noise."
    p = r["significance"]["clicks_p"]
    lift = r.get("lift_vs_trend")
    ch = r["change"]
    raw = ch["clicks_pct"] or 0
    pos = f", position {r['before']['position']} → {r['after']['position']}" if r["before"]["position"] and r["after"]["position"] else ""
    trend = f" ({lift:+.0%} against the site trend)" if lift is not None else ""
    base = f"Clicks {r['before']['clicks']} → {r['after']['clicks']}{trend}{pos}."
    # A clear change needs daily clicks to differ beyond chance AND to beat the rest of the site's trend,
    # so a seasonal lift across the whole site isn't credited to the rewrite.
    if p is not None and p < 0.05:
        if raw > 0 and (lift is None or lift >= 0.05):
            return "improved", base + f" Daily clicks rose beyond what chance explains (p = {p}) and faster than the rest of the site."
        if raw < 0 and (lift is None or lift <= -0.05):
            return "declined", base + f" Daily clicks fell beyond what chance explains (p = {p}) and faster than the rest of the site."
        return "no clear change", base + " Clicks moved, but in step with the rest of the site, so it's likely seasonal or sitewide."
    return "no clear change", base + (f" The difference could be chance (p = {p})." if p is not None else "")


def run(site: str, url: str, changed: str, days: int = 28, prop: str | None = None,
        client: google.Client | None = None, today: dt.date | None = None) -> dict:
    from . import analytics, search_console as sc
    c = client or google.Client()
    win = windows(changed, days, today)
    if win["days"] < 1:
        return {"url": url, "site": site, "window": win, "verdict": "too early",
                "explain": f"The change date {changed} is too recent: Search Console has no settled data after it yet."}
    b0, a1 = win["before"][0], win["after"][1]
    f = [{"dimension": "page", "operator": "equals", "expression": url}]
    page_daily = sc.query(c, site, b0, a1, ["date"], filters=f)
    site_daily = sc.query(c, site, b0, a1, ["date"])
    qb = sc.query(c, site, *win["before"], ["query"], filters=f, max_rows=5000)
    qa = sc.query(c, site, *win["after"], ["query"], filters=f, max_rows=5000)
    ga = None
    if prop:
        try:
            ga = analytics.page_daily(prop, url, b0, a1, c)
        except google.GoogleError:
            ga = None
    ai = {}
    try:
        for k, (s, e) in (("before", win["before"]), ("after", win["after"])):
            t = sc.query(c, site, s, e, filters=f, scope="generativeAi")
            ai[k] = {"impressions": t[0]["impressions"], "clicks": t[0]["clicks"]} if t else {"impressions": 0, "clicks": 0}
    except google.GoogleError:
        ai = {}
    res = analyse(page_daily, site_daily, win, qb, qa, ga, url)
    res["site_url"] = site
    if ai:
        res["ai_features"] = ai
    return res
