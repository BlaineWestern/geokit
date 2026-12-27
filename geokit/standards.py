"""Emerging agent standards: what a site publishes for AI agents beyond HTML.

The same checks as Cloudflare's Agent Readiness scan (isitagentready.com, December 2026), leaving out
DNS records, sign-in metadata and online-shop payment protocols. Reported, never scored: few agents use
most of these yet, so a missing one is not a fault.
"""
from __future__ import annotations

import json
import re

import requests

from .http import Http, origin

WELL_KNOWN = [
    # (name, what it's for, paths, content test)
    ("API catalog", "Lists your public APIs. Only useful if you have one.",
     ["/.well-known/api-catalog"], lambda d: isinstance(d.get("linkset"), list) and bool(d["linkset"])),
    ("MCP server card", "Tells agents about an MCP server they can connect to.",
     ["/.well-known/mcp/server-card.json", "/.well-known/mcp/server-cards.json", "/.well-known/mcp.json"],
     lambda d: any(k in d for k in ("name", "serverInfo", "servers", "cards", "mcpServers"))),
    ("Agent card (A2A)", "Describes an agent of yours that other agents can talk to.",
     ["/.well-known/agent-card.json"], lambda d: bool(d.get("name")) and "skills" in d),
    ("Agent skills", "Instructions agents can load for working with your site.",
     ["/.well-known/agent-skills/index.json"], lambda d: bool(d.get("skills"))),
    ("Resource catalog (ARD)", "One list of everything you offer to agents.",
     ["/.well-known/ai-catalog.json", "/.well-known/ard.json"],
     lambda d: any(isinstance(v, list) and v for v in d.values())),
]
SIGNAL = re.compile(r"(?im)^\s*content-(signal|usage)\s*:\s*(.+)$")
USEFUL_RELS = ("api-catalog", "service-desc", "service-doc", "ai-catalog", "describedby", "sitemap")


def _json(http: Http, url: str) -> dict | None:
    """The file as an object, or None. Many sites answer every address with their home page, so a 200 isn't enough."""
    r = http.get(url)
    if not r.ok or "<html" in r.text[:500].lower():
        return None
    try:
        d = json.loads(r.text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _markdown(url: str, timeout: float) -> tuple[bool, str]:
    try:
        r = requests.get(url, headers={"Accept": "text/markdown", "User-Agent": "geokit/1.0"}, timeout=timeout)
    except requests.RequestException as e:
        return False, f"Could not check: {type(e).__name__}"
    ok = r.ok and "text/markdown" in r.headers.get("content-type", "").lower()
    return ok, "Served when an agent asks for text/markdown." if ok else "The site sends HTML even when an agent asks for Markdown."


def run(url: str, http: Http | None = None) -> list[dict]:
    """[{check, found, what, detail}] for the site's home page and well-known addresses."""
    http = http or Http()
    base = origin(url)
    out = []

    def add(check, found, what, detail=""):
        out.append({"check": check, "found": bool(found), "what": what, "detail": detail})

    ok, detail = _markdown(url, http.timeout)
    add("Markdown version of pages", ok, "A lighter copy of the page that costs agents less to read.", detail)
    robots = http.get(base + "/robots.txt")
    sig = SIGNAL.findall(robots.text if robots.ok and "<html" not in robots.text[:500].lower() else "")
    add("Content signals", sig, "robots.txt lines that say whether AI may train on, search or quote your content.",
        "; ".join(s[1].strip() for s in sig[:3]))
    home = http.browser_get(url)
    rels = [r for r in USEFUL_RELS if re.search(rf'rel="?[^",;]*\b{r}\b', home.headers.get("link", ""))]
    add("Link headers", rels, "HTTP headers that point agents to a sitemap, API description or catalog.", ", ".join(rels))
    html = home.text or ""
    webmcp = re.search(r"modelContext\.(registerTool|provideContext)|toolManager\.registerTool|<form[^>]+\btoolname=", html, re.I)
    add("WebMCP tools", webmcp, "Lets a page offer its own actions, such as search or book, to a browser agent.",
        "" if webmcp else "None in the page's HTML. Tools registered by a separate script file aren't seen.")
    for name, what, paths, test in WELL_KNOWN:
        hit = next((p for p in paths if (d := _json(http, base + p)) is not None and test(d)), None)
        add(name, hit, what, hit or "")
    return out
