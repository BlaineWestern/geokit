"""Captures: every page geokit fetches, saved to a local SQLite database, and snapshots built from it.

Turn capture on with `geokit --capture DB ...`, GEOKIT_CAPTURE_DB, or by running scans from the
dashboard (it saves to <data dir>/captures.db). Each fetch keeps the address asked for, the final
address, status, headers, the HTML/text body (stored once per unique body, compressed), how long it
took, which user agent asked, and when.

A snapshot is a site as geokit saw it at a moment: for each address, the latest capture at or before
that time. Visits are captures of one host with no gap over VISIT_GAP between them; each visit is a
natural snapshot point. Snapshots can be listed, compared (pages added, removed, changed), exported
as a browsable offline folder (scripts stripped, links pointing at the saved copies), and rendered to
screenshots from the saved HTML with the network switched off.
"""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import html as htmllib
import json
import os
import re
import sqlite3
import threading
import zlib
from pathlib import Path
from urllib.parse import urljoin, urlparse

VISIT_GAP = dt.timedelta(minutes=10)
# data sources geokit queries along the way, not sites it scans
NOT_SITES = {"index.commoncrawl.org", "commoncrawl.org", "query.wikidata.org", "wikidata.org",
             "suggestqueries.google.com", "archive.org", "web.archive.org", "pagespeedonline.googleapis.com"}
BOT_WORDS = re.compile(r"bot|crawler|spider|-user\b|gptbot|claudebot|perplexity|bytespider|ccbot", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS bodies (sha TEXT PRIMARY KEY, data BLOB NOT NULL, size INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS captures (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT NOT NULL, final_url TEXT NOT NULL, host TEXT NOT NULL, status INTEGER,
  content_type TEXT, headers TEXT, body_sha TEXT, size INTEGER, elapsed_ms INTEGER,
  user_agent TEXT, is_bot INTEGER NOT NULL DEFAULT 0, redirects TEXT, error TEXT,
  source TEXT, fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS captures_host_time ON captures(host, fetched_at);
CREATE INDEX IF NOT EXISTS captures_url ON captures(final_url);
"""


def host_of(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def page_key(url: str) -> str:
    """One key per page: host without www, path without trailing slash, plus the query."""
    p = urlparse(url)
    path = p.path.rstrip("/") or "/"
    return host_of(url) + path + (f"?{p.query}" if p.query else "")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def norm_time(at: str | None) -> str:
    """ISO time in UTC as stored; a bare date means the end of that day; None means now."""
    if not at:
        return _now()
    if len(at) == 10:
        at += "T23:59:59"
    return _parse_time(at).astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _parse_time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


class Store:
    """A capture database. Safe to share across threads."""

    def __init__(self, path: str | Path, assets: bool = False):
        self.path = str(path)
        self.assets = assets                 # also save each page's CSS, scripts, images and fonts
        # ... and everything the page loads when it runs in a browser (files its scripts ask for, the
        # image sizes a 1280px window picks); GEOKIT_CAPTURE_BROWSER=0 turns that off
        self.browser = assets and os.environ.get("GEOKIT_CAPTURE_BROWSER", "1") not in ("", "0")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=60)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA busy_timeout=60000")    # two scans can share one database
            for _ in range(20):
                try:
                    self._db.execute("PRAGMA journal_mode=WAL")
                    self._db.executescript(SCHEMA)
                    break
                except sqlite3.OperationalError:
                    import time as _t
                    _t.sleep(0.5)

    def close(self):
        with self._lock:
            self._db.close()

    # ---- writing -------------------------------------------------------------------------------
    def add(self, *, url: str, final_url: str, status: int | None, headers: dict | None = None,
            body: str | bytes = "", elapsed_ms: int = 0, user_agent: str = "", redirects=None, error: str | None = None,
            source: str | None = None, fetched_at: str | None = None) -> int:
        headers = {k: v for k, v in (headers or {}).items() if k.lower() not in PRIVATE_HEADERS}
        sha = None
        raw = body if isinstance(body, bytes) else body.encode("utf-8", "replace") if body else b""
        raw = raw[:MAX_BODY]
        if raw:
            sha = hashlib.sha256(raw).hexdigest()
        with self._lock:
            if sha:
                self._db.execute("INSERT OR IGNORE INTO bodies(sha, data, size) VALUES (?,?,?)",
                                 (sha, zlib.compress(raw, 6), len(raw)))
            cur = self._db.execute(
                "INSERT INTO captures(url, final_url, host, status, content_type, headers, body_sha, size, elapsed_ms,"
                " user_agent, is_bot, redirects, error, source, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (url, final_url or url, host_of(final_url or url), status, headers.get("content-type", ""),
                 json.dumps(headers), sha, len(raw), elapsed_ms, user_agent,
                 1 if BOT_WORDS.search(user_agent or "") else 0, json.dumps(redirects or []), error, source,
                 fetched_at or _now()))
            self._db.commit()
            return cur.lastrowid

    def record(self, fetched, user_agent: str, source: str | None = None, raw: bytes | None = None,
               delay: float = 0.0):
        if host_of(fetched.final_url or fetched.url) in NOT_SITES:
            return
        self._record(fetched, user_agent, source, raw)
        if self.assets and fetched.ok and fetched.is_html and fetched.text and not BOT_WORDS.search(user_agent or ""):
            save_assets(self, fetched.final_url, fetched.text, _session(), user_agent, delay=delay)
            if self.browser:
                recorder().record(self, fetched.final_url, fetched.text, user_agent, delay)

    def _record(self, fetched, user_agent: str, source: str | None = None, raw: bytes | None = None):
        """Save an http.Fetched. `raw` is the response as sent (kept as bytes: decoding guesses the charset)."""
        self.add(url=fetched.url, final_url=fetched.final_url, status=fetched.status, headers=fetched.headers,
                 body=raw if raw is not None else fetched.text, elapsed_ms=fetched.elapsed_ms, user_agent=user_agent,
                 redirects=fetched.redirects, error=fetched.error, source=source)

    # ---- reading -------------------------------------------------------------------------------
    def _rows(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def raw(self, sha: str | None) -> bytes:
        if not sha:
            return b""
        with self._lock:
            r = self._db.execute("SELECT data FROM bodies WHERE sha=?", (sha,)).fetchone()
        return zlib.decompress(r["data"]) if r else b""

    def body(self, sha: str | None, content_type: str = "") -> str:
        """The saved body as text, decoded with the charset the server sent, else the page's <meta charset>,
        else UTF-8."""
        return decode(self.raw(sha), content_type)

    def capture(self, cid: int) -> dict | None:
        rows = self._rows("SELECT * FROM captures WHERE id=?", (cid,))
        if not rows:
            return None
        c = _decode(rows[0])
        c["body"] = self.body(c["body_sha"], c["content_type"])
        return c

    def asset(self, url: str, at: str | None = None) -> dict | None:
        """The latest saved copy of a stylesheet, image or font at or before `at`."""
        base = ("SELECT * FROM captures WHERE source='asset' AND (url=? OR final_url=?) AND body_sha IS NOT NULL"
                " AND status BETWEEN 200 AND 299 ")
        # assets are fetched just after their page, so allow the rest of that visit; else the nearest copy
        grace = (_parse_time(norm_time(at)) + VISIT_GAP).isoformat(timespec="seconds")
        rows = self._rows(base + "AND fetched_at<=? ORDER BY fetched_at DESC LIMIT 1", (url, url, grace)) or \
            self._rows(base + "ORDER BY fetched_at ASC LIMIT 1", (url, url))
        if not rows:
            return None
        r = _decode(rows[0])
        r["data"] = self.raw(r["body_sha"])
        return r

    def has_asset(self, url: str, within: dt.timedelta = dt.timedelta(hours=12)) -> bool:
        since = (dt.datetime.now(dt.timezone.utc) - within).isoformat(timespec="seconds")
        return bool(self._rows("SELECT 1 FROM captures WHERE source='asset' AND url=? AND fetched_at>=? LIMIT 1",
                               (url, since)))

    def hosts(self) -> list[dict]:
        rows = self._rows("SELECT host, COUNT(*) n, COUNT(DISTINCT final_url) pages, MIN(fetched_at) first,"
                          " MAX(fetched_at) last FROM captures WHERE COALESCE(source,'')!='asset'"
                          " GROUP BY host ORDER BY last DESC")
        for r in rows:
            r["visits"] = len(self.visits(r["host"]))
        return rows

    def visits(self, host: str) -> list[dict]:
        """Capture sessions for a host, newest first: runs of captures with no gap over VISIT_GAP."""
        rows = self._rows("SELECT fetched_at, final_url, source FROM captures WHERE host=? AND "
                          "COALESCE(source,'')!='asset' ORDER BY fetched_at",
                          (host_of("https://" + host) if "://" not in host else host_of(host),))
        out: list[dict] = []
        for r in rows:
            t = _parse_time(r["fetched_at"])
            if out and t - _parse_time(out[-1]["end"]) <= VISIT_GAP:
                v = out[-1]
                v["end"] = r["fetched_at"]
                v["captures"] += 1
                v["_pages"].add(page_key(r["final_url"]))
                if r["source"]:
                    v["_sources"].add(r["source"])
            else:
                out.append({"start": r["fetched_at"], "end": r["fetched_at"], "captures": 1,
                            "_pages": {page_key(r["final_url"])}, "_sources": {r["source"]} if r["source"] else set()})
        for v in out:
            v["pages"] = len(v.pop("_pages"))
            v["sources"] = sorted(v.pop("_sources"))
        return out[::-1]

    def snapshot(self, host: str, at: str | None = None, include_bots: bool = False, rendered: bool = False) -> dict:
        """The site as captured at `at` (default: now): the latest capture of each page at or before it.
        Bot user agents (AI crawler probes) are left out unless include_bots, so a page blocked only for
        GPTBot doesn't replace what a browser saw."""
        h = host_of("https://" + host) if "://" not in host else host_of(host)
        at = norm_time(at)
        rows = self._rows("SELECT * FROM captures WHERE host=? AND fetched_at<=? " +
                          ("" if include_bots else "AND is_bot=0 ") +
                          ("AND source='rendered' " if rendered else "AND COALESCE(source,'') NOT IN ('rendered','asset') ") +
                          "ORDER BY fetched_at", (h, at))
        latest: dict[str, dict] = {}
        for r in rows:
            k = page_key(r["final_url"])
            prev = latest.get(k)
            # a successful capture isn't replaced by a later failed fetch of the same page (timeouts happen)
            if prev and prev["status"] and 200 <= prev["status"] < 300 and not r["status"]:
                continue
            latest[k] = r
        pages = []
        for k, r in sorted(latest.items()):
            c = _decode(r)
            body = self.body(c["body_sha"], c["content_type"]) if "html" in (c["content_type"] or "") else ""
            pages.append({"key": k, "id": c["id"], "url": c["final_url"], "status": c["status"],
                          "content_type": c["content_type"], "fetched_at": c["fetched_at"], "size": c["size"],
                          "sha": c["body_sha"], "user_agent": c["user_agent"], "source": c["source"],
                          "error": c["error"], "title": _title(body), "words": len(_text(body).split())})
        return {"host": h, "at": at, "pages": pages,
                "summary": {"pages": len(pages), "ok": sum(1 for p in pages if p["status"] and p["status"] < 400),
                            "errors": sum(1 for p in pages if not p["status"] or p["status"] >= 400),
                            "first": min((p["fetched_at"] for p in pages), default=None),
                            "last": max((p["fetched_at"] for p in pages), default=None)}}

    def diff(self, host: str, before: str, after: str | None = None) -> dict:
        """What changed between two snapshots: pages added, removed, changed (status, title or text)."""
        a = {p["key"]: p for p in self.snapshot(host, before)["pages"]}
        b = {p["key"]: p for p in self.snapshot(host, after)["pages"]}
        added = [b[k] for k in sorted(set(b) - set(a))]
        removed = [a[k] for k in sorted(set(a) - set(b))]
        changed = []
        for k in sorted(set(a) & set(b)):
            x, y = a[k], b[k]
            if x["sha"] == y["sha"] and x["status"] == y["status"]:
                continue
            why = []
            if x["status"] != y["status"]:
                why.append(f"status {x['status']} → {y['status']}")
            if x["title"] != y["title"]:
                why.append("title changed")
            tx, ty = _text(self.body(x["sha"], x["content_type"])), _text(self.body(y["sha"], y["content_type"]))
            ratio = difflib.SequenceMatcher(None, tx.split(), ty.split(), autojunk=False).ratio() if tx or ty else 1.0
            if ratio < 0.999:
                why.append(f"text {round((1 - ratio) * 100)}% different")
            if not why:
                continue            # markup-only change (a cache-busting token, a nonce): not worth showing
            changed.append({"key": k, "url": y["url"], "before": x, "after": y, "why": why,
                            "text_change": round((1 - ratio) * 100),
                            "diff": _text_diff(tx, ty)})
        changed.sort(key=lambda c: -c["text_change"])
        return {"host": host_of("https://" + host) if "://" not in host else host_of(host), "before": norm_time(before),
                "after": norm_time(after), "added": added, "removed": removed, "changed": changed,
                "summary": {"added": len(added), "removed": len(removed), "changed": len(changed),
                            "same": len(set(a) & set(b)) - len(changed)}}


PRIVATE_HEADERS = {"set-cookie", "cookie", "authorization", "proxy-authorization"}
MAX_BODY = 5_000_000


def decode(raw: bytes, content_type: str = "") -> str:
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I) or \
        re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
    cs = m.group(1) if m else "utf-8"
    cs = cs.decode() if isinstance(cs, bytes) else cs
    try:
        return raw.decode(cs, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _decode(r: dict) -> dict:
    r = dict(r)
    r["headers"] = json.loads(r.get("headers") or "{}")
    r["redirects"] = json.loads(r.get("redirects") or "[]")
    return r


TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
STRIP = re.compile(r"<(script|style|noscript|template|svg)\b.*?</\1\s*>", re.I | re.S)


def _title(html: str) -> str:
    m = TITLE.search(html or "")
    return htmllib.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""


def _text(html: str) -> str:
    t = STRIP.sub(" ", html or "")
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", htmllib.unescape(t)).strip()


def _text_diff(a: str, b: str, limit: int = 40) -> list[dict]:
    """Sentence-level changes, at most `limit`."""
    sa = re.split(r"(?<=[.!?])\s+", a) if a else []
    sb = re.split(r"(?<=[.!?])\s+", b) if b else []
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            out += [{"op": "removed", "text": s} for s in sa[i1:i2]]
        if op in ("insert", "replace"):
            out += [{"op": "added", "text": s} for s in sb[j1:j2]]
        if len(out) >= limit:
            break
    return out[:limit]


# ---- styles, images and fonts --------------------------------------------------------------------
LINK_CSS = re.compile(r"<link\b[^>]*>", re.I)
IMG_SRC = re.compile(r"<(?:img|source)\b[^>]*?\s(?:src|srcset)\s*=\s*[\"']([^\"']+)[\"']", re.I)
LAZY_SRC = re.compile(r"\sdata-(?:lazy-)?(?:src|srcset|original|bg)\s*=\s*[\"']([^\"']+)[\"']", re.I)
CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.I)
CSS_IMPORT = re.compile(r"@import\s+(?:url\()?['\"]?([^'\")\s;]+)", re.I)
ASSET_TYPES = ("text/css", "image/", "font/", "application/font", "application/x-font", "application/vnd.ms-fontobject",
               "application/javascript", "text/javascript", "application/x-javascript", "application/ecmascript")
SCRIPT_SRC = re.compile(r"<script\b[^>]*?\ssrc\s*=\s*(?:[\"']([^\"']+)[\"']|([^\s>\"']+))", re.I)
# analytics, ads and chat widgets: not needed to draw the page, and replaying them would only send beacons
TRACKERS = re.compile(r"googletagmanager|google-analytics|googleadservices|doubleclick|facebook\.net|connect\.facebook|"
                      r"hotjar|clarity\.ms|snap\.licdn|linkedin\.com/(?:px|insight)|hs-scripts|hs-analytics|hubspot|"
                      r"intercom|drift\.com|segment\.(?:com|io)|tiktok|twitter\.com/i/|ads-twitter|bing\.com/bat|"
                      r"plausible|matomo|cookiebot|onetrust|cookielaw|usercentrics|recaptcha|gstatic\.com/recaptcha", re.I)


def asset_urls(html: str, base: str) -> list[str]:
    out = []
    for tag in LINK_CSS.findall(html or ""):
        if re.search(r"rel\s*=\s*[\"']?[^\"'>]*\b(stylesheet|icon|preload)\b", tag, re.I):
            m = re.search(r"href\s*=\s*[\"']([^\"']+)", tag, re.I)
            if m:
                out.append(urljoin(base, htmllib.unescape(m.group(1))))
    for v in LAZY_SRC.findall(html or ""):
        first = htmllib.unescape(v).split(",")[0].strip().split(" ")[0]
        if first and not first.startswith("data:"):
            out.append(urljoin(base, first))
    for v in IMG_SRC.findall(html or ""):
        first = htmllib.unescape(v).split(",")[0].strip().split(" ")[0]
        if first and not first.startswith("data:"):
            out.append(urljoin(base, first))
    for v in SCRIPT_SRC.findall(html or ""):
        u = urljoin(base, htmllib.unescape(v[0] or v[1]))
        if not TRACKERS.search(u):
            out.append(u)
    for v in CSS_URL.findall(" ".join(re.findall(r"<style\b[^>]*>(.*?)</style>", html or "", re.I | re.S)) +
                             " ".join(re.findall(r"style\s*=\s*\"([^\"]*)\"", html or "", re.I))):
        if not v.startswith("data:"):
            out.append(urljoin(base, htmllib.unescape(v)))
    return list(dict.fromkeys(u for u in out if u.startswith(("http://", "https://"))))


_throttle_lock = threading.Lock()
_next_fetch: dict[str, float] = {}


def _throttle(gap: float, key: str = ""):
    """One timer per host shared by every crawl worker, so --delay 1 means one request a second to the
    site overall, while its CDNs (other hosts) are spaced by their own, shorter gap."""
    import time as _t
    with _throttle_lock:
        now = _t.monotonic()
        at = max(now, _next_fetch.get(key, 0.0))
        _next_fetch[key] = at + gap
    if at > now:
        _t.sleep(at - now)


ASSET_WORKERS = 4


def save_assets(store: "Store", page_url: str, html: str, session, user_agent: str, limit: int = 300,
                timeout: float = 15.0, delay: float = 0.0, workers: int = ASSET_WORKERS) -> int:
    """Fetch and save a page's stylesheets, scripts, images and fonts (and what its CSS pulls in), so a
    snapshot can be shown as it looked. Each asset is fetched at most once every 12 hours. Several are
    fetched at once; the site's own host gets at most 4 file requests a second (fewer if --delay is
    shorter than that), other hosts (CDNs) at most 10 each."""
    from concurrent.futures import ThreadPoolExecutor
    site = host_of(page_url)
    seen: set[str] = set()
    count = [0]
    lock = threading.Lock()

    def one(u: str) -> list[str]:
        with lock:
            if count[0] >= limit:
                return []
        h = host_of(u)
        _throttle(max(min(delay, 0.25), 0.1) if h == site else 0.1, h)
        try:
            r = session.get(u, headers={"User-Agent": user_agent}, timeout=timeout, stream=True)
            raw = r.raw.read(MAX_BODY + 1, decode_content=True)
            r.close()
        except Exception:  # noqa: BLE001
            return []
        ct = r.headers.get("content-type", "").lower()
        if not ct.startswith(ASSET_TYPES) and not re.search(
                r"\.(css|m?js|png|jpe?g|gif|webp|avif|svg|woff2?|ttf|otf|ico)(\?|$)", u, re.I):
            return []
        store.add(url=u, final_url=r.url, status=r.status_code, headers={k.lower(): v for k, v in r.headers.items()},
                  body=raw[:MAX_BODY], user_agent=user_agent, source="asset")
        with lock:
            count[0] += 1
        if "css" in ct and r.status_code < 400:
            css = decode(raw, ct)
            return [urljoin(r.url, x) for x in CSS_URL.findall(css) + CSS_IMPORT.findall(css) if not x.startswith("data:")]
        return []

    wave = asset_urls(html, page_url)
    with ThreadPoolExecutor(max(1, workers)) as pool:
        while wave and count[0] < limit:
            todo = []
            for u in wave:
                if u not in seen:
                    seen.add(u)
                    if not store.has_asset(u):
                        todo.append(u)
            wave = [x for found in pool.map(one, todo[:max(0, limit - count[0]) or 0]) for x in found]
    return count[0]


def rewrite_css(css: str, base: str, asset_for) -> str:
    def fix(m):
        v = m.group(1)
        if v.startswith("data:"):
            return m.group(0)
        return f"url({json.dumps(asset_for(urljoin(base, v)) or '')})"
    return CSS_URL.sub(fix, css)


# ---- offline copies --------------------------------------------------------------------------------
SCRIPT = re.compile(r"<script\b.*?</script\s*>|<script\b[^>]*/>", re.I | re.S)
ON_ATTR = re.compile(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
HREF = re.compile(r"(\s(?:href|src)\s*=\s*)([\"'])(.*?)\2", re.I | re.S)


# Content that fades in on scroll starts hidden and waits for JavaScript, which saved copies don't run.
REVEAL_CSS = ("<style>[data-aos],.aos-init,.wow,.reveal,.fade-in,.fadeIn,.animate__animated,[data-animate],"
              "[data-scroll],[data-sal],[class*=\"fade-\"],[class*=\"reveal\"],[class*=\"animate-\"],[class*=\"in-view\"]"
              "{opacity:1!important;visibility:visible!important;transform:none!important;clip-path:none!important}"
              # carousels (Splide, Swiper, Slick, Glide, Flickity, Owl...) stay hidden until their script starts:
              # show them as a visitor first sees them, one row with whatever runs past the edge cut off
              ".splide,.swiper,.swiper-container,.slick-slider,.glide,.flickity-enabled,.owl-carousel,[class*=\"carousel\"],"
              "[class*=\"slider\"]{visibility:visible!important;opacity:1!important;overflow:hidden!important}"
              ".splide__track,.slick-list,.glide__track,.owl-stage-outer{overflow:hidden!important}"
              ".splide__list,.swiper-wrapper,.slick-track,.glide__slides,.owl-stage{display:flex!important;flex-wrap:nowrap!important;"
              "transform:none!important;width:auto!important}"
              ".splide__slide,.swiper-slide,.slick-slide,.glide__slide,.owl-item{visibility:visible!important;opacity:1!important;"
              "flex:0 0 auto!important;width:33.333%!important;max-width:33.333%!important}"
              ".splide__slide img,.swiper-slide img,.slick-slide img,.glide__slide img,.owl-item img{width:100%;height:auto}"
              # logo rows: small and even
              "[class*=\"logo\"] .splide__slide,[class*=\"client\"] .splide__slide,[class*=\"partner\"] .splide__slide,"
              "[class*=\"logo\"] .swiper-slide,[class*=\"client\"] .swiper-slide,[class*=\"partner\"] .swiper-slide,"
              "[class*=\"logo\"] .slick-slide,[class*=\"client\"] .slick-slide,[class*=\"partner\"] .slick-slide"
              "{width:16.666%!important;max-width:16.666%!important}"
              "[class*=\"logo\"] img,[class*=\"client\"] img,[class*=\"partner\"] img,[class*=\"award\"] img,[class*=\"badge\"] img"
              "{max-height:80px!important;width:auto!important;max-width:100%!important;object-fit:contain}"
              "*{animation:none!important;transition:none!important}</style>")


def unlazy(html: str) -> str:
    """Lazy-loaded images keep their real address in data-src (or similar) and a placeholder in src:
    put the real one in src, since nothing will run to swap them."""
    def fix(m):
        tag = m.group(0)
        lz = re.search(r"\sdata-(?:lazy-)?(?:src|original)\s*=\s*([\"'])(.*?)\1", tag, re.I | re.S)
        if not lz:
            ss = re.search(r"\sdata-(?:lazy-)?srcset\s*=\s*([\"'])(.*?)\1", tag, re.I | re.S)
            if not ss:
                return tag
            val = ss.group(2).split(",")[0].strip().split(" ")[0]
        else:
            val = lz.group(2)
        tag = re.sub(r"\ssrc\s*=\s*([\"']).*?\1", "", tag, count=1, flags=re.I | re.S)
        return tag[:-1].rstrip("/") + f' src="{val}">' if tag.endswith(">") else tag
    return re.sub(r"<(?:img|source|iframe)\b[^>]*>", fix, html, flags=re.I | re.S)


def _reveal_tag() -> tuple[str, str]:
    import base64
    code = "addEventListener('load',function(){try{(" + REVEAL_JS + ")()}catch(e){}});"
    return "<script>" + code + "</script>", "'sha256-" + base64.b64encode(hashlib.sha256(code.encode()).digest()).decode() + "'"


def reveal_hash() -> str:
    """CSP source for the one script saved pages may run: geokit's own layout fix."""
    return _reveal_tag()[1]


def offline_csp() -> str:
    return ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            f'style-src \'unsafe-inline\'; img-src data:; script-src {reveal_hash()}; form-action \'none\'">')


def safe_html(html: str, url: str, link_for=None, banner: str | None = None, live_assets: bool = False,
              asset_for=None, reveal_script: bool = True) -> str:
    """A captured page made safe to open: scripts and on* handlers removed, links that point at another
    captured page rewritten by `link_for(abs_url)`, others made absolute (they open the live site).
    Stylesheets and images were not captured, so by default they are blocked (a page from last month
    shouldn't wear today's CSS); live_assets loads them from the live site, and the banner says so."""
    html = unlazy(html or "")
    assets = set(asset_urls(html, url))
    h = SCRIPT.sub("", html)
    h = ON_ATTR.sub("", h)
    h = re.sub(r"<base\b[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<meta[^>]+http-equiv\s*=\s*[\"']?refresh[^>]*>", "", h, flags=re.I)

    def fix(m):
        val = htmllib.unescape(m.group(3)).strip()
        if not val or val.startswith(("#", "data:", "mailto:", "tel:")):
            return m.group(0)
        if val.lower().startswith("javascript:"):
            return f"{m.group(1)}{m.group(2)}#{m.group(2)}"
        absu = urljoin(url, val)
        if absu in assets or (val.split(",")[0].strip().split(" ")[0] and urljoin(url, val.split(",")[0].strip().split(" ")[0]) in assets):
            if live_assets or not asset_for:
                return f"{m.group(1)}{m.group(2)}{htmllib.escape(absu, quote=True)}{m.group(2)}"
            local = asset_for(urljoin(url, val.split(",")[0].strip().split(" ")[0]))
            return f"{m.group(1)}{m.group(2)}{htmllib.escape(local or '', quote=True)}{m.group(2)}"
        local = link_for(absu) if link_for else None
        return f"{m.group(1)}{m.group(2)}{htmllib.escape(local or absu, quote=True)}{m.group(2)}"
    h = HREF.sub(fix, h)
    h = re.sub(r"\s(?:srcset|imagesrcset|imagesizes)\s*=\s*([\"']).*?\1", "", h, flags=re.I | re.S)  # src is enough
    if asset_for and not live_assets:
        # anything still pointing at the internet (embeds, preloads, posters) is cut, so the copy stays offline
        h = re.sub(r"\s(src|poster|data)\s*=\s*([\"'])(?:https?:)?//.*?\2", r" \1=\2\2", h, flags=re.I | re.S)
        h = re.sub(r"<link\b(?![^>]*rel\s*=\s*[\"']?(?:canonical|alternate))[^>]*href\s*=\s*[\"'](?:https?:)?//[^>]*>",
                   "", h, flags=re.I)
    h = re.sub(r"(<head\b[^>]*>)", lambda m: m.group(1) + REVEAL_CSS, h, count=1, flags=re.I) \
        if re.search(r"<head\b", h, re.I) else REVEAL_CSS + h
    if asset_for and not live_assets:
        h = re.sub(r"(<style\b[^>]*>)(.*?)(</style>)", lambda m: m.group(1) + rewrite_css(m.group(2), url, asset_for)
                   + m.group(3), h, flags=re.I | re.S)
        h = re.sub(r'(\sstyle\s*=\s*")([^"]*)(")', lambda m: m.group(1) + rewrite_css(
            htmllib.unescape(m.group(2)), url, asset_for).replace('"', "'") + m.group(3), h, flags=re.I)
        h = re.sub(r"(\sstyle\s*=\s*')([^']*)(')", lambda m: m.group(1) + rewrite_css(
            htmllib.unescape(m.group(2)), url, asset_for).replace("'", '"') + m.group(3), h, flags=re.I)
    h = re.sub(r"\sloading\s*=\s*[\"']?lazy[\"']?", "", h, flags=re.I)   # nothing scrolls a saved copy into view
    if not live_assets and not asset_for:
        csp = offline_csp()
        h = re.sub(r"(<head\b[^>]*>)", lambda m: m.group(1) + csp, h, count=1, flags=re.I) \
            if re.search(r"<head\b", h, re.I) else csp + h
    if reveal_script:      # carousels laid out as they were (one wide photo slide, cards three across...)
        tag = _reveal_tag()[0]
        h = re.sub(r"(</body\s*>)", lambda m: tag + m.group(1), h, count=1, flags=re.I) \
            if re.search(r"</body\s*>", h, re.I) else h + tag
    if banner:
        banner += (" · styles and images load from the live site today" if live_assets else
                   " · styles and images from the saved copies" if asset_for else
                   " · text and structure only (styles and images weren't captured)")
        bar = ('<div style="all:initial;display:block;position:sticky;top:0;z-index:2147483647;background:#111;'
               'color:#fff;font:13px/1.4 system-ui,sans-serif;padding:6px 12px">' + htmllib.escape(banner) + "</div>")
        h = re.sub(r"(<body\b[^>]*>)", r"\1" + bar.replace("\\", "\\\\"), h, count=1, flags=re.I) \
            if re.search(r"<body\b", h, re.I) else bar + h
    return h


def export(store: Store, host: str, out_dir: str | Path, at: str | None = None, screenshots: bool = False,
           max_screens: int = 40, live_assets: bool = False, scripts: bool = True) -> dict:
    """Write a browsable offline copy of a snapshot: index.html, one file per page, manifest.json and,
    with screenshots, a PNG per page rendered from the saved HTML with the network blocked."""
    snap = store.snapshot(host, at)
    out = Path(out_dir)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    names = {p["key"]: f"pages/{i:04d}.html" for i, p in enumerate(snap["pages"])}

    def link_for(u: str, depth: str = "../"):
        k = page_key(u)
        return depth + names[k] if k in names and host_of(u) == snap["host"] else None

    files: dict[str, str | None] = {}

    def asset_file(u: str, depth: str = "../") -> str | None:
        """Write the saved copy of an asset into assets/ (CSS with its own url()s rewritten)."""
        if u not in files:
            files[u] = None
            a = store.asset(u, snap["at"])
            if a:
                ext = (re.search(r"\.(css|png|jpe?g|gif|webp|avif|svg|woff2?|ttf|otf|ico)(?:\?|$)", u, re.I) or
                       re.search(r"/(css|png|jpeg|gif|webp|avif|svg\+xml|woff2?)", a["content_type"] or "") or [None, "bin"])[1]
                name = f"assets/{a['body_sha'][:16]}.{ext.replace('svg+xml', 'svg').replace('jpeg', 'jpg')}"
                (out / "assets").mkdir(exist_ok=True)
                files[u] = name
                data = a["data"]
                if "css" in (a["content_type"] or "") or name.endswith(".css"):
                    data = rewrite_css(decode(data, a["content_type"]), a["final_url"],
                                       lambda x: (asset_file(x, "") or "").replace("assets/", "", 1) or None).encode()
                (out / name).write_bytes(data)
        return depth + files[u] if files[u] else None

    has_assets = bool(store._rows("SELECT 1 FROM captures WHERE source='asset' AND host=? LIMIT 1", (snap["host"],))) \
        or bool(store._rows("SELECT 1 FROM captures WHERE source='asset' LIMIT 1"))
    for p in snap["pages"]:
        if not p["sha"] or "html" not in (p["content_type"] or ""):
            continue
        banner = f"Saved copy · {p['url']} · captured {p['fetched_at']} · HTTP {p['status']} · geokit"
        (out / names[p["key"]]).write_text(
            safe_html(store.body(p["sha"], p["content_type"]), p["url"], link_for, banner, live_assets,
                      asset_for=None if live_assets or not has_assets else asset_file), "utf-8")
    shots, parts = {}, {}
    if screenshots:
        shots = render_screens(store, snap, out, limit=max_screens, scripts=scripts)
        pj = out / "screens" / "parts.json"
        parts = json.loads(pj.read_text()) if pj.exists() else {}
    rows = "".join(
        f"<tr><td>{htmllib.escape(str(p['status'] or 'failed'))}</td>"
        f"<td>{'<a href=' + json.dumps(names[p['key']]) + '>' if p['sha'] and 'html' in (p['content_type'] or '') else ''}"
        f"{htmllib.escape(p['title'] or p['key'])}{'</a>' if p['sha'] and 'html' in (p['content_type'] or '') else ''}"
        f"<div class=u>{htmllib.escape(p['url'])}</div></td><td>{p['words']}</td>"
        f"<td>{htmllib.escape(p['fetched_at'])}</td>"
        f"<td>{'<img loading=lazy src=' + json.dumps(shots[p['key']]) + '>' if p['key'] in shots else ''}"
        f"{''.join(' <a href=' + json.dumps(x) + '>part ' + str(i + 2) + '</a>' for i, x in enumerate(parts.get(p['key'], [])[1:]))}"
        "</td></tr>"
        for p in snap["pages"])
    s = snap["summary"]
    (out / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Snapshot of " + htmllib.escape(snap["host"]) + "</title>"
        "<style>body{font:14px/1.45 system-ui,sans-serif;margin:32px;color:#111}table{border-collapse:collapse;width:100%}"
        "td,th{border-bottom:1px solid #e5e5e5;padding:8px;text-align:left;vertical-align:top}.u{color:#666;font-size:12px}"
        "img{width:240px;border:1px solid #ddd}</style>"
        f"<h1>{htmllib.escape(snap['host'])}</h1><p>As geokit saw it at {htmllib.escape(snap['at'])}: "
        f"{s['pages']} pages ({s['errors']} errors), captured {htmllib.escape(str(s['first']))} to "
        f"{htmllib.escape(str(s['last']))}. Scripts are removed; links between saved pages stay in this copy.</p>"
        "<table><tr><th>Status</th><th>Page</th><th>Words</th><th>Captured</th><th>Screenshot</th></tr>"
        + rows + "</table>", "utf-8")
    manifest = {**snap, "files": names, "screenshots": shots, "screenshot_parts": parts}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), "utf-8")
    failed = [k for k, m in (json.loads((out / "screens" / "modes.json").read_text()).items()
                             if screenshots and (out / "screens" / "modes.json").exists() else []) if m.get("mode") == "failed"]
    return {"dir": str(out), "pages": s["pages"], "screenshots": len(shots), "at": snap["at"],
            "screenshots_failed": failed,
            "assets": sum(1 for v in files.values() if v)}


REVEAL_JS = """(slides = true) => {
if (!document.getElementById('gk-shown')) { const st = document.createElement('style'); st.id = 'gk-shown';
  st.textContent = '[data-gk-shown]{opacity:1!important;visibility:visible!important;transform:none!important;clip-path:none!important}';
  (document.head || document.documentElement).appendChild(st); }
const show = el => { el.setAttribute('data-gk-shown', ''); el.style.setProperty('opacity', '1', 'important');
  el.style.setProperty('transform', 'none', 'important'); el.style.setProperty('visibility', 'visible', 'important'); };
for (const el of document.querySelectorAll('body *')) {
  const cs = getComputedStyle(el);
  if (cs.position === 'fixed' || cs.display === 'none' || el.closest('[role=dialog],[aria-modal=true]')) continue;
  const r = el.getBoundingClientRect();
  if (parseFloat(cs.opacity) < 0.05 && r.width > 0 && r.height > 0 &&
      ((el.innerText || '').trim().length > 0 || el.matches('img,svg,picture,video') ||
       el.querySelector('img,svg,picture,video') || cs.backgroundImage !== 'none')) {
    show(el);
  } else if (cs.visibility === 'hidden' && r.width > 0 && r.height > 0 &&
             (el.querySelector('img,picture,svg') || (el.textContent || '').trim().length > 0) &&
             !el.closest('nav,header,[role=menu],[aria-expanded],[aria-hidden=true]')) {
    show(el);   // carousels and sections waiting for their script
  }
}
if (!slides) return;
// slides per view: the carousel's own settings when the page has them, else one wide slide when text sits on
// a photo (hero and case-study sliders), else the stylesheet default (three cards, six logos)
const ROOTS = '.splide,.swiper,.swiper-container,.slick-slider,.glide,.owl-carousel';
const SLIDES = '.splide__slide,.swiper-slide,.slick-slide,.glide__slide,.owl-item';
for (const root of document.querySelectorAll(ROOTS)) {
  let per = null;
  for (const a of ['data-splide', 'data-slick', 'data-swiper', 'data-options', 'data-settings', 'data-glide']) {
    try { const o = JSON.parse(root.getAttribute(a) || 'null'); if (o) {
      per = o.perPage || o.slidesToShow || o.slidesPerView || (o.breakpoints && null) || per; } } catch (e) {}
  }
  const slides = [...root.querySelectorAll(SLIDES)].filter(s => !s.parentElement.closest(SLIDES));
  if (!slides.length) continue;
  if (!per || typeof per !== 'number') {
    const s0 = slides[0];
    const overlay = [...s0.querySelectorAll('*')].some(e => {
      const c = getComputedStyle(e);
      return (c.position === 'absolute' || c.position === 'relative' && parseFloat(c.marginTop) < 0) &&
             (e.innerText || '').trim().length > 15;
    });
    const photo = getComputedStyle(s0).backgroundImage !== 'none' || s0.querySelector('[style*="background"]') ||
                  [...s0.querySelectorAll('img')].some(i => (i.naturalWidth || 0) >= 900);
    // or a photo laid behind the text: an absolutely placed image covering most of the slide
    const sr = s0.getBoundingClientRect();
    const cover = sr.width > 0 && [...s0.querySelectorAll('img,picture,figure,video')].some(e => {
      if (getComputedStyle(e).position !== 'absolute' && !e.closest('[style*="absolute"]') &&
          getComputedStyle(e.parentElement).position !== 'absolute') return false;
      const r = e.getBoundingClientRect();
      return r.width * r.height >= 0.8 * sr.width * sr.height;
    }) && (s0.innerText || '').trim().length > 15;
    if ((photo && overlay) || cover) per = 1;
  }
  if (per && per >= 1) {
    const w = (100 / Math.round(per)).toFixed(3) + '%';
    for (const s of slides) { s.style.setProperty('width', w, 'important'); s.style.setProperty('max-width', w, 'important'); }
  }
} }"""

# replaying a page's own scripts: consent pop-ups would cover the shot (they're absent from the live
# comparison once dismissed), so they're hidden
CONSENT_CSS = ("<style>#onetrust-consent-sdk,#CybotCookiebotDialog,#usercentrics-root,.cky-consent-container,"
               "#cookie-law-info-bar,.cc-window,#cookiescript_injected,.osano-cm-window,#hs-eu-cookie-confirmation,"
               "#moove_gdpr_cookie_info_bar,.cmplz-cookiebanner,#termly-code-snippet-support,"
               "[id*=cookie-banner],[class*=cookie-banner],[id*=cookie-consent],[class*=cookie-consent],"
               "[id*=cookie-notice],[class*=cookie-notice]{display:none!important}</style>")

# scroll the whole page so scroll-triggered effects and lazy images run, then back to the top
SCROLL_JS = """async () => { const step = innerHeight * 0.8, wait = ms => new Promise(r => setTimeout(r, ms));
  let y = 0;
  for (let round = 0; round < 8; round++) {           // pages that load more as you scroll: until it stops growing
    for (; y < document.documentElement.scrollHeight && y < 120000; y += step) { scrollTo(0, y); await wait(60); }
    const h = document.documentElement.scrollHeight; await wait(900);
    if (document.documentElement.scrollHeight <= h) break; }
  scrollTo(0, 0); await wait(400); }"""


SCROLL_DOWN_JS = """async () => { const step = innerHeight * 0.8;
  // from the top each time: new batches land mid-page, above the footer, and lazy photos load only in view
  for (let y = 0; y < document.documentElement.scrollHeight && y < 120000; y += step) {
    scrollTo(0, y); await new Promise(r => setTimeout(r, 60)); }
  scrollTo(0, document.documentElement.scrollHeight); }"""

MISSING_IMAGES_JS = """() => [...document.images].filter(i => { const r = i.getBoundingClientRect();
  return r.width > 1 && r.height > 1 && getComputedStyle(i).visibility !== 'hidden' && (!i.complete || !i.naturalWidth)
    && (i.currentSrc || i.src) && !(i.currentSrc || i.src).startsWith('data:'); }).length"""


# a background fixed to the window (a moving canvas, a photo) shows behind every screen a visitor scrolls
# through, but a full-page screenshot draws it once at the top: find it, so it can be repeated down the page
FIXED_BG_JS = """() => { const out = [];
  for (const el of document.querySelectorAll('body *')) { const c = getComputedStyle(el);
    if (c.position !== 'fixed' || c.display === 'none' || c.visibility === 'hidden' || parseFloat(c.opacity) < 0.05) continue;
    const r = el.getBoundingClientRect();
    if (r.width < innerWidth * 0.9 || r.height < innerHeight * 0.9 || (el.innerText || '').trim()) continue;
    if (el.closest('[role=dialog],[aria-modal=true]') || el.parentElement.closest('[data-gk-bg]')) continue;
    el.setAttribute('data-gk-bg', String(out.length)); out.push(out.length); }
  if (out.length) { const st = document.createElement('style'); st.id = 'gk-bg-only';
    st.textContent = 'body *{visibility:hidden!important} [data-gk-bg],[data-gk-bg] *{visibility:visible!important}';
    document.head.appendChild(st); }
  return out.length; }"""

TILE_BG_JS = """async (png) => { document.getElementById('gk-bg-only').remove();
  const els = [...document.querySelectorAll('[data-gk-bg]')], first = els[0], c = getComputedStyle(first);
  // canvases and gradients: every other repeat flipped, so edges meet edges and no seam shows; a photo
  // would show upside down, so photos repeat as they are
  const photo = els.some(e => e.querySelector('img,video,picture') || e.matches('img,video') ||
    [e, ...e.querySelectorAll('*')].some(x => /url\\(/.test(getComputedStyle(x).backgroundImage)));
  let tile = png, th = innerHeight;
  if (!photo) { const i = new Image(); i.src = png; await i.decode();
    const cv = document.createElement('canvas'); cv.width = i.width; cv.height = i.height * 2;
    const g = cv.getContext('2d'); g.drawImage(i, 0, 0); g.translate(0, i.height * 2); g.scale(1, -1);
    g.drawImage(i, 0, 0); tile = cv.toDataURL('image/png'); th = innerHeight * 2; }
  const d = document.createElement('div');
  d.style.cssText = 'position:absolute;left:0;top:0;width:100%;pointer-events:none;background:url(' + tile +
    ') repeat-y 0 0 / 100% ' + th + 'px;z-index:' + (c.zIndex === 'auto' ? '0' : c.zIndex) +
    ';height:' + document.documentElement.scrollHeight + 'px';
  first.parentElement.insertBefore(d, first);
  if (getComputedStyle(document.body).position === 'static') document.body.style.position = 'relative';
  for (const e of els) e.style.setProperty('visibility', 'hidden', 'important'); }"""


def replay_html(html: str) -> str:
    """The captured page as it was, its own scripts included, for screenshots in a browser whose every
    request is answered from the database (or refused). Only redirects and consent pop-ups are removed."""
    h = unlazy(html or "")
    h = re.sub(r"<meta[^>]+http-equiv\s*=\s*[\"']?refresh[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<script\b[^>]*?\ssrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>\s*</script\s*>",
               lambda m: "" if TRACKERS.search(m.group(1)) else m.group(0), h, flags=re.I)
    h = re.sub(r"(<head\b[^>]*>)", lambda m: m.group(1) + CONSENT_CSS, h, count=1, flags=re.I) \
        if re.search(r"<head\b", h, re.I) else CONSENT_CSS + h
    return h


HIDDEN_WORDS_JS = """() => { let n = 0;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const t = w.currentNode, s = t.textContent.trim(), e = t.parentElement;
    if (!s || !e || e.closest('script,style,noscript,template,nav,header,[role=menu],[aria-expanded],[aria-hidden=true],[role=dialog]')) continue;
    const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
    for (let x = e; x && x !== document.documentElement; x = x.parentElement) {
      const c = getComputedStyle(x); if (c.position === 'fixed') break;
      if (parseFloat(c.opacity) < 0.05 || c.visibility === 'hidden') { n += s.split(/\\s+/).length; break; } } }
  return n; }"""

WAIT_IMAGES_JS = """() => Promise.race([
  Promise.all([...document.images].map(i => i.complete ? i.decode().catch(() => 0)
    : new Promise(r => { i.onload = i.onerror = r; }))).then(() => document.fonts ? document.fonts.ready : 0),
  new Promise(r => setTimeout(r, 15000))])"""


def _scripts_missing(store: Store, html: str, url: str) -> str | None:
    """Why the page's scripts can't be replayed, or None when they can."""
    srcs = [urljoin(url, htmllib.unescape(a or b)) for a, b in SCRIPT_SRC.findall(html or "")]
    srcs = [u for u in srcs if not TRACKERS.search(u)]
    if not srcs:
        return "the page has no script files"
    missing = [u for u in srcs if not store.asset(u)]
    return f"{len(missing)} of {len(srcs)} script files weren't saved" if missing else None


# the renderer never reaches the internet: every request is answered from the database or refused, and
# what bypasses request routing (preconnects, DNS prefetch, pings, Chrome's own traffic) hits a dead proxy
NO_NET = {"proxy": {"server": "http://127.0.0.1:9"},
          "args": ["--no-pings", "--dns-prefetch-disable", "--disable-background-networking",
                   "--disable-component-update", "--disable-domain-reliability", "--disable-sync",
                   "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"]}
SIZED = re.compile(r"-\d{2,5}x\d{2,5}(?=\.\w+(?:\?|$))")


def asset_or_size(store: Store, url: str, at: str | None) -> dict | None:
    """The saved copy of `url`, or for an image asked for at another size (photo-1280x720.webp) the
    saved original (photo.webp)."""
    a = store.asset(url, at)
    if not a and SIZED.search(url):
        a = store.asset(SIZED.sub("", url), at)
    return a


def render_screens(store: Store, snap: dict, out: Path, limit: int = 40, width: int = 1280,
                   height: int = 800, max_height: int = 15000, max_total: int = 120000,
                   scripts: bool = True) -> dict:
    """PNG of each saved page, rendered from the database with the network blocked: styles, images,
    fonts and (with scripts, when capture saved them) the page's own scripts come from the saved copies
    as they were at the snapshot time, so carousels, logo rows and effects lay out as on the live site.
    A page whose scripts weren't saved, or whose replay breaks, is drawn from the script-free copy."""
    from playwright.sync_api import sync_playwright
    from .render import browser_kw
    (out / "screens").mkdir(parents=True, exist_ok=True)
    shots, parts, modes = {}, {}, {}
    html_pages = [p for p in snap["pages"] if p["sha"] and "html" in (p["content_type"] or "")][:limit]
    if not html_pages:
        return shots
    with sync_playwright() as pw:
        b = pw.chromium.launch(**browser_kw(), **NO_NET)
        at = snap.get("at")

        def from_db(route):
            a = asset_or_size(store, route.request.url, at)
            if a:
                route.fulfill(status=200, body=a["data"], headers={"content-type": a["content_type"] or ""})
            else:
                route.abort()

        def draw(p, raw_html: str, replay: bool):
            # a fresh context per page: replayed scripts can't leak state (storage, timers) into the next
            ctx = b.new_context(viewport={"width": width, "height": height}, service_workers="block")
            try:
                ctx.route("**/*", from_db)
                page = ctx.new_page()
                body = (replay_html(raw_html) if replay else
                        safe_html(raw_html, p["url"], live_assets=True, reveal_script=False)).encode("utf-8")
                # the page is served at its own address (from the database) so relative links resolve
                page.route(p["url"], lambda route: route.fulfill(
                    status=200, body=body, headers={"content-type": "text/html; charset=utf-8"}))
                page.goto(p["url"], wait_until="load", timeout=20000)
                page.unroute(p["url"])
                if replay:
                    page.wait_for_timeout(800)          # let the page's scripts set up carousels and effects
                    page.evaluate(SCROLL_JS)
                    page.wait_for_timeout(1200)         # sections fade out again once back at the top
                    page.evaluate(REVEAL_JS, False)     # anything still faded: shown by a rule scripts can't undo
                    text = page.evaluate("() => (document.body && document.body.innerText || '').length")
                    if text < 0.5 * len(_text(raw_html)):
                        raise RuntimeError("replay lost the page's text")
                else:
                    page.evaluate(REVEAL_JS, True)
                page.evaluate("() => document.querySelectorAll('img').forEach(i => i.decoding = 'sync')")
                page.evaluate(WAIT_IMAGES_JS)           # every image (and font) drawn before the shot
                page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                page.wait_for_timeout(300)
                if page.evaluate(FIXED_BG_JS):          # repeat a window-fixed background down the page
                    import base64
                    page.evaluate("() => scrollTo(0, 0)")
                    png = page.screenshot(animations="disabled")
                    page.evaluate(TILE_BG_JS, "data:image/png;base64," + base64.b64encode(png).decode())
                hidden = page.evaluate(HIDDEN_WORDS_JS)
                if hidden:                              # something faded again meanwhile: once more
                    page.evaluate(REVEAL_JS, not replay)
                    page.wait_for_timeout(200)
                    hidden = page.evaluate(HIDDEN_WORDS_JS)
                missing = page.evaluate(MISSING_IMAGES_JS)
                full = page.evaluate("Math.min(document.documentElement.scrollHeight, %d)" % max_total)
                # very long pages are split into parts of at most max_height each: 0000.png, 0000-2.png, ...
                files, y, part = [], 0, 1
                while y < max(height, full):
                    h = min(max_height, max(height, full) - y)
                    files.append((y, h, part))
                    y, part = y + h, part + 1
                return page, ctx, files, (hidden, missing)
            except Exception:
                ctx.close()
                raise

        for i, p in enumerate(html_pages):
            name = f"screens/{i:04d}.png"
            raw_html = store.body(p["sha"], p["content_type"])
            why = "turned off" if not scripts else _scripts_missing(store, raw_html, p["url"])
            errors = []
            tries = [False] if why else [True, False]
            for replay in tries:
                try:
                    page, ctx, files, (hidden, missing) = draw(p, raw_html, replay)
                except Exception as e:  # noqa: BLE001 - fall back, or skip this page; one bad page shouldn't stop the rest
                    msg = (str(e).splitlines() or [type(e).__name__])[0][:160]
                    errors.append(("with scripts: " if replay else "script-free: ") + msg)
                    why = why or f"replay failed: {msg}"
                    continue
                try:
                    for y, h, part in files:
                        pname = name if part == 1 else name.replace(".png", f"-{part}.png")
                        page.screenshot(path=str(out / pname), full_page=True, animations="disabled",
                                        clip={"x": 0, "y": y, "width": width, "height": h})
                        if part > 1:
                            parts.setdefault(p["key"], [name]).append(pname)
                    shots[p["key"]] = name
                    modes[p["key"]] = {"mode": "scripts" if replay else "static", "hidden_words": hidden, "missing_images": missing,
                                       **({} if replay else {"why_not_scripts": why})}
                    break
                except Exception as e:  # noqa: BLE001
                    parts.pop(p["key"], None)
                    errors.append(("with scripts: " if replay else "script-free: ") + str(e).splitlines()[0][:160])
                finally:
                    ctx.close()
            if p["key"] not in shots:                   # never silently missing: say which page and why
                modes[p["key"]] = {"mode": "failed", "why": "; ".join(errors) or "unknown"}
        b.close()
    if parts:
        (out / "screens" / "parts.json").write_text(json.dumps(parts, indent=1))
    (out / "screens" / "modes.json").write_text(json.dumps(modes, indent=1))
    return shots


# ---- recording what a page loads in a browser ---------------------------------------------------
class _Recorder:
    """One headless browser on its own thread (Playwright's sync API stays on the thread that started
    it). Each captured page is opened in it at 1280px and scrolled through; every file it asks for that
    isn't saved yet is fetched by geokit (same user agent, same politeness) and saved, so a replay later
    has what the page's scripts load (more scripts, data files, the image size the window picks)."""

    def __init__(self):
        import queue
        self.q: "queue.Queue" = queue.Queue()
        self.ok = True
        self.thread: threading.Thread | None = None
        self.lock = threading.Lock()

    def record(self, store: "Store", url: str, html: str, user_agent: str, delay: float = 0.0,
               timeout: float = 180.0) -> int:
        with self.lock:
            if not self.ok:
                return 0
            if not self.thread:
                self.thread = threading.Thread(target=self._run, daemon=True, name="geokit-capture-browser")
                self.thread.start()
        done, box = threading.Event(), [0]
        self.q.put((store, url, html, user_agent, delay, done, box))
        done.wait(timeout)
        return box[0]

    def _run(self):
        try:
            from playwright.sync_api import sync_playwright
            from .render import browser_kw
            pw = sync_playwright().start()
            b = pw.chromium.launch(**browser_kw(), **NO_NET)
        except Exception:  # noqa: BLE001 - no browser here: capture carries on without this step
            self.ok = False
            while True:
                *_, done, _box = self.q.get()
                done.set()
        while True:
            job = self.q.get()
            try:
                job[6][0] = self._one(b, *job[:5])
            except Exception:  # noqa: BLE001
                pass
            finally:
                job[5].set()

    def _one(self, b, store: "Store", url: str, html: str, user_agent: str, delay: float) -> int:
        site, saved, first = host_of(url), [0], [True]
        sess = _session()

        def handle(route):
            req = route.request
            u = req.url.split("#")[0]
            if first[0] and req.resource_type == "document":
                first[0] = False
                return route.fulfill(status=200, body=html.encode("utf-8"),
                                     headers={"content-type": "text/html; charset=utf-8"})
            if (req.method != "GET" or not u.startswith(("http://", "https://")) or TRACKERS.search(u)
                    or req.resource_type in ("document", "media", "websocket", "eventsource")):
                return route.abort()
            a = store.asset(u) if store.has_asset(u) else None
            if not a:
                h = host_of(u)
                _throttle(max(min(delay, 0.25), 0.1) if h == site else 0.1, h)
                try:
                    r = sess.get(u, headers={"User-Agent": user_agent, "Referer": url}, timeout=15, stream=True)
                    raw = r.raw.read(MAX_BODY + 1, decode_content=True)
                    r.close()
                except Exception:  # noqa: BLE001
                    return route.abort()
                if len(raw) > MAX_BODY:
                    return route.abort()
                store.add(url=u, final_url=r.url, status=r.status_code,
                          headers={k.lower(): v for k, v in r.headers.items()}, body=raw,
                          user_agent=user_agent, source="asset")
                saved[0] += 1
                return route.fulfill(status=r.status_code, body=raw,
                                     headers={"content-type": r.headers.get("content-type", "")})
            return route.fulfill(status=200, body=a["data"], headers={"content-type": a["content_type"] or ""})

        ctx = b.new_context(viewport={"width": 1280, "height": 800}, user_agent=user_agent, service_workers="block")
        try:
            ctx.route("**/*", handle)
            page = ctx.new_page()
            busy = [0]
            page.on("request", lambda r: busy.__setitem__(0, busy[0] + 1))
            page.on("requestfinished", lambda r: busy.__setitem__(0, busy[0] - 1))
            page.on("requestfailed", lambda r: busy.__setitem__(0, busy[0] - 1))

            def settle(quiet_ms: int = 1000, most_ms: int = 20000):
                """Until nothing has been loading for a second (pages that poll never settle: give up)."""
                quiet = waited = 0
                while quiet < quiet_ms and waited < most_ms:
                    page.wait_for_timeout(100)
                    waited += 100
                    quiet = quiet + 100 if busy[0] <= 0 else 0
            page.goto(url, wait_until="load", timeout=30000)
            settle()
            # pages that load more as you reach the bottom: scroll, let each batch (and its photos) arrive,
            # and go again until the page stops growing
            for _ in range(15):
                h = page.evaluate("document.documentElement.scrollHeight")
                page.evaluate(SCROLL_DOWN_JS)
                settle()
                if page.evaluate("document.documentElement.scrollHeight") <= h or h > 120000:
                    break
            page.evaluate(WAIT_IMAGES_JS)
            settle()
        finally:
            ctx.close()
        return saved[0]


_recorder: _Recorder | None = None


def recorder() -> _Recorder:
    global _recorder
    with _active_lock:
        if _recorder is None:
            _recorder = _Recorder()
        return _recorder


# ---- turning capture on --------------------------------------------------------------------------
_active: Store | None = None
_active_lock = threading.Lock()


_tls = threading.local()


def _session():
    import requests
    s = getattr(_tls, "s", None)
    if s is None:
        s = _tls.s = requests.Session()
    return s


def start(path: str | Path, assets: bool | None = None) -> Store:
    """Save every fetch from now on (all threads) to the database at `path`; with assets, each page's
    stylesheets, images and fonts too (GEOKIT_CAPTURE_ASSETS=1)."""
    global _active
    if assets is None:
        assets = os.environ.get("GEOKIT_CAPTURE_ASSETS", "") not in ("", "0")
    with _active_lock:
        if _active and _active.path == str(path):
            _active.assets = assets
            return _active
        _active = Store(path, assets=assets)
        return _active


def active() -> Store | None:
    if _active is None and os.environ.get("GEOKIT_CAPTURE_DB"):
        start(os.environ["GEOKIT_CAPTURE_DB"])
    return _active


def stop():
    global _active
    with _active_lock:
        if _active:
            _active.close()
        _active = None
