"""Check whether AI bot visits really come from the vendor, using published IP ranges.

User agents are easy to fake. Most AI vendors publish the IP ranges their
crawlers use; an IP outside them, for a vendor that publishes ranges, is spoofed.
URLs checked December 2026. Vendors not listed here publish no ranges.
"""
from __future__ import annotations

import ipaddress
import json

import requests

GOOGLE = "https://developers.google.com/static/crawling/ipranges/"
RANGE_URLS = {
    "GPTBot": ["https://openai.com/gptbot.json"],
    "OAI-SearchBot": ["https://openai.com/searchbot.json"],
    "ChatGPT-User": ["https://openai.com/chatgpt-user.json"],
    "ClaudeBot": ["https://claude.com/crawling/bots.json"],
    "Claude-SearchBot": ["https://claude.com/crawling/bots.json"],
    "Claude-User": ["https://claude.com/crawling/bots.json"],
    "PerplexityBot": ["https://www.perplexity.com/perplexitybot.json"],
    "Perplexity-User": ["https://www.perplexity.com/perplexity-user.json"],
    "Googlebot": [GOOGLE + "common-crawlers.json"],
    "Bingbot": ["https://www.bing.com/toolbox/bingbot.json"],
    "Applebot": ["https://search.developer.apple.com/applebot.json"],
}


def _networks(obj) -> list:
    """Every CIDR string anywhere in a JSON document (vendors use different keys)."""
    out = []
    if isinstance(obj, dict):
        for v in obj.values():
            out += _networks(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _networks(v)
    elif isinstance(obj, str) and ("." in obj or ":" in obj) and "/" in obj and not obj.startswith("http"):
        try:
            out.append(ipaddress.ip_network(obj, strict=False))
        except ValueError:
            pass
    return out


def load_ranges(bots, fetch=None) -> dict:
    """{bot: [networks]} or {bot: "error text"}. `fetch(url) -> dict` can be swapped in tests."""
    cache: dict = {}
    out = {}
    for b in bots:
        urls = RANGE_URLS.get(b)
        if not urls:
            continue
        nets, err = [], None
        for u in urls:
            if u not in cache:
                try:
                    cache[u] = fetch(u) if fetch else requests.get(u, timeout=20).json()
                except (requests.RequestException, json.JSONDecodeError, ValueError) as e:
                    cache[u] = e
            if isinstance(cache[u], Exception):
                err = f"Couldn't load {u}: {type(cache[u]).__name__}"
            else:
                nets += _networks(cache[u])
        out[b] = nets if nets else (err or "No ranges found in the published file")
    return out


def verify(ips_by_bot: dict, fetch=None) -> dict:
    """ips_by_bot: {bot: Counter(ip -> hits)}. Returns per-bot verification."""
    ranges = load_ranges(list(ips_by_bot), fetch)
    res = {}
    for bot, ips in ips_by_bot.items():
        r = ranges.get(bot)
        total = sum(ips.values())
        if r is None:
            res[bot] = {"status": "no published ranges", "hits": total}
            continue
        if isinstance(r, str):
            res[bot] = {"status": "couldn't check", "error": r, "hits": total}
            continue
        ok = bad = 0
        spoofed = []
        for ip, n in ips.most_common():
            try:
                a = ipaddress.ip_address(ip)
            except ValueError:
                continue
            if any(a.version == net.version and a in net for net in r):
                ok += n
            else:
                bad += n
                spoofed.append([ip, n])
        res[bot] = {"status": "checked", "hits": total, "verified_hits": ok, "spoofed_hits": bad,
                    "spoofed_ips": spoofed[:10]}
    return res
