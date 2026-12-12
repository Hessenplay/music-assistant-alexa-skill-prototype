"""Read-only local setup UI. No session or credential access."""
import concurrent.futures
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit

if __name__ == '__main__':
    from manager import HealthManager
    from pairing_client import Client, request
    from pairing_trust import load_trust
    from functools import partial

ROOT = Path(__file__).parent
ORIGIN = "127.0.0.1:5802"
CANDIDATES = ("http://homeassistant:8095", "http://172.30.32.1:8095",
              "http://music-assistant.local:8095")

PO_SERVER = "http://d5369777-ytm-po-token-generator:4416"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def https_origin(value):
    if not isinstance(value, str) or not value or any(ord(c) < 33 for c in value) or '\\' in value:
        return None
    try:
        url = urlsplit(value)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment:
            return None
        url.port
        return url.geturl().rstrip('/')
    except ValueError:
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
        if not isinstance(info.get("server_id"), str) or not info["server_id"] or not isinstance(version, str):
            return None
        return {"address": origin, "version": version[:80], "_server_id": info["server_id"],
                "reported_https": https_origin(info.get("external_url")) or https_origin(info.get("base_url"))}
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
        results = [r for r in pool.map(probe, CANDIDATES) if r is not None]
    return group_servers(results)


def group_servers(results):
    """Deduplicate by server identity internally; never publish server IDs."""
    groups = {}
    for result in results:
        key = result["_server_id"]
        if key not in groups:
            groups[key] = {"address": result["address"], "version": result["version"],
                           "addresses": [], "reported_https": result["reported_https"]}
        group = groups[key]
        if group["reported_https"] != result["reported_https"]:
            group["reported_https"] = None  # conflicting advertisements fail closed
        if result["address"] not in group["addresses"]:
            group["addresses"].append(result["address"])
    return list(groups.values())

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
            status = self.server.manager.status()
            status["pairing"] = self.server.pairing.view()
            status["pairing_configured_origin"] = getattr(self.server, "pairing_configured_origin", None)
            data = json.dumps(status).encode()
            kind = "application/json"
        else:
            self.send_error(404)
            return
        self.send_data(data, kind)

    def send_data(self, data, kind):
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

    def do_POST(self):
        # Loopback browser UI only. Cross-origin forms, DNS rebinding and CORS
        # preflights cannot authorize a pairing action.
        if (self.headers.get("Host") != ORIGIN
                or self.headers.get("Origin") != "http://" + ORIGIN
                or self.headers.get("X-Managed-UI") != "1"):
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= length <= 2048 or self.headers.get("Content-Type") != "application/json":
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError()
            if self.path == "/pairing/start" and set(data) == {"origin"}:
                result = self.server.pairing.start(data["origin"])
            elif self.path == "/pairing/poll" and not data:
                result = self.server.pairing.poll()
            elif self.path == "/pairing/disconnect" and not data:
                result = self.server.pairing.disconnect()
            else:
                self.send_error(400)
                return
        except (ValueError, TypeError):
            self.send_error(400)
            return
        except Exception:
            self.send_error(503)
            return
        self.send_data(json.dumps(result).encode(), "application/json")

if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("127.0.0.1", 5802), Handler)
    try:
        trust = load_trust("/data/managed_pairing/trust.json")
        call = partial(request, trust=trust)
        httpd.pairing_configured_origin = trust[0] if trust else None
    except (OSError, ValueError, TypeError, AttributeError):
        # Keep setup UI available but fail closed, never use system trust after
        # invalid explicit trust configuration.
        print("Managed pairing TLS configuration invalid", flush=True)
        def call(*args, **kwargs):
            return {"state": "unreachable"}
    httpd.pairing = Client("/data/managed_pairing", call=call)
    httpd.manager = HealthManager(discover, po_health, paired_health=httpd.pairing.health)
    httpd.manager.start()
    try:
        httpd.serve_forever()
    finally:
        httpd.manager.stop()
        httpd.server_close()
