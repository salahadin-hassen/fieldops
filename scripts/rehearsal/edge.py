"""A stand-in for the nginx container, for machines without Docker (local rehearsal only).

It applies the real header file (frontend/security-headers.conf) and the same routing and cache
rules as frontend/nginx.conf: static files from frontend/dist, /api /admin /static /healthz
/readyz proxied to the backend with Host kept and X-Forwarded-Proto passed through, and the SPA
fallback to index.html. It is not nginx: a green rehearsal does not prove nginx.conf itself.
"""

import http.client
import http.server
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"
HEADERS = [
    (m.group(1), m.group(2))
    for m in re.finditer(r'^add_header\s+(\S+)\s+"?(.*?)"?\s+always;', (ROOT / "frontend" / "security-headers.conf").read_text(), re.M)
]
PROXIED = re.compile(r"^/(api|admin|static|healthz|readyz)")
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json", ".webmanifest": "application/manifest+json", ".ico": "image/x-icon"}


class Edge(http.server.BaseHTTPRequestHandler):
    server_version = "edge"
    sys_version = ""
    backend = ("127.0.0.1", 8002)

    def log_message(self, *args):  # quiet: like the real config, no query strings in logs
        pass

    def _security(self):
        for name, value in HEADERS:
            self.send_header(name, value)

    def _proxy(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        conn = http.client.HTTPConnection(*self.backend, timeout=30)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection",)}
        conn.request(self.command, self.path, body=body, headers=headers)
        upstream = conn.getresponse()
        data = upstream.read()
        self.send_response(upstream.status)
        for k, v in upstream.getheaders():
            if k.lower() not in ("connection", "transfer-encoding", "content-length", "server", "date"):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self._security()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _static(self):
        path = self.path.split("?", 1)[0]
        file = (DIST / path.lstrip("/")).resolve()
        is_asset = path.startswith("/assets/")
        if not file.is_file() or DIST not in file.parents:
            if is_asset:
                self.send_response(404)
                self._security()
                self.end_headers()
                return
            file = DIST / "index.html"
        data = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(file.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable" if is_asset else "no-cache")
        self._security()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _route(self):
        (self._proxy if PROXIED.match(self.path) else self._static)()

    do_GET = do_HEAD = do_POST = do_PATCH = do_DELETE = do_PUT = _route


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
    Edge.backend = ("127.0.0.1", int(sys.argv[2]) if len(sys.argv) > 2 else 8002)
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Edge).serve_forever()
