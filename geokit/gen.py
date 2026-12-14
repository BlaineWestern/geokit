"""Generators: llms.txt from a crawl, and JSON-LD for Organization, WebSite and FAQPage."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from .http import Http
from .page import parse


def llms_txt(audit: dict, name: str | None = None, summary: str | None = None, limit: int = 60) -> str:
    """Build an llms.txt (llmstxt.org format) from a geokit audit: indexable pages, grouped by top folder,
    shallowest and best-linked first."""
    pages = []
    for p in audit.get("pages", []):
        sig = p.get("signals") or {}
        if p.get("status") != 200 or not sig or "noindex" in (sig.get("meta_robots") or ""):
            continue
        url = p.get("final_url") or p["url"]
        if sig.get("canonical") and sig["canonical"].rstrip("/") != url.rstrip("/"):
            continue
        pages.append((p.get("depth") if p.get("depth") is not None else 9, -(p.get("inlinks") or 0), url, sig))
    pages.sort()
    home = next((x for x in pages if urlparse(x[2]).path in ("", "/")), pages[0] if pages else None)
    title = name or (home[3].get("og", {}).get("og:site_name") if home else None) or \
        (home[3].get("title") if home else "Site")
    desc = summary or (home[3].get("meta_description") if home else "") or ""
    groups: dict[str, list] = {}
    for _, _, url, sig in pages[:limit]:
        parts = [x for x in urlparse(url).path.split("/") if x]
        g = parts[0].replace("-", " ").title() if len(parts) > 1 else "Main pages"
        groups.setdefault(g, []).append((url, sig))
    lines = [f"# {title}", ""]
    if desc:
        lines += [f"> {desc}", ""]
    for g, items in groups.items():
        lines.append(f"## {g}")
        lines.append("")
        for url, sig in items:
            t = (sig.get("title") or url).split(" | ")[0].split(" - ")[0].strip()
            d = sig.get("meta_description") or ""
            lines.append(f"- [{t}]({url})" + (f": {d}" if d else ""))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def organization(cfg: dict) -> dict:
    b = cfg.get("brand") or {}
    org = {"@context": "https://schema.org", "@type": b.get("type", "Organization"),
           "name": b.get("name"), "url": b.get("url") or (f"https://{b['domains'][0]}" if b.get("domains") else None)}
    for k in ("logo", "description", "foundingDate", "email", "telephone", "legalName", "alternateName"):
        if b.get(k):
            org[k] = b[k]
    if b.get("address"):
        org["address"] = {"@type": "PostalAddress", **b["address"]}
    if b.get("same_as"):
        org["sameAs"] = b["same_as"]
    return {k: v for k, v in org.items() if v}


def website(cfg: dict) -> dict:
    o = organization(cfg)
    return {"@context": "https://schema.org", "@type": "WebSite", "name": o.get("name"), "url": o.get("url"),
            "publisher": {"@type": "Organization", "name": o.get("name")}}


def faq_from_page(url: str) -> dict:
    """Draft FAQPage JSON-LD from a page's question headings and the text after each one.
    Only publish it if the questions and answers are visible on the page."""
    from bs4 import BeautifulSoup
    f = Http().browser_get(url)
    if not f.ok:
        raise ValueError(f.error or f"HTTP {f.status}")
    soup = BeautifulSoup(f.text, "lxml")
    qa = []
    for h in soup.find_all(["h2", "h3", "h4"]):
        q = h.get_text(" ", strip=True)
        if not q.endswith("?"):
            continue
        parts = []
        for sib in h.find_next_siblings():
            if sib.name in ("h1", "h2", "h3", "h4"):
                break
            parts.append(sib.get_text(" ", strip=True))
        a = " ".join(p for p in parts if p)[:1000]
        if a:
            qa.append({"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}})
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": qa}


def script_tag(data: dict) -> str:
    return '<script type="application/ld+json">\n' + json.dumps(data, indent=2, ensure_ascii=False) + "\n</script>"
