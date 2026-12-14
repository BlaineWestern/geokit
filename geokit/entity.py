"""Entity check: is the brand a clear, connected entity that AI systems can resolve?

Looks at the home page Organization schema and its sameAs links, checks those
profiles resolve, and looks the brand up in Wikidata and Wikipedia, which
knowledge graphs and LLMs lean on heavily.
"""
from __future__ import annotations

import json
from urllib.parse import quote

from .http import Http, origin
from .page import parse, find_nodes
from .visibility import domain_of

PROFILE_HINTS = {
    "wikipedia.org": "Wikipedia", "wikidata.org": "Wikidata", "linkedin.com": "LinkedIn",
    "find-and-update.company-information.service.gov.uk": "Companies House", "crunchbase.com": "Crunchbase",
    "x.com": "X", "twitter.com": "X", "facebook.com": "Facebook", "instagram.com": "Instagram",
    "youtube.com": "YouTube", "tiktok.com": "TikTok", "github.com": "GitHub", "trustpilot.com": "Trustpilot",
    "g2.com": "G2", "clutch.co": "Clutch", "glassdoor.com": "Glassdoor", "bcorporation.net": "B Corp",
}


def wikidata(http: Http, name: str, site: str) -> dict:
    api = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=en&limit=5&search="
           + quote(name))
    f = http.get(api)
    if not f.ok:
        return {"checked": False, "error": f.error or f"HTTP {f.status}"}
    hits = json.loads(f.text).get("search", [])
    match = None
    for h in hits:
        ent = http.get(f"https://www.wikidata.org/wiki/Special:EntityData/{h['id']}.json")
        if not ent.ok:
            continue
        data = json.loads(ent.text)["entities"].get(h["id"], {})
        sites = [c["mainsnak"].get("datavalue", {}).get("value", "")
                 for c in data.get("claims", {}).get("P856", [])]
        if any(domain_of(s) == domain_of(site) for s in sites if s):
            match = {
                "id": h["id"], "label": h.get("label"), "description": h.get("description"),
                "official_website": sites,
                "wikipedia": (data.get("sitelinks", {}).get("enwiki") or {}).get("title"),
                "claims": len(data.get("claims", {})),
            }
            break
    return {"checked": True, "candidates": [(h["id"], h.get("label"), h.get("description")) for h in hits],
            "match": match}


def run(url: str, brand: str | None = None) -> dict:
    http = Http()
    site = origin(url)
    home = http.browser_get(url)
    sig = parse(home.final_url, home.text or "")
    orgs = (find_nodes(sig.jsonld, "Organization") + find_nodes(sig.jsonld, "Corporation")
            + find_nodes(sig.jsonld, "LocalBusiness") + find_nodes(sig.jsonld, "ProfessionalService"))
    org = orgs[0] if orgs else {}
    name = brand or org.get("name") or (sig.og.get("og:site_name")) or domain_of(site)
    same_as = org.get("sameAs") or []
    same_as = [same_as] if isinstance(same_as, str) else same_as
    profiles = []
    for link in same_as:
        f = http.browser_get(link)
        d = domain_of(link)
        label = next((v for k, v in PROFILE_HINTS.items() if d.endswith(k)), d)
        profiles.append({"url": link, "type": label, "status": f.status, "ok": f.ok or f.status in (999, 403)})
    wd = wikidata(http, name, site)

    recs = []
    if not org:
        recs.append("No Organization schema on the home page. Add one with name, url, logo, description, "
                    "foundingDate, address, and sameAs.")
    missing = [k for k in ("name", "url", "logo", "description", "sameAs", "address", "foundingDate") if org and k not in org]
    if missing:
        recs.append(f"Organization schema is missing: {', '.join(missing)}.")
    have = {p["type"] for p in profiles}
    for want in ("LinkedIn", "Wikidata", "Companies House", "Crunchbase"):
        if want not in have:
            recs.append(f"Add your {want} profile to sameAs (create it first if it doesn't exist).")
    for p in profiles:
        if not p["ok"]:
            recs.append(f"sameAs link is broken ({p['status']}): {p['url']}")
    if wd.get("checked") and not wd.get("match"):
        recs.append("No Wikidata item found with your website as 'official website' (P856). A well-sourced Wikidata "
                    "item helps search engines and LLMs resolve the brand.")
    return {"url": url, "brand": name, "organization": org, "profiles": profiles, "wikidata": wd,
            "recommendations": recs}
