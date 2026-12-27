"""Objectives: reading them from a config, judging each test on saved scans, and testing them."""
import json
import time

import pytest
import yaml

from geokit import insights, objectives, visibility
from tests.test_parity import _serve

ENTS = ["Acme", "Rivalco"]


def _answer(text, tags=("geo",), prompt="best agency", cited=(), engine="claude"):
    low = text.lower()
    return {"engine": engine, "run": 0, "prompt": prompt, "tags": list(tags), "answer": {"text": text, "error": None, "citations": []},
            "analysis": {"entities": {n: {"mentioned": n.lower() in low, "cited": n in cited, "position": 1} for n in ENTS}}}


def _vis(records):
    return {"brand": "Acme", "records": records, "entities": [{"name": "Acme", "is_brand": True}, {"name": "Rivalco", "is_brand": False}],
            "summary": {"by_engine": {}}}


@pytest.fixture()
def store(tmp_path):
    n = [0]

    def save(kind, d, rid=None):
        if rid is None:
            n[0] += 1
            rid = f"202612{n[0]:02d}-000000-{kind}-abc"
        (tmp_path / f"{rid}.json").write_text(json.dumps({**d, "_meta": {"id": rid, "kind": kind, "created": f"2026-12-{n[0]:02d}T09:00:00"}}))
        return rid
    return insights.Runs(tmp_path), save


def _cfg(*tests, **extra):
    return {"brand": {"name": "Acme", "domains": ["acme.test"]}, "competitors": [{"name": "Rivalco"}], "prompts": [{"text": "best agency", "tags": ["geo"]}],
            "objectives": [{"name": "It works", "tests": list(tests)}], **extra}


def _one(cfg, runs, **kw):
    return objectives.evaluate(cfg, runs, **kw)["objectives"][0]["tests"][0]


# ---- the config

def test_a_mistake_in_one_objective_is_reported_and_keeps_the_rest():
    rows, problems = objectives.clean([
        "People trust us", {"name": "Good", "tests": [{"type": "mentioned"}, {"type": "mentioned", "min": 400}, {"type": "nope"}]},
        {"tests": []}, {"name": "Good"}, 7, {"name": "Page", "tests": [{"type": "page", "url": "javascript:alert(1)", "says": "x"}, {"type": "page", "url": "https://a.test/"}]},
        {"name": "Rival", "tests": [{"type": "beats", "competitor": "Nobody"}]}], _cfg())
    assert [r["name"] for r in rows] == ["People trust us", "Good", "Good", "Page", "Rival"]
    assert rows[1]["tests"] == [{"type": "mentioned", "min": 50}] and rows[1]["area"] == "web"
    assert len({r["id"] for r in rows}) == 5
    assert len(problems) == 7 and any("between 1 and 100" in p for p in problems) and any("competitors list" in p for p in problems)


def test_tasks_only_an_objective_names_are_still_run():
    cfg = _cfg({"type": "task", "goal": "Contact Acme", "action": True}, {"type": "task", "goal": "find the price"},
               agent_tasks=["Find the price"])
    assert objectives.agent_tasks(cfg) == [{"goal": "Find the price"}, {"goal": "Contact Acme", "type": "action"}]


def test_suggestions_are_valid_and_drop_what_you_already_have():
    cfg = {**_cfg(), "facts": ["x"], "objectives": [{"name": "AI gets our facts right"}]}
    names = [o["name"] for o in objectives.suggest(cfg)]
    assert "AI gets our facts right" not in names and "Acme comes up more than Rivalco" in names
    assert objectives.clean(objectives.suggest(cfg), cfg)[1] == []


# ---- judging

def test_no_scan_is_not_a_pass_or_a_fail(store):
    d = objectives.evaluate(_cfg({"type": "mentioned"}, {"type": "accurate"}, {"type": "task", "goal": "x"}), store[0])
    assert d["objectives"][0]["status"] == "untested" and d["summary"]["met"] == 0 and d["summary"]["not_met"] == 0


def test_ai_answer_tests(store):
    runs, save = store
    save("visibility", _vis([_answer("Acme is a Brighton studio. Rivalco is in Leeds.", cited=["Acme"]), _answer("Rivalco is a Brighton firm. Acme is good."),
                             _answer("Try Rivalco."), _answer("Try Rivalco.", tags=["pr"], prompt="best pr")]))
    save("visibility", {**_vis([_answer("Acme")]), "brand": "Someone else"})            # another brand's scan is never used
    t = _one(_cfg({"type": "mentioned", "min": 50}), runs)
    assert (t["status"], t["measured"]) == ("met", "50% of 4 answers") and "by chance" in t["detail"]
    assert _one(_cfg({"type": "mentioned", "min": 60, "tag": "GEO"}), runs)["measured"] == "67% of 3 answers"
    assert _one(_cfg({"type": "mentioned", "prompt": "best pr"}), runs)["status"] == "not_met"
    assert "isn't in your prompts" in _one(_cfg({"type": "mentioned", "prompt": "never asked"}), runs)["detail"]
    assert _one(_cfg({"type": "cited", "min": 25}), runs)["status"] == "met"
    b = _one(_cfg({"type": "beats", "competitor": "rivalco"}), runs)
    assert b["status"] == "not_met" and b["measured"] == "You 50%, Rivalco 100%, in 4 answers" and b["fix"]
    # "Brighton" in a sentence about someone else doesn't count.
    k = _one(_cfg({"type": "known_for", "words": "brighton", "min": 50}), runs)
    assert (k["status"], k["measured"]) == ("met", "50% of the 2 that name you")


def test_google_scores_visits_and_accuracy(store):
    runs, save = store
    save("search_console", {"site": "sc-domain:acme.test", "days": 56, "totals": {"clicks": 300}, "queries": [{"query": "Acme maps", "position": 8.4, "clicks": 3, "impressions": 90}]})
    save("referrals", {"ai_sessions": 40, "days": 28})
    save("ai_access", {"url": "https://www.acme.test/", "score": 0})
    save("accuracy", {"brand": "Acme", "summary": {"claims_checked": 10, "accuracy_rate": 0.8}, "problems": [{"claim": "Acme was founded in 1901"}]})
    assert _one(_cfg({"type": "google_position", "query": "acme maps"}), runs)["measured"] == "Position 8.4"
    assert _one(_cfg({"type": "google_position", "query": "unknown"}), runs)["measured"] == "Not shown for it"
    c = _one(_cfg({"type": "google_clicks", "min": 150}), runs)
    assert c["status"] == "met" and c["measured"] == "150 every 28 days"
    assert _one(_cfg({"type": "ai_visits", "min": 40}), runs)["status"] == "untested"               # whose visits? nobody knows
    assert _one(_cfg({"type": "ai_visits", "min": 40}), runs, only_brand=True)["status"] == "met"
    s = _one(_cfg({"type": "score", "of": "ai_access", "min": 90}), runs)
    assert (s["status"], s["measured"]) == ("not_met", "0/100")
    a = _one(_cfg({"type": "accurate", "min": 90}), runs)
    assert a["status"] == "not_met" and "1901" in a["detail"]


def test_task_results_across_visitors(store):
    runs, save = store
    row = {"goal": "Find the price", "expect": ["£5"], "success": True, "verified": True, "verdict": "done", "answer": "£5"}
    cfg = _cfg({"type": "task", "goal": "find the price", "expect": "£5"})

    def saved(*rows):
        save("magpie", {"site": "https://acme.test/", "results": list(rows)})
        return _one(cfg, runs)
    assert saved({**row, "user_agent": "browser"})["status"] == "met"
    bad = saved({**row, "user_agent": "browser"}, {**row, "user_agent": "Claude-User", "success": False, "verdict": "blocked", "cause_label": "A bot check", "cause_fix": "Let it in."})
    assert (bad["status"], bad["measured"], bad["fix"]) == ("not_met", "Failed for Claude-User", "Let it in.")
    assert saved({**row, "verdict": "likely"})["status"] == "check"
    assert saved({**row, "success": False, "verdict": "inconclusive"})["status"] == "untested"
    # A result for a different expected answer doesn't settle this one: the last one that matches does.
    assert saved({**row, "expect": ["£9"]})["measured"] == "The test broke"


def test_objective_status_from_its_tests():
    st = lambda *xs: objectives._status([{"status": x} for x in xs])  # noqa: E731
    assert [st(), st("met", "met"), st("met", "not_met"), st("not_met", "untested"), st("met", "untested"), st("met", "check")] == \
        ["untested", "met", "partly", "not_met", "partly", "check"]


# ---- testing

@pytest.fixture()
def web():
    pages = {"/": "<html><head><title>Acme</title></head><body><h1>Acme</h1><p>We’re a certified B Corp in Brighton.</p>"
                  "<a href='mailto:hi@acme.test'>Email us</a><p>" + "We make maps. " * 40 + "</p></body></html>",
             "/directory": "<html><body><a href='https://www.acme.test/x'>Acme</a> makes maps</body></html>",
             "/shut": "<html><body>no</body></html>"}
    srv, url = _serve(pages, {"/shut": 403})
    yield url
    srv.shutdown()


def test_page_checks(web):
    from geokit.http import Http
    go = lambda t: objectives.check_page(t, ["acme.test"], Http())  # noqa: E731
    assert go({"url": web + "/", "says": ["we're a certified b corp"]})["status"] == "met"
    miss = go({"url": web + "/", "says": ["Leeds"], "links": True})
    assert miss["status"] == "not_met" and miss["measured"] == "The page doesn't say “Leeds” and doesn't link to your site"
    assert go({"url": web + "/directory", "links": True})["status"] == "met"
    assert go({"url": web + "/shut", "says": ["x"]})["status"] == "untested"
    assert go({"url": web + "/gone", "says": ["x"]})["status"] == "not_met"


def test_testing_runs_only_what_is_needed_and_never_pays_unasked(store, web):
    runs, save = store
    cfg = _cfg({"type": "page", "url": web + "/", "says": "Brighton"}, {"type": "score", "of": "ai_access"}, {"type": "mentioned"}, {"type": "google_clicks"})
    ran = []

    def scan(kind):
        ran.append(kind)
        raise RuntimeError("no network")
    rid = objectives.test_all(cfg, runs, scan, lambda d, r: save("objectives", d, r))
    d = runs.load(rid)
    assert ran == ["ai_access"] and d["errors"][0]["error"] == "RuntimeError: no network"
    assert [t["status"] for t in d["objectives"][0]["tests"]] == ["met", "untested", "untested", "untested"]
    objectives.test_all(cfg, runs, scan, lambda d, r: save("objectives", d, r), paid=True)
    assert ran == ["ai_access", "ai_access", "visibility"]
    d = objectives.evaluate(cfg, runs)
    assert d["objectives"][0]["before"] == "partly" and len(d["history"]) == 2
    with pytest.raises(ValueError):
        objectives.test_all(_cfg(), runs, scan, save)


def test_api_saves_tests_and_shows_objectives(tmp_path, web):
    from fastapi.testclient import TestClient
    from geokit.server import create_app
    c = TestClient(create_app(tmp_path, scheduler_thread=False))
    cfg = {**_cfg(), "agent_tasks": [], "engines": {"claude": {}}, "runs_per_prompt": 3}
    cfg["brand"]["domains"] = ["127.0.0.1"]
    cfg.pop("objectives")
    (tmp_path / "configs" / "acme.yaml").write_text(yaml.safe_dump(cfg))
    body = {"objectives": [{"name": "People can reach us", "tests": [{"type": "task", "goal": "Contact Acme", "action": True}]},
                           {"name": "AI knows us", "tests": [{"type": "mentioned"}]}]}
    assert c.post("/api/configs/acme.yaml/objectives", json={"objectives": [{"name": "x", "tests": [{"type": "nope"}]}]}).status_code == 400
    assert c.post("/api/configs/acme.yaml/objectives", json=body).status_code == 200
    v = c.get("/api/objectives", params={"config": "acme.yaml"}).json()
    assert v["summary"]["untested"] == 2 and v["plan"]["paid"] == [{"scan": "visibility", "answers": 3}] and v["plan"]["free"] == ["magpie"]
    j = c.post("/api/jobs", json={"kind": "objectives", "config": "acme.yaml", "url": web}).json()
    for _ in range(100):
        j = c.get(f"/api/jobs/{j['id']}").json()
        if j["status"] != "running":
            break
        time.sleep(0.2)
    assert j["status"] == "done", j
    v = c.get("/api/objectives", params={"config": "acme.yaml"}).json()
    assert [o["status"] for o in v["objectives"]] == ["met", "untested"] and v["summary"]["met"] == 1
    kinds = [r["kind"] for r in c.get("/api/runs").json()]
    assert sorted(kinds) == ["magpie", "objectives"]                             # and no paid scan
    assert next(r for r in c.get("/api/runs").json() if r["kind"] == "objectives")["value"] == 1
    assert c.get("/api/objectives", params={"config": "none.yaml"}).status_code == 404


def test_command_line(tmp_path, web, capsys):
    from geokit.cli import main
    p = tmp_path / "acme.yaml"
    cfg = _cfg({"type": "page", "url": web + "/", "says": "Brighton"})
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(SystemExit) as e:
        main(["objectives", str(p), "--data-dir", str(tmp_path / "d"), "--test"])
    assert not e.value.code and "1 of 1 objective met" in capsys.readouterr().out
    assert visibility.load_config(str(p))["objectives"]


def test_crawlers_judges_access_alone(store):
    runs, save = store
    bots = [{"bot": "OAI-SearchBot", "purpose": "search", "allowed_all": True}, {"bot": "Claude-User", "purpose": "user", "allowed_all": True},
            {"bot": "GPTBot", "purpose": "training", "allowed_all": False}]

    def saved(**verdicts):
        save("ai_access", {"url": "https://acme.test/", "score": 83, "robots": bots, "probes": [{"bot": b.replace("_", "-"), "verdict": v} for b, v in verdicts.items()]})
        return _one(_cfg({"type": "crawlers"}), runs)
    ok = saved(OAI_SearchBot="ok", Claude_User="ok", GPTBot="blocked")
    assert (ok["status"], ok["measured"]) == ("met", "All 2 can")              # a low score or a blocked training crawler doesn't count
    bad = saved(OAI_SearchBot="ok", Claude_User="blocked")
    assert (bad["status"], bad["measured"]) == ("not_met", "1 of 2 can") and "Claude-User" in bad["detail"]
    bots[1].update(allowed_all=False, blocked_urls=["https://acme.test/work"])
    assert "Claude-User (robots.txt, e.g. https://acme.test/work)" in saved(OAI_SearchBot="ok", Claude_User="ok")["detail"]
    bots[1].update(allowed_all=True, blocked_urls=[])
    assert saved(OAI_SearchBot="error", Claude_User="ok")["status"] == "untested"


def test_crawler_rules_are_checked_for_pages_only_the_sitemap_lists():
    from geokit import ai_access
    pages = {"/": "<html><body>Home</body></html>"}
    srv, url = _serve(pages, {})
    pages["/robots.txt"] = f"User-agent: Claude-User\nDisallow: /work\n\nSitemap: {url}/sitemap.xml"
    pages["/sitemap.xml"] = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{url}/work</loc></url></urlset>'
    try:
        d = ai_access.run(url + "/", check_common_crawl=False)
    finally:
        srv.shutdown()
    assert d["robots_pages"] == 2 and next(r for r in d["robots"] if r["bot"] == "Claude-User")["blocked_urls"] == [url + "/work"]


def test_no_prompts_is_given_as_the_reason(store):
    assert "no prompts yet" in _one({**_cfg({"type": "mentioned"}), "prompts": []}, store[0])["detail"]


def test_a_config_without_prompts_still_works(tmp_path):
    p = tmp_path / "b.yaml"
    p.write_text("brand: {name: Acme, domains: [acme.test]}\nobjectives: [{name: X, tests: [{type: crawlers}]}]")
    cfg = visibility.load_config(str(p))
    assert cfg["prompts"] == [] and objectives.plan(cfg)["free"] == ["ai_access"]
    with pytest.raises(ValueError, match="no prompts"):
        visibility.run(cfg)


def test_an_untested_objective_does_not_read_as_a_failure():
    s = {"objectives": 6, "met": 3, "partly": 0, "not_met": 2, "check": 0, "untested": 1}
    assert objectives.headline(s) == "3 of 5 tested objectives met, 1 not tested"
    assert objectives.headline({**s, "untested": 0, "objectives": 5}) == "3 of 5 objectives met"
    assert objectives.headline({**s, "untested": 6}) == "6 objectives, none tested yet"


def test_an_answer_starts_and_ends_on_whole_words():
    from geokit.magpie import _snippet
    text = "organisations " * 10 + "Catchment Planner " + "organisations " * 10
    got = _snippet(text, "Catchment Planner")
    assert "Catchment Planner" in got and set(got.split()) == {"organisations", "Catchment", "Planner"}
    assert _snippet("x" * 300 + "KEY" + "y" * 300, "KEY") == "KEY"


def test_an_address_that_redirects_to_www_is_not_a_duplicate():
    from geokit import audit
    def page(url, **kw):
        return {"url": url, "status": 200, "final_url": url, "redirects": [], **kw}
    def codes(first):
        crawl = {"start_url": first["url"], "robots_txt": "x", "sitemaps": ["s"], "sitemap_url_count": 0, "sitemap_urls": [], "inlinks": {},
                 "pages": {first["url"]: first, "https://www.a.test/": page("https://www.a.test/", duplicate_of=first["url"])}}
        return {i["code"] for i in audit.analyse(crawl)["issues"]}
    assert "host_variant" not in codes(page("https://a.test/", final_url="https://www.a.test/", redirects=[(307, "https://a.test/")]))
    assert "host_variant" in codes(page("https://a.test/"))
