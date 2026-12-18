"""One issue model for every module.

Each scan result (audit, AI access, entity, on-page, accuracy, render, redirects,
checklist) is turned into the same shape, so the dashboard can list, compare and
track issues across scans:

    {id, module, code, title, priority, urls, count, detail, why, fix, evidence}

priority is critical, serious, warning or notice. id is stable across scans of the
same target (module:code[:extra]), which is what lets us show new, existing and
fixed issues between two scans.
"""
from __future__ import annotations

import hashlib

PRIORITY_RANK = {"critical": 0, "serious": 1, "warning": 2, "notice": 3}

# Why it matters / how to fix, for technical audit codes.
AUDIT_INFO = {
    "broken": ("Broken internal URLs",
               "Links to 4xx/5xx pages waste crawl budget and dead-end both users and AI crawlers.",
               "Fix or remove the links, or 301 the URL to its closest live replacement."),
    "fetch_failed": ("URLs that could not be fetched",
                     "If geokit can't fetch them, crawlers probably can't either.",
                     "Check DNS, TLS and server errors for these URLs."),
    "redirect_chain": ("Redirect chains",
                       "Each extra hop slows crawling and can drop signals; some bots stop after a few hops.",
                       "Point links and the first redirect straight at the final URL."),
    "internal_redirect": ("Internal links that redirect",
                          "Internal links should point at the final URL so crawlers don't spend requests on redirects.",
                          "Update internal links to the destination URL."),
    "slow": ("Slow server responses",
             "Slow responses reduce how many pages crawlers fetch and how often.",
             "Look at caching, server load and database queries for these pages."),
    "noindex": ("Noindex pages",
                "Noindex pages can't appear in search or in AI answers grounded on search.",
                "Check each one is meant to be hidden."),
    "sitemap_noindex": ("Noindex pages in the sitemap",
                        "The sitemap should only list pages you want indexed; mixed signals waste crawl.",
                        "Remove noindex pages from the sitemap, or remove the noindex."),
    "sitemap_blocked": ("Sitemap URLs blocked by robots.txt",
                        "Listing a URL and blocking it sends contradictory signals.",
                        "Unblock the URLs or drop them from the sitemap."),
    "robots_missing": ("No robots.txt",
                       "Without robots.txt you can't steer crawlers or point them at your sitemap.",
                       "Add a robots.txt with a Sitemap line."),
    "sitemap_missing": ("No XML sitemap",
                        "Sitemaps help crawlers find every page, especially deep or new ones.",
                        "Publish an XML sitemap and reference it in robots.txt."),
    "title_missing": ("Missing titles",
                      "The title is the main label search and AI engines use for a page.",
                      "Write a unique, descriptive title for each page."),
    "title_long": ("Long titles", "Long titles get cut off in results.", "Keep titles under about 60 characters."),
    "title_short": ("Short titles", "Very short titles waste the most important label on the page.",
                    "Describe the page and its topic in the title."),
    "title_duplicate": ("Duplicate titles",
                        "Pages with the same title compete with each other and are hard to tell apart.",
                        "Give each page a unique title."),
    "desc_missing": ("Missing meta descriptions",
                     "Without one, engines pick their own snippet, which is often worse.",
                     "Write a one-sentence summary for each page."),
    "desc_duplicate": ("Duplicate meta descriptions", "Duplicated descriptions don't help any page stand out.",
                       "Write a unique description per page."),
    "h1_missing": ("Missing H1", "The H1 tells readers and parsers what the page is about.", "Add one clear H1."),
    "h1_multiple": ("Multiple H1s", "Several H1s blur the page's main topic.", "Keep one H1 and demote the rest."),
    "canonical_missing": ("No canonical tag", "Canonicals stop duplicate URLs from splitting signals.",
                          "Add a self-referencing canonical."),
    "canonical_bad_target": ("Canonicals pointing at redirects or errors",
                             "A canonical to a non-200 URL is ignored or consolidates signals to a dead page.",
                             "Point canonicals at live, indexable URLs."),
    "lang_missing": ("No lang attribute", "Language helps engines serve the page to the right audience.",
                     "Add lang to the html tag."),
    "thin": ("Thin pages", "Pages with little text in the HTML give engines little to quote or rank.",
             "Expand the content or merge thin pages."),
    "js_dependent": ("Content needs JavaScript",
                     "Most AI crawlers don't run JavaScript, so they see an empty page.",
                     "Server-render or pre-render the main content."),
    "img_alt": ("Images without alt text", "Alt text makes images accessible and describable to engines.",
                "Add short descriptive alt text."),
    "jsonld_invalid": ("Invalid JSON-LD", "Broken structured data is ignored entirely.",
                       "Fix the JSON syntax; validate with the Schema Markup Validator."),
    "schema_incomplete": ("Incomplete structured data",
                          "Missing key properties weaken how engines identify the entity.",
                          "Add the missing properties listed for each page."),
    "hreflang_no_return": ("hreflang without return links", "hreflang only works when both pages reference each other.",
                           "Add the return hreflang link on the target page."),
    "orphan": ("Orphan pages", "Pages with no internal links get crawled rarely and carry little weight.",
               "Link to them from relevant pages, or remove them."),
    "deep": ("Pages deep in the site", "Pages more than 4 clicks from home are crawled less and seen as less important.",
             "Link to them from hub pages or navigation."),
    "few_inlinks": ("Pages with one internal link", "A single inlink makes a page easy to lose in a redesign.",
                    "Add contextual links from related pages."),
    "no_link_path": ("Pages not reachable by links", "Pages only found via the sitemap are weakly linked.",
                     "Link to them from the site structure."),
}
AUDIT_PRIORITY = {"error": "serious", "warning": "warning", "notice": "notice"}
AUDIT_CRITICAL = {"js_dependent", "sitemap_blocked", "broken"}

# Why it matters for checklist items (used for AI access, entity, content and checklist runs).
CHECK_WHY = {
    "AI search and user bots allowed in robots.txt": "Blocked search bots can't fetch your pages, so engines can't cite you.",
    "CDN/firewall does not block AI crawlers": "A WAF block is invisible in robots.txt but stops crawlers just the same.",
    "Content readable without JavaScript": "Most AI crawlers read raw HTML only.",
    "llms.txt present": "llms.txt is optional; it gives agents a curated map of key pages.",
    "Rendered vs raw HTML parity": "Content that only appears after JavaScript is missed by most AI crawlers.",
    "Answer-ready page structure": "Clear headings, lists and direct answers make passages easy for engines to quote.",
    "Covers the fan-out sub-queries": "Engines answer by running sub-queries; uncovered ones go to other sites.",
    "E-E-A-T: named author and dates": "Named authors and dates are trust signals for both search and AI answers.",
    "WebSite schema on the home page": "WebSite schema ties the domain to the brand entity.",
    "Organization schema with sameAs": "sameAs links connect the brand to its profiles so engines resolve the entity.",
    "Wikidata item linked to the site": "Wikidata is a key source LLMs use to resolve entities.",
    "sameAs profiles resolve": "Broken profile links weaken the entity graph.",
    "Structured data valid and complete": "Complete schema helps engines identify what a page is about.",
    "Core Web Vitals pass (field data)": "Slow pages rank worse and convert worse.",
}
CHECK_PRIORITY = {"fail": "serious", "warn": "warning"}
CHECK_CRITICAL = {"AI search and user bots allowed in robots.txt", "CDN/firewall does not block AI crawlers",
                  "Content readable without JavaScript"}


def _slug(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def _mk(module, code, title, priority, urls=(), detail="", why="", fix="", evidence=None, count=None):
    urls = sorted(set(u for u in urls if u))
    return {"id": f"{module}:{code}", "module": module, "code": code, "title": title, "priority": priority,
            "urls": urls[:500], "count": count if count is not None else max(len(urls), 1),
            "detail": detail, "why": why, "fix": fix, "evidence": evidence or {}}


def from_audit(d: dict) -> list[dict]:
    groups: dict[str, list] = {}
    for i in d.get("issues", []):
        groups.setdefault(i["code"], []).append(i)
    out = []
    for code, items in groups.items():
        title, why, fix = AUDIT_INFO.get(code, (code.replace("_", " ").capitalize(), "", ""))
        pr = "critical" if code in AUDIT_CRITICAL else AUDIT_PRIORITY.get(items[0]["severity"], "notice")
        examples = {i["url"] or "site": i["message"] for i in items[:50]}
        out.append(_mk("audit", code, title, pr, [i["url"] for i in items],
                       items[0]["message"] if len(items) == 1 else f"{len(items)} instances",
                       why, fix, {"messages": examples}, count=len(items)))
    return out


def from_checklist_items(items: list[dict], module: str, skip_sections=("Tracking",)) -> list[dict]:
    out = []
    for i in items:
        if i["status"] not in ("fail", "warn") or i["section"] in skip_sections:
            continue
        pr = "critical" if i["check"] in CHECK_CRITICAL and i["status"] == "fail" else CHECK_PRIORITY[i["status"]]
        urls = [u for u in (i.get("detail") or "").split(", ") if u.startswith("http")]
        out.append(_mk(module, _slug(i["check"]), ("Not met: " if i["status"] == "fail" else "Partly met: ") + i["check"], pr, urls, i.get("detail", ""),
                       CHECK_WHY.get(i["check"], ""), i.get("fix", ""), {"section": i["section"]}))
    return out


ENGINE_LABEL = {"openai": "ChatGPT", "claude": "Claude", "gemini": "Gemini", "perplexity": "Perplexity"}


def from_accuracy(d: dict) -> list[dict]:
    out = []
    for p in d.get("problems", []):
        pr = {"high": "critical", "medium": "serious", "low": "warning"}[p.get("severity", "medium")]
        out.append(_mk("accuracy", _slug(p["claim"]), f"{ENGINE_LABEL.get(p['engine'], p['engine'])} says: {p['claim'][:90]}", pr, [],
                       f"{p['verdict']}. Correct: {p.get('correction', '')}",
                       "AI answers repeat what their sources say; wrong claims reach buyers before you do.",
                       "Correct the sources the engine cited (listed), and state the fact clearly on your own site.",
                       {"engine": p["engine"], "question": p.get("question"), "sources": p.get("sources", [])}))
    return out


def from_redirects(d: dict) -> list[dict]:
    groups: dict[str, list] = {}
    for r in d.get("results", []):
        for prob in r.get("problems", []):
            key = prob.split(":")[0]
            groups.setdefault(key, []).append(r["old"])
    return [_mk("redirects", _slug(k), f"Redirects: {k}", "serious" if "404" in k or "no redirect" in k else "warning",
                v, f"{len(v)} URLs", "Broken migration redirects lose rankings and links built over years.",
                "Fix each to a single 301 hop to the expected URL.", count=len(v)) for k, v in groups.items()]


SOCIAL_WHY = {"og": "Without Open Graph tags each platform guesses the title, text and image, often badly or not at all.",
              "image": "Links with a large image card get far more attention and clicks than text-only links.",
              "access": "If a platform's crawler is blocked or challenged, the link shows no preview there.",
              "text": "Cut-off or missing titles make shared links look broken and lower click-through.",
              "icon": "Icons appear next to links in iMessage, Slack, browser tabs and Google results.",
              "consistency": "Conflicting URLs or duplicate tags make platforms pick one at random or cache the wrong version."}


def from_social(d: dict) -> list[dict]:
    groups: dict[str, dict] = {}
    for pg in d.get("social_pages", []):
        if pg.get("error"):
            groups.setdefault("fetch_failed", {"priority": "serious", "message": pg["error"], "fix": "Check the URL loads.",
                                               "area": "access", "urls": []})["urls"].append(pg["url"])
            continue
        items = [c for c in pg["checks"]] + [{**c, "area": "access" if c["code"].endswith(("_blocked", "_robots")) else
                                              "image" if "image" in c["code"] else "text"}
                                             for pr in pg["previews"] for c in pr["problems"]]
        for c in items:
            g = groups.setdefault(c["code"], {**c, "urls": []})
            g["urls"].append(pg["url"])
    return [_mk("social", code, g["message"] if len(set(g["urls"])) == 1 else f"{g['message']} ({len(set(g['urls']))} pages)",
                g["priority"], g["urls"], g["message"], SOCIAL_WHY.get(g.get("area"), ""), g["fix"],
                {"area": g.get("area")}) for code, g in groups.items()]


def from_run(d: dict, kind: str) -> list[dict]:
    from . import checklist
    if kind == "audit":
        return from_audit(d)
    if kind == "checklist":
        return from_checklist_items(d.get("checklist", []), "checklist")
    if kind == "ai_access":
        return from_checklist_items(checklist.build(access=d)["checklist"], "ai_access",
                                    skip_sections=("Tracking", "Off-site authority"))
    if kind == "entity":
        return from_checklist_items(checklist.build(entity=d)["checklist"], "entity")
    if kind == "content":
        return from_checklist_items(checklist.build(content=d)["checklist"], "content",
                                    skip_sections=("Tracking", "Off-site authority"))
    if kind == "render":
        return from_checklist_items(checklist.build(render=d)["checklist"], "render",
                                    skip_sections=("Tracking", "Off-site authority"))
    if kind == "cwv":
        return from_checklist_items(checklist.build(cwv=d)["checklist"], "cwv",
                                    skip_sections=("Tracking", "Off-site authority"))
    if kind == "accuracy":
        return from_accuracy(d)
    if kind == "redirects":
        return from_redirects(d)
    if kind == "social":
        return from_social(d)
    return []


def compare(current: list[dict], previous: list[dict] | None) -> list[dict]:
    """Mark each issue new or existing with the change in URL count, and add fixed ones."""
    if previous is None:
        for i in current:
            i.update(change="first scan", delta=None)
        return current
    prev = {i["id"]: i for i in previous}
    cur_ids = set()
    for i in current:
        cur_ids.add(i["id"])
        p = prev.get(i["id"])
        if p is None:
            i.update(change="new", delta=i["count"])
        else:
            i.update(change="existing", delta=i["count"] - p["count"],
                     fixed_urls=sorted(set(p["urls"]) - set(i["urls"]))[:100])
    for pid, p in prev.items():
        if pid not in cur_ids:
            current.append({**p, "change": "fixed", "delta": -p["count"], "fixed_urls": p["urls"][:100]})
    return current


def sort_key(i: dict):
    return (i.get("change") == "fixed", PRIORITY_RANK[i["priority"]], -i["count"])
