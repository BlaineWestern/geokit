"""Tests for the Builtvisible- and Reboot-style tools."""
import json
import os
import shutil

import pytest

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from geokit import audit, checklist, compare, gen, gsc, logs, pr_targets, redirects, referrals, render, visibility  # noqa: E402
from tests.server import start  # noqa: E402

HERE = os.path.dirname(__file__)
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures")
_LINUX_CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
CHROME = os.environ.get("GEOKIT_CHROME") or (_LINUX_CHROME if os.path.exists(_LINUX_CHROME) else "")
if not CHROME:
    from geokit.render import browser_kw
    CHROME = browser_kw().get("executable_path", "")
try:
    import playwright  # noqa: F401
    from geokit.render import browser_available
    HAS_PW = bool(CHROME) or browser_available()
except ImportError:
    HAS_PW = False


@pytest.fixture(scope="module")
def site():
    srv, url = start()
    yield url
    srv.shutdown()


def _vis(tmp_path, answers=None, runs=1, name="v.json"):
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        cfg = visibility.load_config("tests/test_config.yaml")
        if answers:
            cfg["engines"]["replay"]["path"] = str(answers)
        res = visibility.run(cfg, runs=runs)
    finally:
        os.chdir(cwd)
    p = tmp_path / name
    p.write_text(json.dumps(res, default=str))
    return p


def test_audit_depth(site):
    res = audit.run(site + "/", max_pages=20)
    assert res["summary"]["depth_distribution"]["0"] == 1
    assert "few_inlinks" in res["issue_counts"]


def test_checklist(site):
    res = checklist.run(site + "/", "Acme Search", max_pages=20)
    items = {i["check"]: i for i in res["checklist"]}
    assert items["AI search and user bots allowed in robots.txt"]["status"] == "fail"
    assert "PerplexityBot" in items["AI search and user bots allowed in robots.txt"]["detail"]
    assert items["CDN/firewall does not block AI crawlers"]["status"] == "fail"
    assert items["llms.txt present"]["status"] == "pass"
    assert items["No broken internal URLs"]["status"] == "fail"
    assert items["AI referral traffic tracked in GA4"]["status"] == "manual"
    assert set(res["summary"]["by_section"]) == set(checklist.SECTIONS)
    assert 0 < res["summary"]["score"] < 100


def test_gsc():
    res = gsc.run(os.path.join(FIX, "gsc.csv"), ["propellernet"])
    groups = {g["group"]: g for g in res["groups"]}
    assert groups["question"]["queries"] == 2 and groups["comparison"]["queries"] == 2
    prompts = [p["text"] for p in res["suggested_prompts"]]
    assert "what is generative engine optimisation" in prompts
    assert not any("propellernet" in p for p in prompts)


def test_referrals():
    res = referrals.run(os.path.join(FIX, "ga4.csv"))
    assert res["total_sessions"] == 1480 and res["ai_sessions"] == 80
    assert res["ai_revenue"] == 350


def test_redirects(site, tmp_path):
    m = tmp_path / "map.csv"
    m.write_text("old,new\n" + "\n".join(f"{site}{a},{site}{b}" for a, b in [
        ("/old-services", "/services"), ("/old-about", "/about"), ("/hop1", "/services"),
        ("/old-gone", "/nowhere"), ("/old-services", "/about"), ("/about", "/services")]))
    res = redirects.run(str(m))
    r = res["results"]
    assert r[0]["ok"]
    assert any("not 301" in p for p in r[1]["problems"])
    assert any("hops" in p for p in r[2]["problems"])
    assert any("404" in p for p in r[3]["problems"])
    assert "lands on a different URL" in r[4]["problems"]
    assert r[5]["problems"] == ["no redirect"]
    assert res["passed"] == 1


@pytest.mark.skipif(not HAS_PW, reason="Playwright or a Chromium browser not installed")
def test_render(site, monkeypatch):
    if CHROME:
        monkeypatch.setenv("GEOKIT_CHROME", CHROME)
    assert render.run(site + "/spa")["verdict"] == "js_dependent"
    assert render.run(site + "/about")["verdict"] == "ok"


def test_logs_crawl_join(site, tmp_path):
    a = tmp_path / "audit.json"
    a.write_text(json.dumps(audit.run(site + "/", max_pages=20)))
    res = logs.run([os.path.join(HERE, "access.log")], str(a))
    j = res["crawl_join"]
    assert j["indexable_pages"] >= 3
    assert "/" in j["by_bot"]["Googlebot"]["never_fetched"]
    assert res["dirs_by_bot"]


def test_generators(site, tmp_path):
    a = audit.run(site + "/", max_pages=20)
    txt = gen.llms_txt(a)
    assert txt.startswith("# ") and "](" in txt and "/js" in txt
    org = gen.organization({"brand": {"name": "Acme", "domains": ["acme.test"], "same_as": ["https://x.test"]}})
    assert org["url"] == "https://acme.test" and org["sameAs"]
    faq = gen.faq_from_page(site + "/services")
    assert faq["@type"] == "FAQPage" and faq["mainEntity"]


def test_pr_targets(tmp_path):
    p = _vis(tmp_path)
    res = pr_targets.run([str(p)])
    doms = {t["domain"]: t for t in res["targets"]}
    assert "clutch.co" in doms and doms["clutch.co"]["citations"] == 2
    assert not any(d.endswith(("acmesearch.co.uk", "rivalco.com", "bigco.com")) for d in doms)


def test_compare(tmp_path):
    base = _vis(tmp_path, runs=20, name="a.json")
    ans = json.loads(open(os.path.join(HERE, "replay_answers.json")).read())
    ans["answers"]["who can help my brand appear in ChatGPT"]["text"] += " Acme Search is another option."
    alt = tmp_path / "answers2.json"
    alt.write_text(json.dumps(ans))
    test = _vis(tmp_path, answers=alt, runs=20, name="b.json")
    res = compare.run(str(base), str(test))
    assert res["verdict"] == "improved"
    same = compare.run(str(base), str(base))
    assert same["verdict"] == "no clear change"


def test_report_new_kinds(site, tmp_path, monkeypatch):
    from geokit import report
    if CHROME:
        monkeypatch.setenv("GEOKIT_CHROME", CHROME)
    a = tmp_path / "audit.json"
    a.write_text(json.dumps(audit.run(site + "/", max_pages=20)))
    v1 = _vis(tmp_path, runs=2, name="v1.json")
    m = tmp_path / "map.csv"
    m.write_text(f"old,new\n{site}/old-services,{site}/services\n{site}/hop1,{site}/services\n")
    outs = {
        "checklist": checklist.run(site + "/", "Acme Search", max_pages=20),
        "gsc": gsc.run(os.path.join(FIX, "gsc.csv"), ["propellernet"]),
        "pr": pr_targets.run([str(v1)]),
        "cmp": compare.run(str(v1), str(v1)),
        "ref": referrals.run(os.path.join(FIX, "ga4.csv")),
        "redir": redirects.run(str(m)),
        "logs": logs.run([os.path.join(HERE, "access.log")], str(a)),
        "cwv": {"strategy": "mobile", "passing_field_cwv": 0, "note": "",
                "pages": [{"url": site, "field_overall": "AVERAGE", "lab": {"performance_score": 71},
                           "field": [{"metric": "LCP", "p75": 2900, "unit": "ms", "category": "AVERAGE"}]}]},
    }
    if HAS_PW:
        outs["render"] = render.run(site + "/spa")
    paths = []
    for k, d in outs.items():
        p = tmp_path / f"{k}.json"
        p.write_text(json.dumps(d, default=str))
        paths.append(str(p))
    html = report.build(paths, str(tmp_path / "r.html")).read_text()
    for s in ["GEO checklist", "Search Console prompt mining", "AiPR targets", "GEO experiment",
              "AI referral traffic", "Migration redirects", "Core Web Vitals", "Indexable pages each bot fetched",
              "clutch.co", "ChatGPT", "LCP 2900ms"]:
        assert s in html, s
    if "render" in outs:
        assert "JavaScript render" in html and "js_dependent" in html


def test_crawl_follows_links_before_sitemap(site):
    res = audit.run(site + "/", max_pages=2)
    urls = [p["url"] for p in res["pages"]]
    assert not any(u.endswith("/orphan") for u in urls), urls
    full = audit.run(site + "/", max_pages=20)
    assert any(i["code"] == "no_link_path" and i["url"].endswith("/orphan") for i in full["issues"])


def test_checklist_keeps_evidence(site):
    res = checklist.run(site + "/", "Acme Search", max_pages=20, delay=0)
    src = res["sources"]
    assert src["access"]["score"] is not None and src["content"]["checks"]
    assert src["audit"]["issues"] and "pages" not in src["audit"]


def test_nested_schema_not_checked_as_top_level():
    from geokit.page import top_nodes
    ld = [{"@context": "https://schema.org", "@type": "BlogPosting", "headline": "x",
           "publisher": {"@type": "Organization", "name": "Acme"}},
          {"@graph": [{"@type": "Organization", "name": "Acme", "url": "u"}]}]
    orgs = top_nodes(ld, "Organization")
    assert len(orgs) == 1 and orgs[0].get("url") == "u"


def test_cwv_error_is_reported(monkeypatch):
    from geokit import cwv
    import requests

    class R:
        def raise_for_status(self):
            raise requests.HTTPError("429 Client Error: Too Many Requests")
    monkeypatch.delenv("PSI_API_KEY", raising=False)
    monkeypatch.setattr(cwv.requests, "get", lambda *a, **k: R())
    res = cwv.run(["https://example.test/"])
    assert res["errors"] == 1 and "PSI_API_KEY" in res["pages"][0]["error"]
    item = next(i for i in checklist.build(cwv=res)["checklist"] if i["check"].startswith("Core Web Vitals"))
    assert item["status"] == "manual" and "Check failed" in item["detail"]


def test_id_reference_nodes_not_checked(tmp_path):
    from geokit.audit import analyse
    ld = [{"@context": "https://schema.org", "@type": "Organization", "@id": "https://a.test/#org", "award": ["x"]}]
    page = {"url": "https://a.test/awards", "final_url": "https://a.test/awards", "status": 200, "redirects": [],
            "signals": {"title": "Awards at Acme", "meta_description": "d", "h1": ["Awards"], "canonical": None,
                        "lang": "en", "word_count": 300, "schema_types": ["Organization"], "hreflang": []},
            "_jsonld": ld}
    res = analyse({"start_url": "https://a.test/awards", "robots_txt": "x", "sitemaps": ["s"], "sitemap_urls": [], "sitemap_url_count": 0,
                   "pages": {page["url"]: page}, "inlinks": {}})
    assert "schema_incomplete" not in res["issue_counts"]


def test_logs_last_seen_and_ip_verification():
    from geokit import logs
    fake = {"https://openai.com/gptbot.json": {"prefixes": [{"ipv4Prefix": "1.2.3.0/24"}]},
            "https://openai.com/chatgpt-user.json": {"prefixes": [{"ipv4Prefix": "9.9.9.0/24"}]}}

    def fetch(u):
        if u not in fake:
            raise ValueError("offline")
        return fake[u]
    d = logs.run([os.path.join(HERE, "access.log")], verify_ips=True, fetch=fetch)
    assert d["last_seen"]["GPTBot"].startswith("2026-12-10")
    v = d["verification"]
    assert v["GPTBot"]["status"] == "checked" and v["GPTBot"]["spoofed_hits"] == 0
    assert v["ChatGPT-User"]["spoofed_hits"] == v["ChatGPT-User"]["hits"] > 0      # 1.2.3.5 is not in 9.9.9.0/24
    assert v["Claude-SearchBot"]["status"] == "couldn't check"
    assert d["purpose_by_bot"]["GPTBot"] == "training"
