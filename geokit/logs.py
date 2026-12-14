"""AI bot log analysis: which AI crawlers visit, what they fetch, and what fails.

Reads web server access logs (combined log format; .gz files are fine) and
reports hits by AI bot, by purpose, by day, top paths and error rates. This is
the server-side view that prompt trackers cannot see.
"""
from __future__ import annotations

import gzip
import re
from collections import Counter, defaultdict
from datetime import datetime

from .bots import AI_BOTS, match_bot


def match_bot_token(token: str):
    return next((b for b in AI_BOTS if b["token"] == token), None)

LINE_RE = re.compile(
    r'(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<method>\S+) (?P<path>\S+)[^"]*" '
    r'(?P<status>\d{3}) (?P<size>\S+)(?: "(?P<ref>[^"]*)" "(?P<ua>[^"]*)")?'
)


def _open(path):
    return gzip.open(path, "rt", errors="replace") if path.endswith(".gz") else open(path, errors="replace")


def _dir(path: str) -> str:
    parts = [x for x in path.split("/") if x]
    return "/" + parts[0] + "/" if len(parts) > 1 else "/"


def run(paths: list[str], audit_path: str | None = None, verify_ips: bool = False, fetch=None) -> dict:
    total = parsed = 0
    hits = Counter()
    purpose = Counter()
    by_day = defaultdict(Counter)
    paths_by_bot = defaultdict(Counter)
    status_by_bot = defaultdict(Counter)
    errors = defaultdict(Counter)
    dirs_by_bot = defaultdict(Counter)
    seen_paths = defaultdict(set)
    ips = defaultdict(Counter)
    last_seen: dict = {}
    for p in paths:
        with _open(p) as f:
            for line in f:
                total += 1
                m = LINE_RE.match(line)
                if not m:
                    continue
                parsed += 1
                bot = match_bot(m["ua"] or "")
                if not bot:
                    continue
                name = bot["token"]
                hits[name] += 1
                purpose[bot["purpose"]] += 1
                try:
                    t = datetime.strptime(m["time"].split()[0], "%d/%b/%Y:%H:%M:%S")
                    day = t.date().isoformat()
                    if t.isoformat() > last_seen.get(name, ""):
                        last_seen[name] = t.isoformat()
                except ValueError:
                    day = "unknown"
                ips[name][m["ip"]] += 1
                by_day[day][name] += 1
                path = m["path"].split("?")[0]
                paths_by_bot[name][path] += 1
                dirs_by_bot[name][_dir(path)] += 1
                seen_paths[name].add(path)
                st = int(m["status"])
                status_by_bot[name][st // 100 * 100] += 1
                if st >= 400:
                    errors[name][f"{st} {path}"] += 1
    out = {
        "lines": total, "parsed": parsed,
        "ai_bot_hits": sum(hits.values()),
        "hits_by_bot": hits.most_common(),
        "hits_by_purpose": dict(purpose),
        "by_day": {d: dict(c) for d, c in sorted(by_day.items())},
        "top_paths": {b: c.most_common(20) for b, c in paths_by_bot.items()},
        "status_by_bot": {b: {str(k): v for k, v in c.items()} for b, c in status_by_bot.items()},
        "top_errors": {b: c.most_common(10) for b, c in errors.items()},
        "dirs_by_bot": {b: c.most_common(20) for b, c in dirs_by_bot.items()},
        "last_seen": last_seen,
        "unique_ips": {b: len(c) for b, c in ips.items()},
        "purpose_by_bot": {b: (match_bot_token(b) or {}).get("purpose") for b in hits},
        "note": "User agents can be spoofed. Run with IP verification to check each visit against the vendor's published IP ranges.",
    }
    if verify_ips:
        from .verify import verify
        out["verification"] = verify(ips, fetch)
        out["spoofed_hits"] = sum(v.get("spoofed_hits", 0) for v in out["verification"].values())
        out["note"] = ("Visits from IPs outside a vendor's published ranges are counted as spoofed. "
                       "Vendors without published ranges can't be checked.")
    if audit_path:
        out["crawl_join"] = crawl_join(audit_path, seen_paths)
    return out


def crawl_join(audit_path: str, seen_paths: dict) -> dict:
    """Join a geokit audit with the logs: which indexable pages did each bot never fetch,
    and which fetched paths are not in the crawl (wasted crawl budget or old URLs)."""
    import json
    from urllib.parse import urlparse
    audit = json.loads(open(audit_path).read())
    indexable = set()
    for p in audit.get("pages", []):
        sig = p.get("signals") or {}
        if p.get("status") == 200 and sig and "noindex" not in (sig.get("meta_robots") or ""):
            indexable.add(urlparse(p.get("final_url") or p["url"]).path or "/")
    res = {"indexable_pages": len(indexable), "by_bot": {}}
    for bot in ("Googlebot", "Bingbot", "OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "PerplexityBot", "GPTBot", "ClaudeBot"):
        seen = seen_paths.get(bot, set())
        if not seen and bot not in ("Googlebot",):
            continue
        never = sorted(indexable - seen)
        extra = sorted(p for p in seen - indexable if not p.endswith((".txt", ".xml", ".ico", ".css", ".js", ".png", ".jpg", ".svg", ".webp")))
        res["by_bot"][bot] = {"fetched_indexable": len(indexable & seen),
                              "coverage": round(len(indexable & seen) / max(len(indexable), 1), 3),
                              "never_fetched": never[:100], "not_in_crawl": extra[:100]}
    return res
