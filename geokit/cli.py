"""geokit command line."""
from __future__ import annotations

import argparse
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
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("audit", help="Crawl a site and report technical SEO issues")
    a.add_argument("url")
    a.add_argument("--max-pages", type=int, default=200)
    a.add_argument("--delay", type=float, default=0.0, help="Minimum seconds between requests (shared by all workers)")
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
    g.add_argument("csv", help="Search Console Queries export (CSV)")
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

    rf = sub.add_parser("referrals", help="AI assistant referral traffic from a GA4 export")
    rf.add_argument("csv")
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

    r = sub.add_parser("report", help="Build one HTML report from geokit JSON outputs")
    r.add_argument("inputs", nargs="+")
    r.add_argument("-o", "--out", default="geokit-report.html")
    r.add_argument("--title")

    sv = sub.add_parser("serve", help="Run the local dashboard and API")
    sv.add_argument("--data-dir", default="geokit-data")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)

    args = ap.parse_args(argv)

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
        res = gsc.run(args.csv, args.brand_terms.split(",") if args.brand_terms else None, args.prompts)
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
        res = referrals.run(args.csv)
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
    elif args.cmd == "serve":
        from . import server
        print(f"geokit dashboard: http://{args.host}:{args.port}", file=sys.stderr)
        server.serve(args.data_dir, args.host, args.port)
    elif args.cmd == "report":
        from . import report
        path = report.build(args.inputs, args.out, args.title)
        print(f"Saved {path}")


if __name__ == "__main__":
    main()
