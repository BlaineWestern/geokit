"""Technical SEO crawler and audit.

Crawls a site (same host, breadth first, capped), then reports page-level and
site-level issues: status codes, redirects, indexability, titles, descriptions,
headings, canonicals, hreflang, structured data, thin pages, JS dependence,
broken internal links and sitemap coverage.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, defaultdict, deque
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from .http import Http, normalise, origin, same_site
from .page import parse, top_nodes

SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|webp|svg|pdf|zip|mp4|mp3|css|js|ico|woff2?|ttf|xml|json)(\?|$)", re.I)

# Properties we expect for common schema types (Google rich result + AI entity basics).
SCHEMA_EXPECT = {
    "Organization": ["name", "url", "logo", "sameAs"],
    "LocalBusiness": ["name", "address", "telephone"],
    "WebSite": ["name", "url"],
    "Article": ["headline", "author", "datePublished"],
    "BlogPosting": ["headline", "author", "datePublished"],
    "NewsArticle": ["headline", "author", "datePublished"],
    "Product": ["name", "offers"],
    "FAQPage": ["mainEntity"],
    "BreadcrumbList": ["itemListElement"],
    "Person": ["name"],
    "Service": ["name", "provider"],
    "HowTo": ["name", "step"],
    "Review": ["reviewRating", "author"],
}

SEV = {"error": 3, "warning": 2, "notice": 1}


def issue(sev, code, msg, url=None):
    return {"severity": sev, "code": code, "message": msg, "url": url}


def load_sitemap_urls(http: Http, start: str, robots_text: str, limit: int = 5000):
    sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots_text or "")
    if not sitemaps:
        sitemaps = [origin(start) + "/sitemap.xml"]
    seen, urls, queue = set(), [], deque(sitemaps)
    found = []
    while queue and len(urls) < limit and len(seen) < 50:
        sm = queue.popleft()
        if sm in seen:
            continue
        seen.add(sm)
        f = http.get(sm)
        if not f.ok or not f.text:
            continue
        found.append(sm)
        soup = BeautifulSoup(f.text, "xml")
        for loc in soup.select("sitemap > loc"):
            queue.append(loc.get_text(strip=True))
        for loc in soup.select("url > loc"):
            urls.append(loc.get_text(strip=True))
    return found, urls[:limit]


def page_identity(url: str) -> str:
    u = urlparse(url)
    return f"{(u.hostname or '').lower().removeprefix('www.')}{u.path.rstrip('/') or '/'}" + (f"?{u.query}" if u.query else "")


def crawl(start_url: str, max_pages: int = 200, http: Http | None = None, respect_robots: bool = True,
          progress=None, workers: int = 4):
    """Breadth-first crawl. Each wave of queued URLs is fetched by `workers` threads, then the
    results are processed in queue order, so the crawl (and its click depths) are the same
    whatever the number of workers. Politeness comes from Http's shared `delay`."""
    http = http or Http()
    workers = max(1, int(workers or 1))
    start_url = normalise(start_url)
    robots_url = origin(start_url) + "/robots.txt"
    rf = http.get(robots_url)
    robots_text = rf.text if rf.ok else ""
    rp = RobotFileParser()
    rp.parse(robots_text.splitlines())

    sitemap_files, sitemap_urls = load_sitemap_urls(http, start_url, robots_text)

    pages, inlinks = {}, defaultdict(set)
    queue, queued = deque([start_url]), {start_url}
    finals = {}   # page identity (host without www, path without trailing slash) -> first URL that reached it
    # Follow internal links first so the crawl reflects site structure; sitemap URLs fill any
    # remaining budget, which is how orphan pages get found.
    sitemap_queue = deque(u for u in sitemap_urls if same_site(u, start_url) and u != start_url)

    def fetch(url):
        f = http.get(url)
        sig = parse(f.final_url, f.text) if (f.ok and f.is_html and f.text) else None
        return f, sig

    pool = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        while (queue or sitemap_queue) and len(pages) < max_pages:
            batch = []
            room = max_pages - len(pages)
            while (queue or sitemap_queue) and len(batch) < min(room, workers * 4):
                if queue:
                    url = queue.popleft()
                elif batch:
                    break      # links found by this wave come before any sitemap-only page
                else:
                    url = sitemap_queue.popleft()
                    if url in pages or url in batch:
                        continue
                    queued.add(url)
                if respect_robots and robots_text and not rp.can_fetch("*", url):
                    pages[url] = {"url": url, "status": None, "blocked_by_robots": True}
                    room -= 1
                    continue
                batch.append(url)
            results = list(pool.map(fetch, batch)) if pool else [fetch(u) for u in batch]
            for url, (f, sig) in zip(batch, results):
                rec = {"url": url, "final_url": f.final_url, "status": f.status, "error": f.error,
                       "elapsed_ms": f.elapsed_ms, "redirects": f.redirects,
                       "x_robots_tag": f.headers.get("x-robots-tag"), "content_type": f.headers.get("content-type")}
                key = page_identity(f.final_url or url)
                if f.status and f.status < 400 and key in finals and finals[key] != url:
                    rec["duplicate_of"] = finals[key]    # www/non-www or slash variant of a page already crawled
                    sig = None
                elif f.status and f.status < 400:
                    finals.setdefault(key, url)
                if sig is not None:
                    rec["signals"] = sig.to_dict()
                    rec["_jsonld"] = sig.jsonld
                    for link in sig.internal_links:
                        inlinks[link].add(url)
                        if link not in queued and not SKIP_EXT.search(link) and len(queued) < max_pages * 5:
                            queued.add(link)
                            queue.append(link)
                pages[url] = rec
                if progress:
                    progress(len(pages), url, f.status)
    finally:
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)

    return {
        "start_url": start_url,
        "robots_txt": robots_text,
        "sitemaps": sitemap_files,
        "sitemap_url_count": len(sitemap_urls),
        "sitemap_urls": sitemap_urls,
        "pages": pages,
        "inlinks": {k: sorted(v) for k, v in inlinks.items()},
    }


def analyse(crawl_result: dict) -> dict:
    pages = crawl_result["pages"]
    inlinks = crawl_result["inlinks"]
    issues = []
    titles, descs, canon_targets = defaultdict(list), defaultdict(list), {}
    status_counts = Counter()
    indexable = 0

    if not crawl_result["robots_txt"]:
        issues.append(issue("warning", "robots_missing", "No robots.txt found."))
    if not crawl_result["sitemaps"]:
        issues.append(issue("warning", "sitemap_missing", "No XML sitemap found in robots.txt or at /sitemap.xml."))

    for url, p in pages.items():
        if p.get("blocked_by_robots"):
            status_counts["blocked"] += 1
            if url in crawl_result["sitemap_urls"]:
                issues.append(issue("error", "sitemap_blocked", "URL is in the sitemap but blocked by robots.txt.", url))
            continue
        st = p.get("status")
        status_counts[str(st)] += 1
        if st is None:
            issues.append(issue("error", "fetch_failed", f"Could not fetch: {p.get('error')}", url))
            continue
        if st >= 400:
            src = inlinks.get(url, [])[:3]
            issues.append(issue("error", "broken", f"HTTP {st}. Linked from: {', '.join(src) or 'sitemap'}", url))
            if url in crawl_result["sitemap_urls"]:
                issues.append(issue("error", "sitemap_broken", f"URL is in the sitemap but returns HTTP {st}.", url))
            continue
        if p.get("duplicate_of"):
            first = pages.get(p["duplicate_of"]) or {}
            leads_here = first.get("redirects") and normalise(first["final_url"]) == normalise(url)
            if not p.get("redirects") and not leads_here:      # the first address may be the one that redirects to this
                issues.append(issue("warning", "host_variant",
                                    f"Same page as {p['duplicate_of']} at another address, without a redirect.", url))
            continue
        if len(p.get("redirects") or []) > 1:
            issues.append(issue("warning", "redirect_chain", f"{len(p['redirects'])} redirects before {p['final_url']}", url))
        elif p.get("redirects") and url in inlinks:
            issues.append(issue("notice", "internal_redirect", f"Internal link redirects to {p['final_url']}", url))
        if p.get("elapsed_ms", 0) > 2000:
            issues.append(issue("warning", "slow", f"Server response took {p['elapsed_ms']} ms", url))
        sig = p.get("signals")
        if not sig:
            continue

        robots = " ".join(filter(None, [sig.get("meta_robots"), (p.get("x_robots_tag") or "").lower()]))
        noindex = "noindex" in robots
        canon = sig.get("canonical")
        canon_elsewhere = canon and normalise(canon) != normalise(p["final_url"])
        if noindex:
            issues.append(issue("notice", "noindex", "Page is noindex.", url))
            if url in crawl_result["sitemap_urls"]:
                issues.append(issue("error", "sitemap_noindex", "Noindex page listed in sitemap.", url))
        if canon_elsewhere:
            canon_targets[url] = canon
        if not noindex and not canon_elsewhere:
            indexable += 1
            if sig.get("title"):
                titles[sig["title"]].append(url)
            if sig.get("meta_description"):
                descs[sig["meta_description"]].append(url)

        t = sig.get("title")
        if not t:
            issues.append(issue("error", "title_missing", "Missing <title>.", url))
        elif len(t) > 65:
            issues.append(issue("notice", "title_long", f"Title is {len(t)} characters.", url))
        elif len(t) < 15:
            issues.append(issue("notice", "title_short", f"Title is only {len(t)} characters.", url))
        if not sig.get("meta_description"):
            issues.append(issue("warning", "desc_missing", "Missing meta description.", url))
        h1 = sig.get("h1") or []
        if not h1:
            issues.append(issue("warning", "h1_missing", "No <h1>.", url))
        elif len(h1) > 1:
            issues.append(issue("notice", "h1_multiple", f"{len(h1)} <h1> tags.", url))
        if not canon:
            issues.append(issue("notice", "canonical_missing", "No canonical tag.", url))
        if not sig.get("lang"):
            issues.append(issue("notice", "lang_missing", "<html> has no lang attribute.", url))
        if not noindex and sig.get("word_count", 0) < 200:
            issues.append(issue("warning", "thin", f"Only {sig['word_count']} words of visible text in the HTML.", url))
        if sig.get("has_noscript_shell") or (sig.get("word_count", 0) < 80 and sig.get("script_bytes", 0) > 50_000):
            issues.append(issue("error", "js_dependent",
                                "Main content seems to need JavaScript. Most AI crawlers do not run JavaScript, "
                                "so they may see an empty page.", url))
        if sig.get("images_missing_alt"):
            issues.append(issue("notice", "img_alt", f"{sig['images_missing_alt']} of {sig['images']} images lack alt text.", url))
        for err in sig.get("jsonld_errors", []):
            issues.append(issue("error", "jsonld_invalid", err, url))
        for type_name, props in SCHEMA_EXPECT.items():
            for node in top_nodes(p.get("_jsonld") or [], type_name):
                if "@id" in node and not any(k in node for k in ("name", "url", "headline")):
                    continue  # a reference to an entity defined elsewhere (e.g. the home page), adding a few properties
                missing = [k for k in props if k not in node]
                if missing:
                    issues.append(issue("warning", "schema_incomplete",
                                        f"{type_name} schema is missing: {', '.join(missing)}", url))
        for lang, href in sig.get("hreflang", []):
            target = pages.get(href)
            if target and target.get("signals"):
                back = [h for _, h in target["signals"].get("hreflang", [])]
                if normalise(p["final_url"]) not in [normalise(b) for b in back]:
                    issues.append(issue("warning", "hreflang_no_return", f"hreflang {lang} -> {href} has no return link.", url))

    for text, urls in titles.items():
        if len(urls) > 1:
            issues.append(issue("warning", "title_duplicate", f"Same title on {len(urls)} pages: \"{text[:70]}\"", urls[0]))
    for text, urls in descs.items():
        if len(urls) > 1:
            issues.append(issue("notice", "desc_duplicate", f"Same meta description on {len(urls)} pages.", urls[0]))
    for url, target in canon_targets.items():
        t = pages.get(target)
        if t and t.get("status") and t["status"] >= 300:
            issues.append(issue("error", "canonical_bad_target", f"Canonical points to a {t['status']} URL: {target}", url))

    # Click depth from the start URL, following internal links found in the crawl.
    outlinks = defaultdict(set)
    for tgt, srcs in inlinks.items():
        for src in srcs:
            outlinks[src].add(tgt)
    start = crawl_result["start_url"]
    depth = {start: 0}
    dq = deque([start])
    while dq:
        u = dq.popleft()
        for v in outlinks.get(u, ()):
            if v not in depth:
                depth[v] = depth[u] + 1
                dq.append(v)
    depth_counts = Counter()
    for url, p in pages.items():
        if p.get("status") != 200 or not p.get("signals"):
            continue
        d = depth.get(url)
        p["depth"] = d
        p["inlinks"] = len(inlinks.get(url, []))
        depth_counts[str(d) if d is not None else "unreached"] += 1
        if d is not None and d > 4:
            issues.append(issue("warning", "deep", f"{d} clicks from the home page.", url))
        elif d is None and normalise(url) != normalise(start):
            issues.append(issue("warning", "no_link_path",
                                "No internal link path from the home page in this crawl (found via the sitemap).", url))
        if normalise(url) != normalise(start) and p["inlinks"] == 1:
            issues.append(issue("notice", "few_inlinks", "Only one internal link points here.", url))

    crawled_ok = {u for u, p in pages.items() if p.get("status") == 200}
    sm = set(crawl_result["sitemap_urls"])
    orphan = [u for u in sm if u in crawled_ok and u not in inlinks and normalise(u) != normalise(crawl_result["start_url"])
              and (urlparse(u).path or "/") != "/"]
    for u in orphan[:50]:
        issues.append(issue("notice", "orphan", "In the sitemap but no internal links found to it in the crawl.", u))

    # Schema coverage summary
    type_counter = Counter()
    for p in pages.values():
        for t in (p.get("signals") or {}).get("schema_types", []):
            type_counter[t] += 1

    issues.sort(key=lambda i: -SEV[i["severity"]])
    sev_counts = Counter(i["severity"] for i in issues)
    html_pages = sum(1 for p in pages.values() if p.get("signals"))
    # 100 = no errors or warnings; each error weighs 3, each warning 1, relative to page count.
    score = 100 * max(0.0, 1 - (sev_counts["error"] * 3 + sev_counts["warning"]) / (max(html_pages, 1) * 6))

    return {
        "summary": {
            "pages_crawled": len(pages),
            "html_pages": html_pages,
            "indexable_pages": indexable,
            "status_counts": dict(status_counts),
            "issues": dict(sev_counts),
            "sitemaps": crawl_result["sitemaps"],
            "sitemap_urls": crawl_result["sitemap_url_count"],
            "schema_types": dict(type_counter.most_common()),
            "health_score": round(score),
            "depth_distribution": dict(sorted(depth_counts.items())),
        },
        "issues": issues,
        "issue_counts": dict(Counter(i["code"] for i in issues).most_common()),
        "pages": [
            {k: v for k, v in p.items() if k != "_jsonld"} for p in pages.values()
        ],
    }


def run(url: str, max_pages: int = 200, delay: float = 0.0, progress=None, workers: int = 4) -> dict:
    http = Http(delay=delay)
    cr = crawl(url, max_pages=max_pages, http=http, progress=progress, workers=workers)
    result = analyse(cr)
    result["start_url"] = cr["start_url"]
    return result
