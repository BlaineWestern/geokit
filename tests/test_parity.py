"""Agent tests (Magpie-style), prompt strategy, persona content, coverage, briefing, effort/impact."""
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


def _serve(pages, status=None):
    import http.server, threading  # noqa: E401
    status = status or {}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = self.path.rstrip("/") or "/"
            b = pages.get(path, "nope").encode()
            self.send_response(status.get(path, 200 if path in pages else 404))
            self.send_header("Content-Type", "text/plain" if path.endswith(".txt") else
                             "application/xml" if path.endswith(".xml") else "text/html")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_explorer_live_bugs():
    pages = {
        "/": '<html><head><title>Studio</title></head><body><h1>We build websites</h1>'
             '<a href="/about">About us</a> <a href="/work/">Our work</a> <a href="/work#top">Work again</a></body></html>',
        "/about": '<html><head><title>About</title></head><body><h1>Our team</h1><p>The studio is run by its founder, '
                  'Sam, with a small team.</p><a href="mailto:hello@studio.test">Email us</a></body></html>',
        "/work": "<html><head><title>Work</title></head><body><h1>Projects</h1><p>Case study: a charity website.</p></body></html>",
    }
    srv, url = _serve(pages)
    try:
        res = magpie.run(url, [{"goal": "Find who runs the studio"}, {"goal": "Find a case study or past project"},
                               {"goal": "Find how to contact the studio", "type": "action"},
                               {"goal": "Find the price of a website"}])
    finally:
        srv.shutdown()
    r = {x["goal"]: x for x in res["results"]}
    assert r["Find who runs the studio"]["success"] and r["Find who runs the studio"]["answer_url"].endswith("/about")
    assert r["Find a case study or past project"]["success"]
    c = r["Find how to contact the studio"]
    assert c["success"] and "hello@studio.test" in c["answer"]
    assert not r["Find the price of a website"]["success"]
    # /work/ and /work#top are one page: never opened twice
    opened = [magpie.page_key(s["url"]) for x in res["results"] for s in x["steps"] if s["action"] == "open"]
    for x in res["results"]:
        keys = [magpie.page_key(s["url"]) for s in x["steps"] if s["action"] == "open"]
        assert len(keys) == len(set(keys)), keys
    assert opened
    assert any("Very little text" in n for x in res["results"] for n in x["notes"])
    assert not any("JavaScript" in b for x in res["results"] for b in x["blockers"])


def test_home_page_error_is_reported_as_error():
    srv, url = _serve({"/": "<html><body>Application error</body></html>"}, {"/": 500})
    try:
        res = magpie.run(url, [{"goal": "Find the services"}])
    finally:
        srv.shutdown()
    checks = {c["check"]: c for c in res["site_checks"]}
    assert checks["Home page loads"]["status"] == "fail" and "500" in checks["Home page loads"]["detail"]
    assert "Main content readable without JavaScript" not in checks
    assert "server failed" in res["results"][0]["blockers"][0]


def test_prompt_topics_skip_page_furniture():
    from geokit import prompts as pm
    pages = [{"signals": {"title": f"Case {i} | Acme", "h1": [f"Charity website {i}"],
                          "headings": [(2, "Related work"), (2, "Sectors"), (2, "Frequently asked questions")]}}
             for i in range(6)] + [{"signals": {"title": "Accessible web design | Acme", "h1": ["Accessible web design"],
                                                "headings": [(2, "Latest news")]}}]
    topics, _ = pm.site_signals(pages, ["Acme"])
    names = [t for t, _ in topics]
    assert "accessible web design" in names
    assert not {"related work", "sectors", "frequently asked questions", "latest news"} & set(names)
    assert pm.on_topic("accessible web design checklist", "accessible web design")
    assert not pm.on_topic("related works ao3", "accessible web design")
    res = pm.build({"brand": {"name": "Acme"}, "topics": ["sanity cms websites"]}, pages, None, "light",
                   use_autocomplete=True, suggest=lambda s: [f"{s} uk", "best buy frequently asked questions"])
    assert not any("best buy" in p["text"] for p in res["prompts"])
    assert any("sanity cms websites" in p["text"] for p in res["prompts"])
    thin = pm.build({"brand": {"name": "Acme"}}, [], None, "light")
    assert thin["size"] < 25 and thin["warnings"]


def test_audit_server_errors_and_duplicate_addresses():
    from geokit import ai_access, checklist
    sm = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
          "<url><loc>{u}/</loc></url><url><loc>{u}/a</loc></url></urlset>")
    pages = {"/a": "<html><head><title>A page</title></head><body><a href='/a/'>again</a> <a href='/'>home</a> "
                   + "words " * 300 + "</body></html>",
             "/": "<html><body>Application error</body></html>",
             "/robots.txt": "User-agent: *\nAllow: /\nSitemap: /sitemap.xml"}
    srv, url = _serve(pages, {"/": 500})
    pages["/sitemap.xml"] = sm.format(u=url)
    pages["/robots.txt"] = f"User-agent: *\nAllow: /\nSitemap: {url}/sitemap.xml"
    try:
        a = audit.run(url + "/a", max_pages=10)
        acc = ai_access.run(url + "/", check_common_crawl=False)
        ch = checklist.run(url + "/", "Acme", max_pages=10, delay=0)
    finally:
        srv.shutdown()
    codes = {i["code"] for i in a["issues"]}
    assert "sitemap_broken" in codes and "host_variant" in codes
    assert "dup_title" not in codes and "title_duplicate" not in codes
    assert "HTTP 500" in acc["recommendations"][0]
    assert not any("Server-render" in r for r in acc["recommendations"])
    sm_item = next(i for i in ch["checklist"] if i["check"].startswith("Sitemap holds"))
    assert sm_item["status"] == "fail"


def test_persona_content_brand_name_is_not_an_answer():
    cfg = {"brand": {"name": "Contiguous Studio", "domains": ["contiguous.studio"]},
           "prompts": ["how much does Contiguous Studio charge", "who owns Contiguous Studio"]}
    pages = [{"url": "https://contiguous.studio/work", "title": "Work | Contiguous Studio", "headings": ["Selected work"],
              "text": "Contiguous Studio. Selected work for charities and cultural organisations.", "signals": {}}]
    res = persona_content.build(cfg, pages)
    assert all(r["score"] <= 25 for r in res["rows"])
    assert res["summary"]["new_pages_needed"] == 2


def test_price_needs_an_amount_and_whole_words():
    assert magpie.alternatives("Find the price or cost of a GEO audit") == [
        "Find the price of a GEO audit", "Find the cost of a GEO audit"]
    pages = {
        "/": '<html><head><title>Agency</title></head><body><a href="/geo">GEO audit strategy</a> '
             '<a href="/contact">Contact</a></body></html>',
        "/geo": "<html><head><title>GEO audit</title></head><body><h1>Generative engine optimisation strategy</h1>"
                "<p>Our GEO audit strategy accelerates growth.</p></body></html>",
        "/labs/magpie": "<html><head><title>Magpie | Labs</title></head><body><h1>What is Magpie?</h1>"
                        "<p>Magpie tests AI agents on your site.</p></body></html>",
        "/robots.txt": "User-agent: *\nAllow: /",
    }
    srv, url = _serve(pages)
    pages["/sitemap.xml"] = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                             f"<url><loc>{url}/labs/magpie</loc></url></urlset>")
    try:
        res = magpie.run(url, [{"goal": "Find the price or cost of a GEO audit"}, {"goal": "Find what Magpie is"}],
                         max_steps=10)
        pages["/geo"] = pages["/geo"].replace("growth.", "growth. Audits start at £4,500.")
        priced = magpie.run(url, [{"goal": "Find the price or cost of a GEO audit"}])
    finally:
        srv.shutdown()
    r = {x["goal"]: x for x in res["results"]}
    assert not r["Find the price or cost of a GEO audit"]["success"]
    assert r["Find what Magpie is"]["success"] and r["Find what Magpie is"]["answer_url"].endswith("/labs/magpie")
    assert priced["results"][0]["success"] and priced["results"][0]["answer_url"].endswith("/geo")


def test_topics_from_service_pages_not_blog_headings():
    from geokit import prompts as pm
    pages = [
        {"url": "https://x.co/", "signals": {"title": "Acme | Search agency", "h1": ["Search agency"],
                                            "headings": [(2, "Digital PR"), (2, "What we do")]}},
        {"url": "https://x.co/services/technical-seo", "signals": {"title": "Technical SEO | Acme", "h1": ["Technical SEO"],
                                                                  "headings": [(2, "Log file analysis")]}},
        {"url": "https://x.co/blog/what-we-do-in-the-shadows", "signals": {
            "title": "Max performance tips | Acme", "h1": ["Max performance"],
            "headings": [(2, "Conclusion"), (2, "What you'll learn"), (2, "Is GEO replacing SEO?")]}},
    ]
    topics, questions = pm.site_signals(pages, ["Acme"])
    names = {t for t, _ in topics}
    assert {"search agency", "technical seo", "digital pr", "log file analysis"} <= names
    assert not names & {"max performance", "conclusion", "what you'll learn", "what we do"}
    assert "Is GEO replacing SEO?" in questions
    texts = [t for t, _ in pm.templates("accessible websites for charities", "Acme", [], None)]
    assert "how much do accessible websites for charities cost" in texts
    assert not any("what is accessible websites" in t for t in texts)
    assert "how do I choose an accessibility audit provider" in [t for t, _ in pm.templates("accessibility audit", "A", [], None)]


def test_who_runs_needs_a_role_and_word_passes_are_likely():
    pages = {"/": "<html><head><title>Studio</title></head><body><h1>Our team</h1><p>A small team building websites."
                  ' <a href="mailto:hello@studio.test">hello</a></p><a href="/work">Work</a></body></html>',
             "/work": "<html><head><title>Work</title></head><body><h1>Projects</h1><p>Forest planner.</p></body></html>"}
    srv, url = _serve(pages)
    try:
        res = magpie.run(url, [{"goal": "Find who runs the studio"}, {"goal": "Find a case study or past project"},
                               {"goal": "Contact the studio", "type": "action"}])
    finally:
        srv.shutdown()
    r = {x["goal"]: x for x in res["results"]}
    assert not r["Find who runs the studio"]["success"]          # "team" alone names nobody
    case = r["Find a case study or past project"]
    assert case["success"] and not case["verified"] and case["answer_url"].endswith("/work")
    assert r["Contact the studio"]["verified"]
    assert res["summary"]["succeeded"] == 1 and res["summary"]["likely"] == 1


def test_root_url_with_and_without_slash_is_one_address():
    from geokit.http import normalise
    assert normalise("https://www.example.com") == normalise("https://www.example.com/") == "https://www.example.com/"


def test_round4_topics_suggestions_and_routes():
    from geokit import prompts as pm
    pages = [{"url": "https://x.co/", "signals": {"title": "Acme", "h1": [], "headings": [(2, "AI at Acme")]}}]
    pages += [{"url": f"https://x.co/services/{s.replace(' ', '-')}", "signals": {"title": f"{s} | Acme", "h1": [s], "headings": []}}
              for s in ["seo", "digital pr", "paid media", "automotive marketing", "content strategy", "link building",
                        "web analytics", "conversion rate optimisation", "brand strategy", "social media"]]
    pages += [{"url": "https://x.co/work/puregym", "signals": {"title": "AI overview race for PureGym | Acme", "h1": [], "headings": []}}]
    topics, _ = pm.site_signals(pages, ["Acme"])
    names = [t for t, _ in topics]
    assert names[:4] == ["seo", "digital pr", "paid media", "automotive marketing"]   # crawl order, not a-z
    assert "ai" not in names and not any("puregym" in t for t in names)
    for bad in ["automotive marketing jobs near me", "advanced seo training in nepal", "seo meaning in hindi"]:
        assert not pm.on_topic(bad, bad.split(" jobs")[0].split(" in ")[0].split(" meaning")[0])
    assert pm.on_topic("seo agency in brighton", "seo agency", "Brighton")
    res = pm.build({"brand": {"name": "Acme"}, "competitors": [{"name": "B"}]}, pages, None, "light")
    from collections import Counter
    assert max(Counter(p["topic"] for p in res["prompts"] if p["topic"]).values()) <= 3

    site = {"/": '<html><head><title>Agency</title></head><body>' + "".join(
        f'<a href="/services/s{i}">Service {i}</a>' for i in range(8)) + '<a href="/ai/labs">Our labs</a></body></html>',
        "/ai/labs": '<html><head><title>Labs</title></head><body><a href="/ai/labs/magpie">Our agent tester</a></body></html>',
        "/ai/labs/magpie": "<html><head><title>Magpie</title></head><body><h1>What is Magpie?</h1><p>An agent tester.</p></body></html>"}
    site.update({f"/services/s{i}": f"<html><head><title>Service {i}</title></head><body>Text {i}</body></html>" for i in range(8)})
    srv, url = _serve(site)
    try:
        r = magpie.run(url, [{"goal": "Find what Magpie is"}], max_steps=6)["results"][0]
    finally:
        srv.shutdown()
    assert r["success"] and r["answer_url"].endswith("/ai/labs/magpie"), [s["url"] for s in r["steps"]]


def test_round5_crawl_order_topics_and_names():
    from geokit import prompts as pm
    from geokit.page import parse
    sig = parse("https://x.co/", '<a href="/services/">Services</a><a href="/about/">About</a><a href="/ai/">AI</a>')
    assert sig.internal_links == ["https://x.co/services/", "https://x.co/about/", "https://x.co/ai/"]
    pages = [{"url": "https://x.co/sustainability", "signals": {"title": "Putting people and the planet first", "h1": [], "headings": []}},
             {"url": "https://x.co/about/awards", "signals": {"title": "Awards and accolades", "h1": [], "headings": []}},
             {"url": "https://x.co/services/digital-pr", "signals": {"title": "Digital PR services", "h1": ["Digital PR"], "headings": []}},
             {"url": "https://x.co/blog/old", "signals": {"title": "Old post", "date_published": "2015-01-01",
                                                         "h1": [], "headings": [(2, "What is an Internal Promotion?")]}}]
    topics, qs, strength, aq = pm.site_signals(pages, ["X"], with_strength=True)
    assert [t for t, _ in topics] == ["digital pr"]
    assert not aq
    calls = []
    res = pm.build({"brand": {"name": "X"}}, pages, None, "light", use_autocomplete=True,
                   suggest=lambda s: calls.append(s) or [f"{s} agency uk", "best digital pr player for windows"])
    assert all(len(c.split()) >= 2 for c in calls)
    assert not any("player" in p["text"] for p in res["prompts"])
    assert res["warnings"][0].startswith("Topics were guessed")


def test_crawl_reaches_menu_before_sitemap():
    links = "".join(f'<a href="/s{i}">s{i}</a>' for i in range(3))
    pages = {"/": f"<html><body>{links}</body></html>", "/robots.txt": "User-agent: *\nAllow: /"}
    pages.update({f"/s{i}": "<html><body>x</body></html>" for i in range(3)})
    pages.update({f"/old{i}": "<html><body>x</body></html>" for i in range(20)})
    srv, url = _serve(pages)
    pages["/sitemap.xml"] = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                             + "".join(f"<url><loc>{url}/old{i}</loc></url>" for i in range(20)) + "</urlset>")
    try:
        cr = audit.crawl(url + "/", max_pages=4)
    finally:
        srv.shutdown()
    assert sorted(cr["pages"]) == sorted([url + "/"] + [f"{url}/s{i}" for i in range(3)])


def test_named_thing_in_body_is_likely():
    pages = {"/": '<html><head><title>Agency</title></head><body><a href="/labs">Labs</a></body></html>',
             "/labs": "<html><head><title>Labs</title></head><body><h1>Our experiments</h1><p>Magpie sends AI agents "
                      "to your site.</p></body></html>"}
    srv, url = _serve(pages)
    try:
        r = magpie.run(url, [{"goal": "Find what Magpie is"}, {"goal": "Find which services Labs offers"}])["results"]
    finally:
        srv.shutdown()
    assert r[0]["success"] and not r[0]["verified"] and r[0]["answer_url"].endswith("/labs")


def test_round6_weak_topics_are_suggestions_only():
    from geokit import prompts as pm
    home_only = [{"url": "https://contiguous.studio/", "signals": {
        "title": "Contiguous: making complexity legible", "h1": [], "headings": [(2, "Start a conversation")]}}]
    cfg = {"brand": {"name": "Contiguous Studio", "domains": ["contiguous.studio"]}}
    res = pm.build(cfg, home_only, None, "light")
    assert all(p["intent"] == "brand" or p["sources"] != ["template"] or not p["topic"] for p in res["prompts"])
    assert not any("start a conversation" in p["text"] or "complexity" in p["text"] for p in res["prompts"])
    sug = {s["topic"]: s for s in res["suggested_topics"]}
    assert "making complexity legible" in sug and sug["start a conversation"]["why"] == "home page heading"
    assert not any("contiguous" in t for t in sug)
    pages = [{"url": f"https://x.co/services/{u}", "signals": {"title": f"{t} | X", "h1": [t], "headings": []}}
             for u, t in [("a", "Strategy & insights"), ("b", "Strategy & insight"), ("c", "Content services"), ("d", "Content")]]
    names = [t for t, _ in pm.site_signals(pages, ["X"])[0]]
    assert names == ["strategy & insight", "content services"] or names == ["strategy & insights", "content services"], names
    res = pm.build({"brand": {"name": "X"}}, pages, None, "light")
    assert not any(p["topic"] == "content" for p in res["prompts"])
    for bad in ["digital pr agency india", "analytics services llc", "strategy & insights associate consultant"]:
        assert not pm.on_topic(bad, bad.split(" ")[0])


def test_topics_endpoint(tmp_path):
    from fastapi.testclient import TestClient
    from geokit.server import create_app
    import yaml
    c = TestClient(create_app(tmp_path, scheduler_thread=False))
    (tmp_path / "configs" / "x.yaml").write_text(yaml.safe_dump({"brand": {"name": "X"}, "prompts": []}))
    assert c.post("/api/configs/x.yaml/topics", json={"topics": ["Digital PR", "digital pr", " SEO "]}).json() == {
        "topics": ["digital pr", "seo"]}
    assert c.get("/api/configs/x.yaml/parsed").json()["topics"] == ["digital pr", "seo"]


def test_round7_template_headings_and_saved_topics():
    from geokit import prompts as pm
    pages = [{"url": f"https://x.co/services/{u}", "signals": {"title": f"{t} | X", "h1": [t],
              "headings": [(2, "Tech stack"), (2, f"Why {t}")]}} for u, t in
             [("a", "Digital PR"), ("b", "SEO services"), ("c", "Paid media"), ("d", "Content marketing")]]
    names = [t for t, _ in pm.site_signals(pages, ["X"])[0]]
    assert "tech stack" not in names and "digital pr" in names
    res = pm.build({"brand": {"name": "X"}, "topics": ["seo audits"]}, pages, None, "light")
    assert res["saved_topics"] == ["seo audits"] and res["suggested_topics"]
    assert any("an seo audits provider" in p["text"] or "an seo" in p["text"] for p in res["prompts"]) or \
        not any(" a seo" in p["text"] for p in res["prompts"])


def test_round8_project_issues_autocomplete_briefing(tmp_path):
    from geokit import prompts as pm, insights
    assert not pm.on_topic("best content streaming services", "content services")
    assert pm.on_topic("content services agency uk", "content services")
    assert pm.on_topic("best digital pr agencies", "digital pr")
    ok = insights.project_filter({"brand": {"name": "Acme", "domains": ["acme.co"]}})
    assert ok({"target": "https://www.acme.co/"}) and ok({"target": "Acme"}) and not ok({"target": "https://other.org/"})
