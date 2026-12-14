"""Site migration redirect checker.

Reads a CSV redirect map (old URL, expected new URL) and checks every row:
permanent redirect (301/308), a single hop, lands on the expected URL, and the
destination returns 200.
"""
from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor

from .http import Http, normalise


def _norm(u: str) -> str:
    u = normalise(u.strip())
    return u[:-1] if u.endswith("/") and u.count("/") > 3 else u


def check(http: Http, old: str, expected: str | None) -> dict:
    f = http.get(old)
    chain = [s for s, _ in f.redirects]
    problems = []
    if f.status is None:
        problems.append(f"fetch failed: {f.error}")
    else:
        if not chain:
            problems.append("no redirect" if f.status == 200 else f"returns {f.status} with no redirect")
        else:
            if chain[0] not in (301, 308):
                problems.append(f"first hop is {chain[0]}, not 301")
            if len(chain) > 1:
                problems.append(f"{len(chain)} hops")
        if chain and f.status != 200:
            problems.append(f"destination returns {f.status}")
        if chain and expected and _norm(f.final_url) != _norm(expected):
            problems.append("lands on a different URL")
    return {"old": old, "expected": expected, "final": f.final_url, "status": f.status, "chain": chain,
            "ok": not problems, "problems": problems}


def run(path: str, workers: int = 8) -> dict:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.reader(fh) if r and r[0].strip()]
    if rows and not rows[0][0].lower().startswith("http"):
        rows = rows[1:]  # header
    http = Http()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(lambda r: check(http, r[0].strip(), r[1].strip() if len(r) > 1 and r[1].strip() else None), rows))
    bad = [r for r in results if not r["ok"]]
    kinds = {}
    for r in bad:
        for p in r["problems"]:
            k = p.split(":")[0] if ":" in p else p
            kinds[k] = kinds.get(k, 0) + 1
    return {"source": path, "checked": len(results), "passed": len(results) - len(bad), "failed": len(bad),
            "problem_counts": kinds, "results": results}
