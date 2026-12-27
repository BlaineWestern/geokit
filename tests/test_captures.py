"""Captures database and snapshots built from it."""
import http.server
import json
import threading
import time

import pytest

from geokit import captures
from geokit.http import Http

TYPES = {".css": "text/css", ".svg": "image/svg+xml", ".txt": "text/plain", ".js": "application/javascript"}


def _site(pages):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = self.path.split("?")[0].rstrip("/") or "/"
            body, status = pages.get(path, ("nope", 404)) if isinstance(pages.get(path), tuple) else \
                (pages.get(path, "nope"), 200 if path in pages else 404)
            b = body.encode("latin-1") if path == "/latin" else body.encode()
            self.send_response(status)
            ext = "." + path.rsplit(".", 1)[-1] if "." in path else ""
            ct = TYPES.get(ext, "text/html; charset=iso-8859-1" if path == "/latin" else "text/html")
            self.send_header("Content-Type", ct)
            self.send_header("Set-Cookie", "session=secret")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOKIT_CAPTURE_BROWSER", "0")     # the browser step has its own test
    st = captures.start(tmp_path / "c.db", assets=True)
    yield st
    captures.stop()


def test_capture_snapshot_diff_export(store, tmp_path):
    pages = {
        "/": '<html><head><title>Home</title><link rel="stylesheet" href="/s.css"></head><body>'
             '<h1>Hello</h1><p>We build websites.</p><img src="/logo.svg"><a href="/about">About</a>'
             '<script>alert(1)</script><a href="#" onclick="steal()">x</a></body></html>',
        "/about": "<html><head><title>About</title></head><body><p>Founded in 2020.</p></body></html>",
        "/s.css": "body{background:url(/bg.svg)} h1{color:rgb(200,0,0)}",
        "/logo.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        "/bg.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        "/latin": "<html><head><title>Caf\u00e9</title></head><body>Caf\u00e9 cr\u00e8me</body></html>",
    }
    srv, url = _site(pages)
    h = Http()
    for p in ("/", "/about", "/latin"):
        h.get(url + p)
    h.get(url + "/", user_agent="GPTBot/1.0")          # a bot probe doesn't replace the browser's copy
    first = store.snapshot("127.0.0.1")
    keys = {p["key"].split("/", 1)[-1] for p in first["pages"]}
    assert keys == {"", "about", "latin"}, keys
    lat = next(p for p in first["pages"] if p["key"].endswith("/latin"))
    assert lat["title"] == "Café"                     # charset from the header, not guessed
    cap = store.capture(first["pages"][0]["id"])
    assert "set-cookie" not in cap["headers"]
    assert store.asset(url + "/s.css") and store.asset(url + "/bg.svg") and store.asset(url + "/logo.svg")
    t1 = first["at"]

    time.sleep(1.1)
    pages["/about"] = "<html><head><title>About us</title></head><body><p>Founded in 2019. Now 5 people.</p></body></html>"
    pages["/new"] = "<html><head><title>New</title></head><body>New page</body></html>"
    pages.pop("/latin")
    for p in ("/", "/about", "/new"):
        h.get(url + p)
    d = store.diff("127.0.0.1", t1)
    assert [p["url"] for p in d["added"]] == [url + "/new"]
    assert not d["removed"]                            # /latin wasn't fetched again: it stays as last seen
    ch = {c["url"]: c for c in d["changed"]}
    assert url + "/about" in ch and "title changed" in ch[url + "/about"]["why"]
    assert any(x["op"] == "added" and "5 people" in x["text"] for x in ch[url + "/about"]["diff"])
    assert url + "/" not in ch                         # same body: unchanged

    out = tmp_path / "snap"
    r = captures.export(store, "127.0.0.1", out, t1)
    home = (out / "pages" / "0000.html").read_text()
    assert "alert(1)" not in home and "onclick" not in home
    assert 'href="../pages/0001.html"' in home         # link to the saved About page
    assert "../assets/" in home and r["assets"] >= 2
    css = next((out / "assets").glob("*.css")).read_text()
    assert "url(\"" in css and ".svg" in css and "http" not in css
    m = json.loads((out / "manifest.json").read_text())
    assert m["summary"]["pages"] == 3
    srv.shutdown()


def test_capture_never_breaks_a_scan(tmp_path, monkeypatch):
    st = captures.start(tmp_path / "c.db")
    monkeypatch.setattr(st, "_record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    srv, url = _site({"/": "<html><title>x</title></html>"})
    assert Http().get(url + "/").status == 200
    captures.stop()
    srv.shutdown()


def test_snapshot_api_and_sandboxed_view(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from geokit.server import create_app
    c = TestClient(create_app(tmp_path, scheduler_thread=False))
    srv, url = _site({"/": '<html><head><title>Home</title></head><body><a href="/about">About</a>'
                           '<script>fetch("/api/configs")</script></body></html>',
                      "/about": "<html><head><title>About</title></head><body>Hi</body></html>"})
    Http().get(url + "/")
    Http().get(url + "/about")
    sites = c.get("/api/captures").json()["sites"]
    assert sites[0]["host"] == "127.0.0.1" and sites[0]["visits"] == 1
    snap = c.get("/api/captures/127.0.0.1/snapshot").json()
    assert "pages" in snap, snap
    home = next(p for p in snap["pages"] if p["title"] == "Home")
    v = c.get(f"/api/captures/page/{home['id']}/view")
    assert "sandbox" in v.headers["content-security-policy"] and "fetch(" not in v.text
    assert "/api/captures/127.0.0.1/open?url=" in v.text
    o = c.get(f"/api/captures/127.0.0.1/open?url={url}/about", follow_redirects=False)
    assert o.status_code == 303 and "/view" in o.headers["location"]
    e = c.post("/api/captures/127.0.0.1/export", json={}).json()
    assert e["pages"] == 2 and c.get(e["zip"]).status_code == 200
    captures.stop()
    srv.shutdown()


def test_live_check_fixes(store, tmp_path):
    pages = {
        "/": '<html><head><title>Home</title><link rel="stylesheet" href="/s.css"><link rel="stylesheet" href="/empty.css">'
             '<link rel="preload" as="image" href="https://cdn.example.org/hero.jpg" imagesrcset="https://cdn.example.org/a.jpg 1x">'
             '</head><body><div data-aos="fade-up"><p>Hidden until scrolled</p></div>'
             '<img src="data:image/gif;base64,R0lGOD" data-src="/real.svg" class="lazy">'
             '<iframe src="https://www.youtube.com/embed/xyz"></iframe></body></html>',
        "/s.css": "[data-aos]{opacity:0}",
        "/empty.css": "",
        "/real.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>',
    }
    srv, url = _site(pages)
    Http().get(url + "/")
    Http().get("https://index.commoncrawl.org/collinfo.json")      # a data source, not a scanned site
    assert [h["host"] for h in store.hosts()] == ["127.0.0.1"]
    assert store.asset(url + "/real.svg")                          # lazy image saved
    visit_end = store.visits("127.0.0.1")[0]["end"]
    r = captures.export(store, "127.0.0.1", tmp_path / "x", at=visit_end)   # empty CSS file: no crash
    home = (tmp_path / "x" / "pages" / "0000.html").read_text()
    assert "youtube" not in home and "cdn.example.org" not in home   # nothing left that reaches the internet
    assert "../assets/" in home and "opacity:1!important" in home   # styles at the visit time; reveal CSS
    assert r["assets"] >= 2
    other = captures.Store(store.path)                              # a second scan on the same database
    other.add(url=url + "/x", final_url=url + "/x", status=200, body="<html></html>",
              headers={"content-type": "text/html"})
    other.close()
    srv.shutdown()


def test_second_live_check_fixes():
    html = ('<html><head></head><body><div style="background-image: url(/bg.svg)">x</div>'
            '<img src="/a.png" loading="lazy"></body></html>')
    out = captures.safe_html(html, "https://s.test/", asset_for=lambda u: "../assets/" + u.rsplit("/", 1)[-1])
    assert "../assets/bg.svg" in out
    assert "s.test/bg.svg" not in out and "loading" not in out


def test_carousel_reveal_css():
    out = captures.safe_html('<html><head></head><body><div class="splide"><img src="/a.svg"></div></body></html>',
                             "https://s.test/")
    assert ".splide" in out and "visibility:visible!important" in out


@pytest.mark.skipif(not __import__("geokit.render", fromlist=["x"]).browser_available(), reason="needs Chrome")
def test_photo_slider_one_slide_wide():
    """Propellernet-style slide: absolute photo behind relatively positioned headline, no carousel settings."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    from geokit.render import browser_kw
    slide = ('<li class="splide__slide" style="position:relative;height:500px"><img src="data:image/svg+xml,'
             '%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 width=%221600%22 height=%22700%22/%3E" '
             'style="position:absolute;inset:0;width:100%;height:100%"><h3 style="position:relative">'
             'A long case study headline</h3><span style="position:absolute">Remitly</span></li>')
    cards = '<li class="splide__slide"><img src="x.png" width=300><h3>Insight card title</h3></li>'
    html = (f'<div class="splide" data-splide=""><ul class="splide__list">{slide * 3}</ul></div>'
            f'<div class="splide"><ul class="splide__list">{cards * 4}</ul></div>')
    page_html = captures.safe_html(f"<html><head></head><body>{html}</body></html>", "https://s.test/")
    with sync_playwright() as pw:
        b = pw.chromium.launch(**browser_kw())
        pg = b.new_page(viewport={"width": 1200, "height": 800})
        pg.set_content(page_html)
        pg.evaluate(captures.REVEAL_JS, True)
        widths = pg.evaluate("() => [...document.querySelectorAll('.splide')].map("
                             "r => r.querySelector('.splide__slide').getBoundingClientRect().width)")
        b.close()
    assert widths[0] > 1000 and widths[1] < 500, widths



def test_saved_pages_run_only_geokits_layout_script():
    import base64
    import hashlib
    import re
    out = captures.safe_html('<html><head></head><body><script>steal()</script><p>x</p></body></html>', "https://s.test/")
    tags = re.findall(r"<script>(.*?)</script>", out, re.S)
    assert len(tags) == 1 and "steal" not in out                    # only geokit's own script is left
    h = "'sha256-" + base64.b64encode(hashlib.sha256(tags[0].encode()).digest()).decode() + "'"
    assert h == captures.reveal_hash() and h in out                 # and the offline CSP pins it by hash
    assert "<script>" not in captures.safe_html("<html><body></body></html>", "https://s.test/", reveal_script=False)


def test_scripts_saved_trackers_skipped_assets_in_parallel(store):
    pages = {
        "/": '<html><head><script src="/app.js"></script>'
             '<script src="https://www.googletagmanager.com/gtm.js?id=X"></script>'
             + "".join(f'<link rel="stylesheet" href="/s{i}.css">' for i in range(8)) + "</head><body>hi</body></html>",
        "/app.js": "document.body && 1;",
        **{f"/s{i}.css": "p{}" for i in range(8)},
    }
    srv, url = _site(pages)
    t = time.monotonic()
    Http().get(url + "/")
    assert store.asset(url + "/app.js")
    assert not any("googletagmanager" in r["url"] for r in store._rows("SELECT url FROM captures"))
    assert time.monotonic() - t < 5
    srv.shutdown()


@pytest.mark.skipif(not __import__("geokit.render", fromlist=["x"]).browser_available(), reason="needs Chrome")
def test_screenshots_replay_the_pages_own_scripts(store, tmp_path):
    pytest.importorskip("playwright.sync_api")
    pages = {
        # the script builds what a visitor sees (as carousels and canvas backgrounds do)
        "/": '<html><head><title>Home</title><script src="/app.js"></script></head><body><h1>Welcome to the studio</h1>'
             '<div id=fx></div></body></html>',
        "/app.js": "addEventListener('DOMContentLoaded',()=>{document.getElementById('fx').textContent='drawn by script';"
                   "document.body.dataset.ran='yes'});fetch('https://evil.test/beacon').catch(()=>0);",
        "/plain": "<html><head><title>Plain</title><script src=/missing.js></script></head><body><p>No saved scripts here.</p></body></html>",
    }
    srv, url = _site(pages)
    Http().get(url + "/")
    Http().get(url + "/plain")
    srv.shutdown()                                                  # rendered from the database alone
    store.add(url="https://x", final_url="https://x", status=404, body="", source="asset")  # noise
    r = captures.export(store, "127.0.0.1", tmp_path / "e", screenshots=True)
    modes = json.loads((tmp_path / "e" / "screens" / "modes.json").read_text())
    assert r["screenshots"] == 2
    assert sorted(m["mode"] for m in modes.values()) == ["scripts", "static"]   # replayed where scripts were saved
    assert "1 of 1 script files weren't saved" in json.dumps(modes)              # and says why not


@pytest.mark.skipif(not __import__("geokit.render", fromlist=["x"]).browser_available(), reason="needs Chrome")
def test_browser_capture_then_replay_without_blank_sections(tmp_path, monkeypatch):
    """What scripts load later is saved at capture time; sections that fade out again stay visible;
    script-free shots still lay sliders out; rendering never leaves the database."""
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("GEOKIT_CAPTURE_BROWSER", "1")
    words = " ".join(["Section words that a visitor reads"] * 4)
    pages = {
        "/": '<html><head><title>Home</title><script src="/app.js"></script></head><body>'
             + "".join(f'<section class=fx style="height:600px">{words} {i}</section>' for i in range(4))
             + '<h2 class=fx>Insights</h2>'
             + '<div id=late></div><img srcset="/pic-640x360.svg 640w, /pic-1280x720.svg 1280w" sizes="100vw">'
             '<link rel=preconnect href="https://www.youtube.com"></body></html>',
        # fades every section out at the top of the page (as scroll libraries do), loads more later
        "/app.js": "addEventListener('scroll',()=>{for(const s of document.querySelectorAll('.fx'))"
                   "s.style.opacity=scrollY>5?'1':'0'});"
                   "for(const s of document.querySelectorAll('.fx'))s.style.opacity='0';"
                   "const x=document.createElement('script');x.src='/more.js';document.head.appendChild(x);",
        "/more.js": "fetch('/api/data.json').then(r=>r.json()).then(d=>{document.getElementById('late').textContent=d.t})",
        "/api/data.json": '{"t":"loaded later by a script"}',
        "/pic-1280x720.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"/>',
        "/pic-640x360.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"/>',
    }
    TYPES[".json"] = "application/json"
    srv, url = _site(pages)
    st = captures.start(tmp_path / "b.db", assets=True)
    try:
        Http().get(url + "/")
        saved = {r["url"].replace(url, "") for r in st._rows("SELECT url FROM captures WHERE source='asset'")}
        assert {"/more.js", "/api/data.json"} <= saved                 # loaded by scripts, saved at capture
        srv.shutdown()
        captures.export(st, "127.0.0.1", tmp_path / "e", screenshots=True)
        m = json.loads((tmp_path / "e" / "screens" / "modes.json").read_text())["127.0.0.1/"]
        assert m["mode"] == "scripts" and m["hidden_words"] == 0 and m["missing_images"] == 0, m
    finally:
        captures.stop()


def test_saved_size_stands_in_for_another_size(tmp_path):
    st = captures.Store(tmp_path / "s.db")
    st.add(url="https://s.test/ocean.webp", final_url="https://s.test/ocean.webp", status=200, body=b"x",
           headers={"content-type": "image/webp"}, source="asset")
    assert captures.asset_or_size(st, "https://s.test/ocean-1280x720.webp", None)
    assert not captures.asset_or_size(st, "https://s.test/other-1280x720.webp", None)
    st.close()


@pytest.mark.skipif(not __import__("geokit.render", fromlist=["x"]).browser_available(), reason="needs Chrome")
def test_browser_capture_saves_what_loads_on_scroll(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("GEOKIT_CAPTURE_BROWSER", "1")
    pages = {
        "/": '<html><head><script src="/more.js"></script></head><body><div id=list style="height:2000px">first</div>'
             '<footer style="height:2500px">footer</footer></body></html>',
        # a second batch of projects arrives once the visitor reaches the bottom
        # three more batches, each arriving a little later, once the visitor reaches the bottom
        "/more.js": "let n=0,busy=false;addEventListener('scroll',()=>{if(!busy&&n<3&&scrollY+innerHeight>="
                    "document.body.scrollHeight-50){busy=true;setTimeout(()=>{n++;const d=document.createElement('div');"
                    "for(let k=0;k<3;k++){const b=document.createElement('div');b.style.height='1500px';"
                    "const i=document.createElement('img');i.loading='lazy';i.width=10;i.height=10;"
                    "i.src='/batch'+n+'.svg?k='+k;b.appendChild(i);d.appendChild(b)}"
                    "document.querySelector('footer').before(d);busy=false},700)}});",
        "/batch1.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        "/batch3.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        "/batch2.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
    }
    srv, url = _site(pages)
    st = captures.start(tmp_path / "s.db", assets=True)
    try:
        Http().get(url + "/")
        # every photo of every batch, though each batch lands mid-page and its photos load only in view
        assert all(st.asset(f"{url}/batch{n}.svg?k={k}") for n in (1, 2, 3) for k in range(3))
    finally:
        captures.stop()
        srv.shutdown()


@pytest.mark.skipif(not __import__("geokit.render", fromlist=["x"]).browser_available(), reason="needs Chrome")
def test_window_fixed_background_repeats_down_the_page(store, tmp_path):
    """A moving background fixed to the window shows behind every screen, not only the first."""
    pytest.importorskip("playwright.sync_api")
    pages = {"/": '<html><head><title>Bg</title></head><body style="margin:0">'
                  '<canvas id=bg style="position:fixed;inset:0;width:100%;height:100%;z-index:-1"></canvas>'
                  '<div style="height:3000px"><p>Text over the moving background</p></div>'
                  '<script src="/bg.js"></script></body></html>',
             "/bg.js": "const c=document.getElementById('bg');c.width=innerWidth;c.height=innerHeight;"
                       "const g=c.getContext('2d');g.fillStyle='rgb(255,0,0)';g.fillRect(0,0,c.width,c.height);"}
    srv, url = _site(pages)
    Http().get(url + "/")
    srv.shutdown()
    captures.export(store, "127.0.0.1", tmp_path / "e", screenshots=True)
    png = (tmp_path / "e" / "screens" / "0000.png").read_bytes()
    from playwright.sync_api import sync_playwright
    from geokit.render import browser_kw
    import base64
    with sync_playwright() as pw:       # read the pixel near the bottom of the shot
        b = pw.chromium.launch(**browser_kw())
        pg = b.new_page()
        px = pg.evaluate("""async (src) => { const i = new Image(); i.src = src; await i.decode();
          const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
          const g = c.getContext('2d'); g.drawImage(i, 0, 0); return [i.height, [...g.getImageData(5, i.height - 50, 1, 1).data]]; }""",
                         "data:image/png;base64," + base64.b64encode(png).decode())
        b.close()
    assert px[0] >= 3000 and px[1][0] > 200 and px[1][1] < 50, px



def test_failed_screenshots_are_listed(store, tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    srv, url = _site({"/": "<html><head><title>A</title></head><body>a page</body></html>"})
    Http().get(url + "/")
    srv.shutdown()
    monkeypatch.setattr(captures, "WAIT_IMAGES_JS", "() => { throw new Error('broken on purpose') }")
    r = captures.export(store, "127.0.0.1", tmp_path / "e", screenshots=True)
    m = json.loads((tmp_path / "e" / "screens" / "modes.json").read_text())
    assert r["screenshots_failed"] == ["127.0.0.1/"] and "broken on purpose" in m["127.0.0.1/"]["why"]
