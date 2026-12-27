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
from urllib.parse import urlparse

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
    "sitemap_broken": ("Sitemap URLs that return errors",
                       "The sitemap tells crawlers these pages matter, but they fail. Search and AI crawlers lose trust "
                       "in the sitemap and drop the page.",
                       "Fix the page, or remove it from the sitemap until it works."),
    "host_variant": ("The same page at two addresses",
                     "www and non-www (or with and without a trailing slash) both serve the page, which splits "
                     "links and makes duplicate titles.",
                     "Redirect one address to the other (301) and use one in canonicals and the sitemap."),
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


# Effort to fix: low = a setting, tag or line of config; medium = template or content work on
# some pages; high = engineering (rendering, architecture) or work across many pages or other sites.
EFFORT = {
    "robots_missing": "low", "sitemap_missing": "low", "sitemap_blocked": "low", "sitemap_noindex": "low",
    "sitemap_broken": "medium", "host_variant": "low",
    "lang_missing": "low", "canonical_missing": "low", "canonical_bad_target": "low", "noindex": "low",
    "jsonld_invalid": "low", "h1_multiple": "low", "h1_missing": "low", "desc_missing": "medium",
    "title_missing": "low", "title_long": "medium", "title_short": "medium", "title_duplicate": "medium",
    "desc_duplicate": "medium", "img_alt": "medium", "schema_incomplete": "medium", "hreflang_no_return": "medium",
    "redirect_chain": "low", "internal_redirect": "medium", "broken": "medium", "orphan": "medium",
    "few_inlinks": "medium", "no_link_path": "medium", "deep": "high", "thin": "high", "slow": "high",
    "js_dependent": "high", "fetch_failed": "medium",
}
CHECK_EFFORT = {
    "AI search and user bots allowed in robots.txt": "low", "llms.txt present": "low", "llms.txt is missing": "low", "llms.txt is very short": "low",
    "WebSite schema on the home page": "low", "Organization schema with sameAs": "low",
    "CDN/firewall does not block AI crawlers": "low", "sameAs profiles resolve": "low",
    "Content readable without JavaScript": "high", "Rendered vs raw HTML parity": "high",
    "Core Web Vitals pass (field data)": "high", "Wikidata item linked to the site": "medium",
}
IMPACT = {"critical": "high", "serious": "high", "warning": "medium", "notice": "low"}
_E, _I = {"low": 1, "medium": 2, "high": 3}, {"high": 3, "medium": 2, "low": 1}


def fix_order(issue: dict) -> float:
    """Higher first: impact over effort, nudged by how many URLs it touches."""
    import math
    return round(_I[issue.get("impact", "medium")] / _E[issue.get("effort", "medium")]
                 + 0.1 * math.log10(1 + issue.get("count", 1)), 3)


def _slug(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def _mk(module, code, title, priority, urls=(), detail="", why="", fix="", evidence=None, count=None):
    urls = sorted(set(u for u in urls if u))
    effort = EFFORT.get(code) or CHECK_EFFORT.get(title.split(": ", 1)[-1]) or \
        ("low" if module in ("ai_access", "entity") else "high" if module == "accuracy" else "medium")
    i = {"id": f"{module}:{code}", "module": module, "code": code, "title": title, "priority": priority,
         "urls": urls[:500], "count": count if count is not None else max(len(urls), 1),
         "detail": detail, "why": why, "fix": fix, "evidence": evidence or {},
         "effort": effort, "impact": IMPACT.get(priority, "medium")}
    i["fix_order"] = fix_order(i)
    return i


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


def _check_title(check: str, status: str, missing: bool = True) -> str:
    if check == "llms.txt present" and status == "warn":
        return "Optional: llms.txt is " + ("missing" if missing else "very short")
    return ("Not met: " if status == "fail" else "Partly met: ") + check


def from_checklist_items(items: list[dict], module: str, skip_sections=("Tracking",)) -> list[dict]:
    out = []
    for i in items:
        if i["status"] not in ("fail", "warn") or i["section"] in skip_sections:
            continue
        pr = "critical" if i["check"] in CHECK_CRITICAL and i["status"] == "fail" else CHECK_PRIORITY[i["status"]]
        if i["check"] == "llms.txt present" and i["status"] == "warn":
            pr = "notice"
        urls = [u for u in (i.get("detail") or "").split(", ") if u.startswith("http")]
        out.append(_mk(module, _slug(i["check"]), _check_title(i["check"], i["status"], bool(i.get("fix"))), pr, urls, i.get("detail", ""),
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
    if kind == "opportunities":
        return from_opportunities(d)
    if kind == "search_console":
        return from_search_console(d)
    if kind == "brief":
        return from_brief(d)
    if kind == "magpie":
        return from_magpie(d)
    return []


def from_opportunities(d: dict) -> list[dict]:
    out = []
    st = d.get("striking") or []
    if st:
        top = st[:20]
        gain = sum(p["potential_clicks"] for p in st)
        out.append(_mk("search", "striking", "Pages close to the top of Google (positions 5-20)", "serious",
                       [p["page"] for p in top], f"{len(st)} pages, about {gain} more clicks a period if their queries reach position 3. "
                       "Biggest: " + "; ".join(f"{p['path']} for \"{p['primary_query']}\"" for p in top[:3]),
                       "These pages already rank, so improving the copy moves them faster than new pages would.",
                       "Run `geokit brief <url>` for each page and work through its fixes, biggest first.",
                       {"pages": [{k: p.get(k) for k in ("page", "primary_query", "potential_clicks", "avg_position_in_band")} for p in top]},
                       count=len(st)))
    if d.get("snippet"):
        sn = d["snippet"]
        out.append(_mk("search", "snippet", "Top-5 rankings with a low click-through rate", "warning", [x["page"] for x in sn],
                       f"About {sum(x['lost_clicks'] for x in sn)} clicks a period lost on {len(sn)} pages.",
                       "Searchers see the page but pick another result, or the answer on the results page.",
                       sn[0]["fix"], {"queries": [q["query"] for x in sn[:5] for q in x["queries"][:2]]}, count=len(sn)))
    if d.get("cannibalisation"):
        cn = d["cannibalisation"]
        out.append(_mk("search", "cannibal", "Queries split across several of your pages", "warning",
                       [p["page"] for c in cn[:20] for p in c["pages"]], "; ".join(f"\"{c['query']}\"" for c in cn[:5]),
                       "Two pages competing for one query usually both rank lower than one strong page would.",
                       "Pick one page per query, merge or re-angle the others, and link them to it.",
                       {"queries": [c["query"] for c in cn[:20]]}, count=len(cn)))
    if d.get("decay"):
        dc = d["decay"]
        out.append(_mk("search", "decay", "Pages losing Google clicks", "serious" if len(dc) > 3 else "warning",
                       [x["page"] for x in dc], "; ".join(f"{x['path']} {x['change']:+.0%} ({x['cause']})" for x in dc[:4]),
                       "Lost clicks compound: a page that slips keeps slipping as fresher pages overtake it.",
                       "Refresh the copy and dates, check for a newer competing page or an AI Overview, and fix any technical change.",
                       count=len(dc)))
    return out


def from_search_console(d: dict) -> list[dict]:
    out = []
    bad = [x for x in d.get("inspections") or [] if x.get("verdict") and x["verdict"] != "PASS"]
    if bad:
        out.append(_mk("search", "not_indexed", "High-traffic pages Google hasn't indexed", "critical", [x["url"] for x in bad],
                       "; ".join(f"{x['url']}: {x.get('coverage')}" for x in bad[:5]),
                       "A page that isn't indexed can't rank or be used by AI answers grounded on Google.",
                       "Open each URL in Search Console's URL Inspection, fix the cause and request indexing."))
    mm = [x for x in d.get("inspections") or [] if x.get("canonical_mismatch")]
    if mm:
        out.append(_mk("search", "canonical_mismatch", "Google chose a different canonical", "serious", [x["url"] for x in mm],
                       "; ".join(f"{x['url']} -> {x['google_canonical']}" for x in mm[:5]),
                       "Google is ranking another URL in place of the one you declared.",
                       "Consolidate duplicates, point internal links and the canonical at one URL."))
    sm = [x for x in d.get("sitemaps") or [] if x.get("errors")]
    if sm:
        out.append(_mk("search", "sitemap_errors", "Sitemap errors in Search Console", "warning", [x["path"] for x in sm],
                       "; ".join(f"{x['path']}: {x['errors']} errors" for x in sm),
                       "Sitemap errors slow discovery of new and changed pages.", "Fix the errors listed in Search Console > Sitemaps."))
    return out


def from_brief(d: dict) -> list[dict]:
    sc = d.get("page_score") or {}
    if not sc or not sc.get("fixes"):
        return []
    top = sc["fixes"][:5]
    pr = "serious" if sc["score"] < 55 else "warning" if sc["score"] < 75 else "notice"
    return [_mk("page", f"score:{_slug(d['url'])}", f"Page score {sc['score']}/100 for {d['url']}", pr, [d["url"]],
                "; ".join(f"-{x['points']} {x['reason']}" for x in top),
                "Each point lost is tied to a fix; the biggest ones first.", " ".join(x["fix"] for x in top[:3]),
                {"fixes": sc["fixes"]})]


# What to do about each agent check, by the start of its name.
AGENT_CHECK_FIX = {
    "Home page loads": "Make the home page answer with a normal 200 page for every visitor, with no bot check.",
    "robots.txt lets": "Allow this bot in robots.txt. It only fetches a page when a person asks their assistant about it.",
    "llms.txt": "Optional. Publish /llms.txt: a short list of the key pages, each with one line on what it covers.",
    "Home page forms": "Give every field a <label>, and the form a real submit button.",
    "Links and buttons": "Use <a href> for links and <button> for actions, in place of divs and spans with click handlers.",
    "Home page fits": "Let the wide element wrap or shrink: look for a no-wrap rule or a fixed width on it.",
    "Main content": "Put the main content in the page's HTML, so it can be read before any script runs.",
}


def from_magpie(d: dict) -> list[dict]:
    out = []
    for c in d.get("site_checks", []):
        if c["status"] in ("fail", "warn"):
            fix = next((f for start, f in AGENT_CHECK_FIX.items() if c["check"].startswith(start)), c.get("detail", ""))
            out.append(_mk("agents", _slug(c["check"]), _check_title(c["check"], c["status"]),
                           "serious" if c["status"] == "fail" else "notice" if c["check"].startswith("llms.txt") else "warning", [d.get("site")], detail=c.get("detail", ""),
                           why="AI agents act for users: if they can't read or use the site, the user goes elsewhere.",
                           fix=fix, evidence={"check": c["check"]}))
    # One issue per task and cause: the same failure met by several assistants needs one fix.
    groups: dict[tuple, list[dict]] = {}
    hidden = {r["answer_url"]: r for r in d.get("results", []) if r["success"] and r.get("sitemap_only")}
    for url, r in hidden.items():
        out.append(_mk("agents", _slug("unlinked " + urlparse(url).path), "Page only found through the sitemap", "warning", [url],
                       detail=f"The answer to “{r['goal']}” is here, but no page the agent read links to it.",
                       why="People, and agents that follow links, won't find this page.",
                       fix="Link to it from the home page or main menu, unless it is hidden on purpose."))
    for r in d.get("results", []):
        verdict = r.get("verdict") or ("done" if r["success"] else "failed")     # results saved before verdicts existed
        if verdict == "inconclusive" or (r["success"] and not r.get("flaky")):
            continue
        groups.setdefault((r["goal"], r["success"], verdict == "blocked", r.get("cause")), []).append(r)
    tested = {r.get("user_agent", "browser") for r in d.get("results", [])}
    for (goal, success, blocked, _), rs in groups.items():
        r, agents = rs[0], [x.get("user_agent", "browser") for x in rs]
        who = "" if agents == ["browser"] or set(agents) == tested else f" (as {', '.join(agents)})"
        runs = sum(x["counted"] for x in rs if x.get("runs", 1) > 1)
        tries = f"{sum(x['passed'] for x in rs if x.get('runs', 1) > 1)} of {runs} tries worked. " if runs else ""
        title = f"Agents only sometimes manage: {goal}" if success else \
            f"Agents are turned away: {goal}" if blocked else f"Agent couldn't: {goal}"
        cause = f"{r['cause_label']}. " if r.get("cause_label") else ""
        urls = [u for x in rs for u in ([x["closest_url"]] if x.get("closest_url") else
                                        [s["url"] for s in x.get("steps", []) if s.get("url")][-3:])]
        out.append(_mk("agents", _slug(goal + agents[0]), title + who,
                       # A fact the site never states may be left out on purpose, so it ranks below real faults.
                       "notice" if r.get("cause") == "not_on_site" else "warning" if success or (r.get("type") != "action" and not blocked) else "serious",
                       list(dict.fromkeys(urls)), detail=tries + cause + (r.get("reason") or ""),
                       why="Assistants increasingly complete tasks for users. A task they can't finish is a lost lead.",
                       fix=r.get("cause_fix") or "Fix what blocked the agent (see the reason and steps), then re-run the task.",
                       evidence={"steps": r.get("steps", [])[:15], "cause": r.get("cause"), "agents": agents}))
    return out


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
