"""PR coverage tracker, tied to AI citations.

CoverageBook (spun out of Propellernet) turns a list of coverage links into a
report. geokit does the checks that matter for search and AI:

- does the piece mention the brand, and how often
- does it link to the brand's site, and is the link followed
  (nofollow, sponsored and ugc links pass less or no authority)
- when was it published, on which publication
- is that publication one the AI models cite for your prompts
  (from saved visibility runs), and is this exact article cited

Input: coverage URLs, one per line or as the first column of a CSV.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from .http import Http
from .visibility import domain_of


def read_urls(text: str) -> list[str]:
    urls = []
    for row in csv.reader(io.StringIO(text)):
        for cell in row[:2]:
            cell = cell.strip()
            if cell.startswith(("http://", "https://")):
                urls.append(cell)
                break
    return list(dict.fromkeys(urls))


def _published(soup) -> str | None:
    for attrs in ({"property": "article:published_time"}, {"name": "date"}, {"itemprop": "datePublished"},
                  {"name": "pubdate"}, {"property": "og:published_time"}):
        m = soup.find("meta", attrs=attrs)
        if m and m.get("content"):
            return m["content"][:10]
    for s in soup.find_all("script", type="application/ld+json"):
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', s.string or "")
        if m:
            return m.group(1)[:10]
    t = soup.find("time", datetime=True)
    return t["datetime"][:10] if t else None


def check(url: str, brand: dict, http: Http) -> dict:
    names = [brand["name"]] + list(brand.get("aliases", []))
    domains = [domain_of(d) for d in brand.get("domains", [])]
    f = http.get(url)
    rec = {"url": url, "final_url": f.final_url, "status": f.status, "publication": domain_of(f.final_url or url)}
    if not (f.ok and f.text):
        rec["error"] = f.error or f"HTTP {f.status}"
        return rec
    soup = BeautifulSoup(f.text, "lxml")
    og = soup.find("meta", attrs={"property": "og:site_name"})
    rec["site_name"] = og["content"] if og and og.get("content") else None
    rec["title"] = (soup.title.string or "").strip() if soup.title and soup.title.string else None
    rec["published"] = _published(soup)
    links = []
    for a in soup.find_all("a", href=True):
        d = domain_of(a["href"]) if "://" in a["href"] else ""
        if d and any(d == x or d.endswith("." + x) for x in domains):
            rel = {r.lower() for r in (a.get("rel") or [])}
            kind = "sponsored" if "sponsored" in rel else "ugc" if "ugc" in rel else "nofollow" if "nofollow" in rel else "followed"
            links.append({"href": a["href"], "anchor": a.get_text(" ", strip=True)[:120], "rel": kind})
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    text = soup.get_text(" ", strip=True)
    rec["mentions"] = sum(len(re.findall(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text, re.I)) for n in names)
    rec["links"] = links
    rec["link_status"] = ("followed" if any(l["rel"] == "followed" for l in links)
                          else links[0]["rel"] if links else "no link")
    return rec


def ai_citations(visibility_runs: list[dict]) -> tuple[Counter, Counter]:
    by_domain, by_url = Counter(), Counter()
    for run in visibility_runs:
        for r in run.get("records", []):
            a = r.get("answer") or {}
            for c in a.get("citations") or []:
                u = c.get("url")
                if u:
                    by_domain[domain_of(c.get("domain") or u)] += 1
                    by_url[u.split("#")[0].rstrip("/")] += 1
    return by_domain, by_url


def run(urls: list[str], brand: dict, visibility_runs: list[dict] | None = None, http: Http | None = None,
        progress=None) -> dict:
    http = http or Http()
    by_domain, by_url = ai_citations(visibility_runs or [])
    items = []
    for u in urls:
        rec = check(u, brand, http)
        pub = rec["publication"]
        rec["ai_cites_publication"] = sum(n for d, n in by_domain.items() if d == pub or d.endswith("." + pub))
        rec["ai_cites_article"] = by_url.get((rec.get("final_url") or u).split("#")[0].rstrip("/"), 0)
        items.append(rec)
        if progress:
            progress(u, rec.get("link_status"))
    ok = [i for i in items if "error" not in i]
    pubs = Counter(i["publication"] for i in ok)
    return {
        "brand": brand["name"], "checked": len(items),
        "summary": {
            "live": len(ok), "errors": len(items) - len(ok),
            "mention_brand": sum(1 for i in ok if i["mentions"]),
            "followed_links": sum(1 for i in ok if i["link_status"] == "followed"),
            "nofollow_or_sponsored": sum(1 for i in ok if i["link_status"] in ("nofollow", "sponsored", "ugc")),
            "no_link": sum(1 for i in ok if i["link_status"] == "no link"),
            "publications": len(pubs),
            "on_ai_cited_publications": sum(1 for i in ok if i["ai_cites_publication"]),
            "articles_cited_by_ai": sum(1 for i in ok if i["ai_cites_article"]),
            "used_visibility_runs": len(visibility_runs or []),
        },
        "publications": [{"publication": p, "pieces": n,
                          "ai_citations": next((i["ai_cites_publication"] for i in ok if i["publication"] == p), 0)}
                         for p, n in pubs.most_common()],
        "items": sorted(items, key=lambda i: (-(i.get("ai_cites_publication") or 0), i.get("publication") or "")),
        "note": "Unlinked mentions are worth chasing: ask the publisher to add a link. Coverage on publications the "
                "models already cite is the coverage most likely to change what AI says about you.",
    }


def run_file(path: str, cfg_path: str, visibility_paths: list[str] | None = None) -> dict:
    from . import visibility
    cfg = visibility.load_config(cfg_path)
    with open(path) as f:
        urls = read_urls(f.read())
    runs = [json.load(open(p)) for p in visibility_paths or []]
    return run(urls, cfg["brand"], runs)


def host(url: str) -> str:
    return urlparse(url).hostname or ""
