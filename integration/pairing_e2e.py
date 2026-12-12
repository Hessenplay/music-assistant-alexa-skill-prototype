"""Run inside the actual auth-manager container against isolated native MA."""
import json
import os
import ssl
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://ma-pairing:8095"
DEVICE = "https://ma-pairing:8449"
LOCAL = "http://127.0.0.1:5802"
PREFIX = "/managed-music/v1"
USERNAME = "ci-pairing-admin"
PASSWORD = "synthetic-ma-admin-only-ci"
CA = "/test-ca/ca.crt"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request(url, body=None, headers=None, *, trusted=True):
    context = ssl.create_default_context(cafile=CA) if trusted else ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                         urllib.request.HTTPSHandler(context=context))
    h = dict(headers or {})
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h)
    try:
        with opener.open(req, timeout=8) as res:
            raw = res.read(131073)
            assert len(raw) <= 131072, "response too large"
            return res.status, raw, dict(res.headers)
    except urllib.error.HTTPError as error:
        return error.code, b"", {}

def data(url, body=None, headers=None):
    code, raw, _ = request(url, body, headers)
    assert code == 200, f"Unexpected response status {code} at {url}"
    return json.loads(raw)

def local(action=None, body=None):
    return data(LOCAL + ("/pairing/" + action if action else "/status"), body,
                {"Origin": LOCAL, "X-Managed-UI": "1"} if action else None)

def wait_for(fn, message, seconds=100):
    deadline = time.monotonic() + seconds
    last_error = "condition not met"
    while time.monotonic() < deadline:
        try:
            if result := fn():
                return result
        except (OSError, ValueError, AssertionError) as error:
            # Report only the error class, never request bodies or authentication data.
            reason = error.reason if isinstance(error, urllib.error.URLError) else error
            last_error = type(reason).__name__
            if isinstance(reason, ssl.SSLCertVerificationError):
                last_error += f" verify_code={reason.verify_code}: {reason.verify_message}"
            elif isinstance(reason, OSError):
                last_error += f" errno={reason.errno}"
        time.sleep(2)
    raise AssertionError(message + " (" + last_error + ")")

def ready():
    addresses = wait_for(lambda: socket.getaddrinfo("ma-pairing", 8095, socket.AF_INET, socket.SOCK_STREAM),
                         "Docker DNS resolution failed", 30)
    assert {item[4][0] for item in addresses} == {"172.30.32.5"}
    print("Docker DNS passed.", flush=True)
    def tcp():
        with socket.create_connection(("ma-pairing", 8095), timeout=3):
            return True
    wait_for(tcp, "Native MA TCP port unavailable", 90)
    print("TCP passed.", flush=True)
    def tls():
        context = ssl.create_default_context(cafile=CA)
        with socket.create_connection(("ma-pairing", 8095), timeout=5) as raw:
            with context.wrap_socket(raw, server_hostname="ma-pairing") as connection:
                return connection.version()
    version = wait_for(tls, "Native MA TLS verification failed", 30)
    print("Verified TLS passed: " + version, flush=True)
    wait_for(lambda: request(BASE + "/info")[0] == 200, "Native MA HTTP /info unavailable", 45)
    print("Native MA HTTP /info passed.", flush=True)
    wait_for(lambda: request(LOCAL + "/status")[0] == 200, "Client setup service unavailable")

def login():
    r = data(BASE + "/auth/login", {"provider_id": "builtin", "device_name": "CI pairing",
            "credentials": {"username": USERNAME, "password": PASSWORD}})
    assert r.get("success") is True and r["user"]["role"] == "admin"
    return {"Authorization": "Bearer " + r["token"]}

def health(state):
    def check():
        s = local()
        if s["provider"]["state"] != state:
            return False
        assert s["playback_verified"] is False
        assert s["authorization"] == "provider_cookie_required"
        return s
    return wait_for(check, "Client health did not transition to " + state, 150)

def connect():
    ready()
    # Check the real app option reader and scope; no global trust injection.
    sys.path.insert(0, "/opt/ytmusic/setup")
    from pairing_trust import load_trust, context_for
    trust_path = Path("/data/managed_pairing/trust.json")
    assert trust_path.stat().st_mode & 0o777 == 0o600
    assert trust_path.stat().st_uid == 1000
    assert set(json.loads(trust_path.read_text())) == {"MA_PAIRING_ORIGIN", "MA_PAIRING_CA"}
    assert local()["pairing_configured_origin"] == DEVICE
    trust = load_trust(trust_path)
    assert trust[0] == DEVICE
    assert context_for(DEVICE, trust).check_hostname
    assert context_for(DEVICE, trust).verify_mode == ssl.CERT_REQUIRED
    try:
        context_for(BASE, trust)
    except ValueError:
        pass
    else:
        raise AssertionError("Private CA accepted for another origin")
    print("Explicit CA trust is limited to the configured device origin.", flush=True)
    # Independently confirm that untrusted TLS fails; never use verify=False.
    try:
        request(BASE + "/info", trusted=False)
    except urllib.error.URLError as e:
        assert isinstance(e.reason, ssl.SSLCertVerificationError)
    else:
        raise AssertionError("Untrusted TLS certificate accepted")
    code, raw, headers = request(BASE + PREFIX + "/admin")
    assert code == 200 and b"ytmusic.status.read" in raw
    assert headers.get("Cache-Control") == "no-store"
    assert request(BASE + PREFIX + "/admin.js")[0] == 200
    assert request(BASE + PREFIX + "/admin?code=anything")[0] == 403
    wait_for(lambda: request(DEVICE + PREFIX + "/status", {})[0] == 401, "Dedicated TLS listener unavailable")
    for path in ("/info", "/auth/login", "/api", PREFIX + "/admin", PREFIX + "/approve", PREFIX + "/revoke"):
        assert request(DEVICE + path, {})[0] in (404, 405), "Unexpected device listener route"
    try:
        request(DEVICE + PREFIX + "/status", {}, trusted=False)
    except urllib.error.URLError as e:
        assert isinstance(e.reason, ssl.SSLCertVerificationError)
    else:
        raise AssertionError("Dedicated listener accepted untrusted TLS")
    setup = data(BASE + "/setup", {"username": USERNAME, "password": PASSWORD})
    assert setup.get("success") is True
    assert data(BASE + "/auth/logout", {}, {"Authorization": "Bearer " + setup["token"]})["success"]
    admin = login()
    try:
        pending = local("start", {"origin": DEVICE})
        assert pending["state"] == "pending" and pending["scope"] == "ytmusic.status.read"
        payload = {"user_code": pending["user_code"], "confirm_scope": "ytmusic.status.read"}
        assert request(BASE + PREFIX + "/approve", payload)[0] == 403
        assert request(BASE + PREFIX + "/approve", {**payload, "confirm_scope": "players.control"}, admin)[0] == 403
        assert data(BASE + PREFIX + "/approve", payload, admin)["state"] == "approved"
        grant = wait_for(lambda: (v if (v := local("poll", {}))["state"] == "connected" else None),
                         "Client did not redeem approved grant", 35)
        assert grant["scope"] == "ytmusic.status.read"
        assert "capability" not in grant and "device_secret" not in grant
        s = health("not_loaded")
        assert s["provider"]["instances"] == 0
        assert s["pairing"]["state"] == "connected"
    finally:
        assert data(BASE + "/auth/logout", {}, admin)["success"]
    print("Native admin sign-in, approval, verified TLS and status-only client connected.")

def restart():
    ready()
    s = health("not_loaded")
    assert s["pairing"]["state"] == "connected"
    assert s["pairing"]["origin"] == DEVICE
    p = Path("/data/managed_pairing/grant.json")
    assert p.stat().st_mode & 0o777 == 0o600
    # Only synthetic CI grant; never print its contents.
    grant = json.loads(p.read_text())
    assert grant["grant_id"] == s["pairing"]["grant_id"]
    assert request(BASE + "/auth/me", headers={"Authorization": "Bearer " + grant["capability"]})[0] == 401
    print("Persisted client and server grant survived both container restarts; generic API rejected grant.")

def revoke():
    admin = login()
    try:
        grant_id = local()["pairing"]["grant_id"]
        assert request(BASE + PREFIX + "/revoke", {"grant_id": grant_id})[0] == 403
        assert data(BASE + PREFIX + "/revoke", {"grant_id": grant_id}, admin)["state"] == "revoked"
        health("authorization_required")
        assert local("disconnect", {}) == {"state": "not_connected"}
        assert not Path("/data/managed_pairing/grant.json").exists()
    finally:
        assert data(BASE + "/auth/logout", {}, admin)["success"]
    print("Remote revocation detected; local grant cleared.")

def coexist():
    wait_for(lambda: request("http://ma-pairing:8095/info")[0] == 200,
             "Native HTTP server unavailable", 150)
    assert request("http://ma-pairing:8095" + PREFIX + "/start", {})[0] == 403
    wait_for(lambda: request(DEVICE + PREFIX + "/status", {})[0] == 401,
             "Separate verified TLS endpoint unavailable")
    pending = local("start", {"origin": DEVICE})
    assert pending["state"] == "pending"
    assert local("disconnect", {}) == {"state":"not_connected"}
    print("Native HTTP unchanged; separate certificate-validated device TLS passed.", flush=True)

{"connect": connect, "restart": restart, "revoke": revoke, "coexist": coexist}[sys.argv[1]]()
