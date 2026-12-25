"""Live Google data (Search Console, GA4) and the copy tools, against a fake Google."""
import datetime as dt
import json
import os
import threading
import time
import urllib.parse

import pytest
import requests

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from geokit import analytics, brief, cli, google, impact, opportunities, page_score, plan, search_console, topics  # noqa: E402
from tests import google_fake  # noqa: E402
from tests.server import start as site_start  # noqa: E402

END = "2026-11-15"
TODAY = dt.date(2026, 12, 18)


@pytest.fixture(scope="module")
def site():
    srv, url = site_start()
    yield url
    srv.shutdown()


@pytest.fixture()
def fake(site, tmp_path, monkeypatch):
    srv, url, st = google_fake.start(site)
    monkeypatch.setenv("GEOKIT_GOOGLE_API_BASE", url)
    monkeypatch.setenv("GEOKIT_CONFIG_DIR", str(tmp_path / "cfg"))
    for k in ("GOOGLE_APPLICATION_CREDENTIALS", "GEOKIT_GOOGLE_SERVICE_ACCOUNT", "GEOKIT_GSC_SITE", "GEOKIT_GA4_PROPERTY",
              "GEOKIT_GOOGLE_TOKEN", "SERPAPI_KEY", "BRAVE_SEARCH_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path / "no-gcloud"))
    yield {"url": url, "state": st, "site": site, "tmp": tmp_path}
    srv.shutdown()


def _connect(tmp):
    google._write_private(google.token_path(), {"type": "authorized_user", "client_id": "cid", "client_secret": "sec",
                                                "refresh_token": "fake-refresh", "email": "tester@example.com"})


def test_not_connected(fake):
    assert google.credential_source() is None
    with pytest.raises(google.NotConnected):
        google.Client()
    assert google.status()["connected"] is False


def test_login_flow_loopback(fake):
    """The browser lands on the loopback server with ?code=&state=; geokit swaps the code for a refresh token."""
    secret = fake["tmp"] / "client_secret.json"
    secret.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "sec"}}))
    seen = {}

    def browser(url):  # stands in for the user clicking Allow
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        seen.update(q)

        def go():
            time.sleep(0.2)
            requests.get(q["redirect_uri"], params={"code": "good-code", "state": q["state"]}, timeout=5)
        threading.Thread(target=go, daemon=True).start()

    tok = google.login(str(secret), open_browser=False, on_url=browser, timeout=10)
    assert seen["code_challenge_method"] == "S256" and seen["access_type"] == "offline"
    assert "webmasters.readonly" in seen["scope"] and "analytics.readonly" in seen["scope"]
    assert tok["refresh_token"] == "fake-refresh" and tok["email"] == "tester@example.com"
    assert oct(os.stat(google.token_path()).st_mode)[-3:] == "600"
    assert google.credential_source()["method"] == "geokit_login"
    s = google.status()
    assert s["connected"] and s["email"] == "tester@example.com"
    assert google.logout() and google.credential_source() is None


def test_login_manual_paste(fake):
    """--no-browser: the user pastes the address the browser ended on."""
    google.save_client_secret({"installed": {"client_id": "cid", "client_secret": "sec"}})
    holder = {}

    def show(url):
        holder["q"] = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))

    tok = google.login(None, port=0, open_browser=False, on_url=show,
                       manual_input=lambda: f"http://127.0.0.1:1/?code=good-code&state={holder['q']['state']}")
    assert tok["refresh_token"] == "fake-refresh"
    with pytest.raises(google.GoogleError):
        google.login(None, open_browser=False, on_url=show, manual_input=lambda: "http://127.0.0.1:1/?code=good-code&state=wrong")


def test_bad_client_secret(fake):
    with pytest.raises(google.GoogleError):
        google.read_client_secret({"foo": 1})


def test_expired_refresh_token(fake):
    google._write_private(google.token_path(), {"type": "authorized_user", "client_id": "c", "client_secret": "s",
                                                "refresh_token": "revoked"})
    with pytest.raises(google.NotConnected, match="login"):
        google.Client().sites()


def test_retry_and_401_refresh(fake):
    _connect(fake["tmp"])
    c = google.Client(sleep=lambda s: None)
    path = f"/webmasters/v3/sites/{urllib.parse.quote(google_fake.SITE, safe='')}/searchAnalytics/query"
    fake["state"].fail_once.add(path)
    rows = search_console.query(c, google_fake.SITE, "2026-11-01", "2026-11-07", ["page"])
    assert rows and fake["state"].calls.count(("POST", path)) == 2
    c._token = "stale"   # server says 401 -> refresh once and retry
    assert search_console.query(c, google_fake.SITE, "2026-11-01", "2026-11-07")


def test_discovery_and_settings(fake):
    _connect(fake["tmp"])
    c = google.Client()
    assert [s["site"] for s in c.sites()] == ["https://other.test/", google_fake.SITE]
    assert c.properties()[0]["property"] == "123456"
    google.save_settings(site=google_fake.SITE, property="properties/123456")
    assert google.load_settings()["site"] == google_fake.SITE
    assert google.normalise_property("properties/123456") == "123456"


def test_gsc_pull(fake):
    _connect(fake["tmp"])
    snap = search_console.pull(google_fake.SITE, days=28, end=END, inspect_top=4)
    assert snap["start"] == "2026-10-19" and snap["end"] == END and not snap["errors"]
    assert snap["totals"]["clicks"] == sum(p["clicks"] for p in snap["pages"])
    assert len(snap["daily"]) == 28 and snap["previous"]["start"] == "2026-09-21"
    assert snap["branded"]["branded"]["clicks"] + snap["branded"]["non_branded"]["clicks"] == snap["totals"]["clicks"]
    ai = snap["generative_ai"]
    assert ai["totals"]["impressions"] > 0 and ai["totals"]["position"] is None
    assert {r["page"] for r in snap["page_queries"]} == {fake["site"] + p for p in google_fake.PAIRS}
    ins = {i["url"]: i for i in snap["inspections"]}
    assert ins[fake["site"] + "/orphan"]["verdict"] == "NEUTRAL" if fake["site"] + "/orphan" in ins else True
    assert snap["sitemaps"][0]["warnings"] == 1
    # paging: a small rowLimit still returns every row
    rows = search_console.query(google.Client(), google_fake.SITE, snap["start"], END, ["page", "query"], max_rows=5)
    assert len(rows) == 5
    from geokit import gsc
    mined = gsc.analyse(search_console.to_mining_rows(snap), "live", ["acme"])
    assert any(p["text"] == "how to get cited by chatgpt" for p in mined["suggested_prompts"])


def test_ga4_pull(fake):
    _connect(fake["tmp"])
    g = analytics.pull("properties/123456", days=28, end=END)
    assert g["property"] == "123456" and g["live"] and g["ai_sessions"] > 0
    names = [a["assistant"] for a in g["assistants"]]
    assert names[0] == "ChatGPT" and "Perplexity" in names
    assert g["ai_landing_pages"][0]["page"] == "/services"
    assert g["ai_landing_pages"][0]["by_assistant"]["ChatGPT"] > 0
    assert len(g["daily"]) == 28 and g["daily"][0]["date"] == "2026-10-19"
    assert g["previous"]["ai_sessions"] > 0
    assert any(p["page"] == "/services" and p["conversion_rate"] > 0 for p in g["landing_pages"])


def _snap_and_ga(fake):
    _connect(fake["tmp"])
    return search_console.pull(google_fake.SITE, days=28, end=END), analytics.pull("123456", days=28, end=END)


def test_opportunities(fake):
    snap, ga = _snap_and_ga(fake)
    o = opportunities.analyse(snap, ga, ["acme"])
    st = {p["path"]: p for p in o["striking"]}
    assert "/services" in st and st["/services"]["potential_clicks"] > 0
    assert st["/services"]["primary_query"] in {q for q, *_ in google_fake.PAIRS["/services"]}
    assert st["/services"]["potential_conversions"] is not None
    assert all(5 - 0.5 <= q["position"] <= 20 for q in st["/services"]["top_queries"])
    assert "/orphan" not in st      # position 25: outside the band
    assert o["snippet"][0]["path"] == "/" and o["snippet"][0]["queries"][0]["query"] == "technical seo audit"
    assert o["decay"][0]["path"] == "/about" and o["decay"][0]["cause"] == "demand fell"
    assert any(c["query"] == "ai search optimisation agency" for c in o["cannibalisation"])
    assert o["ai_features"] and o["rewrite_first"][0]["reasons"]
    assert all(o["ctr_curve"][i] >= o["ctr_curve"][i + 1] for i in range(1, 20))
    from geokit import issues
    codes = {i["code"] for i in issues.from_run(o, "opportunities")}
    assert {"striking", "snippet", "decay", "cannibal"} <= codes


def test_ctr_curve_calibrates():
    rows = [{"position": 3, "impressions": 1000, "clicks": 300} for _ in range(40)]
    c = opportunities.ctr_curve(rows)
    assert c[3] > opportunities.DEFAULT_CTR[3] and c[2] >= c[3] and c[1] >= c[2]


def test_topic_gap():
    ours = topics.doc("https://a.test/", "<html><title>Boiler repair</title><body><h1>Boiler repair</h1>"
                      "<p>We repair boilers in Leeds quickly and safely.</p></body></html>")
    comp = lambda i: topics.doc(f"https://c{i}.test/", f"""<html><title>Boiler repair guide {i}</title><body><main>
        <h1>Boiler repair</h1><h2>How much does boiler repair cost?</h2><p>Boiler repair cost depends on the fault.
        A gas safe engineer will quote a fixed price. Annual boiler service keeps the warranty valid.</p>
        <h2>Common boiler faults</h2><p>Low pressure, frozen condensate pipe and pilot light issues are common.</p>
        <h3>Is it worth repairing an old boiler?</h3><p>Compare repair cost with a new boiler installation.</p></main></body></html>""")
    g = topics.gap(ours, [comp(i) for i in range(3)], [{"query": "boiler repair cost leeds", "impressions": 100, "position": 8},
                                                         {"query": "boiler repair leeds", "impressions": 50, "position": 4}])
    phrases = [m["phrase"] for m in g["missing_phrases"]]
    assert any("gas safe engineer" in p for p in phrases) and any("condensate" in p for p in phrases)
    assert g["phrase_coverage"] < 0.5
    subs = [s["subtopic"] for s in g["missing_subtopics"]]
    assert any("cost" in s.lower() for s in subs) and any("faults" in s.lower() for s in subs)
    assert g["missing_questions"]
    assert g["uncovered_queries"][0]["query"] == "boiler repair cost leeds" and g["query_coverage"] == 0.5


def test_from_visibility():
    runs = [{"records": [{"prompt": "best geo audit services uk", "answer": {"citations": [
        {"url": "https://rival.test/geo-audit"}, {"url": "https://acme.test/x"}]}},
        {"prompt": "pizza near me", "answer": {"citations": [{"url": "https://pizza.test/"}]}}]}]
    got = topics.from_visibility(runs, "https://acme.test/services", ["geo audit services"])
    assert got == ["https://rival.test/geo-audit"]


def test_brief_and_page_score(fake):
    snap, ga = _snap_and_ga(fake)
    url = fake["site"] + "/services"
    b = brief.build(url, snap, [fake["site"] + "/about", fake["site"] + "/"], ga4=ga)
    t = b["target"]
    assert t["primary_query"] in {q for q, *_ in google_fake.PAIRS["/services"]} and t["potential_clicks"] > 0
    assert 5 <= t["position"] <= 20 and t["secondary"]
    sc = b["page_score"]
    assert 0 <= sc["score"] <= 100 and not sc["not_measured"]
    assert abs(sum(f["points"] for f in sc["fixes"]) - sc["lost_points"]) < 1.5
    assert all(f["fix"] and f["reason"] for f in sc["fixes"])
    assert b["recommendations"]["title"]["draft"] and b["ai_sessions"]["page"] == "/services"
    md = brief.to_markdown(b)
    assert "## Fixes, biggest first" in md and t["primary_query"] in md and "geokit impact" in md
    # without Search Console or competitors: those parts are "not measured", not scored as zero
    bare = brief.build(url, None, None, None, use_serp=False)
    assert {x["part"] for x in bare["page_score"]["not_measured"]} == {"Query fit", "Topic coverage"}


def test_internal_links(fake):
    snap, _ = _snap_and_ga(fake)
    links = brief.internal_links(snap, fake["site"] + "/services", "ai search optimisation agency")
    assert links and links[0]["from"].endswith("/about")


def test_impact_live(fake):
    _connect(fake["tmp"])
    r = impact.run(google_fake.SITE, fake["site"] + "/services", "2026-11-20", 21, "123456", today=TODAY)
    assert r["window"]["before"] == ["2026-10-30", "2026-11-19"] and r["window"]["after"] == ["2026-11-21", "2026-12-11"]
    assert r["verdict"] == "improved" and r["significance"]["clicks_p"] < 0.05
    assert r["after"]["position"] < r["before"]["position"] and r["lift_vs_trend"] > 0
    assert r["query_summary"]["improved"] >= 3 and r["ga4"]["sessions_after"] > r["ga4"]["sessions_before"]
    assert r["ai_features"]["after"]["clicks"] >= r["ai_features"]["before"]["clicks"]
    # a page that didn't change
    flat = impact.run(google_fake.SITE, fake["site"] + "/", "2026-11-20", 21, today=TODAY)
    assert flat["verdict"] == "no clear change"
    early = impact.run(google_fake.SITE, fake["site"] + "/services", "2026-12-14", 28, today=TODAY)
    assert early["verdict"] == "too early"


def test_impact_window_caps():
    w = impact.windows("2026-12-01", 28, dt.date(2026, 12, 18))
    assert w["days"] == 14 and w["after"][1] == "2026-12-15"


def test_plan(fake, tmp_path):
    _connect(fake["tmp"])
    res = plan.run(google_fake.SITE, "123456", 28, 2, ["acme"], None, False, False, None, str(tmp_path / "plan"), end=END)
    assert len(res["briefs"]) == 2 and all(b["score"] is not None for b in res["briefs"])
    assert (tmp_path / "plan" / "brief-1.md").exists() and (tmp_path / "plan" / "opportunities.json").exists()
    saved = json.loads((tmp_path / "plan" / "plan.json").read_text())
    assert saved["kind"] == "rewrite_plan" and "_snapshot" not in saved


def test_cli(fake, tmp_path, capsys):
    _connect(fake["tmp"])
    cli.main(["google", "use", "--site", google_fake.SITE, "--property", "123456"])
    cli.main(["google", "status"])
    assert "Connected via geokit_login" in capsys.readouterr().out
    out = tmp_path / "sc.json"
    cli.main(["gsc-pull", "--end", END, "-o", str(out)])
    assert json.loads(out.read_text())["site"] == google_fake.SITE
    cli.main(["opportunities", str(out), "-o", str(tmp_path / "o.json")])
    assert "Rewrite first" in capsys.readouterr().out
    cli.main(["brief", fake["site"] + "/services", "--snapshot", str(out), "--competitor", fake["site"] + "/about",
              "--no-serp", "-o", str(tmp_path / "b.json")])
    assert (tmp_path / "b.md").exists() and "Page score" in capsys.readouterr().out
    cli.main(["gsc", "--days", "28", "-o", str(tmp_path / "g.json")])
    assert json.loads((tmp_path / "g.json").read_text())["source"].startswith("Search Console API")
    cli.main(["referrals", "-o", str(tmp_path / "r.json")])
    assert json.loads((tmp_path / "r.json").read_text())["live"]


def test_server_google(fake, tmp_path):
    from fastapi.testclient import TestClient
    from geokit import server
    c = TestClient(server.create_app(tmp_path / "data", scheduler_thread=False))
    assert c.get("/api/google/status").json()["connected"] is False
    assert c.post("/api/jobs", json={"kind": "opportunities"}).status_code == 400
    assert c.post("/api/google/client", json={"text": "{}"}).status_code == 400
    assert c.post("/api/google/client", json={"text": json.dumps({"installed": {"client_id": "cid", "client_secret": "sec"}})}).status_code == 200
    r = c.get("/api/google/login", follow_redirects=False, headers={"host": "127.0.0.1:8000"})
    assert r.status_code == 307
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.headers["location"]).query))
    assert q["redirect_uri"] == "http://127.0.0.1:8000/"
    cb = c.get("/", params={"code": "good-code", "state": q["state"]}, follow_redirects=False)
    assert cb.status_code == 303 and cb.headers["location"] == "/search?google=connected"
    assert c.get("/api/google/status").json()["connected"] is True
    sites = c.get("/api/google/sites").json()
    assert sites["properties"][0]["property"] == "123456"
    c.put("/api/google/settings", json={"site": google_fake.SITE, "property": "123456"})
    assert c.post("/api/jobs", json={"kind": "impact", "url": "x"}).status_code == 400
    job = c.post("/api/jobs", json={"kind": "opportunities", "days": 28}).json()
    for _ in range(100):
        j = c.get(f"/api/jobs/{job['id']}").json()
        if j["status"] != "running":
            break
        time.sleep(0.1)
    assert j["status"] == "done", j.get("error")
    kinds = {r["kind"] for r in c.get("/api/runs").json()}
    assert {"search_console", "opportunities", "referrals"} <= kinds
    s = c.get("/api/search").json()
    assert s["search"]["clicks"] and s["opportunities"]["rewrite_first"] and s["ga4"]["live"]
    iss = c.get("/api/issues").json()["issues"]
    assert any(i["module"] == "search" for i in iss)
    job = c.post("/api/jobs", json={"kind": "brief", "url": fake["site"] + "/services",
                                    "competitors": [fake["site"] + "/about"]}).json()
    for _ in range(100):
        j = c.get(f"/api/jobs/{job['id']}").json()
        if j["status"] != "running":
            break
        time.sleep(0.1)
    assert j["status"] == "done", j.get("error")
    assert c.get("/api/search").json()["briefs"][0]["score"] is not None
    assert c.post("/api/google/logout").json()["signed_out"]
