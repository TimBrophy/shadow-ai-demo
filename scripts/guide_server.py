#!/usr/bin/env python3
"""./demo guide: serves the presenter console (guide/web) and its model (guide/model.json) on port 3210. Standard library only.
Serves ONLY: the static files under guide/web, /api/model (guide/model.json) and /api/data ($SHADOW_AI_HOME/out/guide-data.json, produced by ./demo guide-data, or {} when absent).
GET and HEAD only; requests whose Host is not 127.0.0.1 or localhost are refused; no listing of directories; no external requests; nothing is written. The compose service publishes it on 127.0.0.1 only, runs it with a read-only filesystem and mounts only local/out."""
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "guide" / "web"
MODEL = ROOT / "guide" / "model.json"
DATA = Path(os.environ.get("SHADOW_AI_HOME", str(ROOT))) / "out" / "guide-data.json"
PORT = int(os.environ.get("GUIDE_PORT", "3210"))
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


class H(BaseHTTPRequestHandler):
    server_version = "guide"

    def _send(self, code, body, ctype, head=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _route(self, head):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):               # a page on another site cannot reach the console through a rebinding DNS name
            return self._send(403, b"forbidden host", "text/plain", head)
        path = self.path.split("?", 1)[0]
        if path == "/api/model":
            return self._send(200, MODEL.read_bytes(), "application/json", head)
        if path == "/api/data":
            return self._send(200, DATA.read_bytes() if DATA.exists() else b"{}", "application/json", head)
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (WEB / rel).resolve()
        if WEB.resolve() not in f.parents or not f.is_file():
            return self._send(404, b"not found", "text/plain", head)
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        return self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") or ctype.endswith("json") else ""), head)

    def do_GET(self):
        self._route(False)

    def do_HEAD(self):
        self._route(True)

    def do_POST(self):
        self._send(405, b"read only", "text/plain")

    do_PUT = do_DELETE = do_PATCH = do_POST

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    bind = os.environ.get("GUIDE_BIND", "0.0.0.0")           # inside the container; the compose file publishes the port on 127.0.0.1 only
    print(f"Presenter console: http://127.0.0.1:{PORT}   (this computer only; Ctrl-C stops it)", flush=True)
    try:
        ThreadingHTTPServer((bind, PORT), H).serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
