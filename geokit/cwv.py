"""Core Web Vitals from Google's PageSpeed Insights API.

Returns real-user field data (Chrome UX Report: LCP, INP, CLS at the 75th
percentile) where Google has it, plus the Lighthouse lab performance score.
Works without a key for light use; set PSI_API_KEY for more.
"""
from __future__ import annotations

import os

import requests

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
FIELD = {
    "LARGEST_CONTENTFUL_PAINT_MS": ("LCP", "ms", 2500, 4000),
    "INTERACTION_TO_NEXT_PAINT": ("INP", "ms", 200, 500),
    "CUMULATIVE_LAYOUT_SHIFT_SCORE": ("CLS", "", 0.1, 0.25),
    "FIRST_CONTENTFUL_PAINT_MS": ("FCP", "ms", 1800, 3000),
    "EXPERIMENTAL_TIME_TO_FIRST_BYTE": ("TTFB", "ms", 800, 1800),
}


def parse(data: dict) -> dict:
    out = {"field": [], "origin_field": [], "lab": {}}
    for key, target in (("loadingExperience", "field"), ("originLoadingExperience", "origin_field")):
        metrics = (data.get(key) or {}).get("metrics") or {}
        for m, (name, unit, good, poor) in FIELD.items():
            if m in metrics:
                p75 = metrics[m].get("percentile")
                if name == "CLS" and p75 is not None:
                    p75 = p75 / 100
                out[target].append({"metric": name, "p75": p75, "unit": unit, "category": metrics[m].get("category"),
                                    "good": good, "poor": poor})
        if key == "loadingExperience":
            out["field_overall"] = (data.get(key) or {}).get("overall_category")
    lh = data.get("lighthouseResult") or {}
    perf = ((lh.get("categories") or {}).get("performance") or {}).get("score")
    out["lab"]["performance_score"] = round(perf * 100) if perf is not None else None
    for a in ("largest-contentful-paint", "total-blocking-time", "cumulative-layout-shift", "speed-index"):
        au = (lh.get("audits") or {}).get(a)
        if au:
            out["lab"][a] = au.get("displayValue")
    return out


def run(urls: list[str], strategy: str = "mobile") -> dict:
    key = os.environ.get("PSI_API_KEY")
    pages = []
    for u in urls:
        params = {"url": u, "strategy": strategy, "category": "performance"}
        if key:
            params["key"] = key
        try:
            r = requests.get(API, params=params, timeout=120)
            r.raise_for_status()
            pages.append({"url": u, **parse(r.json())})
        except (requests.RequestException, ValueError) as e:
            msg = str(e)[:300]
            if "429" in msg and not key:
                msg = "PageSpeed Insights rate limit (429). Set PSI_API_KEY (free from Google Cloud) and retry."
            pages.append({"url": u, "error": msg})
    passed = [p for p in pages if p.get("field_overall") == "FAST"]
    return {"strategy": strategy, "pages": pages, "passing_field_cwv": len(passed),
            "errors": sum(1 for p in pages if p.get("error")),
            "note": "Field data needs enough Chrome traffic; small sites often only have lab data."}
