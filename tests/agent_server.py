"""Test site for agent tasks: pricing, a good contact form and a broken quote form.
robots.txt blocks Claude-User so user-agent runs can be tested."""
import http.server
import os
import threading

ROOT = os.path.join(os.path.dirname(__file__), "site_agent")


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/robots.txt":
            return self._send(200, "text/plain", "User-agent: Claude-User\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
        f = os.path.join(ROOT, "index.html" if path == "/" else path.lstrip("/") + ".html")
        if os.path.exists(f):
            return self._send(200, "text/html; charset=utf-8", open(f).read())
        return self._send(404, "text/html", "<html><title>Not found</title></html>")

    def _send(self, code, ct, body):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def start():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
