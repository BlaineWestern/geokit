"""Parse one HTML page into the signals that matter for SEO and AI search."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict

from bs4 import BeautifulSoup

from .http import normalise, same_site

WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass
class PageSignals:
    url: str
    title: str | None = None
    meta_description: str | None = None
    h1: list = field(default_factory=list)
    headings: list = field(default_factory=list)  # [(level, text)]
    canonical: str | None = None
    meta_robots: str | None = None
    lang: str | None = None
    hreflang: list = field(default_factory=list)  # [(lang, href)]
    og: dict = field(default_factory=dict)
    jsonld: list = field(default_factory=list)  # parsed objects
    jsonld_errors: list = field(default_factory=list)
    schema_types: list = field(default_factory=list)
    microdata_types: list = field(default_factory=list)
    internal_links: list = field(default_factory=list)
    external_links: list = field(default_factory=list)
    images: int = 0
    images_missing_alt: int = 0
    word_count: int = 0
    text_sample: str = ""
    script_bytes: int = 0
    html_bytes: int = 0
    text_to_html_ratio: float = 0.0
    has_noscript_shell: bool = False
    question_headings: int = 0
    lists: int = 0
    tables: int = 0
    faq_like: bool = False
    author: str | None = None
    date_published: str | None = None
    date_modified: str | None = None

    def to_dict(self):
        d = asdict(self)
        d.pop("jsonld", None)
        return d


def parse(url: str, html: str) -> PageSignals:
    soup = BeautifulSoup(html, "lxml")
    s = PageSignals(url=url, html_bytes=len(html.encode("utf-8", "ignore")))

    if soup.title and soup.title.string:
        s.title = soup.title.string.strip()
    md = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    if md and md.get("content"):
        s.meta_description = md["content"].strip()
    mr = soup.find("meta", attrs={"name": re.compile("^robots$", re.I)})
    if mr and mr.get("content"):
        s.meta_robots = mr["content"].strip().lower()
    html_tag = soup.find("html")
    if html_tag and html_tag.get("lang"):
        s.lang = html_tag["lang"]

    for link in soup.find_all("link", href=True):
        rel = " ".join(link.get("rel") or []).lower()
        if rel == "canonical" and s.canonical is None:
            s.canonical = normalise(link["href"], url)
        elif "alternate" in rel and link.get("hreflang"):
            s.hreflang.append((link["hreflang"], normalise(link["href"], url)))

    for m in soup.find_all("meta", attrs={"property": re.compile("^og:", re.I)}):
        if m.get("content"):
            s.og[m["property"].lower()] = m["content"]
    for name in ("author", "article:author"):
        m = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
        if m and m.get("content"):
            s.author = m["content"]
            break

    # Structured data
    for tag in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        raw = (tag.string or tag.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            s.jsonld_errors.append(f"Invalid JSON-LD: {e.msg} (line {e.lineno})")
            continue
        s.jsonld.append(data)
    s.schema_types = sorted(set(_collect_types(s.jsonld)))
    s.microdata_types = sorted({t.get("itemtype", "").rsplit("/", 1)[-1]
                                for t in soup.find_all(attrs={"itemtype": True})} - {""})
    for node in _walk(s.jsonld):
        if not isinstance(node, dict):
            continue
        s.date_published = s.date_published or node.get("datePublished")
        s.date_modified = s.date_modified or node.get("dateModified")
        if not s.author and isinstance(node.get("author"), (dict, list, str)):
            a = node["author"]
            a = a[0] if isinstance(a, list) and a else a
            s.author = a.get("name") if isinstance(a, dict) else (a if isinstance(a, str) else None)

    # Scripts size (before we strip them)
    for sc in soup.find_all("script"):
        if not sc.get("type") or "javascript" in sc.get("type", "") or sc.get("type") == "module":
            s.script_bytes += len((sc.string or "").encode("utf-8", "ignore"))

    # Links and images
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absu = normalise(href, url)
        if not absu.startswith("http"):
            continue
        (s.internal_links if same_site(absu, url) else s.external_links).append(absu)
    s.internal_links = list(dict.fromkeys(s.internal_links))   # page order: menu links come first
    s.external_links = list(dict.fromkeys(s.external_links))
    imgs = soup.find_all("img")
    s.images = len(imgs)
    s.images_missing_alt = sum(1 for i in imgs if i.get("alt") is None)

    # Content shape (what answer engines like to lift)
    for level in range(1, 7):
        for h in soup.find_all(f"h{level}"):
            text = " ".join(h.get_text(" ").split())
            if level == 1:
                s.h1.append(text)
            s.headings.append((level, text))
    s.question_headings = sum(1 for _, t in s.headings if t.endswith("?") or
                              re.match(r"^(what|how|why|when|where|who|which|can|does|is|are|should)\b", t, re.I))
    s.lists = len(soup.find_all(["ul", "ol"]))
    s.tables = len(soup.find_all("table"))
    s.faq_like = "FAQPage" in s.schema_types or s.question_headings >= 3
    s.has_noscript_shell = bool(re.search(r"enable javascript|you need to enable javascript", html, re.I))

    for t in soup(["script", "style", "noscript", "template", "svg"]):
        t.decompose()
    body = soup.body or soup
    text = " ".join(body.get_text(" ").split())
    s.word_count = len(WORD_RE.findall(text))
    s.text_sample = text[:400]
    s.text_to_html_ratio = round(len(text) / max(s.html_bytes, 1), 3)
    return s


def _walk(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from _walk(x)
    elif isinstance(obj, dict):
        yield obj
        for k, v in obj.items():
            if k == "@graph" or isinstance(v, (dict, list)):
                yield from _walk(v)


def _collect_types(jsonld):
    for node in _walk(jsonld):
        t = node.get("@type") if isinstance(node, dict) else None
        if isinstance(t, str):
            yield t
        elif isinstance(t, list):
            yield from (x for x in t if isinstance(x, str))


def top_nodes(jsonld, type_name: str):
    """Top-level JSON-LD entities of a type: items in the script or in @graph, not nested
    references such as the Organization inside BlogPosting.publisher."""
    items = jsonld if isinstance(jsonld, list) else [jsonld]
    flat = []
    for it in items:
        if isinstance(it, dict):
            flat.extend(g for g in it.get("@graph", []) if isinstance(g, dict)) if "@graph" in it else flat.append(it)
        elif isinstance(it, list):
            flat.extend(x for x in it if isinstance(x, dict))
    out = []
    for node in flat:
        t = node.get("@type")
        if type_name in ([t] if isinstance(t, str) else (t or [])):
            out.append(node)
    return out


def find_nodes(jsonld, type_name: str):
    """All JSON-LD nodes whose @type includes type_name."""
    out = []
    for node in _walk(jsonld):
        t = node.get("@type")
        types = [t] if isinstance(t, str) else (t or [])
        if type_name in types:
            out.append(node)
    return out
