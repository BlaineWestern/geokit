"""Tiny test site: serves tests/site, blocks one bot UA, writes robots and sitemap."""
import http.server, os, struct, threading, zlib


def png(w, h):
    """A valid grey PNG of any size."""
    raw = b"".join(b"\x00" + b"\x80" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

ROOT = os.path.join(os.path.dirname(__file__), "site")


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, *a):
        pass

    def do_GET(self):
        ua = self.headers.get("User-Agent", "")
        host = f"http://{self.headers['Host']}"
        if "Bytespider" in ua or "ClaudeBot" in ua:
            return self._send(403, "text/html", "<html><title>Access denied</title>Access denied</html>")
        if "LinkedInBot" in ua and self.path.startswith("/share"):
            return self._send(403, "text/html", "<html><title>Forbidden</title></html>")
        if self.path in ("/img/share.png", "/img/small.png"):
            w, h = (1200, 630) if "share" in self.path else (150, 150)
            return self._send(200, "image/png", png(w, h))
        if self.path == "/robots.txt":
            return self._send(200, "text/plain",
                              "User-agent: GPTBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n\n"
                              f"User-agent: *\nAllow: /\n\nSitemap: {host}/sitemap.xml\n")
        if self.path == "/sitemap.xml":
            urls = "".join(f"<url><loc>{host}{p}</loc></url>" for p in ["/", "/services", "/about", "/orphan"])
            return self._send(200, "application/xml",
                              f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
        path = self.path.split("?")[0]
        moves = {"/old-services": (301, "/services"), "/old-about": (302, "/about"),
                 "/hop1": (301, "/hop2"), "/hop2": (301, "/services"), "/old-gone": (301, "/nowhere")}
        if path in moves:
            code, to = moves[path]
            self.send_response(code)
            self.send_header("Location", host + to)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        f = os.path.join(ROOT, "index.html" if path == "/" else path.lstrip("/") + ("" if "." in path else ".html"))
        if os.path.exists(f):
            body = open(f).read()
            ct = "text/plain" if f.endswith(".txt") else "text/html; charset=utf-8"
            return self._send(200, ct, body)
        return self._send(404, "text/html", "<html><title>Not found</title></html>")

    def _send(self, code, ct, body):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def start():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
