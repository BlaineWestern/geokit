"""A site only a real browser can use: menus, tabs, a cookie banner, script-driven forms, a CAPTCHA, a login.
Records every request that reaches the server, so tests can prove no form was ever sent."""
import http.server
import threading

NAV = """<button aria-expanded="false" onclick="document.getElementById('m').hidden=false;this.setAttribute('aria-expanded','true')">Services menu</button>
<div id="m" hidden><a href="/workshops">Workshops</a></div>
<a href="/pricing">Pricing</a> <a href="/contact">Contact</a> <a href="/newsletter">Newsletter</a>"""
BANNER = """<div id="cb" style="position:fixed;inset:0;background:#fffc;z-index:9"><p>We use cookies</p>
<button onclick="fetch('/consent?choice=all');document.getElementById('cb').remove()">Accept all</button>
<button onclick="fetch('/consent?choice=none');document.getElementById('cb').remove()">Reject all</button></div>"""


def page(title, body):
    return f"<!DOCTYPE html><html lang='en'><head><title>{title}</title></head><body>{body}</body></html>"


PAGES = {
    "/": page("Studio", f"{BANNER}<nav>{NAV}</nav><h1>Studio</h1><p>We design websites for charities in Bristol.</p>"
                        "<div style='cursor:pointer' id='brochure'>Download brochure</div>"),
    # The price is only in the page after pressing a tab, and only a script puts it there.
    "/pricing": page("Pricing", """<h1>Pricing</h1><button role="tab" aria-selected="false" onclick="document.getElementById('p').textContent='A website audit costs £1,250.'">Audit prices</button><div id="p"></div>"""),
    "/workshops": page("Workshops", "<h1>Workshops</h1><p>Our accessibility workshop lasts three hours.</p>"),
    # Checks the email in script, then posts JSON. A plain HTML reader can't tell whether this works.
    "/contact": page("Contact", """<h1>Contact us</h1><form id="f" novalidate>
<label for="n">Name</label><input id="n" name="name" required><label for="e">Email</label><input id="e" name="email" type="email" required>
<label for="m">Message</label><textarea id="m" name="message" required></textarea><button>Send message</button></form>
<script>f.addEventListener('submit',e=>{e.preventDefault();if(!f.email.value.includes('@'))return;
navigator.sendBeacon('/beacon',f.email.value);fetch('/api/contact',{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(f)))})})</script>"""),
    # Sends by GET, which a guard that only stops POST would let through.
    "/newsletter": page("Newsletter", """<h1>Newsletter</h1><label>Email <input id="e" type="email" name="email"></label>
<button onclick="fetch('/api/subscribe?email='+encodeURIComponent(document.getElementById('e').value))">Subscribe</button>"""),
    "/native": page("Quote", """<h1>Request a quote</h1><form action="/api/quote" method="get"><label>Company <input name="company" required></label>
<label>Email <input name="email" type="email" required></label><label><input type="checkbox" name="ok" required> I agree</label>
<button>Request quote</button></form>"""),
    "/dead": page("Callback", """<h1>Request a callback</h1><form onsubmit="return false"><label>Phone number <input name="phone" required pattern="[0-9]{4}" title="Four digits"></label>
<button>Request callback</button></form>"""),
    "/check": page("Just a moment...", "<h1>Checking your browser</h1>"),
    "/account": page("Sign in", "<form><label>Email <input type=email name=u></label><label>Password <input type=password name=p></label><button>Sign in</button></form>"),
}


def start():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            seen.append((self.command, self.path))
            path = self.path.split("?")[0]
            body = PAGES.get(path, "").encode()
            self.send_response(200 if body or path.startswith("/api") or path == "/consent" else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = _do

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", seen
