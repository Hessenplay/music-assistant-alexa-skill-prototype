"""Client for explicitly approved, YTM-status-only MA device grants."""
import json
import ssl
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.error
import urllib.request

from manager import NoRedirect, validate_origin
from pairing_trust import context_for

SCOPE = "ytmusic.status.read"
PREFIX = "/managed-music/v1"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def secret_ok(value):
    return isinstance(value, str) and len(value) == 43 and all(
        c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in value)


def request(origin, action, body, capability=None, *, trust=None):
    if validate_origin(origin) != origin or action not in ("start", "poll", "status"):
        return {"state": "invalid_configuration"}
    headers = {"Content-Type": "application/json"}
    if capability is not None:
        if action != "status" or not secret_ok(capability):
            return {"state": "invalid_configuration"}
        headers["X-Managed-Capability"] = capability
    try:
        req = urllib.request.Request(origin + PREFIX + "/" + action,
                                     data=json.dumps(body).encode(), headers=headers, method="POST")
        context = context_for(origin, trust)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                             urllib.request.HTTPSHandler(context=context))
        with opener.open(req, timeout=5) as res:
            raw = res.read(8193)
        if len(raw) > 8192:
            return {"state": "invalid_response"}
        result = json.loads(raw)
        return result if isinstance(result, dict) else {"state": "invalid_response"}
    except urllib.error.HTTPError as error:
        return {"state": {401: "authorization_required", 403: "authorization_required",
                          404: "pairing_not_supported", 429: "slow_down",
                          400: "invalid_or_expired"}.get(error.code, "unreachable")}
    except ssl.SSLCertVerificationError:
        return {"state": "unreachable"}
    except (OSError, ValueError, TypeError):
        return {"state": "unreachable"}


class Client:
    def __init__(self, directory, call=request, clock=time.time):
        self.directory = Path(directory)
        self.call = call
        self.clock = clock
        self.lock = threading.RLock()
        self.pending = None
        self.grant = None
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.is_symlink() or self.directory.stat().st_mode & 0o077:
            raise PermissionError("Pairing directory must be private")
        self.path = self.directory / "grant.json"
        if self.path.exists() or self.path.is_symlink():
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "r") as f:
                if os.fstat(f.fileno()).st_mode & 0o077:
                    raise PermissionError("Pairing grant must be private")
                data = json.loads(f.read(8193))
            if (isinstance(data, dict) and validate_origin(data.get("origin")) == data.get("origin")
                    and isinstance(data.get("origin"), str) and secret_ok(data.get("capability"))
                    and isinstance(data.get("expires"), (int, float))
                    and isinstance(data.get("grant_id"), str) and len(data["grant_id"]) == 32
                    and all(c in "0123456789abcdef" for c in data["grant_id"])):
                self.grant = data

    def save(self, data):
        fd, tmp = tempfile.mkstemp(dir=self.directory)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def start(self, origin):
        origin = validate_origin(origin)
        if not origin:
            return {"state": "invalid_configuration"}
        with self.lock:
            if self.grant:
                return {"state": "disconnect_first"}
            if self.pending and self.pending["expires"] > self.clock():
                return self.view()
            result = self.call(origin, "start", {})
            code = result.get("user_code")
            if (result.get("state") != "pending" or result.get("scope") != SCOPE
                    or not secret_ok(result.get("device_secret")) or not isinstance(code, str)
                    or len(code) != 8 or any(c not in ALPHABET for c in code)):
                return {"state": result.get("state") if result.get("state") in
                        ("pairing_not_supported", "unreachable", "slow_down", "authorization_required")
                        else "invalid_response"}
            self.pending = {"origin": origin, "secret": result["device_secret"], "code": code,
                            "expires": self.clock() + 300, "next_poll": self.clock() + 5}
            return self.view()

    def poll(self):
        with self.lock:
            p = self.pending
            if not p or p["expires"] <= self.clock():
                self.pending = None
                return {"state": "invalid_or_expired"}
            if self.clock() < p["next_poll"]:
                return self.view()
            p["next_poll"] = self.clock() + 5
            result = self.call(p["origin"], "poll", {"device_secret": p["secret"]})
            state = result.get("state")
            if state == "connected":
                gid = result.get("grant_id")
                ttl = result.get("expires_in")
                if (result.get("scope") != SCOPE or not secret_ok(result.get("capability"))
                        or not isinstance(gid, str) or len(gid) != 32
                        or any(c not in "0123456789abcdef" for c in gid)
                        or type(ttl) is not int or not 1 <= ttl <= 86400):
                    self.pending = None
                    return {"state": "invalid_response"}
                grant = {"origin": p["origin"], "capability": result["capability"],
                         "grant_id": gid, "expires": self.clock() + ttl}
                self.save(grant)
                self.grant, self.pending = grant, None
                return self.view()
            if state == "invalid_or_expired":
                self.pending = None
                return {"state": state}
            if state not in ("pending", "slow_down", "unreachable"):
                return {"state": "invalid_response"}
            return self.view()

    def view(self):
        with self.lock:
            if self.grant:
                return {"state": "connected" if self.grant["expires"] > self.clock() else "expired",
                        "origin": self.grant["origin"], "grant_id": self.grant["grant_id"],
                        "expires": self.grant["expires"], "scope": SCOPE}
            if self.pending and self.pending["expires"] > self.clock():
                return {"state": "pending", "origin": self.pending["origin"],
                        "user_code": self.pending["code"], "expires": self.pending["expires"], "scope": SCOPE}
            return {"state": "not_connected"}

    def disconnect(self):
        # Local deletion only. Remote revocation is a separate admin operation.
        with self.lock:
            if self.path.exists():
                self.path.unlink()
            self.grant, self.pending = None, None
            return {"state": "not_connected"}

    def health(self):
        with self.lock:
            g = self.grant
            if not g:
                return None
            if g["expires"] <= self.clock():
                return {"state": "authorization_required"}
            result = self.call(g["origin"], "status", {}, g["capability"])
            state = result.get("state")
            if state in ("loaded", "degraded", "not_loaded"):
                n, a = result.get("instances"), result.get("available")
                if type(n) is int and type(a) is int and 0 <= a <= n <= 10000:
                    return {"state": state, "instances": n, "available": a}
            if state in ("authorization_required", "unauthorized"):
                return {"state": "authorization_required"}
            return {"state": "unreachable"}
