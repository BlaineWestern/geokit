"""Social and link previews: how a page's share card renders on each platform.

For each URL it reads the Open Graph, Twitter/X card and fallback tags (title, meta
description, canonical, icons, theme colour) from the raw HTML, the way link
crawlers see it, fetches the share image to check its size, type and weight, and
fetches the page as each platform's crawler to catch blocks. Then it works out what
each platform would show (title, description, image, small or large card), lists
problems with fixes, and scores each page out of 100.

The per-platform rules are published guidance and observed behaviour as of
December 2026 (character counts are approximate: platforms cut by pixel width and
change their layouts). Treat the previews as close mock-ups, not screenshots, and
confirm important pages in each platform's own debugger (listed under `debuggers`).
"""
from __future__ import annotations

import re
import struct
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from .http import Http, origin

PLATFORMS = {
    "facebook": {"label": "Facebook", "ua": "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
                 "robots": "facebookexternalhit", "debugger": "https://developers.facebook.com/tools/debug/"},
    "linkedin": {"label": "LinkedIn", "ua": "LinkedInBot/1.0 (compatible; Mozilla/5.0; Apache-HttpClient +http://www.linkedin.com)",
                 "robots": "LinkedInBot", "debugger": "https://www.linkedin.com/post-inspector/"},
    "x": {"label": "X (Twitter)", "ua": "Twitterbot/1.0", "robots": "Twitterbot", "debugger": None},
    "slack": {"label": "Slack", "ua": "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)", "robots": None,
              "debugger": None},
    "whatsapp": {"label": "WhatsApp", "ua": "WhatsApp/2.24.20.80 A", "robots": None, "debugger": None},
    "imessage": {"label": "iMessage", "ua": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                 "(KHTML, like Gecko) Version/17.0 Safari/605.1.15 facebookexternalhit/1.1 Facebot Twitterbot/1.0",
                 "robots": None, "debugger": None},
    "discord": {"label": "Discord", "ua": "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)",
                "robots": "Discordbot", "debugger": None},
    "google": {"label": "Google result", "ua": None, "robots": "Googlebot",
               "debugger": "https://search.google.com/test/rich-results"},
}

# Approximate visible characters before a platform cuts text off.
LIMITS = {
    "facebook": {"title": 88, "description": 110},
    "linkedin": {"title": 100, "description": 0},
    "x": {"title": 70, "description": 0},
    "slack": {"title": 120, "description": 300},
    "whatsapp": {"title": 65, "description": 80},
    "imessage": {"title": 75, "description": 0},
    "discord": {"title": 256, "description": 350},
    "google": {"title": 60, "description": 155},
}

IMAGE_MAX_BYTES = {"facebook": 8_000_000, "linkedin": 5_000_000, "x": 5_000_000, "slack": 8_000_000,
                   "whatsapp": 600_000, "imessage": 10_000_000, "discord": 8_000_000}
IMAGE_CAP = 12_000_000  # stop downloading after this

CHALLENGE_RE = re.compile(r"just a moment\.\.\.|attention required|cf-challenge|captcha|access denied|"
                          r"request blocked|are you a robot|datadome|_incapsula_resource", re.I)

WHY = {
    "og": "Without Open Graph tags each platform guesses the title, text and image, often badly or not at all.",
    "image": "Posts with a large image card get far more attention and clicks than text-only links.",
    "access": "If a platform's crawler is blocked or challenged, the link shows no preview anywhere it is shared.",
    "text": "Cut-off or missing titles make shared links look broken and lower click-through.",
    "icon": "Icons appear next to links in iMessage, Slack, browser tabs and Google results.",
    "consistency": "Conflicting URLs or duplicate tags make platforms pick one at random or cache the wrong version.",
}


# ---------------------------------------------------------------- parsing

def extract(html: str, base_url: str) -> dict:
    """All share-related tags from raw HTML. Values are lists where a tag can repeat."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or "", "lxml")
    meta: dict[str, list[str]] = {}
    for m in soup.find_all("meta"):
        key = (m.get("property") or m.get("name") or "").strip().lower()
        val = m.get("content")
        if key and val is not None:
            meta.setdefault(key, []).append(" ".join(val.split()))
    head = soup.head
    in_body = sorted({(m.get("property") or m.get("name") or "").lower() for m in soup.find_all("meta")
                      if head is not None and m.find_parent("head") is None
                      and (m.get("property") or m.get("name") or "").lower().startswith(("og:", "twitter:"))})
    icons = []
    for ln in soup.find_all("link"):
        rel = " ".join(ln.get("rel") or []).lower()
        if ln.get("href") and ("icon" in rel or rel == "mask-icon"):
            icons.append({"rel": rel, "href": urljoin(base_url, ln["href"]), "sizes": ln.get("sizes"),
                          "type": ln.get("type")})
    canonical = next((urljoin(base_url, ln["href"]) for ln in soup.find_all("link")
                      if "canonical" in (ln.get("rel") or []) and ln.get("href")), None)
    manifest = next((urljoin(base_url, ln["href"]) for ln in soup.find_all("link")
                     if "manifest" in (ln.get("rel") or []) and ln.get("href")), None)
    title = soup.title.get_text(" ", strip=True) if soup.title else None
    html_tag = soup.find("html")
    return {
        "title": " ".join(title.split()) if title else None,
        "meta": meta,
        "tags_in_body": in_body,
        "canonical": canonical,
        "icons": icons,
        "manifest": manifest,
        "lang": html_tag.get("lang") if html_tag else None,
    }


def first(meta: dict, *keys) -> str | None:
    for k in keys:
        for v in meta.get(k, []):
            if v:
                return v
    return None


# ---------------------------------------------------------------- images

def image_size(data: bytes) -> tuple[str | None, int | None, int | None]:
    """Format, width and height from the first bytes of an image, without Pillow."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return "png", w, h
        if data[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", data[6:10])
            return "gif", w, h
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return "webp", w & 0x3FFF, h & 0x3FFF
            if chunk == b"VP8L":
                b = data[21:25]
                w = 1 + (((b[1] & 0x3F) << 8) | b[0])
                h = 1 + (((b[3] & 0x0F) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
                return "webp", w, h
            if chunk == b"VP8X":
                w = 1 + int.from_bytes(data[24:27], "little")
                h = 1 + int.from_bytes(data[27:30], "little")
                return "webp", w, h
            return "webp", None, None
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return "jpeg", w, h
                i += 2 + seg
            return "jpeg", None, None
        head = data[:400].lstrip().lower()
        if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
            return "svg", None, None
        if data[4:12] in (b"ftypavif", b"ftypavis"):
            return "avif", None, None
    except (struct.error, IndexError):
        pass
    return None, None, None


def check_image(http: Http, url: str | None, ua: str) -> dict | None:
    if not url:
        return None
    out = {"url": url, "status": None, "content_type": None, "bytes": None, "format": None,
           "width": None, "height": None, "error": None}
    if urlparse(url).scheme not in ("http", "https"):
        out["error"] = "not an http(s) URL"
        return out
    import requests
    try:
        r = http.session.get(url, headers={"User-Agent": ua}, timeout=http.timeout, stream=True)
        out["status"] = r.status_code
        out["content_type"] = (r.headers.get("content-type") or "").split(";")[0].strip() or None
        out["final_url"] = r.url
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf) > IMAGE_CAP:
                break
        r.close()
        size = int(r.headers.get("content-length") or 0) or len(buf)
        out["bytes"] = size
        out["truncated"] = len(buf) > IMAGE_CAP
        out["format"], out["width"], out["height"] = image_size(bytes(buf[:IMAGE_CAP]))
    except requests.RequestException as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


# ---------------------------------------------------------------- access

def probe(http: Http, url: str, ua: str) -> dict:
    f = http.get(url, user_agent=ua)
    challenged = bool(f.text and CHALLENGE_RE.search(f.text[:20000]))
    tags = bool(f.text and re.search(r"""property=["']og:title""", f.text, re.I))
    ok = f.ok and not challenged
    return {"status": f.status, "ok": ok, "challenged": challenged, "og_tags_seen": tags,
            "final_url": f.final_url, "error": f.error}


def robots_allows(http: Http, url: str, tokens: list[str]) -> dict:
    f = http.get(origin(url) + "/robots.txt")
    if not f.ok or not f.text:
        return {t: True for t in tokens}
    rp = RobotFileParser()
    rp.parse(f.text.splitlines())
    return {t: rp.can_fetch(t, url) for t in tokens}


# ---------------------------------------------------------------- per platform

def _cut(text: str | None, n: int) -> tuple[str | None, bool]:
    if not text or not n:
        return (None if not n else text), False
    if len(text) <= n:
        return text, False
    return text[: n - 1].rstrip() + "…", True


def _ratio_ok(img: dict, target: float, tol: float) -> bool:
    return bool(img.get("width") and img.get("height")) and abs(img["width"] / img["height"] - target) <= tol


STRICT_URLS = ("facebook", "linkedin", "x", "whatsapp")  # don't resolve a relative og:image


def _image_usable(img: dict | None, platform: str | None = None) -> tuple[bool, str | None]:
    if not img:
        return False, "no share image"
    if img.get("relative") and platform in STRICT_URLS:
        return False, "og:image is a relative URL"
    if img.get("error"):
        return False, f"image could not be fetched ({img['error']})"
    if img.get("status") and not 200 <= img["status"] < 300:
        return False, f"image returns HTTP {img['status']}"
    if img.get("format") == "svg":
        return False, "SVG images are not shown by social platforms"
    if img.get("content_type") and not img["content_type"].startswith("image/"):
        return False, f"image is served as {img['content_type']}"
    return True, None


def preview(platform: str, d: dict, img: dict | None, twitter_img: dict | None, icon: str | None,
            access: dict | None, url: str) -> dict:
    """What one platform would show, and the problems with it."""
    m = d["meta"]
    lim = LIMITS[platform]
    domain = (urlparse(first(m, "og:url") or url).hostname or "").removeprefix("www.")
    site = first(m, "og:site_name")
    probs: list[dict] = []

    def prob(code, prio, text, fix):
        probs.append({"code": code, "priority": prio, "message": text, "fix": fix})

    if platform == "google":
        title = d["title"] or first(m, "og:title")
        desc = first(m, "description")
        image, layout = None, "result"
        if not d["title"]:
            prob("google_title", "serious", "No <title>; Google will write its own.", "Add a unique <title>.")
        if not desc:
            prob("google_desc", "warning", "No meta description; Google picks text from the page.",
                 "Add a meta description of about 150 characters that answers the query.")
    elif platform == "x":
        card = first(m, "twitter:card")
        title = first(m, "twitter:title", "og:title") or d["title"]
        desc = first(m, "twitter:description", "og:description", "description")
        chosen = twitter_img if first(m, "twitter:image", "twitter:image:src") else img
        ok, why = _image_usable(chosen, platform)
        image = chosen["url"] if ok else None
        if not card:
            prob("x_card", "warning", "No twitter:card tag, so X shows a small card or none.",
                 'Add <meta name="twitter:card" content="summary_large_image">.')
        layout = "large" if (card == "summary_large_image" and ok) else ("small" if ok else "text")
        if ok and layout == "large" and chosen.get("width") and (chosen["width"] < 300 or chosen["height"] < 157):
            layout = "small"
            prob("x_image_small", "warning", f"Image is {chosen['width']}×{chosen['height']}; X needs at least 300×157 for a large card.",
                 "Use a 1200×630 (or 1200×600) image.")
        if not ok:
            prob("x_image", "serious", f"X shows no image: {why}.", "Add og:image (or twitter:image) pointing at a 1200×630 JPG or PNG.")
    else:
        title = first(m, "og:title") or (first(m, "twitter:title") if platform in ("slack", "discord") else None) or d["title"]
        desc = first(m, "og:description") or (first(m, "twitter:description") if platform in ("slack", "discord") else None) \
            or first(m, "description")
        ok, why = _image_usable(img, platform)
        if not ok and platform in ("slack", "discord") and twitter_img:
            ok, why = _image_usable(twitter_img)
            chosen = twitter_img
        else:
            chosen = img
        image = chosen["url"] if ok and chosen else None
        w, h = (chosen or {}).get("width"), (chosen or {}).get("height")
        layout = "large" if ok else "text"
        if ok and w and h:
            if platform == "facebook":
                if w < 200 or h < 200:
                    image, layout = None, "text"
                    prob("fb_image_small", "serious", f"Image is {w}×{h}; Facebook ignores images under 200×200.", "Use a 1200×630 image.")
                elif w < 600 or h < 315:
                    layout = "small"
                    prob("fb_image_thumb", "warning", f"Image is {w}×{h}; Facebook shows it as a small thumbnail.", "Use 1200×630 for the large card.")
            elif platform == "linkedin" and w < 401:
                layout = "small"
                prob("li_image_thumb", "warning", f"Image is {w}px wide; LinkedIn shows images under 401px wide as a small thumbnail.",
                     "Use a 1200×627 image.")
            elif platform == "whatsapp" and w < 300:
                layout = "small"
            elif platform == "discord" and first(m, "twitter:card") != "summary_large_image":
                layout = "small"
        if platform == "imessage" and not ok and icon:
            image, layout = icon, "icon"
        if ok and chosen and chosen.get("bytes") and chosen["bytes"] > IMAGE_MAX_BYTES[platform]:
            mb = chosen["bytes"] / 1e6
            if platform == "whatsapp":
                layout = "small"
                prob("wa_image_heavy", "warning", f"Image is {mb:.1f} MB; WhatsApp often drops or shrinks images over about 600 KB.",
                     "Compress the share image to under 300 KB (JPG at quality 80 is usually enough).")
            else:
                image, layout = None, "text"
                prob(f"{platform}_image_heavy", "serious", f"Image is {mb:.1f} MB, over {PLATFORMS[platform]['label']}'s "
                     f"{IMAGE_MAX_BYTES[platform] / 1e6:.0f} MB limit, so no image is shown.", "Compress the image to under 1 MB.")
        if not ok and platform not in ("imessage",):
            prob(f"{platform}_no_image", "serious" if platform in ("facebook", "linkedin") else "warning",
                 f"{PLATFORMS[platform]['label']} shows no image: {why}.", "Add an og:image of 1200×630.")
        if not first(m, "og:title"):
            prob(f"{platform}_fallback_title", "notice", f"No og:title, so {PLATFORMS[platform]['label']} falls back to the page title.",
                 "Add og:title written for sharing (it can differ from the SEO title).")
        if platform == "discord" and first(m, "theme-color"):
            site = site or domain

    shown_title, cut_t = _cut(title, lim["title"])
    shown_desc, cut_d = _cut(desc, lim["description"])
    if not title:
        prob(f"{platform}_no_title", "serious", "No title at all; the link shows as a bare URL.", "Add og:title and <title>.")
    elif cut_t:
        prob(f"{platform}_title_cut", "notice", f"Title is {len(title)} characters; about {lim['title']} show before it is cut.",
             f"Put the key words in the first {lim['title']} characters.")
    if cut_d and platform in ("google", "facebook", "whatsapp"):
        prob(f"{platform}_desc_cut", "notice", f"Description is {len(desc)} characters; about {lim['description']} show.",
             "Lead with the point; keep the first sentence short.")

    blocked = access and not access.get("ok")
    if blocked:
        image, layout, shown_title, shown_desc = None, "none", None, None
        reason = "a bot challenge" if access.get("challenged") else f"HTTP {access.get('status') or access.get('error')}"
        prob(f"{platform}_blocked", "critical", f"{PLATFORMS[platform]['label']}'s crawler gets {reason}, so no preview is shown.",
             "Allow this crawler's user agent through the CDN or firewall (and robots.txt).")
    elif access and access.get("robots_blocked"):
        image, layout, shown_title, shown_desc = None, "none", None, None
        prob(f"{platform}_robots", "critical", f"robots.txt blocks {PLATFORMS[platform]['robots']}, so no preview is shown.",
             f"Allow {PLATFORMS[platform]['robots']} in robots.txt.")

    probs.sort(key=lambda p: ["critical", "serious", "warning", "notice"].index(p["priority"]))
    pen = {"critical": 60, "serious": 30, "warning": 12, "notice": 4}
    score = max(0, 100 - sum(pen[p["priority"]] for p in probs))
    return {"platform": platform, "label": PLATFORMS[platform]["label"], "layout": layout,
            "title": shown_title, "description": shown_desc, "full_title": title, "full_description": desc,
            "image": image, "site_name": site, "domain": domain, "icon": icon,
            "theme_color": first(m, "theme-color"), "score": score, "problems": probs,
            "debugger": PLATFORMS[platform]["debugger"]}


# ---------------------------------------------------------------- page-level checks

def page_checks(d: dict, url: str, final_url: str, img: dict | None) -> list[dict]:
    m = d["meta"]
    out = []

    def add(code, prio, area, text, fix):
        out.append({"code": code, "priority": prio, "area": area, "message": text, "fix": fix})

    for tag, prio in (("og:title", "serious"), ("og:description", "warning"), ("og:image", "serious"),
                      ("og:url", "warning"), ("og:type", "notice"), ("og:site_name", "notice")):
        if not first(m, tag):
            add(f"missing_{tag.replace(':', '_')}", prio, "og", f"No {tag} tag.", f'Add <meta property="{tag}" content="…"> to the <head>.')
    if not first(m, "twitter:card"):
        add("missing_twitter_card", "warning", "og", "No twitter:card tag.", 'Add <meta name="twitter:card" content="summary_large_image">.')
    if not first(m, "description"):
        add("missing_meta_description", "warning", "text", "No meta description.", "Add one of about 150 characters.")
    for tag in ("og:title", "og:description", "og:image", "og:url", "twitter:card"):
        vals = set(m.get(tag, []))
        if len(vals) > 1:
            add(f"duplicate_{tag.replace(':', '_')}", "warning", "consistency", f"{len(vals)} different {tag} values.",
                "Keep one; plugins and themes often add a second set.")
    if d["tags_in_body"]:
        add("tags_in_body", "warning", "consistency", f"Share tags outside <head>: {', '.join(d['tags_in_body'][:5])}.",
            "Move all og: and twitter: tags into <head>; some crawlers stop reading at </head>.")
    raw_img = first(m, "og:image")
    if raw_img:
        if not raw_img.startswith(("http://", "https://")):
            add("og_image_relative", "serious", "image", f"og:image is a relative URL ({raw_img[:60]}).",
                "Use an absolute https:// URL; most platforms don't resolve relative ones.")
        elif raw_img.startswith("http://"):
            add("og_image_http", "warning", "image", "og:image uses http://.", "Serve the image over https://.")
        if not first(m, "og:image:width") or not first(m, "og:image:height"):
            add("og_image_dims", "notice", "image", "No og:image:width and og:image:height.",
                "Add them so Facebook and LinkedIn show the image on the very first share.")
        if not first(m, "og:image:alt", "twitter:image:alt"):
            add("og_image_alt", "notice", "image", "No og:image:alt.", "Describe the image for screen reader users.")
    if img:
        ok, why = _image_usable(img)
        if not ok:
            add("og_image_broken", "critical", "image", f"Share image unusable: {why}.", "Point og:image at a working JPG or PNG.")
        else:
            w, h = img.get("width"), img.get("height")
            if w and h and not _ratio_ok(img, 1.91, 0.25):
                add("og_image_ratio", "warning", "image", f"Share image is {w}×{h} ({w / h:.2f}:1); platforms crop to about 1.91:1.",
                    "Use 1200×630 and keep text and logos away from the edges.")
            if w and w < 1200:
                add("og_image_lowres", "notice", "image", f"Share image is {w}px wide; it will look soft on large and high-DPI screens.",
                    "Use at least 1200×630.")
            if img.get("bytes") and img["bytes"] > 1_000_000:
                add("og_image_heavy", "warning", "image", f"Share image is {img['bytes'] / 1e6:.1f} MB.",
                    "Compress it to under 300 KB so WhatsApp and slow connections show it.")
            if img.get("format") in ("webp", "avif"):
                add("og_image_format", "notice", "image", f"Share image is {img['format'].upper()}; some apps and older clients don't show it.",
                    "Use JPG or PNG for og:image.")
    og_url, canon = first(m, "og:url"), d.get("canonical")
    norm = lambda u: (u or "").rstrip("/").replace("://www.", "://")
    if og_url and canon and norm(og_url) != norm(canon):
        add("og_url_mismatch", "warning", "consistency", f"og:url ({og_url}) differs from the canonical ({canon}).",
            "Make og:url match the canonical so shares and likes count against one URL.")
    if not canon:
        add("missing_canonical", "notice", "consistency", "No canonical link.", 'Add <link rel="canonical" href="…">.')
    title = first(m, "og:title") or d["title"] or ""
    if title and len(title) < 15:
        add("title_short", "notice", "text", f"Share title is only {len(title)} characters.", "Say what the page offers, in 40 to 60 characters.")
    desc = first(m, "og:description", "description") or ""
    if desc and len(desc) < 50:
        add("desc_short", "notice", "text", f"Share description is only {len(desc)} characters.", "Write 100 to 150 characters.")
    rels = " ".join(i["rel"] for i in d["icons"])
    if "apple-touch-icon" not in rels:
        add("no_apple_touch_icon", "notice", "icon", "No apple-touch-icon.", "Add a 180×180 PNG apple-touch-icon (iMessage and iOS use it).")
    if not any(r in rels.split() for r in ("icon",)) and "shortcut" not in rels:
        add("no_favicon_link", "notice", "icon", "No <link rel=\"icon\">.", "Add a favicon of 48×48 or larger (Google shows it in results).")
    if not first(m, "theme-color"):
        add("no_theme_color", "notice", "icon", "No theme-color.", "Add <meta name=\"theme-color\"> (Discord uses it for the card's accent).")
    if not d.get("lang"):
        add("no_lang", "notice", "text", "No lang attribute on <html>.", 'Add lang (e.g. lang="en-GB").')
    return out


# ---------------------------------------------------------------- run

def scan_page(url: str, http: Http | None = None, probe_platforms: bool = True) -> dict:
    http = http or Http()
    f = http.get(url, user_agent=PLATFORMS["facebook"]["ua"])
    if not f.ok or not f.is_html:
        f2 = http.browser_get(url)
        if f2.ok:
            f = f2
    if not f.ok:
        return {"url": url, "error": f.error or f"HTTP {f.status}", "previews": [], "checks": [], "score": 0}
    d = extract(f.text, f.final_url)
    m = d["meta"]
    og_img = first(m, "og:image:secure_url", "og:image", "og:image:url")
    tw_img = first(m, "twitter:image", "twitter:image:src")
    resolve = lambda u: urljoin(f.final_url, u) if u else None
    img = check_image(http, resolve(og_img), PLATFORMS["facebook"]["ua"])
    if img and not og_img.startswith(("http://", "https://")):
        img["relative"] = True
    twitter_img = img if (tw_img and resolve(tw_img) == resolve(og_img)) else check_image(http, resolve(tw_img), PLATFORMS["x"]["ua"])
    if twitter_img and twitter_img is not img and not tw_img.startswith(("http://", "https://")):
        twitter_img["relative"] = True
    icons = d["icons"]
    icon = next((i["href"] for i in icons if "apple-touch-icon" in i["rel"]), None) or \
        next((i["href"] for i in icons if "icon" in i["rel"].split()), None) or origin(f.final_url) + "/favicon.ico"

    access: dict[str, dict] = {}
    if probe_platforms:
        tokens = [p["robots"] for p in PLATFORMS.values() if p["robots"]]
        allowed = robots_allows(http, f.final_url, tokens)
        uas = {k: p["ua"] for k, p in PLATFORMS.items() if p["ua"]}
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = dict(zip(uas, ex.map(lambda ua: probe(http, url, ua), uas.values())))
        for k, p in PLATFORMS.items():
            a = res.get(k, {"ok": True})
            a["robots_blocked"] = bool(p["robots"]) and not allowed.get(p["robots"], True)
            access[k] = a
    previews = [preview(k, d, img, twitter_img, icon, access.get(k), f.final_url) for k in PLATFORMS]
    checks = page_checks(d, url, f.final_url, img)
    pen = {"critical": 25, "serious": 12, "warning": 5, "notice": 1}
    page_part = max(0, 100 - sum(pen[c["priority"]] for c in checks))
    plat_part = round(sum(p["score"] for p in previews) / len(previews))
    score = round(0.6 * plat_part + 0.4 * page_part)
    return {"url": url, "final_url": f.final_url, "score": score, "platform_score": plat_part, "tag_score": page_part,
            "tags": {"title": d["title"], "canonical": d["canonical"], "lang": d["lang"], "icons": icons,
                     "manifest": d["manifest"], "meta": {k: v for k, v in m.items()
                                                         if k.startswith(("og:", "twitter:", "article:", "fb:"))
                                                         or k in ("description", "theme-color", "robots", "author")}},
            "image": img, "twitter_image": twitter_img if twitter_img is not img else None,
            "access": access, "previews": previews, "checks": checks}


def with_sitemap(start: str, n: int, http: Http | None = None) -> list[str]:
    """The start URL plus up to n-1 more same-site pages from the sitemap."""
    from .audit import load_sitemap_urls
    from .http import same_site
    http = http or Http()
    robots = http.get(origin(start) + "/robots.txt")
    _, found = load_sitemap_urls(http, start, robots.text if robots.ok else "", limit=max(n * 4, 50))
    out = [start]
    for u in found:
        if len(out) >= n:
            break
        if same_site(u, start) and u.rstrip("/") not in {x.rstrip("/") for x in out}:
            out.append(u)
    return out


def run(urls: list[str], probe_platforms: bool = True, delay: float = 0.0, progress=None, sitemap: int = 0) -> dict:
    http = Http(delay=delay)
    if sitemap and urls:
        urls = list(dict.fromkeys(with_sitemap(urls[0], sitemap, http) + urls[1:]))
    pages = []
    for i, u in enumerate(urls, 1):
        if progress:
            progress(f"{i}/{len(urls)}", u)
        pages.append(scan_page(u, http, probe_platforms))
    ok = [p for p in pages if not p.get("error")]
    by_platform = {}
    for k, p in PLATFORMS.items():
        scores = [pr["score"] for pg in ok for pr in pg["previews"] if pr["platform"] == k]
        large = sum(1 for pg in ok for pr in pg["previews"] if pr["platform"] == k and pr["layout"] == "large")
        by_platform[k] = {"label": p["label"], "score": round(sum(scores) / len(scores)) if scores else None,
                          "large_cards": large, "pages": len(scores), "debugger": p["debugger"]}
    counts = {"critical": 0, "serious": 0, "warning": 0, "notice": 0}
    for pg in ok:
        for c in pg["checks"]:
            counts[c["priority"]] += 1
        for pr in pg["previews"]:
            for c in pr["problems"]:
                counts[c["priority"]] += 1
    return {
        "url": urls[0] if urls else None,
        "social_pages": pages,
        "platforms": by_platform,
        "summary": {"score": round(sum(p["score"] for p in ok) / len(ok)) if ok else 0,
                    "pages": len(pages), "errors": len(pages) - len(ok), "problem_counts": counts},
        "note": "Previews follow each platform's published guidance and observed behaviour (Dec 2026). "
                "Character limits are approximate. Confirm key pages in the platform debuggers.",
    }
