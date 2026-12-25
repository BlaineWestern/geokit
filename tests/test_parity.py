"""Agent tests (Magpie-style), prompt strategy, persona content, coverage, briefing, effort/impact."""
import json
import os
from types import SimpleNamespace as NS

import pytest

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from geokit import audit, briefing, coverage, issues, magpie, persona_content, prompts, visibility  # noqa: E402
from tests.agent_server import start as start_agent_site  # noqa: E402
from tests.server import start  # noqa: E402

HERE = os.path.dirname(__file__)
ROOT = os.path.dirname(HERE)
TASKS = [{"goal": "Find the price of a GEO audit", "expect": ["£2,000"]},
         {"goal": "Book a discovery call", "type": "action"},
         {"goal": "Request a quote for my company", "type": "action"}]


@pytest.fixture(scope="module")
def agent_site():
    srv, url = start_agent_site()
    yield url
    srv.shutdown()


def test_explorer_agent(agent_site):
    res = magpie.run(agent_site, TASKS, user_agents=["browser", "Claude-User"])
    by = {(r["user_agent"], r["goal"]): r for r in res["results"]}
    price = by[("browser", TASKS[0]["goal"])]
    assert price["success"] and "£2,000" in price["answer"] and price["answer_url"].endswith("/pricing")
    assert by[("browser", TASKS[1]["goal"])]["success"]
    quote = by[("browser", TASKS[2]["goal"])]
    assert not quote["success"] and "no label" in quote["reason"] and "No submit button" in quote["reason"]
    assert all(not by[("Claude-User", t["goal"])]["success"] for t in TASKS)
    assert "robots.txt disallows Claude-User" in by[("Claude-User", TASKS[0]["goal"])]["reason"]
    checks = {c["check"]: c["status"] for c in res["site_checks"]}
    assert checks["robots.txt lets Claude-User fetch pages"] == "fail"
    assert checks["Links and buttons are real elements"] == "warn"
    assert res["summary"]["by_user_agent"]["browser"]["succeeded"] == 2
    iss = issues.from_run(res, "magpie")
    assert any("Request a quote" in i["title"] for i in iss) and all("effort" in i for i in iss)


class FakeClient:
    """Plays a scripted Claude: open home, follow 'Pricing', finish with the price; or fill the contact form."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        name, inp = self.script.pop(0)
        block = NS(type="tool_use", id=f"t{len(self.calls)}", name=name, input=inp)
        return NS(content=[block], stop_reason="tool_use", usage=NS(input_tokens=100, output_tokens=20))


def test_claude_agent_is_checked_not_trusted(agent_site):
    site = magpie.Site(agent_site)
    c = FakeClient([("open_url", {"url": "/"}), ("follow_link", {"n": 1}),
                    ("finish", {"success": True, "answer": "Our GEO audit costs £2,000", "evidence_url": "/pricing"})])
    r = magpie.claude_agent(site, TASKS[0], client=c)
    assert r["success"] and r["pages"] == 2 and r["usage"]["input_tokens"] == 300
    # tool results go back to the model on the next turn
    assert c.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"
    liar = FakeClient([("open_url", {"url": "/"}), ("finish", {"success": True, "answer": "It costs £99"})])
    assert not magpie.claude_agent(site, TASKS[0], client=liar)["success"]
    form = FakeClient([("open_url", {"url": "/contact"}),
                       ("fill_form", {"n": 0, "values": {"name": "Agent Test", "email": "a@example.com"}}),
                       ("finish", {"success": True, "answer": "Booked"})])
    r = magpie.claude_agent(site, TASKS[1], client=form)
    assert r["success"] and r["steps"][-1]["result"]["would_send"]["method"] == "POST"
    off = FakeClient([("open_url", {"url": "https://evil.example.com/"}), ("finish", {"success": False, "answer": "x"})])
    r = magpie.claude_agent(site, TASKS[0], client=off)
    assert r["pages"] == 0


def _cfg():
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        return visibility.load_config("tests/test_config.yaml")
    finally:
        os.chdir(cwd)


def test_prompt_strategy():
    srv, url = start()
    try:
        pages = list(audit.crawl(url + "/", max_pages=20)["pages"].values())
    finally:
        srv.shutdown()
    cfg = _cfg()
    cfg["personas"] = [{"name": "SEO lead", "context": "I lead SEO at an ecommerce brand."}]
    gsc_res = {"suggested_prompts": [{"text": "how to get cited in chatgpt"}]}
    res = prompts.build(cfg, pages, gsc_res, "light", use_autocomplete=True,
                        suggest=lambda s: [f"{s} for startups", f"{s} uk"], location="Brighton")
    assert res["size"] == 25 and set(res["intent_mix"]) >= {"discovery", "comparison", "problem", "brand"}
    texts = [p["text"] for p in res["prompts"]]
    assert "how to get cited in chatgpt" in texts
    assert any("Rivalco" in t for t in texts)
    assert any(p["sources"] == ["autocomplete"] for p in res["prompts"])
    deep = prompts.build(cfg, pages, gsc_res, "in-depth", location="Brighton")
    assert deep["size"] > res["size"] or deep["size"] == deep["candidates"]
    assert "prompts:" in prompts.to_yaml(res)


def test_persona_content(agent_site):
    cfg = {"brand": {"name": "Acme Search", "domains": ["acmesearch.co.uk"]},
           "personas": [{"name": "Charity lead", "context": "I run digital for a charity with a small budget."}],
           "prompts": [{"text": "how much does a GEO audit cost", "personas": ["Charity lead"]},
                       {"text": "best quantum computing hardware vendors"}]}
    pages = persona_content.fetch_pages(agent_site + "/", max_pages=10)
    res = persona_content.build(cfg, pages)
    rows = {r["prompt"]: r for r in res["rows"]}
    cost = rows["how much does a GEO audit cost"]
    assert cost["page"].endswith("/pricing") and cost["persona"] == "Charity lead"
    assert any("Charity lead" in x for x in cost["recommendations"])
    assert rows["best quantum computing hardware vendors"]["page"] is None
    assert res["summary"]["new_pages_needed"] == 1


def test_coverage(agent_site):
    import http.server, threading  # noqa: E401

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            pages = {
                "/a": '<html><head><title>Best agencies</title><meta property="article:published_time" content="2026-11-02T09:00">'
                      '</head><body>Acme Search is great. <a href="https://www.acmesearch.co.uk/">Acme</a></body></html>',
                "/b": '<html><body>We spoke to Acme Search. <a rel="nofollow" href="https://acmesearch.co.uk/x">site</a></body></html>',
                "/c": "<html><body>Acme gets a mention but no link.</body></html>",
            }
            b = pages.get(self.path, "nope").encode()
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        urls = coverage.read_urls(f"url,notes\n{base}/a,x\n{base}/b,y\n{base}/c\n{base}/missing\n")
        vis = {"records": [{"answer": {"citations": [{"url": f"{base}/a"}, {"url": f"{base}/other"}]}}]}
        res = coverage.run(urls, {"name": "Acme Search", "aliases": ["Acme"], "domains": ["acmesearch.co.uk"]}, [vis])
    finally:
        srv.shutdown()
    s = res["summary"]
    assert s["live"] == 3 and s["errors"] == 1
    assert s["followed_links"] == 1 and s["nofollow_or_sponsored"] == 1 and s["no_link"] == 1
    a = next(i for i in res["items"] if i["url"].endswith("/a"))
    assert a["published"] == "2026-11-02" and a["ai_cites_article"] == 1 and a["ai_cites_publication"] == 2


def _vis_run(rate, created, model="m1", cited=("a.com",)):
    recs = []
    for i in range(10):
        hit = i < rate * 10
        recs.append({"engine": "claude", "prompt": f"p{i % 5}", "answer": {"model": model},
                     "analysis": {"entities": {"Acme": {"mentioned": hit}}, "cited_domains": list(cited)}})
    row = lambda r: {"answers": 10, "entities": [{"name": "Acme", "is_brand": True, "mention_rate": r, "share_of_voice": r},  # noqa: E731
                                                 {"name": "Rival", "is_brand": False, "mention_rate": 0.5, "share_of_voice": 1 - r}]}
    return {"_meta": {"kind": "visibility", "created": created}, "brand": "Acme", "records": recs,
            "summary": {"by_engine": {"all": row(rate), "claude": row(rate)}},
            "cost": {"all": {"answers": 10, "cost_usd": 0.42}}}


def test_briefing():
    runs = [_vis_run(0.2, "2026-12-01T09:00:00"), _vis_run(0.6, "2026-12-08T09:00:00", "m2", ("a.com", "b.org"))]
    b = briefing.build(runs)
    text = b["markdown"]
    assert "Visibility up 40 pts" in text and "b.org" in text and "m1 → m2" in text and "$0.42" in text
    assert briefing.build([])["headline"] == ["No scans yet: run a scan to start the briefing."]


def test_fix_order_prefers_cheap_high_impact():
    cheap = issues._mk("ai_access", "x", "Not met: llms.txt present", "serious")
    costly = issues._mk("audit", "js_dependent", "Content needs JavaScript", "critical", ["u1", "u2"])
    assert cheap["effort"] == "low" and costly["effort"] == "high"
    assert cheap["fix_order"] > costly["fix_order"]


def test_server_new_kinds(tmp_path, agent_site):
    from fastapi.testclient import TestClient
    from geokit.server import create_app
    import time
    import yaml
    app = create_app(tmp_path, scheduler_thread=False)
    c = TestClient(app)
    cfg = {"brand": {"name": "Acme Search", "domains": ["acmesearch.co.uk"]}, "competitors": [],
           "prompts": [{"text": "how much does a GEO audit cost"}], "agent_tasks": TASKS[:2]}
    (tmp_path / "configs" / "acme.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True))
    for body in ({"kind": "magpie", "url": agent_site, "config": "acme.yaml"},
                 {"kind": "persona_content", "url": agent_site, "config": "acme.yaml", "max_pages": 10},
                 {"kind": "prompt_strategy", "url": agent_site, "config": "acme.yaml", "max_pages": 10},
                 {"kind": "briefing"}):
        j = c.post("/api/jobs", json=body).json()
        for _ in range(100):
            st = next(x for x in c.get("/api/jobs").json() if x["id"] == j["id"])
            if st["status"] != "running":
                break
            time.sleep(0.1)
        assert st["status"] == "done", (body["kind"], st)
    kinds = {r["kind"] for r in c.get("/api/runs").json()}
    assert kinds >= {"magpie", "persona_content", "prompt_strategy", "briefing"}
    iss = c.get("/api/issues").json()["issues"]
    assert any(i["module"] == "agents" for i in iss)
    bad = c.post("/api/jobs", json={"kind": "magpie", "url": agent_site, "config": "acme.yaml", "agent": "rm -rf"})
    assert bad.status_code == 400
