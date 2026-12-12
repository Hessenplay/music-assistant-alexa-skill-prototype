"""Managed, read-only health monitoring. No Google credentials or browser profile access."""
from concurrent.futures import ThreadPoolExecutor
from collections import deque
import copy
import time
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from uuid import uuid4

MAX_RESPONSE = 262144
INTERVAL = 60


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def configuration(path=Path("/data/options.json")):
    try:
        values = json.loads(path.read_text())
        if not isinstance(values, dict):
            return "", ""
        return values.get("MA_STATUS_URL") or "", values.get("MA_STATUS_TOKEN") or ""
    except (OSError, ValueError):
        return "", ""


def validate_origin(value):
    """Only explicit HTTPS origins. Never forward a token to discovered addresses."""
    if not isinstance(value, str) or not value or any(ord(c) < 33 for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path not in ("", "/")
                or parsed.query or parsed.fragment or "\\" in value):
            return None
        parsed.port  # validate explicit port
        return parsed.geturl().rstrip("/")
    except ValueError:
        return None


def provider_health(url, token):
    if not url and not token:
        return {"state": "not_configured"}
    origin = validate_origin(url)
    if (not origin or not isinstance(token, str) or not token
            or len(token) > 16384 or any(ord(c) < 33 or ord(c) > 126 for c in token)):
        return {"state": "invalid_configuration"}
    # Explicit, user-authorized read-only MA API call; TLS certificate validation
    # remains enabled. No redirects, environment proxies, cookie jar or writes.
    try:
        req = urllib.request.Request(
            origin + "/api",
            data=json.dumps({"message_id": str(uuid4()), "command": "providers", "args": {}}).encode(),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=5) as response:
            if response.status != 200:
                return {"state": "unreachable"}
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return {"state": "invalid_response"}
        providers = json.loads(raw)
        if not isinstance(providers, list) or not all(isinstance(p, dict) for p in providers):
            return {"state": "invalid_response"}
        selected = [p for p in providers if p.get("domain") == "ytmusic"]
        count = len(selected)
        available = sum(p.get("available") is True for p in selected)
        state = "not_loaded" if not count else ("loaded" if available == count else "degraded")
        return {"state": state, "instances": count, "available": available}
    except urllib.error.HTTPError as error:
        return {"state": "authorization_required" if error.code in (401, 403) else "unreachable"}
    except (OSError, ValueError, TypeError):
        return {"state": "unreachable"}


RECOVERY = {
    "starting": "wait_for_initial_check",
    "ma_unreachable": "check_ma_service",
    "po_unreachable": "check_po_service",
    "ma_authorization_required": "authorize_ma_status",
    "ma_configuration_invalid": "correct_ma_configuration",
    "provider_setup_required": "open_ma_provider_setup",
    "provider_loaded": "verify_playback_in_ma",
    "provider_degraded": "inspect_provider_in_ma",
    "provider_status_unknown": "check_ma_api",
    "check_failed": "inspect_service_health",
}


def summarize(servers, po, provider):
    # Provider availability is not proof of Google authentication or playback.
    if not servers and provider["state"] not in ("loaded", "degraded", "not_loaded"):
        return "ma_unreachable"
    if not po.get("reachable"):
        return "po_unreachable"
    states = {"not_configured": "ma_authorization_required",
              "authorization_required": "ma_authorization_required",
              "invalid_configuration": "ma_configuration_invalid",
              "not_loaded": "provider_setup_required",
              "loaded": "provider_loaded",
              "degraded": "provider_degraded"}
    return states.get(provider["state"], "provider_status_unknown")


class HealthManager:
    def __init__(self, discover, po_health, config=configuration, interval=INTERVAL, paired_health=None):
        self.discover = discover
        self.po_health = po_health
        self.config = config
        self.paired_health = paired_health
        self.interval = interval
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.snapshot = {"state": "starting", "servers": [], "po_token": {},
                         "provider": {"state": "unknown"}, "checked_at": None,
                         "authorization": "provider_cookie_required", "playback_verified": False}
        self.thread = None
        self.events = deque(maxlen=32)
        self.last_checked_monotonic = None
        self.consecutive_checks = 0

    def provider_check(self, url, token):
        if self.paired_health is not None:
            paired = self.paired_health()
            if paired is not None:
                return paired  # no fallback on expiry or revocation
        return provider_health(url, token)

    def check(self):
        try:
            url, token = self.config()
            with ThreadPoolExecutor(max_workers=3) as pool:
                ma = pool.submit(self.discover)
                po = pool.submit(self.po_health)
                provider = pool.submit(self.provider_check, url, token)
                servers, po_result, provider_result = ma.result(), po.result(), provider.result()
            result = {"servers": servers, "po_token": po_result, "provider": provider_result,
                      "state": summarize(servers, po_result, provider_result),
                      "authorization": "provider_cookie_required", "playback_verified": False,
                      "checked_at": datetime.now(timezone.utc).isoformat()}
        except Exception:
            # Never include exception text or old potentially stale health data.
            result = {"state": "check_failed", "servers": [], "po_token": {},
                      "provider": {"state": "unknown"}, "authorization": "provider_cookie_required",
                      "playback_verified": False, "checked_at": datetime.now(timezone.utc).isoformat()}
        with self.lock:
            previous = self.snapshot["state"]
            current = result["state"]
            self.consecutive_checks = self.consecutive_checks + 1 if current == previous else 1
            if previous != current:
                self.events.append({"from": previous, "to": current, "at": result["checked_at"]})
                print(f"Managed status: {previous} -> {current}", flush=True)
            result["next_action"] = RECOVERY.get(current, "inspect_service_health")
            result["consecutive_checks"] = self.consecutive_checks
            self.snapshot = result
            self.last_checked_monotonic = time.monotonic()

    def status(self):
        with self.lock:
            result = copy.deepcopy(self.snapshot)
            result["events"] = list(copy.deepcopy(self.events))
            result["next_action"] = RECOVERY.get(result["state"], "inspect_service_health")
            result["age_seconds"] = (None if self.last_checked_monotonic is None else
                                     max(0, round(time.monotonic() - self.last_checked_monotonic)))
            result["stale"] = (result["age_seconds"] is not None and
                               result["age_seconds"] > self.interval * 3)
            return result

    def run(self):
        while not self.stop_event.is_set():
            self.check()
            self.stop_event.wait(self.interval)

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.run, name="managed-health", daemon=True)
            self.thread.start()

    def stop(self):
        self.stop_event.set()
