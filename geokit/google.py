"""Google sign-in and API client for Search Console and GA4.

Sign in once and every scan can pull fresh data:

    geokit google login --client-secret ~/Downloads/client_secret.json
    geokit google sites            # Search Console sites and GA4 properties you can read
    geokit google status

Three ways to authenticate, tried in this order:

1. A service account key (GEOKIT_GOOGLE_SERVICE_ACCOUNT, or GOOGLE_APPLICATION_CREDENTIALS
   pointing at a service_account JSON). Add the service account's email as a user in
   Search Console and GA4. Needs the `cryptography` package to sign the JWT.
2. geokit's own saved sign-in (`geokit google login`): an OAuth "Desktop app" client from
   your Google Cloud project, a loopback redirect on 127.0.0.1 and PKCE. The refresh token
   is saved to ~/.config/geokit/google-token.json (mode 600) or GEOKIT_GOOGLE_TOKEN.
3. gcloud application-default credentials (`gcloud auth application-default login
   --scopes=...`), read from ~/.config/gcloud/application_default_credentials.json.

Everything is read-only: the scopes are webmasters.readonly and analytics.readonly.
No Google client library is needed; this talks to the REST APIs with requests.

For tests, GEOKIT_GOOGLE_API_BASE points every Google endpoint at one local server.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import http.server
import json
import os
import random
import secrets
import socket
import stat
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "openid",
    "email",
]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
RETRY_STATUS = {429, 500, 502, 503, 504}


class GoogleError(RuntimeError):
    pass


class NotConnected(GoogleError):
    pass


def _base() -> str | None:
    return (os.environ.get("GEOKIT_GOOGLE_API_BASE") or "").rstrip("/") or None


def endpoints() -> dict:
    b = _base()
    if b:
        return {"token": f"{b}/token", "auth": f"{b}/auth", "userinfo": f"{b}/userinfo",
                "gsc": f"{b}/webmasters/v3", "inspect": f"{b}/v1/urlInspection/index:inspect",
                "ga4": f"{b}/v1beta", "admin": f"{b}/admin/v1beta"}
    return {"token": "https://oauth2.googleapis.com/token", "auth": AUTH_URL,
            "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
            "gsc": "https://www.googleapis.com/webmasters/v3",
            "inspect": "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
            "ga4": "https://analyticsdata.googleapis.com/v1beta",
            "admin": "https://analyticsadmin.googleapis.com/v1beta"}


# ---------- where things are stored ----------

def config_dir() -> Path:
    return Path(os.environ.get("GEOKIT_CONFIG_DIR") or Path.home() / ".config" / "geokit")


def token_path() -> Path:
    return Path(os.environ.get("GEOKIT_GOOGLE_TOKEN") or config_dir() / "google-token.json")


def client_secret_path() -> Path:
    return config_dir() / "google-client.json"


def settings_path() -> Path:
    return config_dir() / "google-settings.json"


def _write_private(p: Path, obj: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:  # pragma: no cover - Windows
        pass
    tmp.replace(p)


def _read(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def load_settings() -> dict:
    """Default Search Console site and GA4 property, set with `geokit google use` or the dashboard."""
    s = _read(settings_path()) or {}
    if os.environ.get("GEOKIT_GSC_SITE"):
        s["site"] = os.environ["GEOKIT_GSC_SITE"]
    if os.environ.get("GEOKIT_GA4_PROPERTY"):
        s["property"] = os.environ["GEOKIT_GA4_PROPERTY"]
    return s


def save_settings(**kw) -> dict:
    s = _read(settings_path()) or {}
    for k, v in kw.items():
        if v is None:
            continue
        if v == "":
            s.pop(k, None)
        else:
            s[k] = v
    _write_private(settings_path(), s)
    return s


def normalise_property(p: str | None) -> str | None:
    """'123', 'properties/123' and 'G-…'-less numeric IDs all become '123'."""
    if not p:
        return None
    p = str(p).strip()
    return p.split("/")[-1]


# ---------- client secret ----------

def read_client_secret(path_or_obj) -> dict:
    """Accept the JSON Google Cloud gives you for an OAuth client ('installed' or 'web')."""
    d = path_or_obj if isinstance(path_or_obj, dict) else json.loads(Path(path_or_obj).expanduser().read_text())
    inner = d.get("installed") or d.get("web") or d
    if not inner.get("client_id") or not inner.get("client_secret"):
        raise GoogleError("That file has no client_id and client_secret. Download the JSON for an OAuth client "
                          "of type 'Desktop app' from Google Cloud > APIs & Services > Credentials.")
    return {"client_id": inner["client_id"], "client_secret": inner["client_secret"]}


def save_client_secret(path_or_obj) -> dict:
    c = read_client_secret(path_or_obj)
    _write_private(client_secret_path(), c)
    return c


def stored_client() -> dict | None:
    return _read(client_secret_path())


# ---------- OAuth: installed-app flow with PKCE ----------

def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def auth_url(client_id: str, redirect_uri: str, state: str, challenge: str, login_hint: str | None = None) -> str:
    q = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": " ".join(SCOPES),
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
         "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"}
    if login_hint:
        q["login_hint"] = login_hint
    return endpoints()["auth"] + "?" + urllib.parse.urlencode(q)


def exchange_code(client: dict, code: str, redirect_uri: str, verifier: str) -> dict:
    r = requests.post(endpoints()["token"], data={
        "code": code, "client_id": client["client_id"], "client_secret": client["client_secret"],
        "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier}, timeout=30)
    if r.status_code >= 400:
        raise GoogleError(f"Google refused the sign-in code: {_err(r)}")
    tok = r.json()
    if not tok.get("refresh_token"):
        raise GoogleError("Google sent no refresh token. Remove geokit's access at https://myaccount.google.com/permissions "
                          "and sign in again.")
    saved = {"type": "authorized_user", "client_id": client["client_id"], "client_secret": client["client_secret"],
             "refresh_token": tok["refresh_token"], "scopes": (tok.get("scope") or " ".join(SCOPES)).split(),
             "created": dt.datetime.now().isoformat(timespec="seconds")}
    try:
        info = requests.get(endpoints()["userinfo"], headers={"Authorization": f"Bearer {tok['access_token']}"},
                            timeout=20).json()
        saved["email"] = info.get("email")
    except (requests.RequestException, ValueError, KeyError):
        pass
    _write_private(token_path(), saved)
    return saved


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def login(client_secret: str | dict | None = None, port: int = 0, open_browser: bool = True,
          timeout: float = 300, on_url=print, manual_input=None) -> dict:
    """Run the one-time sign-in. Opens the browser at Google's consent page and catches the
    redirect on http://127.0.0.1:<port>/. With open_browser=False the URL is printed and, if
    the browser can't reach this machine, `manual_input` is asked for the address it landed on."""
    client = save_client_secret(client_secret) if client_secret else stored_client()
    if not client:
        raise GoogleError("Pass --client-secret with the OAuth client JSON from Google Cloud (Desktop app type). "
                          "See docs/google-setup.md.")
    port = port or _free_port()
    redirect = f"http://127.0.0.1:{port}/"
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    url = auth_url(client["client_id"], redirect, state, challenge)
    got: dict = {}
    done = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            got.update(q)
            ok = q.get("state") == state and "code" in q
            body = ("<h2>geokit is connected to Google.</h2><p>You can close this tab.</p>" if ok else
                    f"<h2>Sign-in failed</h2><p>{q.get('error', 'state mismatch')}</p>").encode()
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    srv = http.server.HTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        on_url(url)
        if open_browser:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass
        if manual_input and not done.wait(timeout if open_browser else 0.5):
            landed = manual_input()
            got.update(dict(urllib.parse.parse_qsl(urllib.parse.urlparse(landed.strip()).query)))
        elif not done.wait(timeout):
            raise GoogleError("Timed out waiting for Google sign-in.")
    finally:
        srv.shutdown()
        srv.server_close()
    if got.get("error"):
        raise GoogleError(f"Google sign-in failed: {got['error']}")
    if got.get("state") != state or not got.get("code"):
        raise GoogleError("Sign-in reply didn't match this request (state mismatch). Try again.")
    return exchange_code(client, got["code"], redirect, verifier)


def logout() -> bool:
    tok = _read(token_path())
    if not tok:
        return False
    try:  # best effort: tell Google to drop the grant too
        requests.post("https://oauth2.googleapis.com/revoke", params={"token": tok.get("refresh_token")}, timeout=10) \
            if not _base() else None
    except requests.RequestException:
        pass
    token_path().unlink(missing_ok=True)
    return True


# ---------- credentials ----------

def _service_account_file() -> Path | None:
    for env in ("GEOKIT_GOOGLE_SERVICE_ACCOUNT", "GOOGLE_APPLICATION_CREDENTIALS"):
        p = os.environ.get(env)
        if p and Path(p).expanduser().exists():
            d = _read(Path(p).expanduser()) or {}
            if d.get("type") == "service_account":
                return Path(p).expanduser()
    return None


def _adc_file() -> Path | None:
    p = Path(os.environ.get("CLOUDSDK_CONFIG") or Path.home() / ".config" / "gcloud") / "application_default_credentials.json"
    d = _read(p) or {}
    return p if d.get("type") == "authorized_user" else None


def credential_source() -> dict | None:
    """Which credentials geokit will use, without calling Google."""
    sa = _service_account_file()
    if sa:
        d = _read(sa) or {}
        return {"method": "service_account", "email": d.get("client_email"), "path": str(sa)}
    tok = _read(token_path())
    if tok and tok.get("refresh_token"):
        return {"method": "geokit_login", "email": tok.get("email"), "path": str(token_path()),
                "created": tok.get("created"), "scopes": tok.get("scopes")}
    adc = _adc_file()
    if adc:
        return {"method": "gcloud_adc", "email": None, "path": str(adc)}
    return None


def _jwt_assertion(sa: dict, scopes: list[str]) -> str:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError as e:  # pragma: no cover
        raise GoogleError("Service account keys need the cryptography package: pip install cryptography") from e
    now = int(time.time())
    enc = lambda o: base64.urlsafe_b64encode(json.dumps(o, separators=(",", ":")).encode()).decode().rstrip("=")
    head = enc({"alg": "RS256", "typ": "JWT", "kid": sa.get("private_key_id")})
    claims = enc({"iss": sa["client_email"], "scope": " ".join(scopes), "aud": sa.get("token_uri") or endpoints()["token"],
                  "iat": now, "exp": now + 3600})
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    sig = key.sign(f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{claims}." + base64.urlsafe_b64encode(sig).decode().rstrip("=")


def _err(r) -> str:
    try:
        j = r.json()
        e = j.get("error")
        if isinstance(e, dict):
            return f"HTTP {r.status_code} {e.get('status', '')} {e.get('message', '')}".strip()
        return f"HTTP {r.status_code} {e or ''} {j.get('error_description', '')}".strip()
    except ValueError:
        return f"HTTP {r.status_code} {(r.text or '')[:200]}"


class Client:
    """Authorised JSON calls to Google APIs with token refresh, retries and backoff."""

    def __init__(self, retries: int = 4, sleep=time.sleep, session: requests.Session | None = None):
        self.retries = retries
        self.sleep = sleep
        self.http = session or requests.Session()
        self._token: str | None = None
        self._expires = 0.0
        self._lock = threading.Lock()
        self.source = credential_source()
        if not self.source:
            raise NotConnected("Google isn't connected. Run `geokit google login --client-secret <file>` once "
                               "(see docs/google-setup.md), or upload CSV exports instead.")
        self.calls = 0

    def _refresh(self):
        src = self.source
        if src["method"] == "service_account":
            sa = _read(Path(src["path"]))
            r = requests.post(sa.get("token_uri") if not _base() else endpoints()["token"], data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": _jwt_assertion(sa, SCOPES[:2])}, timeout=30)
        else:
            d = _read(Path(src["path"]))
            r = requests.post(endpoints()["token"], data={
                "grant_type": "refresh_token", "refresh_token": d["refresh_token"],
                "client_id": d["client_id"], "client_secret": d["client_secret"]}, timeout=30)
        if r.status_code >= 400:
            hint = ""
            if "invalid_grant" in (r.text or ""):
                hint = (" The saved sign-in has expired or was revoked. Run `geokit google login` again. If this keeps "
                        "happening every 7 days, your OAuth consent screen is in Testing: set it to In production.")
            raise NotConnected(f"Couldn't refresh the Google token: {_err(r)}.{hint}")
        j = r.json()
        self._token = j["access_token"]
        self._expires = time.time() + int(j.get("expires_in", 3600)) - 60

    def token(self) -> str:
        with self._lock:
            if not self._token or time.time() >= self._expires:
                self._refresh()
            return self._token

    def call(self, method: str, url: str, body: dict | None = None, params: dict | None = None, label: str = "Google") -> dict:
        last = ""
        refreshed = False
        for attempt in range(1, self.retries + 2):
            self.calls += 1
            try:
                r = self.http.request(method, url, json=body, params=params, timeout=120,
                                      headers={"Authorization": f"Bearer {self.token()}"})
            except requests.RequestException as e:
                last, wait = f"{type(e).__name__}: {e}", None
            else:
                if r.status_code < 400:
                    return r.json() if r.content else {}
                last = _err(r)
                if r.status_code == 401 and not refreshed:
                    refreshed = True
                    self._token = None
                    continue
                if r.status_code == 403:
                    raise GoogleError(f"{label}: {last}. Check this Google account can see that property, and that the "
                                      "API is enabled in your Google Cloud project.")
                if r.status_code not in RETRY_STATUS:
                    raise GoogleError(f"{label}: {last}")
                ra = r.headers.get("Retry-After")
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else None
            if attempt > self.retries:
                break
            self.sleep(min(wait if wait is not None else min(60.0, 2 ** (attempt - 1)) * (0.5 + random.random() / 2), 120))
        raise GoogleError(f"{label}: gave up after {self.retries + 1} attempts ({last})")

    # ---- discovery ----
    def sites(self) -> list[dict]:
        d = self.call("GET", f"{endpoints()['gsc']}/sites", label="Search Console sites")
        return sorted(({"site": s["siteUrl"], "permission": s.get("permissionLevel")} for s in d.get("siteEntry", [])),
                      key=lambda s: s["site"])

    def properties(self) -> list[dict]:
        out, token = [], None
        while True:
            d = self.call("GET", f"{endpoints()['admin']}/accountSummaries",
                          params={"pageSize": 200, **({"pageToken": token} if token else {})}, label="GA4 accounts")
            for a in d.get("accountSummaries", []):
                for p in a.get("propertySummaries", []):
                    out.append({"property": normalise_property(p["property"]), "name": p.get("displayName"),
                                "account": a.get("displayName")})
            token = d.get("nextPageToken")
            if not token:
                return out


def status() -> dict:
    """Connection state for the CLI and dashboard. Calls Google only to confirm the token works."""
    src = credential_source()
    s = load_settings()
    out = {"connected": False, "method": None, "email": None, "site": s.get("site"), "property": s.get("property"),
           "client_saved": bool(stored_client()), "token_path": str(token_path())}
    if not src:
        return out
    out.update(method=src["method"], email=src.get("email"))
    try:
        Client(retries=1).token()
        out["connected"] = True
    except GoogleError as e:
        out["error"] = str(e)
    except requests.RequestException as e:
        out["error"] = f"Couldn't reach Google: {type(e).__name__}"
    return out


# ---------- dates ----------

def date_range(days: int = 28, end: str | None = None, lag: int = 3) -> tuple[str, str]:
    """Search Console data settles after about 2-3 days, so the default window ends 3 days ago."""
    e = dt.date.fromisoformat(end) if end else dt.date.today() - dt.timedelta(days=lag)
    return (e - dt.timedelta(days=days - 1)).isoformat(), e.isoformat()


def previous_range(start: str, end: str) -> tuple[str, str]:
    s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    n = (e - s).days + 1
    return (s - dt.timedelta(days=n)).isoformat(), (s - dt.timedelta(days=1)).isoformat()
