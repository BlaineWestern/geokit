"""Before/after GEO experiments.

Compares two `geokit visibility` runs of the same prompt set (a baseline and a
test, for example before and after a content change, a PR push or an llms.txt
launch) and says whether the change in mention and citation rates is bigger
than chance, using a two-proportion z-test. Run each prompt several times
(runs_per_prompt) so the test has enough answers to work with.
"""
from __future__ import annotations

import json
import math
from pathlib import Path


def _counts(res, name, engine):
    recs = [r for r in res["records"] if "analysis" in r and (engine == "all" or r["engine"] == engine)]
    n = len(recs)
    m = sum(r["analysis"]["entities"][name]["mentioned"] for r in recs if name in r["analysis"]["entities"])
    c = sum(r["analysis"]["entities"][name]["cited"] for r in recs if name in r["analysis"]["entities"])
    return n, m, c


def ztest(x1, n1, x2, n2):
    if not n1 or not n2:
        return None
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"diff": round(p2 - p1, 3), "z": 0.0, "p_value": 1.0}
    z = (p2 - p1) / se
    pval = math.erfc(abs(z) / math.sqrt(2))
    return {"diff": round(p2 - p1, 3), "z": round(z, 2), "p_value": round(pval, 4)}


def run(baseline_path: str, test_path: str, label: str | None = None) -> dict:
    a = json.loads(Path(baseline_path).read_text())
    b = json.loads(Path(test_path).read_text())
    engines = sorted(set(a["summary"]["by_engine"]) & set(b["summary"]["by_engine"]))
    names = [e["name"] for e in a["summary"]["by_engine"].get("all", {}).get("entities", [])]
    rows = []
    for eng in engines:
        for name in names:
            n1, m1, c1 = _counts(a, name, eng)
            n2, m2, c2 = _counts(b, name, eng)
            mt, ct = ztest(m1, n1, m2, n2), ztest(c1, n1, c2, n2)
            rows.append({
                "engine": eng, "name": name, "is_brand": name == a["brand"],
                "answers": [n1, n2],
                "mention_rate": [round(m1 / n1, 3) if n1 else None, round(m2 / n2, 3) if n2 else None],
                "citation_rate": [round(c1 / n1, 3) if n1 else None, round(c2 / n2, 3) if n2 else None],
                "mention_test": mt, "citation_test": ct,
                "significant": bool((mt and mt["p_value"] < 0.05) or (ct and ct["p_value"] < 0.05)),
            })
    brand_all = next((r for r in rows if r["is_brand"] and r["engine"] == "all"), None)
    verdict = "not enough data"
    if brand_all and brand_all["mention_test"]:
        t = brand_all["mention_test"]
        if t["p_value"] < 0.05:
            verdict = "improved" if t["diff"] > 0 else "got worse"
        else:
            verdict = "no clear change"
    pa = {r["prompt"] for r in a["records"]}
    pb = {r["prompt"] for r in b["records"]}
    return {"label": label or "GEO experiment", "brand": a["brand"], "baseline": {"path": baseline_path, "ran_at": a["ran_at"]},
            "test": {"path": test_path, "ran_at": b["ran_at"]}, "verdict": verdict, "rows": rows,
            "prompt_set_matches": pa == pb,
            "note": "p < 0.05 means the change is unlikely to be chance. Small samples rarely reach it; "
                    "use 3+ runs per prompt and 20+ prompts."}
