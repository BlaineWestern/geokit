"""A fake Google: OAuth token endpoint, Search Console, URL Inspection, GA4 Data and Admin APIs.

Data is generated from one table of (page, query, date) rows so every dimension mix,
filter and scope adds up the way the real API does. Start with start(site_base) where
site_base is the test site's URL, so the pages it reports can really be fetched.
"""
import datetime as dt
import http.server
import json
import re
import threading
import urllib.parse

CHANGED = dt.date(2026, 11, 20)
START = min(dt.date(2026, 9, 1), dt.date.today() - dt.timedelta(days=150))
END = max(dt.date(2026, 12, 31), dt.date.today())
SITE = "sc-domain:acme.test"

# page path -> [(query, position, daily impressions, branded)]
PAIRS = {
    "/services": [("geo audit services", 8.2, 60, False), ("ai search optimisation agency", 11.5, 40, False),
                  ("how to get cited by chatgpt", 14.0, 30, False), ("what is generative engine optimisation", 6.5, 25, False),
                  ("acme search services", 1.4, 10, True)],
    "/about": [("acme search", 1.1, 30, True), ("geo agency london", 9.0, 20, False), ("ai search optimisation agency", 16.0, 12, False)],
    "/": [("acme search", 1.0, 50, True), ("technical seo audit", 3.2, 45, False)],
    "/orphan": [("old landing page", 25.0, 5, False)],
}
CTR = {1: 0.3, 2: 0.16, 3: 0.11, 4: 0.08, 5: 0.06, 6: 0.045, 7: 0.035, 8: 0.028, 9: 0.022, 10: 0.02}


def ctr_at(pos):
    b = round(pos)
    return CTR.get(b, 0.01 if b <= 20 else 0.002)


def build_table(base):
    rows = []
    d = START
    while d <= END:
        for path, qs in PAIRS.items():
            for q, pos, imp, branded in qs:
                p = pos
                if path == "/services" and d > CHANGED:
                    p = max(1.0, pos - 4)   # the rewrite worked
                if path == "/about" and d < dt.date(2026, 11, 1):
                    imp2 = imp * 3            # /about decayed: demand fell
                else:
                    imp2 = imp
                c = imp2 * ctr_at(p)
                if q == "technical seo audit":
                    c = imp2 * 0.01           # top-3 but poor CTR: snippet problem
                rows.append({"page": base + path, "query": q, "date": d.isoformat(), "device": "MOBILE" if len(q) % 2 else "DESKTOP",
                             "country": "gbr", "searchAppearance": "WEB", "branded": branded,
                             "clicks": round(c), "impressions": imp2, "position": p,
                             "ai": q.startswith(("how", "what"))})
        d += dt.timedelta(days=1)
    return rows


def ga_table():
    rows = []
    d = START
    srcs = [("google", "organic", 120), ("chatgpt.com", "referral", 6), ("perplexity.ai", "referral", 3), ("(direct)", "(none)", 40)]
    pages = ["/services", "/about", "/"]
    while d <= END:
        for s, m, n in srcs:
            for i, pg in enumerate(pages):
                sess = max(1, n // (i + 2))
                if pg == "/services" and d > CHANGED and s == "google":
                    sess = int(sess * 1.5)
                rows.append({"date": d.strftime("%Y%m%d"), "sessionSource": s, "sessionMedium": m, "landingPage": pg,
                             "sessions": sess, "totalUsers": int(sess * 0.9), "engagedSessions": int(sess * 0.6),
                             "keyEvents": round(sess * 0.05, 2), "totalRevenue": 0.0})
        d += dt.timedelta(days=1)
    return rows


class State:
    def __init__(self, base):
        self.base = base
        self.table = build_table(base)
        self.ga = ga_table()
        self.calls = []
        self.fail_once = set()   # paths that answer 503 once (retry test)


def gsc_query(st, body):
    s, e = body["startDate"], body["endDate"]
    rows = [r for r in st.table if s <= r["date"] <= e]
    if body.get("scope") == "generativeAi":
        rows = [r for r in rows if r["ai"]]
    for g in body.get("dimensionFilterGroups") or []:
        for f in g["filters"]:
            dim, op, ex = f["dimension"], f.get("operator", "equals"), f["expression"]
            if dim == "brandedClassification":
                rows = [r for r in rows if r["branded"] == (ex == "BRANDED")]
                continue
            if op == "equals":
                rows = [r for r in rows if r[dim] == ex]
            elif op == "contains":
                rows = [r for r in rows if ex in r[dim]]
            elif op == "includingRegex":
                rows = [r for r in rows if re.search(ex, r[dim])]
    dims = body.get("dimensions") or []
    agg = {}
    for r in rows:
        k = tuple(r[d] for d in dims)
        a = agg.setdefault(k, {"clicks": 0, "impressions": 0, "pw": 0.0})
        a["clicks"] += r["clicks"]
        a["impressions"] += r["impressions"]
        a["pw"] += r["position"] * r["impressions"]
    out = []
    for k, a in agg.items():
        row = {"keys": list(k), "clicks": a["clicks"], "impressions": a["impressions"],
               "ctr": a["clicks"] / a["impressions"] if a["impressions"] else 0}
        if body.get("scope") != "generativeAi":
            row["position"] = a["pw"] / a["impressions"] if a["impressions"] else 0
        out.append(row)
    out.sort(key=lambda r: (-r["clicks"], -r["impressions"]))
    if not dims and not out:
        out = []
    start, lim = body.get("startRow", 0), body.get("rowLimit", 1000)
    return {"rows": out[start:start + lim], "responseAggregationType": "byProperty"}


def ga_report(st, body):
    s, e = body["dateRanges"][0]["startDate"].replace("-", ""), body["dateRanges"][0]["endDate"].replace("-", "")
    rows = [r for r in st.ga if s <= r["date"] <= e]
    f = (body.get("dimensionFilter") or {}).get("filter")
    if f:
        sf = f["stringFilter"]
        if sf["matchType"] == "EXACT":
            rows = [r for r in rows if r[f["fieldName"]] == sf["value"]]
        else:
            rows = [r for r in rows if re.search(sf["value"], r[f["fieldName"]], re.I)]
    dims = [d["name"] for d in body["dimensions"]]
    mets = [m["name"] for m in body["metrics"]]
    agg = {}
    for r in rows:
        k = tuple(r[d] for d in dims)
        a = agg.setdefault(k, {m: 0.0 for m in mets})
        for m in mets:
            a[m] += r[m]
    out = [{"dimensionValues": [{"value": v} for v in k], "metricValues": [{"value": str(a[m])} for m in mets]}
           for k, a in sorted(agg.items())]
    off, lim = body.get("offset", 0), body.get("limit", 10000)
    return {"rows": out[off:off + lim], "rowCount": len(out)}


def make_handler(st):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n).decode() if n else ""
            if "json" in (self.headers.get("Content-Type") or ""):
                return json.loads(raw or "{}")
            return dict(urllib.parse.parse_qsl(raw))

        def _authed(self):
            if self.headers.get("Authorization") != "Bearer fake-access":
                self._json(401, {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "bad token"}})
                return False
            return True

        def do_GET(self):
            p = urllib.parse.urlparse(self.path).path
            st.calls.append(("GET", p))
            if p == "/userinfo":
                return self._json(200, {"email": "tester@example.com"})
            if not self._authed():
                return
            if p == "/webmasters/v3/sites":
                return self._json(200, {"siteEntry": [{"siteUrl": SITE, "permissionLevel": "siteOwner"},
                                                      {"siteUrl": "https://other.test/", "permissionLevel": "siteRestrictedUser"}]})
            if p.endswith("/sitemaps"):
                return self._json(200, {"sitemap": [{"path": st.base + "/sitemap.xml", "lastDownloaded": "2026-12-10T00:00:00Z",
                                                     "isPending": False, "errors": "0", "warnings": "1",
                                                     "contents": [{"type": "web", "submitted": "4"}]}]})
            if p == "/admin/v1beta/accountSummaries":
                return self._json(200, {"accountSummaries": [{"displayName": "Acme", "propertySummaries": [
                    {"property": "properties/123456", "displayName": "acme.test GA4"}]}]})
            return self._json(404, {"error": {"message": "not found"}})

        def do_POST(self):
            p = urllib.parse.urlparse(self.path).path
            body = self._body()
            st.calls.append(("POST", p))
            if p == "/token":
                g = body.get("grant_type")
                if g == "authorization_code":
                    if body.get("code") != "good-code" or not body.get("code_verifier"):
                        return self._json(400, {"error": "invalid_grant"})
                    return self._json(200, {"access_token": "fake-access", "expires_in": 3600, "refresh_token": "fake-refresh",
                                            "scope": "https://www.googleapis.com/auth/webmasters.readonly https://www.googleapis.com/auth/analytics.readonly"})
                if g == "refresh_token":
                    if body.get("refresh_token") != "fake-refresh":
                        return self._json(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
                    return self._json(200, {"access_token": "fake-access", "expires_in": 3600})
                return self._json(400, {"error": "unsupported_grant_type"})
            if not self._authed():
                return
            if p in st.fail_once:
                st.fail_once.discard(p)
                return self._json(503, {"error": {"code": 503, "message": "backend error"}})
            if p.endswith("/searchAnalytics/query"):
                return self._json(200, gsc_query(st, body))
            if p == "/v1/urlInspection/index:inspect":
                u = body["inspectionUrl"]
                return self._json(200, {"inspectionResult": {"inspectionResultLink": "https://search.google.com/x",
                                                             "indexStatusResult": {"verdict": "PASS" if "orphan" not in u else "NEUTRAL",
                                                                                   "coverageState": "Submitted and indexed" if "orphan" not in u else "Crawled - currently not indexed",
                                                                                   "googleCanonical": u, "userCanonical": u,
                                                                                   "lastCrawlTime": "2026-12-01T10:00:00Z"}}})
            if re.match(r"^/v1beta/properties/\d+:runReport$", p):
                return self._json(200, ga_report(st, body))
            return self._json(404, {"error": {"message": "not found"}})

    return H


def start(site_base: str):
    st = State(site_base.rstrip("/"))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", st
