"""Read-only local setup UI. No session or credential access."""
import concurrent.futures
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import urllib.request

if __name__ == '__main__':
    from manager import HealthManager

ROOT = Path(__file__).parent
ORIGIN = "127.0.0.1:5802"
CANDIDATES = ("http://homeassistant:8095", "http://172.30.32.1:8095",
              "http://music-assistant.local:8095")

PO_SERVER = "http://d5369777-ytm-po-token-generator:4416"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def probe(origin):
    try:
        # No proxy, redirects, authorization headers or cookies.
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(origin + "/info", timeout=2) as response:
            if response.status != 200:
                return None
            raw = response.read(65537)
        if len(raw) > 65536:
            return None
        info = json.loads(raw)
        version = info.get("server_version")
        if not info.get("server_id") or not isinstance(version, str):
            return None
        return {"address": origin, "version": version[:80]}
    except (OSError, ValueError, AttributeError):
        return None

def po_health():
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(PO_SERVER + "/ping", timeout=2) as response:
            return {"address": PO_SERVER, "reachable": response.status == 200}
    except (OSError, ValueError):
        return {"address": PO_SERVER, "reachable": False}

def discover():
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CANDIDATES)) as pool:
        return [r for r in pool.map(probe, CANDIDATES) if r is not None]

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.headers.get("Host") != ORIGIN:
            self.send_error(403)
            return
        if self.path == "/":
            data = (ROOT / "index.html").read_bytes()
            kind = "text/html; charset=utf-8"
        elif self.path == "/setup.js":
            data = (ROOT / "setup.js").read_bytes()
            kind = "text/javascript; charset=utf-8"
        elif self.path == "/status":
            data = json.dumps(self.server.manager.status()).encode()
            kind = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("127.0.0.1", 5802), Handler)
    httpd.manager = HealthManager(discover, po_health)
    httpd.manager.start()
    try:
        httpd.serve_forever()
    finally:
        httpd.manager.stop()
        httpd.server_close()
