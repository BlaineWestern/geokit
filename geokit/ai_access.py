"""AI crawler access audit.

Answers: can the AI engines actually reach, read and reuse this site?
  1. robots.txt rules for each AI crawler (training, search and user fetchers)
  2. live probes with each crawler's user agent, to catch CDN or WAF blocks
     that robots.txt does not show
  3. llms.txt and llms-full.txt
  4. whether the main content is in the raw HTML (most AI crawlers skip JS)
  5. presence in Common Crawl, a major source of training data
  6. Organization / WebSite schema on the home page (entity basics)
"""
from __future__ import annotations

import re
from urllib.parse import quote
from urllib.robotparser import RobotFileParser

from .bots import AI_BOTS
from .http import Http, origin, same_site
from .page import parse, find_nodes

CHALLENGE_RE = re.compile(
    r"just a moment\.\.\.|attention required|cf-browser-verification|cf-challenge|captcha|"
    r"access denied|request blocked|are you a robot|px-captcha|_incapsula_resource|datadome",
    re.I,
)


def robots_matrix(robots_text: str, urls: list[str]) -> list[dict]:
    rp = RobotFileParser()
    rp.parse((robots_text or "").splitlines())
    rows = []
    for bot in AI_BOTS:
        allowed = {u: (rp.can_fetch(bot["token"], u) if robots_text else True) for u in urls}
        named = bool(re.search(rf"(?im)^\s*user-agent:\s*{re.escape(bot['token'])}\s*$", robots_text or ""))
        rows.append({
            "bot": bot["token"], "vendor": bot["vendor"], "purpose": bot["purpose"],
            "named_in_robots": named,
            "allowed_all": all(allowed.values()),
            "blocked_urls": [u for u, ok in allowed.items() if not ok],
        })
    return rows


def probe_bots(http: Http, url: str) -> list[dict]:
    base = http.browser_get(url)
    base_len = len(base.text or "")
    rows = [{"bot": "Browser (baseline)", "status": base.status, "bytes": base_len,
             "challenge": bool(CHALLENGE_RE.search(base.text or "")) and base_len < 30000, "verdict": "baseline"}]
    for bot in AI_BOTS:
        if not bot["ua"]:
            continue
        f = http.get(url, user_agent=bot["ua"])
        n = len(f.text or "")
        challenge = bool(CHALLENGE_RE.search(f.text or "")) and n < 30000
        if f.status is None:
            verdict = "error"
        elif f.status in (401, 403, 429, 503) or challenge:
            verdict = "blocked"
        elif base_len and n < base_len * 0.5:
            verdict = "reduced"  # much less content than a browser gets
        elif f.ok:
            verdict = "ok"
        else:
            verdict = f"http_{f.status}"
        rows.append({"bot": bot["token"], "vendor": bot["vendor"], "purpose": bot["purpose"],
                     "status": f.status, "bytes": n, "challenge": challenge, "verdict": verdict})
    return rows


def llms_txt(http: Http, site: str) -> dict:
    out = {}
    for name in ("llms.txt", "llms-full.txt"):
        f = http.get(f"{site}/{name}")
        present = f.ok and bool(f.text) and "<html" not in f.text[:500].lower()
        info = {"present": present, "status": f.status}
        if present:
            lines = f.text.splitlines()
            info.update({
                "bytes": len(f.text),
                "has_h1": any(l.startswith("# ") for l in lines[:5]),
                "has_summary": any(l.startswith("> ") for l in lines[:15]),
                "links": len(re.findall(r"\]\((https?://[^)]+)\)", f.text)),
                "sections": [l[3:].strip() for l in lines if l.startswith("## ")][:20],
            })
            # A file with a heading and no links is a stub, not a map of the site.
            info["stub"] = len(f.text) < 80 or info["links"] == 0
        out[name] = info
    return out


def common_crawl(http: Http, site: str) -> dict:
    """Count captures of the site's domain in the latest Common Crawl index."""
    info = http.get("https://index.commoncrawl.org/collinfo.json")
    if not info.ok:
        return {"checked": False, "error": info.error or f"HTTP {info.status}"}
    try:
        import json
        latest = json.loads(info.text)[0]
    except Exception as e:  # noqa: BLE001
        return {"checked": False, "error": str(e)}
    host = re.sub(r"^https?://", "", site).split("/")[0]
    api = latest["cdx-api"] + f"?url={quote(host)}/*&output=json&limit=1000&fl=url,status"
    f = http.get(api)
    if f.status == 404:
        return {"checked": True, "crawl": latest["id"], "captures": 0}
    if not f.ok:
        return {"checked": False, "crawl": latest.get("id"), "error": f.error or f"HTTP {f.status}"}
    n = len([l for l in f.text.splitlines() if l.strip()])
    return {"checked": True, "crawl": latest["id"], "captures": n, "capped_at_1000": n >= 1000}


def entity_basics(home_signals) -> dict:
    orgs = find_nodes(home_signals.jsonld, "Organization") + find_nodes(home_signals.jsonld, "LocalBusiness") \
        + find_nodes(home_signals.jsonld, "Corporation")
    org = orgs[0] if orgs else {}
    same_as = org.get("sameAs") or []
    if isinstance(same_as, str):
        same_as = [same_as]
    return {
        "organization_schema": bool(org),
        "name": org.get("name"),
        "logo": bool(org.get("logo")),
        "same_as": same_as,
        "website_schema": bool(find_nodes(home_signals.jsonld, "WebSite")),
        "schema_types": home_signals.schema_types,
    }


def score(result: dict) -> tuple[int, list[str]]:
    pts, recs = 100, []
    search_bots = [r for r in result["robots"] if r["purpose"] in ("search", "user")]
    blocked_search = [r["bot"] for r in search_bots if not r["allowed_all"]]
    if blocked_search:
        pts -= min(40, 8 * len(blocked_search))
        recs.append(f"robots.txt blocks AI search or user fetchers: {', '.join(blocked_search)}. "
                    "These bots fetch pages to cite them in answers; blocking them removes you from AI answers.")
    live_blocked = [r["bot"] for r in result["probes"] if r["verdict"] in ("blocked", "reduced")]
    if live_blocked:
        pts -= min(30, 5 * len(live_blocked))
        recs.append(f"The server or CDN blocks or cuts content for: {', '.join(live_blocked)}, even where robots.txt allows "
                    "them. Check your WAF or bot-management rules (Cloudflare, Akamai, etc.).")
    training_blocked = [r["bot"] for r in result["robots"] if r["purpose"] == "training" and not r["allowed_all"]]
    if training_blocked:
        recs.append(f"Training crawlers blocked: {', '.join(training_blocked)}. That is a business choice; it can reduce "
                    "how well future models know the brand.")
    if not result["llms_txt"]["llms.txt"]["present"]:
        pts -= 5
        recs.append("Add /llms.txt: a short Markdown map of your key pages for AI agents.")
    raw = result["raw_html"]
    if raw.get("status") and raw["status"] >= 400:
        pts -= 40
        recs.insert(0, f"The home page returns HTTP {raw['status']}: people and every AI crawler get an error "
                       "instead of the page. Fix this first; the other checks on the home page can't be judged until it loads.")
    elif raw["word_count"] < 150:
        pts -= 20
        recs.append(f"The home page HTML has only {raw['word_count']} words without JavaScript. Server-render the main content.")
    ent = result["entity"]
    if not ent["organization_schema"]:
        pts -= 10
        recs.append("Add Organization schema to the home page with name, url, logo and sameAs links "
                    "(Wikipedia, Wikidata, LinkedIn, Companies House, social profiles).")
    elif len(ent["same_as"]) < 3:
        pts -= 5
        recs.append("Organization schema has few sameAs links. Add the brand's authoritative profiles to tie the entity together.")
    lt = result["llms_txt"]["llms.txt"]
    if lt["present"] and lt.get("stub"):
        pts -= 3
        recs.append(f"/llms.txt is a stub ({lt['bytes']} bytes, {lt['links']} links). List your key pages with one-line descriptions.")
    full = result["llms_txt"].get("llms-full.txt", {})
    if full.get("present") and full.get("stub"):
        recs.append(f"/llms-full.txt is a stub ({full['bytes']} bytes). Either fill it with your key content as Markdown or remove it.")
    if not ent.get("website_schema"):
        pts -= 2
        recs.append("Add WebSite schema to the home page (name, url, publisher) so engines can tie the site to the brand.")
    cc = result.get("common_crawl", {})
    if cc and not cc.get("checked"):
        recs.append(f"Common Crawl check failed ({cc.get('error', 'unknown error')}); not scored. Try again later.")
    if cc.get("checked") and cc.get("captures", 0) == 0:
        pts -= 5
        recs.append("No pages found in the latest Common Crawl. Check that CCBot is not blocked if you want to be in training data.")
    return max(0, pts), recs


def run(url: str, check_common_crawl: bool = True) -> dict:
    http = Http()
    site = origin(url)
    rf = http.get(site + "/robots.txt")
    robots_text = rf.text if rf.ok else ""
    home = http.browser_get(url)
    home_sig = parse(home.final_url, home.text or "")
    from .audit import load_sitemap_urls
    listed = [u for u in load_sitemap_urls(http, home.final_url or url, robots_text)[1] if same_site(u, url)]
    # Pages the home page doesn't link to matter too. Only their robots.txt rules are checked, so this costs no fetches.
    sample = list(dict.fromkeys([url, *home_sig.internal_links[:10], *listed[:200]]))
    result = {
        "url": url,
        "robots_txt_found": bool(robots_text),
        "robots_pages": len(sample),
        "robots": robots_matrix(robots_text, sample),
        "probes": probe_bots(http, url),
        "llms_txt": llms_txt(http, site),
        "raw_html": {
            "status": home.status,
            "word_count": home_sig.word_count,
            "script_kb": round(home_sig.script_bytes / 1024, 1),
            "text_to_html_ratio": home_sig.text_to_html_ratio,
            "noscript_shell": home_sig.has_noscript_shell,
        },
        "entity": entity_basics(home_sig),
    }
    if check_common_crawl:
        result["common_crawl"] = common_crawl(http, site)
    result["score"], result["recommendations"] = score(result)
    return result
