import os

os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from fastapi.testclient import TestClient  # noqa: E402

from geokit import logs, server  # noqa: E402

HERE = os.path.dirname(__file__)


def test_api(tmp_path):
    c = TestClient(server.create_app(tmp_path, scheduler_thread=False))
    assert c.get("/api/health").json()["ok"]
    assert any(x["name"] == "example.yaml" for x in c.get("/api/configs").json())
    assert c.put("/api/configs/bad.yaml", json={"text": "foo: ["}).status_code == 400
    assert c.put("/api/configs/../x.yaml", json={"text": "brand: {name: x}\nprompts: [a]"}).status_code in (400, 404, 405)
    assert not (tmp_path / "x.yaml").exists()
    assert c.post("/api/jobs", json={"kind": "audit", "url": "nope"}).status_code == 400
    rid = c.post("/api/import", json=logs.run([os.path.join(HERE, "access.log")])).json()["id"]
    runs = c.get("/api/runs").json()
    assert runs[0]["id"] == rid and runs[0]["value"] == 3
    assert c.get(f"/api/runs/{rid}").json()["_meta"]["kind"] == "logs"
    assert c.post("/api/import", json={"x": 1}).status_code == 400
    assert c.delete(f"/api/runs/{rid}").status_code == 200
    if server.WEB_DIR.exists():
        assert c.get("/").status_code == 200 and c.head("/runs").status_code == 200


def _demo_client(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("seed_demo", os.path.join(HERE, "..", "scripts", "seed_demo.py"))
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    seed.main(str(tmp_path))
    return TestClient(server.create_app(tmp_path, scheduler_thread=False))


def test_dashboard_apis(tmp_path):
    c = _demo_client(tmp_path)
    st = c.get("/api/status").json()
    assert st["runs_by_kind"]["visibility"] == 7 and st["experiments"] >= 1

    ov = c.get("/api/overview").json()
    vis = ov["kpis"]["visibility"]
    assert 0 <= vis["value"] <= 1 and vis["n"] > 0 and len(vis["per_model"]) == 4 and vis["sentence"]
    assert ov["matrix"] and ov["trend"] and ov["latest_answers"]
    one = c.get("/api/overview?engines=claude").json()["kpis"]["visibility"]
    assert [m["engine"] for m in one["per_model"]] == ["claude"] and one["n"] < vis["n"]

    iss = c.get("/api/issues").json()
    assert "issues" in iss and "counts" in iss
    if iss["issues"]:
        i = iss["issues"][0]
        assert {"priority", "why", "fix", "urls"} <= set(i)
        assert c.put("/api/issue-state", json={"id": i["id"], "status": "in progress", "owner": "me"}).status_code == 200
        again = next(x for x in c.get("/api/issues").json()["issues"] if x["id"] == i["id"])
        assert again["status"] == "in progress" and again["owner"] == "me"
    assert c.put("/api/issue-state", json={"id": "x", "status": "bogus"}).status_code in (400, 422)

    ans = c.get("/api/answers").json()
    p = ans["prompts"][0]
    key, cell = next((k, v) for k, v in p["cells"].items() if v["answers"])
    run, a = key.split("|", 1)[1], cell["answers"][0]
    d = c.get(f"/api/answers/{run}/{a['index']}").json()
    assert d["record"]["prompt"] == p["prompt"] and "sources" in d
    assert c.get("/api/answers/nope/0").status_code == 404

    ev = c.get(f"/api/evidence?run={vis['run_id']}&engine=claude").json()
    assert ev["answers"] and all(x["engine"] == "claude" for x in ev["answers"])

    cfg = c.get("/api/configs/demo-acme.yaml/parsed").json()
    assert cfg["brand"]["name"] == "Acme Search" and len(cfg["prompts"]) == 12 and cfg["facts"]
    r = c.post("/api/configs/demo-acme.yaml/prompts", json={"add": [{"text": "new prompt", "tags": ["t"]}], "remove": [cfg["prompts"][0]["text"]]}).json()
    assert r["prompts"] == 12 and r["added"] == 1

    exps = c.get("/api/experiments").json()
    e = c.post("/api/experiments", json={"name": "Test"}).json()
    assert e["baseline_run"] and len(c.get("/api/experiments").json()) == len(exps) + 1
    later = [m["id"] for m in c.get("/api/runs?kind=visibility").json()][0]
    m = c.post(f"/api/experiments/{e['id']}/measure", json={"name": "x", "test_run": later}).json()
    assert m["verdict"] in ("improved", "got worse", "no clear change", "not enough data")

    s = c.post("/api/schedules", json={"job": {"kind": "ai_access", "url": "https://example.com"}, "every_days": 7}).json()
    assert c.get("/api/schedules").json()[0]["id"] == s["id"]
    assert c.post("/api/schedules", json={"job": {"kind": "ai_access"}, "every_days": 0}).status_code == 400
    c.delete(f"/api/schedules/{s['id']}")
    assert c.get("/api/schedules").json() == []

    for what, ctype in (("issues", "text/csv"), ("visibility", "text/csv"), ("answers", "application/x-ndjson"), ("report", "text/html")):
        r = c.get(f"/api/export?what={what}&engines=claude")
        assert r.status_code == 200 and r.headers["content-type"].startswith(ctype), what
    assert "engines=claude" in c.get("/api/export?what=visibility&engines=claude").text.splitlines()[0]
    assert c.get("/api/export?what=nope").status_code == 400


def test_filters_branding_notes_personas(tmp_path):
    c = _demo_client(tmp_path)
    ov = c.get("/api/overview").json()
    assert ov["countries"] == ["GB"] and set(ov["personas"]) == {"In-house SEO lead", "Marketing director"}
    gb = c.get("/api/overview?country=GB").json()["kpis"]["visibility"]["n"]
    assert gb == ov["kpis"]["visibility"]["n"] and "visibility" not in c.get("/api/overview?country=US").json()["kpis"] \
        or c.get("/api/overview?country=US").json()["kpis"]["visibility"]["n"] == 0
    pn = c.get("/api/overview?persona=Marketing director").json()["kpis"]["visibility"]["n"]
    assert 0 < pn < gb
    # custom period and compare with the scan before the period
    runs = c.get("/api/runs?kind=visibility").json()
    first, last = runs[-1]["created"][:10], runs[0]["created"][:10]
    o2 = c.get(f"/api/overview?period={runs[2]['created'][:10]}..{last}&compare=period").json()
    assert o2["compare"]["mode"] == "period" and o2["compare"]["with"] == runs[3]["id"]
    assert len(c.get(f"/api/overview?period={first}..{first}").json()["trend"]) == 1
    # notes appear on the trend
    assert c.post("/api/annotations", json={"date": "nope", "label": "x"}).status_code == 400
    n = c.post("/api/annotations", json={"date": last, "label": "FAQ pages live"}).json()
    assert any(e["kind"] == "note" and e["label"] == "FAQ pages live" for e in c.get("/api/overview").json()["events"])
    c.delete(f"/api/annotations/{n['id']}")
    assert c.get("/api/annotations").json() == []
    # branding goes into the report
    assert c.put("/api/branding", json={"logo": "javascript:alert(1)"}).status_code == 400
    assert c.put("/api/branding", json={"color": "red"}).status_code == 400
    c.put("/api/branding", json={"client": "Acme <Client>", "agency": "Us", "color": "#123456"})
    html = c.get("/api/export?what=report&country=GB").text
    assert "Prepared for Acme &lt;Client&gt;" in html and "country=GB" in html
    # personas in the parsed config
    cfg = c.get("/api/configs/demo-acme.yaml/parsed").json()
    p = {x["name"]: x for x in cfg["personas"]}
    assert p["Marketing director"]["prompts"] == 3 and p["Marketing director"]["n"] > 0


def test_pdf_export(tmp_path):
    import pytest
    if not os.environ.get("GEOKIT_CHROME") and not os.path.exists("/opt/pw-browsers"):
        pytest.skip("no Chromium for Playwright")
    c = _demo_client(tmp_path)
    r = c.get("/api/export?what=pdf")
    assert r.status_code in (200, 501)
    if r.status_code == 200:
        assert r.content[:4] == b"%PDF"
