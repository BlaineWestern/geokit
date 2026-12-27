"""Small HTTP helper shared by the tools."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse, urldefrag

import requests

from .bots import BROWSER_UA

DEFAULT_UA = "geokit/0.1 (+technical SEO and GEO audit)"


@dataclass
class Fetched:
    url: str
    final_url: str
    status: int | None
    headers: dict = field(default_factory=dict)
    text: str = ""
    elapsed_ms: int = 0
    redirects: list = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def is_html(self) -> bool:
        return "html" in self.headers.get("content-type", "").lower()


class Http:
    """Thread-safe fetcher. `delay` is the minimum gap in seconds between the starts of any two
    requests, shared across threads, so a concurrent crawl stays as polite as a serial one."""

    def __init__(self, user_agent: str = DEFAULT_UA, timeout: float = 20.0, delay: float = 0.0):
        self.user_agent = user_agent
        self.timeout = timeout
        self.delay = delay
        self._local = threading.local()
        self._lock = threading.Lock()
        self._next_at = 0.0

    @property
    def session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:  # requests.Session is not guaranteed thread-safe: one per thread
            s = requests.Session()
            s.headers.update({"User-Agent": self.user_agent, "Accept-Language": "en-GB,en;q=0.9"})
            self._local.session = s
        return s

    def _wait_turn(self):
        if not self.delay:
            return
        with self._lock:
            now = time.monotonic()
            at = max(now, self._next_at)
            self._next_at = at + self.delay
        if at > now:
            time.sleep(at - now)

    def get(self, url: str, user_agent: str | None = None, allow_redirects: bool = True) -> Fetched:
        headers = {"User-Agent": user_agent} if user_agent else {}
        self._wait_turn()
        start = time.monotonic()
        try:
            r = self.session.get(url, headers=headers, timeout=self.timeout, allow_redirects=allow_redirects)
        except requests.RequestException as e:
            _capture(Fetched(url=url, final_url=url, status=None, error=f"{type(e).__name__}: {e}"),
                     user_agent or self.user_agent)
            return Fetched(url=url, final_url=url, status=None, error=f"{type(e).__name__}: {e}")
        elapsed = int((time.monotonic() - start) * 1000)
        if "charset" not in r.headers.get("content-type", "").lower():
            # With no charset given, requests assumes Latin-1 and garbles ’ and £ on the many pages that are UTF-8.
            try:
                r.content.decode("utf-8")
                r.encoding = "utf-8"
            except UnicodeDecodeError:
                pass
        text = r.text if _is_text(r.headers.get("content-type", "")) else ""
        f = Fetched(
            url=url, final_url=r.url, status=r.status_code,
            headers={k.lower(): v for k, v in r.headers.items()}, text=text, elapsed_ms=elapsed,
            redirects=[(h.status_code, h.url) for h in r.history],
        )
        _capture(f, user_agent or self.user_agent, raw=r.content, delay=self.delay)
        return f

    def browser_get(self, url: str) -> Fetched:
        return self.get(url, user_agent=BROWSER_UA)


def _capture(f: Fetched, user_agent: str, raw: bytes | None = None, delay: float = 0.0):
    """Save the fetch to the capture database, if capture is on. Never breaks a scan."""
    from . import captures
    store = captures.active()
    if store is None:
        return
    try:
        store.record(f, user_agent, raw=raw, delay=delay)
    except Exception:  # noqa: BLE001
        pass


def _is_text(content_type: str) -> bool:
    ct = content_type.lower()
    return any(t in ct for t in ("text/", "html", "xml", "json", "javascript")) or ct == ""


def normalise(url: str, base: str | None = None) -> str:
    if base:
        url = urljoin(base, url)
    url, _ = urldefrag(url)
    if url.startswith(("http://", "https://")) and "/" not in url.split("://", 1)[1]:
        url += "/"                     # https://example.com and https://example.com/ are one address
    return url


def same_site(a: str, b: str) -> bool:
    ha, hb = urlparse(a).hostname or "", urlparse(b).hostname or ""
    strip = lambda h: h[4:] if h.startswith("www.") else h
    return strip(ha) == strip(hb)


def origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"
