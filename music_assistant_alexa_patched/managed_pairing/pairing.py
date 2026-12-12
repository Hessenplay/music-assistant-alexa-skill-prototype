"""Transport-independent, experimental device pairing for YTM status only.

The trusted MA adapter must enforce administrator authentication before approval
or revocation. Never expose this registry directly as an unauthenticated API.
No Google credentials, MA login tokens, or provider write operations.
"""
from collections import deque
from dataclasses import dataclass
import hashlib
import secrets
import threading
import time

SCOPE = "ytmusic.status.read"
PAIR_TTL = 300
POLL_INTERVAL = 5
GRANT_TTL = 86400
MAX_PENDING = 32
MAX_GRANTS = 32
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def valid_secret(value):
    return isinstance(value, str) and len(value) == 43 and all(
        c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in value
    )


@dataclass
class Pending:
    user_code_hash: str
    expires: float
    next_poll: float
    approved: bool = False


@dataclass
class Grant:
    grant_id: str
    expires: float


class PairingRegistry:
    """Bounded pending state; optional durable grant store."""
    def __init__(self, clock=time.monotonic, store=None):
        self.clock = clock
        self.store = store
        self.lock = threading.RLock()
        self.pending = {}
        self.grants = {}
        self.starts = deque()
        self.approvals = deque()

    def _prune(self, now):
        self.pending = {key: item for key, item in self.pending.items() if item.expires > now}
        self.grants = {key: item for key, item in self.grants.items() if item.expires > now}
        for queue in (self.starts, self.approvals):
            while queue and queue[0] <= now - 60:
                queue.popleft()

    def start(self):
        with self.lock:
            now = self.clock()
            self._prune(now)
            if len(self.starts) >= 8 or len(self.pending) >= MAX_PENDING:
                return {"state": "rate_limited"}
            self.starts.append(now)
            device_secret = secrets.token_urlsafe(32)
            for _ in range(8):
                user_code = "".join(secrets.choice(ALPHABET) for _ in range(8))
                code_hash = digest(user_code)
                if all(p.user_code_hash != code_hash for p in self.pending.values()):
                    break
            else:
                return {"state": "unavailable"}
            self.pending[digest(device_secret)] = Pending(code_hash, now + PAIR_TTL, now + POLL_INTERVAL)
            return {"state": "pending", "device_secret": device_secret, "user_code": user_code,
                    "scope": SCOPE, "expires_in": PAIR_TTL, "interval": POLL_INTERVAL}

    def approve(self, user_code, *, administrator):
        """administrator is supplied by the trusted server-side MA auth context only."""
        if administrator is not True:
            return {"state": "forbidden"}
        with self.lock:
            now = self.clock()
            self._prune(now)
            if len(self.approvals) >= 12:
                return {"state": "rate_limited"}
            self.approvals.append(now)
            if not isinstance(user_code, str) or len(user_code) > 16:
                return {"state": "invalid_or_expired"}
            code = user_code.strip().upper().replace("-", "")
            if len(code) != 8 or any(c not in ALPHABET for c in code):
                return {"state": "invalid_or_expired"}
            for pending in self.pending.values():
                if secrets.compare_digest(pending.user_code_hash, digest(code)):
                    if pending.approved:
                        return {"state": "already_approved"}
                    pending.approved = True
                    return {"state": "approved", "scope": SCOPE}
            return {"state": "invalid_or_expired"}

    def poll(self, device_secret):
        if not valid_secret(device_secret):
            return {"state": "invalid_or_expired"}
        with self.lock:
            now = self.clock()
            self._prune(now)
            key = digest(device_secret)
            pending = self.pending.get(key)
            if pending is None:
                return {"state": "invalid_or_expired"}
            if now < pending.next_poll:
                return {"state": "slow_down", "interval": POLL_INTERVAL}
            pending.next_poll = now + POLL_INTERVAL
            if not pending.approved:
                return {"state": "pending"}
            if self.store is None and len(self.grants) >= MAX_GRANTS:
                return {"state": "capacity_reached"}
            capability = secrets.token_urlsafe(32)
            grant_id = secrets.token_hex(16)
            if self.store is not None:
                if not self.store.issue(capability, grant_id):
                    return {"state": "capacity_reached"}
            else:
                self.grants[digest(capability)] = Grant(grant_id, now + GRANT_TTL)
            del self.pending[key]  # one-time redemption, including concurrent callers
            return {"state": "connected", "capability": capability, "grant_id": grant_id,
                    "scope": SCOPE, "expires_in": GRANT_TTL}

    def allows(self, capability, scope):
        if scope != SCOPE or not valid_secret(capability):
            return False
        with self.lock:
            self._prune(self.clock())
            if self.store is not None:
                return self.store.allows(capability, scope)
            return digest(capability) in self.grants

    def revoke(self, grant_id, *, administrator):
        if administrator is not True:
            return {"state": "forbidden"}
        with self.lock:
            if self.store is not None:
                self.store.revoke(grant_id)
                return {"state": "revoked"}
            for key, grant in list(self.grants.items()):
                if grant.grant_id == grant_id:
                    del self.grants[key]
            return {"state": "revoked"}

    def status(self, capability, provider_snapshot):
        """Dedicated scope-limited operation. Snapshot supplied by trusted MA adapter."""
        if not self.allows(capability, SCOPE):
            return {"state": "unauthorized"}
        selected = [p for p in provider_snapshot if p.get("domain") == "ytmusic"]
        count = len(selected)
        available = sum(p.get("available") is True for p in selected)
        return {"state": "loaded" if count and count == available else "degraded" if count else "not_loaded",
                "instances": count, "available": available, "playback_verified": False}
