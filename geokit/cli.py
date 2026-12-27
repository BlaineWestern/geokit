"""geokit command line."""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path


def _write(data, out: str | None, default_name: str):
    path = Path(out or default_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str))
    print(f"Saved {path}", file=sys.stderr)
    return path


def _prog(*parts):
    print("  " + " | ".join(str(p) for p in parts if p is not None), file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="geokit", description="Technical SEO, AI search and GEO toolkit")
    ap.add_argument("--capture", metavar="DB", help="Save every page fetched to this SQLite database "
                    "(or set GEOKIT_CAPTURE_DB); build snapshots from it with `geokit snapshot`")
    ap.add_argument("--capture-assets", action="store_true",
                    help="With --capture, also save each page's CSS, images and fonts (snapshots then look as the site did)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sn = sub.add_parser("snapshot", help="Snapshots of sites built from saved captures (see --capture)")
    sn.add_argument("--db", default=os.environ.get("GEOKIT_CAPTURE_DB") or "geokit-data/captures.db")
    snsub = sn.add_subparsers(dest="scmd", required=True)
    snsub.add_parser("sites", help="Sites in the capture database")
    sv_ = snsub.add_parser("visits", help="When a site was captured (each visit is a snapshot point)")
    sv_.add_argument("host")
    sl = snsub.add_parser("show", help="Pages in a snapshot")
    sl.add_argument("host")
    sl.add_argument("--at", help="ISO time or date (default: now)")
    sl.add_argument("--bots", action="store_true", help="Include captures made as AI crawlers")
    sl.add_argument("-o", "--out")
    se = snsub.add_parser("export", help="Browsable offline copy of a snapshot (+ screenshots)")
    se.add_argument("host")
    se.add_argument("--at")
    se.add_argument("-o", "--out", required=True)
    se.add_argument("--screenshots", action="store_true", help="Render a PNG per page from the saved HTML")
    se.add_argument("--no-scripts", action="store_true",
                    help="Screenshots without replaying the pages' saved scripts (script-free copies only)")
    se.add_argument("--live-assets", action="store_true", help="Load CSS and images from the live site")
    sd = snsub.add_parser("diff", help="What changed between two snapshots")
    sd.add_argument("host")
    sd.add_argument("--before", required=True)
    sd.add_argument("--after")
    sd.add_argument("-o", "--out")

    a = sub.add_parser("audit", help="Crawl a site and report technical SEO issues")
    a.add_argument("url")
    a.add_argument("--max-pages", type=int, default=200)
    a.add_argument("--delay", type=float, default=0.0, help="Minimum seconds between page requests (shared by all workers). With --capture-assets, the site's own styles, scripts and images are fetched at up to 4 a second, gentler than a browser visit")
    a.add_argument("--workers", type=int, default=4, help="Parallel fetches (default 4)")
    a.add_argument("-o", "--out")

    b = sub.add_parser("ai-access", help="Can AI crawlers reach and read the site?")
    b.add_argument("url")
    b.add_argument("--no-common-crawl", action="store_true")
    b.add_argument("-o", "--out")

    e = sub.add_parser("entity", help="Organization schema, sameAs profiles and Wikidata")
    e.add_argument("url")
    e.add_argument("--brand")
    e.add_argument("-o", "--out")

    c = sub.add_parser("content", help="On-page GEO check for a URL and target query")
    c.add_argument("url")
    c.add_argument("--query")
    c.add_argument("--fanout", action="store_true", help="Use Claude to grade fan-out sub-query coverage")
    c.add_argument("--subqueries", help="File with one captured fan-out query per line")
    c.add_argument("-o", "--out")

    v = sub.add_parser("visibility", help="Track brand visibility in AI answers")
    v.add_argument("config")
    v.add_argument("--engines", help="Comma list, e.g. claude,openai")
    v.add_argument("--runs", type=int)
    v.add_argument("--judge", action="store_true", help="Claude judges sentiment and recommendation")
    v.add_argument("--workers", type=int, default=4)
    v.add_argument("--out-dir", default="geokit-out")

    acc = sub.add_parser("accuracy", help="Check what AI engines say about the brand against a fact sheet")
    acc.add_argument("config")
    acc.add_argument("--engines")
    acc.add_argument("-o", "--out")

    lg = sub.add_parser("logs", help="Analyse AI bot visits in access logs")
    lg.add_argument("paths", nargs="+")
    lg.add_argument("--audit", help="geokit audit JSON: find indexable pages each bot never fetched")
    lg.add_argument("--verify-ips", action="store_true", help="Check visits against vendors' published IP ranges (spoofing)")
    lg.add_argument("-o", "--out")

    ck = sub.add_parser("checklist", help="Full GEO checklist audit: technical, on-site, off-site, tracking")
    ck.add_argument("url")
    ck.add_argument("--brand")
    ck.add_argument("--query", help="Target query for the on-page check")
    ck.add_argument("--max-pages", type=int, default=50)
    ck.add_argument("--delay", type=float, default=0.5, help="Seconds between crawl requests")
    ck.add_argument("--cwv", action="store_true", help="Include Core Web Vitals (PageSpeed Insights)")
    ck.add_argument("--render", action="store_true", help="Include the JavaScript render test (needs Playwright)")
    ck.add_argument("-o", "--out")

    so = sub.add_parser("social", help="Open Graph and social previews: how shared links render on each platform")
    so.add_argument("urls", nargs="+")
    so.add_argument("--sitemap", type=int, default=0, help="Also check up to N pages from the sitemap")
    so.add_argument("--no-probe", action="store_true", help="Skip fetching as each platform's crawler")
    so.add_argument("--delay", type=float, default=0.0)
    so.add_argument("-o", "--out")

    g = sub.add_parser("gsc", help="Mine Search Console queries for AI-style prompts")
    g.add_argument("csv", nargs="?", help="Search Console Queries export (CSV). Leave out to pull live data")
    g.add_argument("--site", help="Search Console site for a live pull (default: geokit google use)")
    g.add_argument("--days", type=int, default=90)
    g.add_argument("--brand-terms", help="Comma list of brand terms to exclude")
    g.add_argument("--prompts", type=int, default=25)
    g.add_argument("-o", "--out")

    pt = sub.add_parser("pr-targets", help="Outlets AI engines cite where the brand is missing (AiPR)")
    pt.add_argument("results", nargs="+", help="visibility-*.json files")
    pt.add_argument("--fetch", action="store_true", help="Fetch each page and check which competitors it names")
    pt.add_argument("--brief", action="store_true", help="Claude drafts a pitch angle for the top targets")
    pt.add_argument("--limit", type=int, default=60)
    pt.add_argument("-o", "--out")

    cp = sub.add_parser("compare", help="Before/after GEO experiment from two visibility runs")
    cp.add_argument("baseline")
    cp.add_argument("test")
    cp.add_argument("--label")
    cp.add_argument("-o", "--out")

    rf = sub.add_parser("referrals", help="AI assistant referral traffic from a GA4 export or the live GA4 API")
    rf.add_argument("csv", nargs="?", help="GA4 export (CSV). Leave out to pull live data")
    rf.add_argument("--property", help="GA4 property ID for a live pull (default: geokit google use)")
    rf.add_argument("--days", type=int, default=28)
    rf.add_argument("-o", "--out")

    cw = sub.add_parser("cwv", help="Core Web Vitals from PageSpeed Insights (field and lab)")
    cw.add_argument("urls", nargs="+")
    cw.add_argument("--desktop", action="store_true")
    cw.add_argument("-o", "--out")

    rn = sub.add_parser("render", help="Compare raw HTML with the JavaScript-rendered page")
    rn.add_argument("url")
    rn.add_argument("-o", "--out")

    rd = sub.add_parser("redirects", help="Check a migration redirect map (CSV: old,new)")
    rd.add_argument("csv")
    rd.add_argument("--workers", type=int, default=8)
    rd.add_argument("-o", "--out")

    gn = sub.add_parser("gen", help="Generate llms.txt or JSON-LD")
    gn.add_argument("what", choices=["llms-txt", "organization", "website", "faq"])
    gn.add_argument("source", help="audit JSON (llms-txt), config YAML (organization, website) or page URL (faq)")
    gn.add_argument("-o", "--out")

    gg = sub.add_parser("google", help="Connect Search Console and GA4 (one-time sign-in)")
    gsub = gg.add_subparsers(dest="gcmd", required=True)
    gl = gsub.add_parser("login", help="Sign in with Google in the browser and save a refresh token")
    gl.add_argument("--client-secret", help="OAuth client JSON (Desktop app) from Google Cloud; saved for next time")
    gl.add_argument("--port", type=int, default=0, help="Loopback port for the redirect (default: any free port)")
    gl.add_argument("--no-browser", action="store_true", help="Print the URL instead of opening a browser")
    gsub.add_parser("status", help="Which Google account and defaults geokit is using")
    gsub.add_parser("logout", help="Forget the saved Google sign-in")
    gsub.add_parser("sites", help="List Search Console sites and GA4 properties this account can read")
    gu = gsub.add_parser("use", help="Set the default Search Console site and GA4 property")
    gu.add_argument("--site")
    gu.add_argument("--property")

    gp = sub.add_parser("gsc-pull", help="Pull live Search Console data (pages, queries, AI Overviews, index status)")
    gp.add_argument("site", nargs="?", help="e.g. sc-domain:example.com or https://www.example.com/")
    gp.add_argument("--days", type=int, default=28)
    gp.add_argument("--end", help="Last day (YYYY-MM-DD). Default: 3 days ago, when data has settled")
    gp.add_argument("--inspect", type=int, default=0, help="Run URL Inspection on the top N pages (2,000 a day)")
    gp.add_argument("--no-compare", action="store_true", help="Skip the previous period")
    gp.add_argument("--max-rows", type=int, default=50000)
    gp.add_argument("-o", "--out")

    ga = sub.add_parser("ga4-pull", help="Pull live GA4 data: AI assistant traffic, landing pages, key events")
    ga.add_argument("property", nargs="?", help="GA4 property ID (numbers only)")
    ga.add_argument("--days", type=int, default=28)
    ga.add_argument("--end")
    ga.add_argument("--no-compare", action="store_true")
    ga.add_argument("-o", "--out")

    op = sub.add_parser("opportunities", help="Which pages to rewrite first: striking distance, snippets, decay, cannibalisation")
    op.add_argument("source", nargs="?", help="search-console JSON from gsc-pull, or a site to pull live")
    op.add_argument("--ga4", help="ga4-pull JSON; or use --property for a live pull")
    op.add_argument("--property")
    op.add_argument("--days", type=int, default=28)
    op.add_argument("--brand-terms", help="Comma list: leave branded queries out")
    op.add_argument("--min-pos", type=float, default=5)
    op.add_argument("--max-pos", type=float, default=20)
    op.add_argument("--target-pos", type=int, default=3)
    op.add_argument("--min-impressions", type=int, default=20)
    op.add_argument("-o", "--out")

    br = sub.add_parser("brief", help="Rewrite brief for a page: queries, topic gap, page score, fixes")
    br.add_argument("url")
    br.add_argument("--snapshot", help="search-console JSON (else pulls live if Google is connected)")
    br.add_argument("--site", help="Search Console site for a live pull")
    br.add_argument("--query", help="Primary query (default: the page's best striking-distance query)")
    br.add_argument("--competitor", action="append", default=[], help="Competing page URL (repeat)")
    br.add_argument("--visibility", nargs="*", default=[], help="visibility-*.json: compare with pages AI engines cited")
    br.add_argument("--no-serp", action="store_true", help="Don't use SERPAPI_KEY / BRAVE_SEARCH_API_KEY")
    br.add_argument("--llm", action="store_true", help="Claude drafts titles, description, opening and outline (uses tokens)")
    br.add_argument("--model", help="Claude model for --llm (default GEOKIT_CLAUDE_MODEL)")
    br.add_argument("-o", "--out", help="JSON path; a .md is written next to it")

    ps = sub.add_parser("page-score", help="One score out of 100 for a page, every lost point tied to a fix")
    ps.add_argument("url")
    ps.add_argument("--snapshot")
    ps.add_argument("--site")
    ps.add_argument("--query")
    ps.add_argument("--competitor", action="append", default=[])
    ps.add_argument("--no-serp", action="store_true")
    ps.add_argument("-o", "--out")

    im = sub.add_parser("impact", help="Before/after Google clicks and position for a page you changed")
    im.add_argument("url")
    im.add_argument("--changed", required=True, help="Date the change went live (YYYY-MM-DD)")
    im.add_argument("--days", type=int, default=28)
    im.add_argument("--site")
    im.add_argument("--property", help="GA4 property: also compare landing-page sessions and key events")
    im.add_argument("-o", "--out")

    pl = sub.add_parser("plan", help="Pull Google data, rank pages to rewrite and write a brief for each of the top ones")
    pl.add_argument("--site")
    pl.add_argument("--property")
    pl.add_argument("--days", type=int, default=28)
    pl.add_argument("--top", type=int, default=5)
    pl.add_argument("--brand-terms")
    pl.add_argument("--visibility", nargs="*", default=[])
    pl.add_argument("--no-serp", action="store_true")
    pl.add_argument("--llm", action="store_true")
    pl.add_argument("--model")
    pl.add_argument("--out-dir", default="geokit-out/plan")
    mg = sub.add_parser("agents", help="Can AI agents find information and complete tasks on the site? (Magpie-style)")
    mg.add_argument("config", help="YAML with site: and tasks: (or a brand config with agent_tasks:)")
    mg.add_argument("--site", help="Override the site URL")
    mg.add_argument("--agent", choices=["explorer", "claude"], default="explorer",
                    help="explorer: free link-following search; claude: Claude browses with tools (paid)")
    mg.add_argument("--as", dest="user_agents", default="browser",
                    help="Comma list: browser, ChatGPT-User, Claude-User, Perplexity-User")
    mg.add_argument("--max-steps", type=int, default=15)
    mg.add_argument("--browser", action="store_true",
                    help="Click through the site in a real browser and save a video and screenshots (needs Playwright)")
    mg.add_argument("--repeats", type=int, default=1, help="Tries per task, 1 to 10. Use 3 with --agent claude, which varies")
    mg.add_argument("--media-dir", default="geokit-out/agent-media", help="Where --browser saves videos and screenshots")
    mg.add_argument("-o", "--out")

    ob = sub.add_parser("objectives", help="Does the site, and its wider web presence, do what you want it to?")
    ob.add_argument("config", help="Brand YAML with objectives:")
    ob.add_argument("--data-dir", default="geokit-data", help="Where the dashboard keeps its results")
    ob.add_argument("--test", action="store_true", help="Run the free scans the objectives need, then judge them")
    ob.add_argument("--paid", action="store_true", help="With --test, also ask the AI models (uses your API keys)")
    ob.add_argument("--browser", action="store_true", help="With --test, run agent tasks in a real browser")
    ob.add_argument("--site", help="The site to test (default: the brand's first domain)")

    fp = sub.add_parser("fix-prompt", help="Turn scan results into instructions for Claude Code, Cursor or Codex")
    fp.add_argument("files", nargs="+", help="Results saved by geokit (audit, ai-access, agents...)")
    fp.add_argument("--limit", type=int, default=25, help="Most issues to include")
    fp.add_argument("-o", "--out", help="Write a Markdown file instead of printing")

    ps = sub.add_parser("prompts", help="Build a prompt strategy (Light: 25, In-depth: 100) to track")
    ps.add_argument("config")
    ps.add_argument("--site", help="Crawl the site for topics and question headings")
    ps.add_argument("--tier", choices=["light", "in-depth"], default="light")
    ps.add_argument("--gsc", help="Search Console queries CSV")
    ps.add_argument("--autocomplete", action="store_true", help="Add Google autocomplete suggestions (live)")
    ps.add_argument("--claude", action="store_true", help="Add persona prompts written by Claude (paid)")
    ps.add_argument("--yaml", action="store_true", help="Print a prompts: block to paste into the config")
    ps.add_argument("-o", "--out")

    pc = sub.add_parser("persona-content", help="Which page answers each persona's prompts, and what to rewrite")
    pc.add_argument("config")
    pc.add_argument("site")
    pc.add_argument("--visibility", nargs="*", help="visibility-*.json runs, to show which pages AI cites")
    pc.add_argument("--claude", action="store_true", help="Draft the missing answers with Claude (paid)")
    pc.add_argument("--max-pages", type=int, default=60)
    pc.add_argument("-o", "--out")

    cv = sub.add_parser("coverage", help="Check PR coverage links: mentions, followed links, AI-cited publications")
    cv.add_argument("urls", help="Text or CSV file with one coverage URL per line")
    cv.add_argument("config")
    cv.add_argument("--visibility", nargs="*", help="visibility-*.json runs, to flag AI-cited publications")
    cv.add_argument("-o", "--out")

    bf = sub.add_parser("briefing", help="What changed since the last scans, in a few sentences")
    bf.add_argument("--data-dir", default="geokit-data")
    bf.add_argument("-o", "--out")

    r = sub.add_parser("report", help="Build one HTML report from geokit JSON outputs")
    r.add_argument("inputs", nargs="+")
    r.add_argument("-o", "--out", default="geokit-report.html")
    r.add_argument("--title")

    sv = sub.add_parser("serve", help="Run the local dashboard and API")
    sv.add_argument("--data-dir", default="geokit-data")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)

    args = ap.parse_args(argv)
    if args.capture:
        from . import captures
        captures.start(args.capture, assets=args.capture_assets or None)

    if args.cmd == "snapshot":
        return _site_snapshot(args)
    if args.cmd == "audit":
        from . import audit
        res = audit.run(args.url, max_pages=args.max_pages, delay=args.delay, workers=args.workers,
                        progress=lambda n, u, s: _prog(n, s, u))
        s = res["summary"]
        print(f"Health {s['health_score']}/100 · {s['html_pages']} pages · issues {s['issues']}")
        _write(res, args.out, "geokit-out/audit.json")
    elif args.cmd == "ai-access":
        from . import ai_access
        res = ai_access.run(args.url, check_common_crawl=not args.no_common_crawl)
        print(f"AI access score {res['score']}/100")
        for rec in res["recommendations"]:
            print(" -", rec)
        _write(res, args.out, "geokit-out/ai-access.json")
    elif args.cmd == "entity":
        from . import entity
        res = entity.run(args.url, args.brand)
        for rec in res["recommendations"]:
            print(" -", rec)
        _write(res, args.out, "geokit-out/entity.json")
    elif args.cmd == "content":
        from . import content
        subs = Path(args.subqueries).read_text().split("\n") if args.subqueries else None
        res = content.run(args.url, args.query, args.fanout, [q for q in (subs or []) if q.strip()] or None)
        print(f"Structure score {res.get('structure_score')}/100")
        if "fanout" in res:
            print(f"Fan-out coverage {res['fanout']['coverage_rate']:.0%}: {res['fanout']['summary']}")
        _write(res, args.out, "geokit-out/content.json")
    elif args.cmd == "visibility":
        from . import visibility
        cfg = visibility.load_config(args.config)
        res = visibility.run(cfg, args.engines.split(",") if args.engines else None, args.runs, args.judge,
                             args.workers, progress=lambda e, p, err: _prog(e, p[:60], err))
        path = visibility.save(res, args.out_dir)
        for row in res["summary"]["by_engine"].get("all", {}).get("entities", []):
            flag = "*" if row["is_brand"] else " "
            print(f"{flag} {row['name']:<28} mentioned {row['mention_rate']:.0%}  cited {row['citation_rate']:.0%}  "
                  f"SoV {row['share_of_voice']:.0%}")
        c = (res.get("cost") or {}).get("all")
        if c:
            extra = f", {c['unpriced']} unpriced (add prices under pricing:)" if c["unpriced"] else ""
            print(f"Cost ${c['cost_usd']:.3f} · {c['answers']} answers · {c['input_tokens'] + c['output_tokens']:,} tokens"
                  f" · {c['searches']} searches · {c['retries']} retries{extra}", file=sys.stderr)
        print(f"Saved {path}", file=sys.stderr)
    elif args.cmd == "accuracy":
        from . import accuracy, visibility
        cfg = visibility.load_config(args.config)
        res = accuracy.run(cfg, args.engines.split(",") if args.engines else None,
                           progress=lambda e, q, err: _prog(e, q[:60], err))
        print(f"Accuracy {res['summary']['accuracy_rate']:.0%} of {res['summary']['claims_checked']} claims")
        _write(res, args.out, "geokit-out/accuracy.json")
    elif args.cmd == "logs":
        from . import logs
        res = logs.run(args.paths, args.audit, args.verify_ips)
        print(f"{res['ai_bot_hits']} AI bot hits in {res['lines']} lines")
        _write(res, args.out, "geokit-out/logs.json")
    elif args.cmd == "checklist":
        from . import checklist
        res = checklist.run(args.url, args.brand, args.query, args.max_pages, args.cwv, args.render,
                            progress=lambda step: _prog("running", step), delay=args.delay)
        s = res["summary"]
        print(f"GEO checklist {s['score']}/100 · pass {s['pass']} · warn {s['warn']} · fail {s['fail']} · manual {s['manual']}")
        for i in res["checklist"]:
            if i["status"] in ("fail", "warn"):
                print(f" [{i['status']}] {i['section']}: {i['check']}  {i['detail']}")
        _write(res, args.out, "geokit-out/checklist.json")
    elif args.cmd == "gsc":
        from . import gsc
        terms = args.brand_terms.split(",") if args.brand_terms else None
        if args.csv:
            res = gsc.run(args.csv, terms, args.prompts)
        else:
            from . import search_console as sc
            site = _site(args.site)
            snap = sc.pull(site, days=args.days, compare=False, generative_ai=False, branded=False,
                           progress=lambda step: _prog("search console", step))
            res = gsc.analyse(sc.to_mining_rows(snap), f"Search Console API {site} {snap['start']}..{snap['end']}", terms, args.prompts)
        for g in res["groups"]:
            print(f" {g['group']:<12} {g['queries']:>6} queries  {g['clicks']:>7} clicks")
        print("Suggested prompts:")
        for p in res["suggested_prompts"][:10]:
            print(" -", p["text"])
        _write(res, args.out, "geokit-out/gsc.json")
    elif args.cmd == "pr-targets":
        from . import pr_targets
        res = pr_targets.run(args.results, args.fetch, args.brief, args.limit)
        for t in res["targets"][:15]:
            print(f" {t.get('priority', ''):<6} {t['domain']:<32} {t['type']:<12} cited {t['citations']}x")
        _write(res, args.out, "geokit-out/pr-targets.json")
    elif args.cmd == "compare":
        from . import compare
        res = compare.run(args.baseline, args.test, args.label)
        print(f"{res['label']}: {res['verdict']}")
        _write(res, args.out, "geokit-out/compare.json")
    elif args.cmd == "referrals":
        from . import referrals
        if args.csv:
            res = referrals.run(args.csv)
        else:
            from . import analytics
            res = analytics.pull(_prop(args.property), days=args.days, progress=lambda step: _prog("GA4", step))
        print(f"AI assistants: {res['ai_sessions']} of {res['total_sessions']} sessions ({res['ai_share']:.1%})")
        _write(res, args.out, "geokit-out/referrals.json")
    elif args.cmd == "cwv":
        from . import cwv
        res = cwv.run(args.urls, "desktop" if args.desktop else "mobile")
        for p in res["pages"]:
            if p.get("error"):
                print(f"ERROR {p['url']}: {p['error']}", file=sys.stderr)
        ok = len(res["pages"]) - res["errors"]
        if ok:
            print(f"{res['passing_field_cwv']} of {ok} pages pass Core Web Vitals (field)")
        _write(res, args.out, "geokit-out/cwv.json")
        if res["errors"]:
            sys.exit(1)
    elif args.cmd == "render":
        from . import render
        res = render.run(args.url)
        print(f"{res['verdict']}: {res['advice']}")
        _write(res, args.out, "geokit-out/render.json")
    elif args.cmd == "social":
        from . import social
        res = social.run(args.urls, probe_platforms=not args.no_probe, delay=args.delay, sitemap=args.sitemap,
                         progress=lambda n, u: _prog(n, u))
        for pg in res["social_pages"]:
            if pg.get("error"):
                print(f"{pg['url']}: {pg['error']}")
                continue
            print(f"\n{pg['url']}  score {pg['score']}/100")
            for pr in pg["previews"]:
                t = (pr["title"] or "(no title)")[:60]
                print(f"  {pr['label']:<14} {pr['layout']:<6} {pr['score']:>3}  {t}")
            worst = sorted(pg["checks"] + [c for pr in pg["previews"] for c in pr["problems"]],
                           key=lambda c: ["critical", "serious", "warning", "notice"].index(c["priority"]))
            for c in list({c["code"]: c for c in worst}.values())[:8]:
                print(f"  - [{c['priority']}] {c['message']} Fix: {c['fix']}")
        print(f"\nOverall social preview score {res['summary']['score']}/100")
        _write(res, args.out, "geokit-out/social.json")
    elif args.cmd == "redirects":
        from . import redirects
        res = redirects.run(args.csv, args.workers)
        print(f"{res['passed']} of {res['checked']} redirects pass")
        _write(res, args.out, "geokit-out/redirects.json")
    elif args.cmd == "gen":
        from . import gen
        if args.what == "llms-txt":
            text = gen.llms_txt(json.loads(Path(args.source).read_text()))
        elif args.what == "faq":
            text = gen.script_tag(gen.faq_from_page(args.source))
        else:
            from . import visibility
            cfg = visibility.load_config(args.source)
            text = gen.script_tag(getattr(gen, args.what)(cfg))
        if args.out:
            Path(args.out).write_text(text)
            print(f"Saved {args.out}", file=sys.stderr)
        else:
            print(text)
    elif args.cmd == "google":
        _google(args)
    elif args.cmd == "gsc-pull":
        from . import search_console as sc
        res = sc.pull(_site(args.site), days=args.days, end=args.end, compare=not args.no_compare, inspect_top=args.inspect,
                      max_rows=args.max_rows, progress=lambda step: _prog("search console", step))
        m = sc.summary(res)
        print(f"{res['site']} {res['start']}..{res['end']}: {m['clicks']} clicks, {m['impressions']} impressions, "
              f"position {m['position']}, {m['pages']} pages, {m['queries']} queries"
              + (f", {m['ai_impressions']} AI feature impressions" if m["ai_impressions"] is not None else ""))
        for e in res["errors"]:
            print(" !", e, file=sys.stderr)
        _write(res, args.out, "geokit-out/search-console.json")
    elif args.cmd == "ga4-pull":
        from . import analytics
        res = analytics.pull(_prop(args.property), days=args.days, end=args.end, compare=not args.no_compare,
                             progress=lambda step: _prog("GA4", step))
        print(f"AI assistants: {res['ai_sessions']} of {res['total_sessions']} sessions ({res['ai_share']:.1%}), "
              f"{res['ai_conversions']:.0f} key events")
        _write(res, args.out, "geokit-out/ga4.json")
    elif args.cmd == "opportunities":
        from . import opportunities as opp
        snap = _snapshot(args.source, args.days)
        ga4 = json.loads(Path(args.ga4).read_text()) if args.ga4 else _ga4_or_none(args.property, args.days)
        res = opp.analyse(snap, ga4, args.brand_terms.split(",") if args.brand_terms else None, args.min_pos, args.max_pos,
                          args.target_pos, args.min_impressions)
        s = res["summary"]
        print(f"{s['striking_pages']} striking-distance pages (~{s['potential_clicks']} more clicks), {s['snippet_pages']} snippet fixes, "
              f"{s['decaying_pages']} decaying, {s['cannibal_queries']} split queries")
        print("Rewrite first:")
        for x in res["rewrite_first"][:10]:
            print(f" {x['score']:>6}  {x['kind']:<16} {x['path']}  {x['primary_query'] or ''}")
        _write(res, args.out, "geokit-out/opportunities.json")
    elif args.cmd in ("brief", "page-score"):
        from . import brief
        snap = _snapshot(args.snapshot or args.site, 28, optional=True)
        runs = [json.loads(Path(p).read_text()) for p in getattr(args, "visibility", [])]
        res = brief.build(args.url, snap, args.competitor, runs, not args.no_serp, args.query,
                          getattr(args, "llm", False), getattr(args, "model", None), progress=lambda step: _prog(step))
        if res.get("error"):
            print(f"ERROR {res['error']}", file=sys.stderr)
            sys.exit(1)
        sc_ = res["page_score"]
        print(f"Page score {sc_['score']}/100 ({sc_['grade']})" + (f" for \"{res['target']['primary_query']}\"" if res["target"]["primary_query"] else ""))
        for x in sc_["fixes"][:12]:
            print(f" -{x['points']:>4}  {x['part']:<16} {x['fix']}")
        for x in sc_["not_measured"]:
            print(f"   not measured: {x['part']} ({x['how']})")
        default = "geokit-out/brief.json" if args.cmd == "brief" else "geokit-out/page-score.json"
        path = _write(res if args.cmd == "brief" else {"url": res["url"], "query": res["target"]["primary_query"], **sc_},
                      args.out, default)
        if args.cmd == "brief":
            md = path.with_suffix(".md")
            md.write_text(brief.to_markdown(res))
            print(f"Saved {md}", file=sys.stderr)
    elif args.cmd == "impact":
        from . import impact
        res = impact.run(_site(args.site), args.url, args.changed, args.days, _prop(args.property, required=False))
        print(f"{res['verdict']}: {res['explain']}")
        _write(res, args.out, "geokit-out/impact.json")
    elif args.cmd == "plan":
        from . import plan
        res = plan.run(_site(args.site), _prop(args.property, required=False), args.days, args.top,
                       args.brand_terms.split(",") if args.brand_terms else None,
                       [json.loads(Path(p).read_text()) for p in args.visibility], not args.no_serp, args.llm, args.model,
                       args.out_dir, progress=lambda *p: _prog(*p))
        for b in res["briefs"]:
            print(f" {b.get('score', '–'):>4}/100  {b['url']}  {b.get('primary_query') or ''}  -> {b.get('markdown')}")
        print(f"Saved {res['plan_path']}", file=sys.stderr)
    elif args.cmd == "agents":
        from . import magpie
        cfg = magpie.load_tasks(args.config)
        from . import objectives
        tasks = cfg.get("tasks") or objectives.agent_tasks(cfg)
        site = args.site or cfg.get("site")
        if not 1 <= args.repeats <= 10:
            sys.exit("--repeats must be between 1 and 10")
        if not site:
            sys.exit("Give the site with --site or site: in the config")
        res = magpie.run(site, tasks, args.agent, [u.strip() for u in args.user_agents.split(",")], args.max_steps,
                         repeats=args.repeats, live=args.browser, media_dir=args.media_dir if args.browser else None,
                         progress=lambda ua, g, ok: _prog(ua, g[:60], None if ok else "failed"))
        s = res["summary"]
        n = len(res["user_agents"])
        split = f" ({len(tasks)} tasks, each as {n} kinds of visitor)" if n > 1 else ""
        print(f"Confirmed {s['succeeded']} of {s['counted']}{split}: {s['score']}%. "
              f"{s.get('likely', 0)} more likely (check these by hand)")
        for r_ in res["results"]:
            tag = r_["verdict"].upper() + (f" {r_['passed']}/{r_['counted']}" if r_["runs"] > 1 else "")
            print(f"{tag:<12} [{r_['user_agent']}] {r_['goal']}" + (f" -> {r_.get('answer_url')}" if r_["success"] else "")
                  + ("" if r_["success"] else f": {r_.get('cause_label')} ({r_.get('reason')})"))
        if args.browser:
            print(res["video_note"] or f"Videos and screenshots are in {args.media_dir}", file=sys.stderr)
        _write(res, args.out, "geokit-out/agents.json")
    elif args.cmd == "objectives":
        sys.exit(_objectives(args))
    elif args.cmd == "fix-prompt":
        from . import fixprompt, issues as issue_model
        from .report import kind as detect_kind
        found, sites = [], set()
        for name in args.files:
            d = json.loads(Path(name).read_text())
            found += issue_model.from_run(d, detect_kind(d))
            sites.add(d.get("site") or d.get("url") or d.get("start_url"))
        res = fixprompt.build(found, next(iter(sites)) if len(sites) == 1 else None, args.limit)
        if not res["prompt"]:
            sys.exit("Nothing to fix in the code: no open issues in these files")
        if args.out:
            Path(args.out).write_text(res["prompt"])
        else:
            print(res["prompt"])
        print(f"{res['included']} issues, {res['left_out']} left out, {res['not_code']} that code can't fix", file=sys.stderr)
    elif args.cmd == "prompts":
        from . import prompts
        res = prompts.run(args.config, args.site, args.tier, args.gsc, args.autocomplete, args.claude)
        if args.yaml:
            print(prompts.to_yaml(res))
        else:
            print(f"{res['size']} prompts from {res['candidates']} candidates · mix {res['intent_mix']}")
            for w in res.get("warnings", []):
                print(" !", w, file=sys.stderr)
            if res.get("suggested_topics"):
                print("Suggested topics (add the right ones under topics: in the config):", file=sys.stderr)
                for t in res["suggested_topics"]:
                    print(f"   - {t['topic']}  ({t['why']})", file=sys.stderr)
            for p_ in res["prompts"]:
                print(f"  [{p_['priority']:<6}] {p_['intent']:<10} {p_['text']}")
        _write(res, args.out, "geokit-out/prompts.json")
    elif args.cmd == "persona-content":
        from . import persona_content
        res = persona_content.run(args.config, args.site, args.visibility, args.claude, args.max_pages)
        s = res["summary"]
        print(f"Average answer score {s['avg_score']}/100 · {s['gaps']} gaps · {s['new_pages_needed']} new pages needed")
        for r_ in res["rows"][:15]:
            print(f"  {r_['score']:>3} {r_['prompt'][:60]:<60} {r_.get('persona') or '':<20} {r_['page'] or '(no page)'}")
        _write(res, args.out, "geokit-out/persona-content.json")
    elif args.cmd == "coverage":
        from . import coverage
        res = coverage.run_file(args.urls, args.config, args.visibility)
        s = res["summary"]
        print(f"{s['live']} live pieces · {s['followed_links']} followed links · {s['no_link']} unlinked mentions · "
              f"{s['on_ai_cited_publications']} on AI-cited publications")
        _write(res, args.out, "geokit-out/coverage.json")
    elif args.cmd == "briefing":
        from . import briefing
        res = briefing.run(args.data_dir)
        print(res["markdown"])
        if args.out:
            _write(res, args.out, args.out)
    elif args.cmd == "serve":
        from . import server
        print(f"geokit dashboard: http://{args.host}:{args.port}", file=sys.stderr)
        server.serve(args.data_dir, args.host, args.port)
    elif args.cmd == "report":
        from . import report
        path = report.build(args.inputs, args.out, args.title)
        print(f"Saved {path}")


def _objectives(args) -> int:
    import datetime as dt
    import uuid
    from . import insights, objectives, visibility
    cfg = visibility.load_config(args.config)
    folder = Path(args.data_dir) / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    runs, url = insights.Runs(folder), args.site or objectives.site_of(cfg)

    def save(kind: str, result: dict, rid: str | None = None) -> str:
        now = dt.datetime.now()
        rid = rid or f"{now:%Y%m%d-%H%M%S}-{kind}-{uuid.uuid4().hex[:6]}"
        meta = {"id": rid, "kind": kind, "created": now.isoformat(timespec="seconds")}
        (folder / f"{rid}.json").write_text(json.dumps({**result, "_meta": meta}, default=str))
        return rid

    def scan(kind: str):
        if kind == "visibility":
            return save(kind, visibility.run(cfg, progress=_prog))
        if kind == "accuracy":
            from . import accuracy
            return save(kind, accuracy.run(cfg, progress=_prog))
        if not url:
            raise ValueError("Give the site with --site, or add domains: to the brand")
        if kind == "magpie":
            from . import magpie
            media = uuid.uuid4().hex[:12] if args.browser else None
            res = magpie.run(url, objectives.agent_tasks(cfg), live=args.browser,
                             media_dir=str(Path(args.data_dir) / "agent-media" / media) if media else None)
            return save(kind, {**res, "media": media})
        import importlib
        mod = importlib.import_module(f"geokit.{kind}")
        return save(kind, mod.run([url]) if kind == "social" else mod.run(url, cfg["brand"]["name"]) if kind == "checklist" else mod.run(url))

    if args.paid and not args.test:
        sys.exit("--paid only works with --test")
    if args.test:
        rid = objectives.test_all(cfg, runs, scan, lambda d, r: save("objectives", d, r), args.paid, log=_prog)
        for e in runs.load(rid)["errors"]:
            print(f"Couldn't run {e['scan']}: {e['error']}", file=sys.stderr)
    d = objectives.evaluate(cfg, runs)
    word = {"met": "MET", "partly": "PARTLY MET", "not_met": "NOT MET", "check": "CHECK BY HAND", "untested": "NOT TESTED"}
    for p in d["problems"]:
        print(f"Skipped: {p}", file=sys.stderr)
    if not d["objectives"]:
        print("No objectives in this config yet. A starting point to paste in:\n")
        import yaml
        rows = [{k: v for k, v in o.items() if k != "id"} for o in objectives.suggest(cfg)]
        print(yaml.safe_dump({"objectives": rows}, sort_keys=False, allow_unicode=True))
        return 0
    for area, label in objectives.AREAS.items():
        rows = [o for o in d["objectives"] if o["area"] == area]
        if rows:
            print(f"\n{label}")
        for o in rows:
            print(f"  {word[o['status']]:<14}{o['name']}")
            for t in o["tests"]:
                when = f", {t['scanned'][:10]}" if t["scanned"] else ""
                print(f"      {word[t['status']].lower():<14}{t['label']}: {t['measured'] or 'no scan yet'}{when}")
                if t["detail"]:
                    print(f"      {'':<14}{t['detail']}")
                if t["fix"]:
                    print(f"      {'':<14}Next: {t['fix']}")
    s = d["summary"]
    print(f"\n{objectives.headline(s)}")
    return 0


def _site(arg: str | None) -> str:
    from . import google
    site = arg or google.load_settings().get("site")
    if not site:
        sys.exit("No Search Console site. Pass one (e.g. sc-domain:example.com) or run: geokit google use --site ...")
    return site


def _prop(arg: str | None, required: bool = True) -> str | None:
    from . import google
    p = google.normalise_property(arg or google.load_settings().get("property"))
    if not p and required:
        sys.exit("No GA4 property. Pass its ID or run: geokit google use --property 123456789")
    return p


def _snapshot(src: str | None, days: int, optional: bool = False) -> dict | None:
    """A saved gsc-pull JSON, or a live pull for a site (or the default site)."""
    from . import google, search_console as sc
    if src and Path(src).exists():
        return json.loads(Path(src).read_text())
    site = src or google.load_settings().get("site")
    if not site:
        if optional:
            return None
        sys.exit("Pass a gsc-pull JSON or a Search Console site, or set one with: geokit google use --site ...")
    try:
        return sc.pull(site, days=days, progress=lambda step: _prog("search console", step))
    except google.NotConnected as e:
        if optional:
            print(f"Search Console not used: {e}", file=sys.stderr)
            return None
        sys.exit(str(e))


def _ga4_or_none(prop: str | None, days: int) -> dict | None:
    from . import analytics, google
    p = _prop(prop, required=False)
    if not p:
        return None
    try:
        return analytics.pull(p, days=days, compare=False, progress=lambda step: _prog("GA4", step))
    except google.GoogleError as e:
        print(f"GA4 not used: {e}", file=sys.stderr)
        return None


def _google(args):
    from . import google
    if args.gcmd == "login":
        def ask():
            return input("If the browser couldn't reach this computer, paste the full address it ended on: ")
        tok = google.login(args.client_secret, args.port, not args.no_browser,
                           on_url=lambda u: print(f"Open this link to sign in with Google:\n{u}\n", file=sys.stderr),
                           manual_input=ask if args.no_browser else None)
        print(f"Connected as {tok.get('email') or 'your Google account'}. Token saved to {google.token_path()}")
        try:
            c = google.Client()
            sites, props = c.sites(), c.properties()
            print(f"{len(sites)} Search Console sites, {len(props)} GA4 properties. Pick defaults with: geokit google use --site ... --property ...")
        except google.GoogleError as e:
            print(f"Signed in, but listing sites failed: {e}", file=sys.stderr)
    elif args.gcmd == "status":
        s = google.status()
        if not s["method"]:
            print("Not connected. Run: geokit google login --client-secret <file>  (see docs/google-setup.md)")
        else:
            print(f"{'Connected' if s['connected'] else 'NOT working'} via {s['method']}" + (f" as {s['email']}" if s["email"] else ""))
            if s.get("error"):
                print(" ", s["error"])
        print(f"Default site: {s['site'] or 'none'} · default GA4 property: {s['property'] or 'none'}")
    elif args.gcmd == "logout":
        print("Signed out." if google.logout() else "No saved sign-in.")
    elif args.gcmd == "sites":
        c = google.Client()
        print("Search Console sites:")
        for x in c.sites():
            print(f"  {x['site']:<45} {x['permission']}")
        print("GA4 properties:")
        for x in c.properties():
            print(f"  {x['property']:<14} {x['name']}  ({x['account']})")
    elif args.gcmd == "use":
        s = google.save_settings(site=args.site, property=google.normalise_property(args.property) if args.property else None)
        print(f"Default site: {s.get('site') or 'none'} · default GA4 property: {s.get('property') or 'none'}")


def _site_snapshot(args):
    from . import captures
    if not os.path.exists(args.db):
        sys.exit(f"No capture database at {args.db}. Capture with: geokit --capture {args.db} audit <url>")
    st = captures.Store(args.db)
    if args.scmd == "sites":
        for h in st.hosts():
            print(f"{h['host']:<40} {h['pages']:>5} pages  {h['visits']:>3} visits  last {h['last']}")
    elif args.scmd == "visits":
        for v in st.visits(args.host):
            print(f"{v['start']} → {v['end']}  {v['pages']} pages, {v['captures']} fetches")
    elif args.scmd == "show":
        snap = st.snapshot(args.host, args.at, include_bots=args.bots)
        for p in snap["pages"]:
            print(f"{str(p['status'] or 'ERR'):>4}  {p['url']}  {p['title'][:60]}")
        s = snap["summary"]
        print(f"{s['pages']} pages, {s['errors']} errors, as at {snap['at']}")
        if args.out:
            _write(snap, args.out, args.out)
    elif args.scmd == "export":
        r = captures.export(st, args.host, args.out, args.at, screenshots=args.screenshots, live_assets=args.live_assets,
                            scripts=not args.no_scripts)
        print(f"{r['pages']} pages, {r['screenshots']} screenshots → {r['dir']}/index.html")
        if r.get("screenshots_failed"):
            print(f"{len(r['screenshots_failed'])} screenshots failed (reasons in screens/modes.json): "
                  + ", ".join(r["screenshots_failed"][:10]))
    elif args.scmd == "diff":
        d = st.diff(args.host, args.before, args.after)
        s = d["summary"]
        print(f"{d['before']} → {d['after']}: {s['added']} added, {s['removed']} removed, {s['changed']} changed, {s['same']} same")
        for p in d["added"]:
            print(f"  + {p['url']}")
        for p in d["removed"]:
            print(f"  - {p['url']}")
        for c in d["changed"]:
            print(f"  ~ {c['url']}  ({'; '.join(c['why'])})")
        if args.out:
            _write(d, args.out, args.out)
    st.close()


if __name__ == "__main__":
    main()
