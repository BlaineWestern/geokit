"""GEO checklist audit, in the shape of an agency LLM/GEO audit.

Runs the technical crawl, AI access, entity and on-page checks (plus Core Web
Vitals and a JavaScript render test when asked) and maps the results onto one
checklist in four sections: technical, on-site, off-site authority and tracking.
Each item is pass, warn, fail or manual (needs a person or data we don't have).
"""
from __future__ import annotations

SECTIONS = ["Technical", "On-site", "Off-site authority", "Tracking"]


def _item(section, check, status, detail="", fix=""):
    return {"section": section, "check": check, "status": status, "detail": detail, "fix": fix}


def _n(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _codes(audit):
    return audit.get("issue_counts", {}) if audit else {}


def build(audit=None, access=None, entity=None, content=None, cwv=None, render=None, logs=None,
          visibility=None, referrals=None) -> dict:
    T, O, X, K = SECTIONS
    items = []
    codes = _codes(audit)

    if access:
        rob = access.get("robots", [])
        blocked_search = [r["bot"] for r in rob if r.get("purpose") in ("search", "user") and not r.get("allowed_all", True)]
        items.append(_item(T, "AI search and user bots allowed in robots.txt",
                           "fail" if blocked_search else "pass", ", ".join(blocked_search),
                           "Allow OAI-SearchBot, ChatGPT-User, Claude-SearchBot, Claude-User, PerplexityBot and "
                           "Perplexity-User. Training bots are a business choice." if blocked_search else ""))
        bad = [p["bot"] for p in access.get("probes", []) if p.get("verdict") in ("blocked", "reduced")]
        if not access.get("entity", {}).get("website_schema"):
            items.append(_item(O, "WebSite schema on the home page", "warn", "", "Run `geokit gen website config.yaml`."))
        items.append(_item(T, "CDN/firewall does not block AI crawlers", "fail" if bad else "pass", ", ".join(bad),
                           "Allowlist verified AI crawler IP ranges at the CDN or WAF." if bad else ""))
        raw = access.get("raw_html", {})
        js = raw.get("noscript_shell") or raw.get("word_count", 0) < 80
        if (raw.get("status") or 200) >= 400:
            items.append(_item(T, "Content readable without JavaScript", "manual",
                               f"Not checked: the home page returns HTTP {raw['status']}",
                               "Fix the home page error, then rerun."))
        else:
            items.append(_item(T, "Content readable without JavaScript", "fail" if js else "pass",
                               f"{raw.get('word_count', 0)} words in raw HTML",
                               "Server-render or pre-render main content." if js else ""))
        lt = access.get("llms_txt", {}).get("llms.txt", {})
        items.append(_item(T, "llms.txt present", "warn" if lt.get("stub") else "pass" if lt.get("present") else "warn",
                           f"{lt.get('bytes')} bytes, {lt.get('links')} links" if lt.get("present") else "",
                           "" if lt.get("present") else "Optional. Run `geokit gen llms-txt` and watch logs to see if any bot reads it."))
        cc = access.get("common_crawl")
        if cc is not None:
            items.append(_item(T, "Site present in Common Crawl", "pass" if cc.get("captures") else
                               ("manual" if not cc.get("checked") else "warn"),
                               f"Check failed: {cc.get('error')}"[:120] if not cc.get("checked") else f"{cc.get('captures', 0)} pages",
                               "Training data for many models comes from Common Crawl; don't block CCBot unless you mean to."))
    if render:
        v = render.get("verdict")
        items.append(_item(T, "Rendered vs raw HTML parity", {"ok": "pass", "partial": "warn", "error": "manual"}.get(v, "fail"),
                           render.get("advice", ""), "" if v == "ok" else "Move key content into the server HTML."))
    if audit:
        s = audit["summary"]
        items.append(_item(T, "Crawl health score", "pass" if s["health_score"] >= 80 else
                           "warn" if s["health_score"] >= 50 else "fail", f"{s['health_score']}/100 across {s['html_pages']} pages"))
        codes = dict(codes)
        codes["sitemap_noindex"] = codes.get("sitemap_noindex", 0) + codes.get("sitemap_broken", 0)
        for code, label, sev in [("broken", "No broken internal URLs", "fail"),
                                 ("redirect_chain", "No redirect chains", "warn"),
                                 ("sitemap_noindex", "Sitemap holds only live, indexable URLs", "fail"),
                                 ("canonical_bad_target", "Canonicals point at live pages", "fail"),
                                 ("hreflang_no_return", "hreflang has return links", "warn"),
                                 ("deep", "Key pages within 4 clicks of home", "warn"),
                                 ("no_link_path", "Every page reachable by internal links", "warn"),
                                 ("orphan", "No orphan pages", "warn")]:
            n = codes.get(code, 0)
            items.append(_item(T, label, sev if n else "pass", _n(n, "URL") if n else ""))
        items.append(_item(T, "XML sitemap found", "pass" if s.get("sitemaps") else "fail"))
    if cwv:
        pages = cwv.get("pages", [])
        errs = [p["error"] for p in pages if p.get("error")]
        bad = [p.get("url") for p in pages if p.get("field_overall") == "SLOW"]
        nodata = all(not p.get("field_overall") for p in pages)
        if errs:
            items.append(_item(T, "Core Web Vitals pass (field data)", "manual", "Check failed: " + errs[0][:150],
                               "Set PSI_API_KEY and run `geokit cwv URL`."))
        else:
            lab = (pages[0].get("lab") or {}).get("performance_score") if pages else None
            items.append(_item(T, "Core Web Vitals pass (field data)", "manual" if nodata else "fail" if bad else
                               "pass" if cwv.get("passing_field_cwv") == len(pages) else "warn",
                               ", ".join(bad[:3]) or ("No Chrome field data for this URL" + (f"; lab score {lab}/100" if lab is not None else "")
                                                      if nodata else "")))

    if audit:
        n = codes.get("schema_incomplete", 0) + codes.get("jsonld_invalid", 0)
        items.append(_item(O, "Structured data valid and complete", "warn" if n else "pass", _n(n, "problem") if n else ""))
        n = codes.get("thin", 0)
        items.append(_item(O, "No thin pages", "warn" if n else "pass", _n(n, "page") + " under 200 words" if n else ""))
        n = codes.get("title_missing", 0) + codes.get("title_duplicate", 0)
        items.append(_item(O, "Unique titles", "warn" if n else "pass", _n(n, "problem") if n else ""))
    if content:
        sc = content.get("structure_score", 0)
        items.append(_item(O, "Answer-ready page structure", "pass" if sc >= 70 else "warn" if sc >= 45 else "fail",
                           f"{sc}/100 on {content.get('url')}",
                           "; ".join(c["check"] for c in content.get("checks", []) if not c["pass"])[:200]))
        fo = content.get("fanout")
        if fo:
            r = fo.get("coverage_rate", 0)
            items.append(_item(O, "Covers the fan-out sub-queries", "pass" if r >= .7 else "warn" if r >= .4 else "fail",
                               f"{r:.0%} coverage", fo.get("summary", "")[:200]))
        else:
            items.append(_item(O, "Covers the fan-out sub-queries", "manual", "",
                               "Run `geokit content URL --query ... --fanout`."))
        names = {c["check"]: c["pass"] for c in content.get("checks", [])}
        miss = [n for n, k in (("named author", "Named author"), ("published/updated date in schema",
                "Published or updated date in schema")) if not names.get(k)]
        items.append(_item(O, "E-E-A-T: named author and dates", "warn" if miss else "pass",
                           ("Missing on " + str(content.get("url")) + ": " + ", ".join(miss)) if miss else "",
                           "Add a visible author with a bio page, and datePublished/dateModified in Article schema." if miss else ""))

    if entity:
        org = entity.get("organization") or {}
        items.append(_item(X, "Organization schema with sameAs", "pass" if org.get("sameAs") else "fail" if not org else "warn"))
        wd = entity.get("wikidata", {})
        items.append(_item(X, "Wikidata item linked to the site", "pass" if wd.get("match") else
                           "manual" if not wd.get("checked") else "warn",
                           (wd["match"].get("id", "") if wd.get("match") else
                            f"Lookup failed: {wd.get('error', '')}"[:150] if not wd.get("checked") else
                            "No Wikidata item has this site as its official website (P856)."),
                           "" if wd.get("match") else "Create or fix a well-sourced Wikidata item with P856 set to your site."))
        broken = [p["url"] for p in entity.get("profiles", []) if not p["ok"]]
        items.append(_item(X, "sameAs profiles resolve", "fail" if broken else "pass", ", ".join(broken[:3])))
    items.append(_item(X, "Brand cited by the sources AI engines use", "manual" if not visibility else "pass", "",
                       "Run `geokit pr-targets` on visibility results to get the outlet list."))
    items.append(_item(X, "Reviews and forum presence (Reddit, G2, Trustpilot)", "manual"))

    items.append(_item(K, "AI bot visits monitored in server logs", "pass" if logs else "manual", "",
                       "" if logs else "Run `geokit logs` on a month of access logs."))
    items.append(_item(K, "AI referral traffic tracked in GA4", "pass" if referrals else "manual", "",
                       "" if referrals else "Add the AI-referrer channel group and run `geokit referrals`."))
    items.append(_item(K, "Monthly prompt tracking", "pass" if visibility else "manual", "",
                       "" if visibility else "Schedule `geokit visibility` monthly."))

    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("pass", "warn", "fail", "manual")}
    scored = counts["pass"] + counts["warn"] + counts["fail"]
    score = round(100 * (counts["pass"] + 0.5 * counts["warn"]) / scored) if scored else 0
    by_section = {s: {k: sum(1 for i in items if i["section"] == s and i["status"] == k)
                      for k in ("pass", "warn", "fail", "manual")} for s in SECTIONS}
    return {"checklist": items, "summary": {"score": score, **counts, "by_section": by_section}}


def run(url: str, brand: str | None = None, query: str | None = None, max_pages: int = 50,
        with_cwv: bool = False, with_render: bool = False, progress=None, delay: float = 0.5) -> dict:
    from . import audit, ai_access, entity, content
    say = progress or (lambda *_: None)
    parts = {}
    say("audit")
    parts["audit"] = audit.run(url, max_pages=max_pages, delay=delay)
    say("ai-access")
    parts["access"] = ai_access.run(url, check_common_crawl=False)
    say("entity")
    parts["entity"] = entity.run(url, brand)
    say("content")
    parts["content"] = content.run(url, query)
    if with_cwv:
        from . import cwv
        say("cwv")
        parts["cwv"] = cwv.run([url])
    if with_render:
        from . import render
        say("render")
        try:
            parts["render"] = render.run(url)
        except Exception as e:  # Playwright missing
            parts["render"] = {"verdict": "error", "advice": str(e)[:200]}
    out = build(**parts)
    out["url"] = url
    # Keep the evidence behind each item (minus the per-page crawl data, which can be large).
    out["sources"] = {k: v for k, v in parts.items() if k != "audit"}
    a = parts["audit"]
    out["sources"]["audit"] = {"summary": a["summary"], "issue_counts": a["issue_counts"], "issues": a["issues"][:300]}
    return out
