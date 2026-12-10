"""Bounded per-member transport echo suppression for active playback groups.

Amazon TextCommand returns ordinary intents, without a trustworthy origin flag.
This guard is a mitigation, not a proof of command origin. Never reserve static
group members that are not currently captured by the same playback owner.
"""
from threading import RLock
from time import monotonic
from uuid import uuid4

TTL = 15
CAPACITY = 256
COMMANDS = {"pause", "stop", "resume"}


def active_scope(player_id, states):
    """Use MA's live synced_to/active_group relationships, never configured members."""
    if not isinstance(states, list):
        return None
    by_id = {p["player_id"]: p for p in states
             if isinstance(p, dict) and isinstance(p.get("player_id"), str)}

    def owner(pid):
        seen = set()
        while pid in by_id and pid not in seen:
            seen.add(pid)
            state = by_id[pid]
            target = next((value for value in (state.get("synced_to"), state.get("active_group"))
                           if isinstance(value, str) and value and value != pid), None)
            if not target:
                return pid
            pid = target
        return None

    root = owner(player_id)
    if root is None:
        return None
    members = {pid for pid, state in by_id.items()
               if state.get("available", True) and state.get("enabled", True)
               and owner(pid) == root}
    if player_id not in members:
        return None
    return root, members


class TransportGuard:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.pending = {}

    def _prune(self):
        now = self.clock()
        self.pending = {key: value for key, value in self.pending.items()
                        if value[1] > now}

    def reserve(self, members, command):
        """Reserve the whole active scope atomically, before forwarding."""
        if command not in COMMANDS or not members or len(members) > CAPACITY:
            return None
        with self.lock:
            self._prune()
            keys = {(pid, command) for pid in members}
            if keys.intersection(self.pending) or len(self.pending) + len(keys) > CAPACITY:
                return None
            lease = uuid4().hex
            for key in keys:
                self.pending[key] = (lease, self.clock() + TTL, False)
            return lease

    def classify(self, player_id, command):
        """First matching callback is local-only; repeated callbacks are ignored."""
        with self.lock:
            self._prune()
            key = (player_id, command)
            value = self.pending.get(key)
            if value is None:
                return "new"
            lease, expiry, consumed = value
            self.pending[key] = (lease, expiry, True)
            return "duplicate" if consumed else "echo"

    def cancel(self, lease):
        """Only for a failure known to precede command dispatch."""
        with self.lock:
            self.pending = {key: value for key, value in self.pending.items()
                            if value[0] != lease}


class RequestClaims:
    """Deduplicate verified Alexa request IDs before irreversible MA commands.

    Keep uncertain requests claimed: a timeout is not proof of no dispatch.
    A full registry fails closed rather than evicting an unexpired claim.
    """
    def __init__(self, clock=monotonic, ttl=150, capacity=2048):
        self.clock = clock
        self.ttl = ttl
        self.capacity = capacity
        self.lock = RLock()
        self.pending = {}

    def claim(self, device_id, request_id):
        if not isinstance(device_id, str) or not device_id or not isinstance(request_id, str) or not request_id:
            return False
        with self.lock:
            now = self.clock()
            self.pending = {key: expiry for key, expiry in self.pending.items() if expiry > now}
            key = (device_id, request_id)
            if key in self.pending or len(self.pending) >= self.capacity:
                return False
            self.pending[key] = now + self.ttl
            return True


request_claims = RequestClaims()
guard = TransportGuard()
