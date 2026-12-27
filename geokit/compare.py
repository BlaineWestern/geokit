"""Before/after GEO experiments.

Compares two `geokit visibility` runs of the same prompt set (a baseline and a
test, for example before and after a content change, a PR push or an llms.txt
launch) and says whether the change in mention and citation rates is bigger
than chance.

Repeated runs of one prompt are not independent answers, so the headline verdict
uses a paired test over prompts: each prompt's mention rate before and after,
a sign-flip permutation test on the mean change, and a bootstrap 95% interval.
The per-row two-proportion z-tests are kept for detail, with Benjamini-Hochberg
q-values because many rows are tested at once. Run each prompt several times
(runs_per_prompt) and use 20+ prompts so the test has enough to work with.
"""
from __future__ import annotations

import json
import itertools
import math
import random
from collections import defaultdict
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


def per_prompt_rates(res, name, engine="all", field="mentioned"):
    hits = defaultdict(list)
    for r in res["records"]:
        if "analysis" not in r or (engine != "all" and r["engine"] != engine):
            continue
        e = r["analysis"]["entities"].get(name)
        if e is not None:
            hits[r["prompt"]].append(1.0 if e[field] else 0.0)
    return {p: sum(v) / len(v) for p, v in hits.items() if v}


def paired_test(before: dict, after: dict, n_boot: int = 2000, seed: int = 7) -> dict | None:
    """Sign-flip permutation test and bootstrap CI on the mean per-prompt change."""
    shared = sorted(set(before) & set(after))
    d = [after[p] - before[p] for p in shared]
    n = len(d)
    if n < 2:
        return None
    obs = sum(d) / n
    rng = random.Random(seed)
    if n <= 16:
        flips = itertools.product((1, -1), repeat=n)
        total = 2 ** n
    else:
        total = 20000
        flips = ([rng.choice((1, -1)) for _ in range(n)] for _ in range(total))
    extreme = sum(1 for f in flips if abs(sum(x * s for x, s in zip(d, f)) / n) >= abs(obs) - 1e-12)
    boots = sorted(sum(rng.choice(d) for _ in range(n)) / n for _ in range(n_boot))
    lo, hi = boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]
    sd = math.sqrt(sum((x - obs) ** 2 for x in d) / (n - 1)) if n > 1 else 0.0
    return {"prompts": n, "mean_change": round(obs, 3), "ci95": [round(lo, 3), round(hi, 3)],
            "p_value": round(extreme / total, 4), "improved_prompts": sum(x > 0 for x in d),
            "worse_prompts": sum(x < 0 for x in d),
            # smallest change this many prompts could reliably detect (80% power, alpha 0.05)
            "min_detectable_change": round(2.8 * sd / math.sqrt(n), 3) if sd else None}


def bh_qvalues(pvals: list[float | None]) -> list[float | None]:
    idx = sorted((p, i) for i, p in enumerate(pvals) if p is not None)
    m, out, prev = len(idx), [None] * len(pvals), 1.0
    for rank in range(m, 0, -1):
        p, i = idx[rank - 1]
        prev = min(prev, p * m / rank)
        out[i] = round(prev, 4)
    return out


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
    qs = bh_qvalues([min(x for x in (r["mention_test"] and r["mention_test"]["p_value"],
                                       r["citation_test"] and r["citation_test"]["p_value"]) if x is not None)
                     if (r["mention_test"] or r["citation_test"]) else None for r in rows])
    for r, q in zip(rows, qs):
        r["q_value"] = q
        r["significant"] = q is not None and q < 0.05
    paired = {}
    for eng in engines:
        t = paired_test(per_prompt_rates(a, a["brand"], eng), per_prompt_rates(b, a["brand"], eng))
        if t:
            paired[eng] = t
    brand_all = next((r for r in rows if r["is_brand"] and r["engine"] == "all"), None)
    verdict, method = "not enough data", None
    pt = paired.get("all")
    if pt and pt["prompts"] >= 5:
        method = "paired by prompt"
        if pt["p_value"] < 0.05:
            verdict = "improved" if pt["mean_change"] > 0 else "got worse"
        else:
            verdict = "no clear change"
    elif brand_all and brand_all["mention_test"]:
        method = "two-proportion z-test (fewer than 5 shared prompts)"
        t = brand_all["mention_test"]
        if t["p_value"] < 0.05:
            verdict = "improved" if t["diff"] > 0 else "got worse"
        else:
            verdict = "no clear change"
    pa = {r["prompt"] for r in a["records"]}
    pb = {r["prompt"] for r in b["records"]}
    return {"label": label or "GEO experiment", "brand": a["brand"], "baseline": {"path": baseline_path, "ran_at": a["ran_at"]},
            "test": {"path": test_path, "ran_at": b["ran_at"]}, "verdict": verdict, "method": method, "paired": paired, "rows": rows,
            "prompt_set_matches": pa == pb,
            "note": "The verdict pairs each prompt with itself, so repeat runs are not over-counted. "
                    "p < 0.05 means the change is unlikely to be chance; q-values correct the per-row "
                    "tests for testing many rows. Small samples rarely reach it: use 3+ runs per prompt "
                    "and 20+ prompts, and check min_detectable_change."}
