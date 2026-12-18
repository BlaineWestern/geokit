"""AI referral traffic from analytics exports.

Reads a GA4 (or any analytics) CSV export with a session source or referrer
column and counts sessions, users, engagement and conversions from AI
assistants: ChatGPT, Perplexity, Gemini, Copilot, Claude, DeepSeek and others.
Also prints the regex to build an "AI assistants" channel group in GA4.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict

AI_SOURCES = [
    ("ChatGPT", r"chatgpt\.com|chat\.openai\.com|openai"),
    ("Perplexity", r"perplexity"),
    ("Gemini", r"gemini\.google|bard\.google"),
    ("Copilot", r"copilot\.microsoft|copilot\.com|bing\.com/chat|edgeservices"),
    ("Claude", r"claude\.ai|anthropic"),
    ("DeepSeek", r"deepseek"),
    ("Meta AI", r"meta\.ai"),
    ("Mistral", r"mistral|chat\.mistral"),
    ("You.com", r"you\.com"),
    ("Grok", r"grok\.com|x\.ai"),
]
GA4_REGEX = "|".join(p for _, p in AI_SOURCES)

SOURCE_COLS = ["session source", "session source / medium", "source", "session source/medium", "first user source",
               "referrer", "page referrer", "source / medium"]
NUM_COLS = {"sessions": ["sessions"], "users": ["total users", "users", "active users"],
            "engaged": ["engaged sessions"], "conversions": ["conversions", "key events"],
            "revenue": ["total revenue", "revenue", "purchase revenue"]}


def _num(v):
    try:
        return float((v or "0").replace(",", "").replace("£", "").replace("$", ""))
    except ValueError:
        return 0.0


def match(source: str | None) -> str | None:
    """Which AI assistant a session source or referrer belongs to, if any."""
    return next((name for name, rx in AI_SOURCES if re.search(rx, source or "", re.I)), None)


def run(path: str) -> dict:
    # GA4 exports start with comment lines beginning with '#'.
    with open(path, encoding="utf-8-sig") as f:
        lines = [l for l in f if not l.startswith("#") and l.strip()]
    rdr = csv.DictReader(lines)
    lower = {h.lower().strip(): h for h in rdr.fieldnames or []}
    src = next((lower[c] for c in SOURCE_COLS if c in lower), None)
    if not src:
        raise ValueError(f"No source or referrer column. Columns: {rdr.fieldnames}")
    cols = {k: next((lower[c] for c in cands if c in lower), None) for k, cands in NUM_COLS.items()}
    rows = [{"source": (r.get(src) or "").strip(), **{k: _num(r.get(c)) if c else 0.0 for k, c in cols.items()}} for r in rdr]
    return summarise(rows, path, has_engaged=bool(cols["engaged"]))


def summarise(rows: list[dict], source: str = "", has_engaged: bool = True) -> dict:
    """rows: [{source, sessions, users, engaged, conversions, revenue}] from a CSV or the GA4 API."""
    tot = defaultdict(float)
    by = defaultdict(lambda: defaultdict(float))
    rows_by = defaultdict(list)
    for r in rows:
        s = r.get("source") or ""
        vals = {k: float(r.get(k) or 0.0) for k in NUM_COLS}
        for k, v in vals.items():
            tot[k] += v
        hit = match(s)
        if hit:
            for k, v in vals.items():
                by[hit][k] += v
            rows_by[hit].append(s)
    ai = defaultdict(float)
    for v in by.values():
        for k, x in v.items():
            ai[k] += x
    assistants = sorted(({"assistant": n, **{k: round(v, 2) for k, v in d.items()},
                          "sources": sorted(set(rows_by[n]))[:5]} for n, d in by.items()),
                        key=lambda x: -x.get("sessions", 0))
    share = round(ai["sessions"] / tot["sessions"], 4) if tot["sessions"] else 0.0
    return {"source": source, "total_sessions": int(tot["sessions"]), "ai_sessions": int(ai["sessions"]),
            "ai_share": share, "ai_conversions": ai["conversions"], "ai_revenue": round(ai["revenue"], 2),
            "assistants": assistants, "ga4_channel_regex": GA4_REGEX,
            "engagement_rate_ai": round(ai["engaged"] / ai["sessions"], 3) if ai["sessions"] and has_engaged else None,
            "engagement_rate_all": round(tot["engaged"] / tot["sessions"], 3) if tot["sessions"] and has_engaged else None}
