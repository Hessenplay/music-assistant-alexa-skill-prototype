"""Thread-safe device-scoped stream snapshots, never persisted across restarts."""
from threading import RLock
from time import monotonic, time
from urllib.parse import urlsplit, parse_qs, unquote

PREFIX = "/api/music_assistant_alexa_skill/stream/"
MAX_SESSIONS = 128
MAPPED_MAX_AGE = 86400
UNMAPPED_MAX_AGE = 120


def stream_player_id(url):
    """Extract the MA player ID from documented MA 2.10 stream routes."""
    try:
        parsed = urlsplit(url)
        path = parsed.path
        if path.startswith(PREFIX):
            path = "/" + path[len(PREFIX):]
        parts = [unquote(x) for x in path.strip("/").split("/")]
        route = parts[0]
        if route == "ugp" and len(parts) == 2:
            members = parse_qs(parsed.query).get("player_id", [])
            return members[0] if len(members) == 1 and members[0] else None
        if ((route in ("single", "flow") and len(parts) == 5)
                or (route == "source" and len(parts) == 4)
                or (route == "announcement" and len(parts) == 2)):
            player, dot, extension = parts[-1].rpartition(".")
            return player if dot and extension and player and "/" not in player else None
    except (TypeError, ValueError, IndexError):
        pass
    return None


class StreamStore:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = RLock()
        self._sessions = {}
        self._latest = None
        self._alexa = None
        self._alexa_sessions = {}
        self._version = 0

    def publish_ma(self, payload):
        player_id = payload.get("player_id") or stream_player_id(payload["streamUrl"])
        # Unknown routes are kept separate rather than sharing a None-key.
        # Strip the expiring capability query from the fallback identity.
        parsed = urlsplit(payload["streamUrl"])
        key = player_id or ("unmapped", parsed.netloc, parsed.path)
        with self._lock:
            now = self._clock()
            self._sessions = {k: v for k, v in self._sessions.items()
                              if now - v[0] <= MAPPED_MAX_AGE}
            self._version += 1
            snapshot = {**payload, "player_id": player_id, "version": self._version,
                        "timestamp": time()}
            self._sessions[key] = (now, snapshot)
            if len(self._sessions) > MAX_SESSIONS:
                oldest = min(self._sessions, key=lambda k: self._sessions[k][0])
                del self._sessions[oldest]
            self._latest = snapshot
            return dict(snapshot)

    def issue_if_current(self, player_id, version, issue):
        """Atomically validate a local generation and build a short local directive.

        The callback must not perform network IO. This does not order upstream
        pushes or Alexa's delivery of an already-created response.
        """
        with self._lock:
            item = self._sessions.get(player_id)
            if (not player_id or version is None or not item
                    or self._clock() - item[0] > MAPPED_MAX_AGE
                    or item[1]["version"] != version):
                return False
            issue()
            return True

    def latest_ma(self):
        with self._lock:
            return dict(self._latest) if self._latest else None

    def select_ma(self, player_id=None):
        """Never substitute another player's stream for an explicit mapping.

        For an unpaired Echo retain legacy single-player operation only when
        exactly one recently published target is unambiguous. Multiroom needs
        explicit device mappings. No inference from Alexa's opaque device ID.
        """
        with self._lock:
            now = self._clock()
            if player_id:
                item = self._sessions.get(player_id)
                return dict(item[1]) if item and now - item[0] <= MAPPED_MAX_AGE else None
            candidates = [s for ts, s in self._sessions.values()
                          if now - ts <= UNMAPPED_MAX_AGE]
            return dict(candidates[0]) if len(candidates) == 1 else None

    def publish_alexa(self, payload, expected_version=None):
        """Keep receiver metadata isolated; do not publish superseded MA snapshots.

        The unscoped latest entry remains a compatibility/diagnostic view only.
        """
        with self._lock:
            now = self._clock()
            player_id = payload.get("player_id")
            if expected_version is not None:
                item = self._sessions.get(player_id)
                if (not item or now - item[0] > MAPPED_MAX_AGE
                        or item[1]["version"] != expected_version):
                    return False
            snapshot = dict(payload)
            if player_id:
                self._alexa_sessions = {k: v for k, v in self._alexa_sessions.items()
                                        if now - v[0] <= MAPPED_MAX_AGE}
                self._alexa_sessions[player_id] = (now, snapshot)
                if len(self._alexa_sessions) > MAX_SESSIONS:
                    oldest = min(self._alexa_sessions, key=lambda k: self._alexa_sessions[k][0])
                    del self._alexa_sessions[oldest]
            self._alexa = snapshot
            return True

    def select_alexa(self, player_id):
        with self._lock:
            item = self._alexa_sessions.get(player_id)
            return (dict(item[1]) if item and self._clock() - item[0] <= MAPPED_MAX_AGE
                    else None)

    def latest_alexa(self):
        with self._lock:
            return dict(self._alexa) if self._alexa else None


store = StreamStore()
