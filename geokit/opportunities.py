"""Which pages to rewrite first, from Search Console (and GA4 if connected).

    geokit opportunities sc-domain:example.com          # live pull, then analyse
    geokit opportunities search-console.json            # a saved snapshot

- Striking distance: pages whose queries sit at positions 5 to 20. For each query the
  extra clicks it would get at position 3 are estimated from a click-through curve
  calibrated on the site's own data, and summed per page.
- Snippet fixes: queries in the top 5 with a CTR far below what that position usually
  gets. The title and meta description are the likely problem, not the copy.
- Cannibalisation: queries where two or more of your pages split the impressions.
- Decay: pages that lost 30% or more of their clicks against the previous period.
- AI features: pages shown in Google's AI Overviews / AI Mode, and how often they're clicked.

With GA4, each page's conversion rate turns extra clicks into expected key events.
No AI tokens are used.
"""
from __future__ import annotations

import json
import re
import statistics
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

# Typical organic CTR by position on desktop+mobile web results, used where the site's own
# data is thin. Public CTR studies vary widely by query type, so the site's own curve wins
# wherever it has enough queries.
DEFAULT_CTR = {1: 0.28, 2: 0.155, 3: 0.105, 4: 0.075, 5: 0.055, 6: 0.042, 7: 0.033, 8: 0.027, 9: 0.022, 10: 0.019,
               11: 0.012, 12: 0.011, 13: 0.010, 14: 0.009, 15: 0.008, 16: 0.007, 17: 0.007, 18: 0.006, 19: 0.006, 20: 0.005}


def path_of(u: str) -> str:
    p = urlparse(u)
    return (p.path or "/") if p.scheme else u.split("?")[0]


def ctr_curve(rows: list[dict], min_impressions: int = 50, prior: int = 10) -> dict[int, float]:
    """Blend the site's median CTR per rounded position with DEFAULT_CTR: weight n / (n + prior)."""
    buckets = defaultdict(list)
    for r in rows:
        pos = r.get("position")
        if pos is None or r.get("impressions", 0) < min_impressions:
            continue
        b = max(1, min(20, round(pos)))
        buckets[b].append(r["clicks"] / r["impressions"])
    curve = {}
    for pos, base in DEFAULT_CTR.items():
        vals = buckets.get(pos, [])
        if vals:
            w = len(vals) / (len(vals) + prior)
            curve[pos] = round(w * statistics.median(vals) + (1 - w) * base, 4)
        else:
            curve[pos] = base
    # Keep it monotonic: a lower position should never expect a higher CTR.
    for pos in range(2, 21):
        curve[pos] = min(curve[pos], curve[pos - 1])
    return curve


def expected_ctr(curve: dict, pos: float | None) -> float:
    if pos is None:
        return 0.0
    b = max(1, round(pos))
    return curve.get(b, curve[20] * 0.5 if b > 20 else curve[1])


def _brand_rx(terms):
    terms = [t.strip() for t in terms or [] if t.strip()]
    return re.compile("|".join(re.escape(t) for t in terms), re.I) if terms else None


def load_snapshot(src: str | dict) -> dict:
    return src if isinstance(src, dict) else json.loads(Path(src).read_text())


def analyse(snap: dict, ga4: dict | None = None, brand_terms: list[str] | None = None, min_pos: float = 5,
            max_pos: float = 20, target_pos: int = 3, min_impressions: int = 20, top: int = 25) -> dict:
    pq = snap.get("page_queries") or []
    brand = _brand_rx(brand_terms)
    curve = ctr_curve(pq or snap.get("queries") or [])
    conv = {}
    if ga4:
        for p in ga4.get("landing_pages") or []:
            if p.get("sessions", 0) >= 20:
                conv[p["page"]] = p.get("conversion_rate") or 0.0
    ai_sessions = {p["page"]: p.get("sessions", 0) for p in (ga4 or {}).get("ai_landing_pages") or []}
    pages_now = {p["page"]: p for p in snap.get("pages") or []}
    pages_prev = {p["page"]: p for p in (snap.get("previous") or {}).get("pages") or []}

    # ---- striking distance ----
    by_page = defaultdict(list)
    for r in pq:
        if brand and brand.search(r.get("query", "")):
            continue
        by_page[r["page"]].append(r)
    striking = []
    for page, rows in by_page.items():
        band = [r for r in rows if r.get("position") is not None and min_pos - 0.5 <= r["position"] <= max_pos
                and r["impressions"] >= min_impressions]
        if not band:
            continue
        items = []
        for r in band:
            gain = max(0.0, expected_ctr(curve, target_pos) * r["impressions"] - r["clicks"])
            items.append({**r, "potential_clicks": round(gain, 1), "expected_ctr_now": expected_ctr(curve, r["position"])})
        items.sort(key=lambda x: -x["potential_clicks"])
        imp = sum(r["impressions"] for r in band)
        pos = sum(r["position"] * r["impressions"] for r in band) / imp if imp else None
        gain = sum(x["potential_clicks"] for x in items)
        cr = conv.get(path_of(page))
        now, prev = pages_now.get(page, {}), pages_prev.get(page)
        striking.append({
            "page": page, "path": path_of(page), "primary_query": items[0]["query"],
            "queries_in_band": len(band), "impressions_in_band": imp, "avg_position_in_band": round(pos, 1) if pos else None,
            "clicks": now.get("clicks", sum(r["clicks"] for r in rows)), "impressions": now.get("impressions"),
            "position": now.get("position"), "potential_clicks": round(gain), "conversion_rate": cr,
            "potential_conversions": round(gain * cr, 1) if cr is not None else None,
            "page_one": sum(1 for r in band if r["position"] <= 10.5), "page_two": sum(1 for r in band if r["position"] > 10.5),
            "clicks_change": (now.get("clicks", 0) - prev["clicks"]) if prev else None,
            "ai_sessions": ai_sessions.get(path_of(page)),
            "top_queries": [{k: x.get(k) for k in ("query", "position", "impressions", "clicks", "potential_clicks")}
                            for x in items[:12]],
        })
    striking.sort(key=lambda p: -(p["potential_conversions"] if p["potential_conversions"] is not None and conv else p["potential_clicks"]))

    # ---- snippet (title/meta) fixes ----
    snippet = []
    for page, rows in by_page.items():
        low = []
        for r in rows:
            if r.get("position") is None or r["position"] > 5.5 or r["impressions"] < max(100, min_impressions):
                continue
            exp = expected_ctr(curve, r["position"])
            if r["ctr"] < 0.5 * exp:
                low.append({**r, "expected_ctr": exp, "lost_clicks": round(exp * r["impressions"] - r["clicks"], 1)})
        if low:
            low.sort(key=lambda x: -x["lost_clicks"])
            snippet.append({"page": page, "path": path_of(page), "lost_clicks": round(sum(x["lost_clicks"] for x in low)),
                            "queries": low[:8],
                            "fix": "Rewrite the title and meta description around these queries: the page already ranks, "
                                   "but searchers aren't choosing it. Check whether an AI Overview or rich result is taking the click."})
    snippet.sort(key=lambda x: -x["lost_clicks"])

    # ---- cannibalisation ----
    by_query = defaultdict(list)
    for r in pq:
        by_query[r["query"]].append(r)
    cannibal = []
    for q, rows in by_query.items():
        tot = sum(r["impressions"] for r in rows)
        if len(rows) < 2 or tot < max(50, min_impressions):
            continue
        split = [r for r in rows if r["impressions"] / tot >= 0.1 and (r.get("position") or 99) <= 30]
        if len(split) >= 2:
            split.sort(key=lambda r: -r["impressions"])
            cannibal.append({"query": q, "impressions": tot, "pages": [
                {"page": r["page"], "share": round(r["impressions"] / tot, 3), "position": r.get("position"), "clicks": r["clicks"]}
                for r in split],
                "fix": f"Pick one page for \"{q}\". Merge or re-angle the others and link them to it with this query as the anchor."})
    cannibal.sort(key=lambda x: -x["impressions"])

    # ---- decay ----
    decay = []
    for page, prev in pages_prev.items():
        if prev["clicks"] < 20:
            continue
        now = pages_now.get(page, {"clicks": 0, "impressions": 0, "position": None})
        ch = (now["clicks"] - prev["clicks"]) / prev["clicks"]
        if ch <= -0.3:
            decay.append({"page": page, "path": path_of(page), "clicks": now["clicks"], "clicks_before": prev["clicks"],
                          "change": round(ch, 3), "position": now.get("position"), "position_before": prev.get("position"),
                          "impressions": now.get("impressions"), "impressions_before": prev.get("impressions"),
                          "cause": ("ranking dropped" if now.get("position") and prev.get("position") and now["position"] - prev["position"] >= 2
                                    else "demand fell" if now.get("impressions", 0) < 0.7 * (prev.get("impressions") or 0)
                                    else "CTR fell (check AI Overviews and the title)")})
    decay.sort(key=lambda x: x["clicks"] - x["clicks_before"])

    # ---- AI features (AI Overviews / AI Mode) ----
    ai = snap.get("generative_ai") or {}
    ai_pages = []
    for p in ai.get("pages") or []:
        tot = pages_now.get(p["page"], {})
        ai_pages.append({"page": p["page"], "path": path_of(p["page"]), "ai_impressions": p["impressions"],
                         "ai_clicks": p["clicks"], "ai_ctr": p["ctr"], "impressions": tot.get("impressions"),
                         "ai_share_of_impressions": round(p["impressions"] / tot["impressions"], 3) if tot.get("impressions") else None})
    ai_pages.sort(key=lambda x: -x["ai_impressions"])

    # ---- one ranked list: what to rewrite first and why ----
    reasons = defaultdict(list)
    score = defaultdict(float)
    for p in striking:
        score[p["page"]] += p["potential_clicks"]
        reasons[p["page"]].append(f"{p['queries_in_band']} queries at positions {min_pos:g}-{max_pos:g}, "
                                  f"about {p['potential_clicks']} more clicks a period at position {target_pos}")
    for s in snippet:
        score[s["page"]] += s["lost_clicks"]
        reasons[s["page"]].append(f"ranks top 5 but CTR is low: about {s['lost_clicks']} clicks lost to the snippet")
    for d in decay:
        score[d["page"]] += (d["clicks_before"] - d["clicks"])
        reasons[d["page"]].append(f"clicks down {abs(d['change']):.0%} ({d['cause']})")
    for c in cannibal:
        for x in c["pages"][1:]:
            reasons[x["page"]].append(f"splits \"{c['query']}\" with another page")
    first = []
    sp = {p["page"]: p for p in striking}
    for page, sc in sorted(score.items(), key=lambda x: -x[1])[:top]:
        s = sp.get(page, {})
        snip = next((x for x in snippet if x["page"] == page), None)
        pq = s.get("primary_query") or (snip["queries"][0]["query"] if snip else None)
        first.append({"page": page, "path": path_of(page), "score": round(sc), "primary_query": pq,
                      "potential_clicks": s.get("potential_clicks"), "potential_conversions": s.get("potential_conversions"),
                      "kind": ("rewrite copy" if page in sp else "rewrite snippet" if any(x["page"] == page for x in snippet)
                               else "recover"), "reasons": reasons[page]})

    return {"site": snap.get("site"), "start": snap.get("start"), "end": snap.get("end"),
            "settings": {"min_position": min_pos, "max_position": max_pos, "target_position": target_pos,
                         "min_impressions": min_impressions, "brand_terms": brand_terms or [], "ga4": bool(ga4)},
            "ctr_curve": curve, "rewrite_first": first, "striking": striking[:200], "snippet": snippet[:100],
            "cannibalisation": cannibal[:100], "decay": decay[:100], "ai_features": ai_pages[:100],
            "summary": {"striking_pages": len(striking), "potential_clicks": round(sum(p["potential_clicks"] for p in striking)),
                        "snippet_pages": len(snippet), "cannibal_queries": len(cannibal), "decaying_pages": len(decay),
                        "ai_feature_pages": len(ai_pages),
                        "ai_impressions": (ai.get("totals") or {}).get("impressions"),
                        "clicks": (snap.get("totals") or {}).get("clicks")}}


def queries_for(snap: dict, page: str, limit: int = 40) -> list[dict]:
    """The queries one URL is shown for, most impressions first."""
    rows = [r for r in snap.get("page_queries") or [] if r["page"] == page or path_of(r["page"]) == path_of(page)]
    return sorted(rows, key=lambda r: -r["impressions"])[:limit]
