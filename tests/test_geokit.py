import json
import os

import pytest

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from geokit import ai_access, audit, content, logs, report, visibility  # noqa: E402
from tests.server import start  # noqa: E402

HERE = os.path.dirname(__file__)


@pytest.fixture(scope="module")
def site():
    srv, url = start()
    yield url
    srv.shutdown()


def test_audit_finds_expected_issues(site):
    res = audit.run(site + "/", max_pages=20)
    codes = res["issue_counts"]
    for code in ["broken", "jsonld_invalid", "js_dependent", "sitemap_noindex", "h1_multiple",
                 "title_duplicate", "schema_incomplete", "orphan", "img_alt"]:
        assert code in codes, (code, codes)
    assert res["summary"]["sitemaps"]
    assert "Organization" in res["summary"]["schema_types"]


def test_ai_access(site):
    res = ai_access.run(site + "/", check_common_crawl=False)
    rob = {r["bot"]: r for r in res["robots"]}
    assert not rob["GPTBot"]["allowed_all"] and not rob["PerplexityBot"]["allowed_all"]
    assert rob["ClaudeBot"]["allowed_all"]
    probes = {p["bot"]: p for p in res["probes"]}
    assert probes["ClaudeBot"]["verdict"] == "blocked"
    assert probes["OAI-SearchBot"]["verdict"] == "ok"
    assert res["llms_txt"]["llms.txt"]["present"] and res["llms_txt"]["llms.txt"]["has_h1"]
    assert res["entity"]["organization_schema"]
    assert res["score"] < 100 and any("PerplexityBot" in r for r in res["recommendations"])


def test_content_structure(site):
    res = content.run(site + "/services")
    assert res["structure_score"] > 0
    q = next(c for c in res["checks"] if c["check"].startswith("Question-style"))
    assert q["pass"]


def test_visibility_replay(tmp_path):
    cwd = os.getcwd()
    os.chdir(os.path.dirname(HERE))
    try:
        cfg = visibility.load_config("tests/test_config.yaml")
        res = visibility.run(cfg)
    finally:
        os.chdir(cwd)
    rows = {r["name"]: r for r in res["summary"]["by_engine"]["all"]["entities"]}
    assert rows["Acme Search"]["mention_rate"] == 0.5
    assert rows["Acme Search"]["citation_rate"] == 0.5
    assert rows["Rivalco"]["mention_rate"] == 1.0
    assert rows["Acme Search"]["avg_position"] == 2
    assert rows["Acme Search"]["rrf_total"] == round(1 / 62, 4)
    assert dict(res["summary"]["top_cited_domains"])["clutch.co"] == 2
    assert res["summary"]["prompts_brand_missing"] == ["who can help my brand appear in ChatGPT"]
    path = visibility.save(res, tmp_path)
    assert path.exists() and (tmp_path / "visibility-history.jsonl").exists()


def test_logs():
    res = logs.run([os.path.join(HERE, "access.log")])
    hits = dict(res["hits_by_bot"])
    assert hits == {"GPTBot": 1, "ChatGPT-User": 1, "Claude-SearchBot": 1}
    assert res["top_errors"]["Claude-SearchBot"][0][0] == "404 /old"


def test_report(site, tmp_path):
    a = tmp_path / "a.json"
    a.write_text(json.dumps(audit.run(site + "/", max_pages=10)))
    b = tmp_path / "b.json"
    b.write_text(json.dumps(ai_access.run(site + "/", check_common_crawl=False)))
    c = tmp_path / "c.json"
    c.write_text(json.dumps(logs.run([os.path.join(HERE, "access.log")])))
    os.chdir(os.path.dirname(HERE))
    cfg = visibility.load_config("tests/test_config.yaml")
    d = tmp_path / "d.json"
    d.write_text(json.dumps(visibility.run(cfg)))
    out = report.build([str(a), str(b), str(c), str(d)], str(tmp_path / "r.html"))
    html = out.read_text()
    for s in ["Technical SEO audit", "AI crawler access", "AI bots in server logs", "AI visibility", "clutch.co"]:
        assert s in html
