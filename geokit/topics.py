"""Topic gap: what the pages that rank or get cited cover that your page doesn't.

Competitor pages come from, in order of preference:
- URLs you pass (--competitor)
- pages AI engines cited in your saved visibility runs, for prompts close to the page's queries
- Google's top results, if a SERP API key is set (SERPAPI_KEY or BRAVE_SEARCH_API_KEY)

The comparison runs offline with no AI tokens: phrases (1-3 words) most competitors use
and you don't, competitor subheadings whose subject your page never covers, the questions
they answer, the Search Console queries your copy doesn't mention, and length.
"""
from __future__ import annotations

import math
import os
import re
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from .http import Http, same_site

STOP = set("""a about above after again against all also am an and any are aren't as at be because been before being
below between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for
from further get gets got had hadn't has hasn't have haven't having he her here hers herself him himself his how i if in
into is isn't it it's its itself just let's like make makes may me might more most much must mustn't my myself new no nor
not now of off on once one only or other our ours ourselves out over own per same she should shouldn't so some such than
that that's the their theirs them themselves then there there's these they they're this those through to too under until
up upon us use used using very via was wasn't we we're well were weren't what what's when where which while who whom why
will with within without won't would wouldn't yes yet you you're your yours yourself yourselves etc ie eg vs also really
need needs way ways thing things lot lots many every across along around best top good great""".split())
WORD = re.compile(r"[a-z0-9][a-z0-9'+-]*")
QUESTION = re.compile(r"^(who|what|when|where|why|how|which|does|do|can|could|is|are|should|will|would)\b|\?$", re.I)


def tokens(text: str) -> list[str]:
    return [w.strip("'-") for w in WORD.findall(text.lower()) if w.strip("'-")]


def key_terms(text: str) -> list[str]:
    return [w for w in tokens(text) if w not in STOP and len(w) > 2 and not w.isdigit()]


def _stem(w: str) -> str:
    for suf in ("ies", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def phrases(text: str) -> Counter:
    """1-3 word phrases that don't start or end with a stopword."""
    c = Counter()
    for block in re.split(r"[\n.;:!?()\[\]|•·–—]", text.lower()):
        ws = tokens(block)
        for n in (1, 2, 3):
            for i in range(len(ws) - n + 1):
                g = ws[i:i + n]
                if g[0] in STOP or g[-1] in STOP or any(len(x) < 3 and n == 1 for x in g) or any(x.isdigit() for x in g):
                    continue
                if n == 1 and (len(g[0]) < 4 or g[0] in STOP):
                    continue
                c[" ".join(_stem(x) for x in g)] += 1
    return c


def doc(url: str, html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    title = (soup.title.get_text(" ").strip() if soup.title else "")
    for t in soup(["script", "style", "noscript", "template", "svg", "nav", "footer", "header", "form", "aside"]):
        t.decompose()
    heads = [(int(h.name[1]), " ".join(h.get_text(" ").split())) for h in soup.find_all(["h1", "h2", "h3", "h4"])]
    heads = [(l, t) for l, t in heads if t]
    body = soup.find("main") or soup.find("article") or soup.body or soup
    lines = [" ".join(el.get_text(" ").split()) for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th", "dt", "dd"])]
    text = "\n".join(l for l in lines if l)
    return {"url": url, "title": title, "headings": heads, "text": text, "words": len(tokens(text)),
            "phrases": phrases(title + "\n" + text), "stems": {_stem(w) for w in key_terms(title + " " + text)}}


def stem_doc(text: str) -> dict:
    return {"stems": {_stem(w) for w in key_terms(text)}}


def covers(d: dict, terms: list[str], need: float = 0.6) -> tuple[bool, float]:
    ts = [_stem(t) for t in terms]
    if not ts:
        return True, 1.0
    have = sum(1 for t in ts if t in d["stems"])
    rate = have / len(ts)
    return rate >= need, rate


def covers_query(d: dict, query: str) -> tuple[bool, float]:
    """A query counts as covered when its words are on the page: all of them for short queries."""
    terms = key_terms(query)
    return covers(d, terms, 1.0 if len(terms) <= 4 else 0.75)


def gap(ours: dict, comps: list[dict], queries: list[dict] | None = None, top: int = 30) -> dict:
    n = len(comps)
    out = {"competitors": [{"url": c["url"], "title": c["title"], "words": c["words"]} for c in comps],
           "words": ours["words"], "competitor_words_median": int(statistics.median([c["words"] for c in comps])) if comps else None}
    if comps:
        need = max(2, math.ceil(0.4 * n)) if n >= 3 else n if n == 2 else 1
        df, tf = Counter(), Counter()
        for c in comps:
            for p, k in c["phrases"].items():
                df[p] += 1
                tf[p] += k
        common = [p for p, k in df.items() if k >= need]
        have = [p for p in common if p in ours["phrases"]]
        missing = [p for p in common if p not in ours["phrases"]]
        rank = lambda p: df[p] * (1 + 0.6 * (len(p.split()) - 1)) * math.log1p(tf[p] / df[p])
        missing.sort(key=lambda p: -rank(p))
        picked: list[str] = []
        for p in missing:   # drop single words already inside a picked phrase, and near-duplicates
            pw = set(p.split())
            if any(p in q or q in p or len(pw & set(q.split())) >= 2 for q in picked):
                continue
            picked.append(p)
            if len(picked) >= top:
                break
        out["common_phrases"] = len(common)
        out["phrase_coverage"] = round(len(have) / len(common), 3) if common else None
        out["missing_phrases"] = [{"phrase": p, "competitors": df[p], "uses": tf[p],
                                   "example": next((c["url"] for c in comps if p in c["phrases"]), None)} for p in picked]
        # Subtopics: competitor subheadings grouped by shared terms, kept if your copy doesn't cover them.
        groups: list[dict] = []
        # The page's own subject (its title and H1 words) says nothing about a subtopic: leave it out.
        core = {_stem(t) for t in key_terms(ours["title"] + " " + " ".join(t for l, t in ours["headings"] if l == 1))}
        for c in comps:
            for lvl, h in c["headings"]:
                if lvl < 2:
                    continue
                kt = set(_stem(t) for t in key_terms(h)) - core
                if not kt:
                    continue
                g = next((g for g in groups if len(kt & g["terms"]) / len(kt | g["terms"]) >= 0.5), None)
                if g:
                    g["terms"] |= kt
                    g["urls"].add(c["url"])
                    g["headings"].append(h)
                else:
                    groups.append({"terms": set(kt), "urls": {c["url"]}, "headings": [h]})
        subs, qs = [], []
        for g in groups:
            ok, rate = covers(ours, sorted(g["terms"]), 0.5)
            if ok:
                continue
            item = {"subtopic": g["headings"][0], "competitors": len(g["urls"]), "headings": g["headings"][:4],
                    "covered": round(rate, 2), "urls": sorted(g["urls"])[:4]}
            if any(QUESTION.search(h) for h in g["headings"]):
                qs.append(item)
            subs.append(item)
        subs.sort(key=lambda x: (-x["competitors"], x["covered"]))
        qs.sort(key=lambda x: -x["competitors"])
        out["missing_subtopics"] = subs[:25]
        out["missing_questions"] = qs[:15]
    if queries:
        uncovered, covered = [], 0
        head_text = " ".join(t for _, t in ours["headings"]) + " " + ours["title"]
        hd = {"stems": {_stem(w) for w in key_terms(head_text)}}
        for q in queries:
            ok, rate = covers_query(ours, q["query"])
            in_head, _ = covers(hd, key_terms(q["query"]), 0.75)
            if ok:
                covered += 1
            else:
                uncovered.append({"query": q["query"], "impressions": q.get("impressions"), "position": q.get("position"),
                                  "term_coverage": round(rate, 2)})
            q["in_headings"] = in_head
        out["query_coverage"] = round(covered / len(queries), 3)
        out["uncovered_queries"] = sorted(uncovered, key=lambda x: -(x["impressions"] or 0))[:20]
    return out


# ---------- finding competitor pages ----------

def from_visibility(runs: list[dict], own_url: str, queries: list[str] | None = None, limit: int = 8) -> list[str]:
    """Pages AI engines cited for prompts that share words with the page's queries."""
    qterms = [set(key_terms(q)) for q in queries or []]
    count = Counter()
    for d in runs:
        for r in d.get("records") or []:
            pt = set(key_terms(r.get("prompt") or ""))
            if qterms and not any(pt and len(pt & q) / max(1, len(q)) >= 0.5 for q in qterms):
                continue
            for c in r.get("citations") or (r.get("answer") or {}).get("citations") or []:
                u = c.get("url") if isinstance(c, dict) else c
                if u and u.startswith("http") and not same_site(u, own_url):
                    count[u.split("#")[0]] += 1
    return [u for u, _ in count.most_common(limit)]


def from_serp(query: str, own_url: str, limit: int = 8, gl: str = "uk") -> tuple[list[str], str | None]:
    """Google's top results via SerpApi, or Brave's via the Brave Search API, if a key is set."""
    try:
        if os.environ.get("SERPAPI_KEY"):
            r = requests.get("https://serpapi.com/search.json", timeout=40, params={
                "engine": "google", "q": query, "num": 10, "gl": gl, "api_key": os.environ["SERPAPI_KEY"]})
            r.raise_for_status()
            urls = [x.get("link") for x in r.json().get("organic_results", [])]
            src = "serpapi"
        elif os.environ.get("BRAVE_SEARCH_API_KEY"):
            r = requests.get("https://api.search.brave.com/res/v1/web/search", timeout=40,
                             params={"q": query, "count": 10, "country": "gb" if gl == "uk" else gl},
                             headers={"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"], "Accept": "application/json"})
            r.raise_for_status()
            urls = [x.get("url") for x in (r.json().get("web") or {}).get("results", [])]
            src = "brave"
        else:
            return [], None
    except (requests.RequestException, ValueError) as e:
        return [], f"SERP lookup failed: {type(e).__name__}"
    return [u for u in urls if u and not same_site(u, own_url)][:limit], src


def fetch_docs(urls: list[str], workers: int = 4) -> tuple[list[dict], list[dict]]:
    http = Http(timeout=20)

    def one(u):
        f = http.browser_get(u)
        if not f.ok or not f.is_html:
            return None, {"url": u, "error": f.error or f"HTTP {f.status}"}
        d = doc(f.final_url, f.text)
        if d["words"] < 80:
            return None, {"url": u, "error": "too little text in the HTML (needs JavaScript?)"}
        return d, None

    docs, errs = [], []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for d, e in ex.map(one, urls):
            (docs.append(d) if d else errs.append(e))
    return docs, errs


def host(u: str) -> str:
    return urlparse(u).netloc
