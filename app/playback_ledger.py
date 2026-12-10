"""Correlate Alexa playback callbacks without exposing stream capabilities.

The token identifies one directive, not a URL or MA queue. A late callback from
a replaced directive cannot change the active stream or its resume position.
An Alexa Started event is a receiver acknowledgement, not proof of audible PCM.
"""
from collections import OrderedDict
from hashlib import sha256
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit, parse_qs, unquote
from uuid import uuid4

MAX_DEVICES = 128
MAX_AGE = 86400
PREFIX = "/api/music_assistant_alexa_skill/stream/"


def stream_identity(url):
    """Stable content route, excluding capability expiration and signature."""
    parsed = urlsplit(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query = tuple(sorted((k, tuple(v)) for k, v in query.items()
                         if not k.startswith("_ma_bridge_")))
    return sha256(repr((parsed.scheme, parsed.netloc, unquote(parsed.path), query)).encode()).hexdigest()


def stream_route(url):
    path = urlsplit(url).path
    if path.startswith(PREFIX):
        path = path[len(PREFIX):]
    return path.strip("/").split("/", 1)[0]


def valid_offset(value):
    return value if type(value) is int and 0 <= value <= 86400000 else 0


class PlaybackLedger:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = RLock()
        self._current = OrderedDict()

    def issue(self, device_id, url, player_id=None, offset=0, generation=None):
        token = uuid4().hex
        if not device_id:
            return token
        with self._lock:
            self._current[device_id] = {
                "token": token, "identity": stream_identity(url),
                "route": stream_route(url), "player": player_id, "generation": generation,
                "issued": self._clock(), "state": "issued",
                "requested_offset": valid_offset(offset), "offset": 0,
            }
            self._current.move_to_end(device_id)
            while len(self._current) > MAX_DEVICES:
                self._current.popitem(last=False)
        return token

    def _active(self, device_id):
        entry = self._current.get(device_id)
        if entry and self._clock() - entry["issued"] <= MAX_AGE:
            return entry
        self._current.pop(device_id, None)
        return None

    def event(self, device_id, token, state, offset=None):
        """Return safe diagnostic fields for current events; ignore stale ones."""
        with self._lock:
            entry = self._active(device_id)
            if not entry or not token or entry["token"] != token:
                return None
            if state not in {"started", "stopped", "finished", "failed", "nearly_finished"}:
                return None
            if entry["state"] in {"stopped", "finished", "failed"}:
                return None
            if state != "nearly_finished":
                entry["state"] = state
            entry["offset"] = valid_offset(offset)
            return {
                "trace": token[:12], "route": entry["route"],
                "generation": entry["generation"],
                "event": state, "requested_ms": entry["requested_offset"],
                "reported_ms": entry["offset"],
                "since_directive_ms": round((self._clock() - entry["issued"]) * 1000),
            }

    def resume_offset(self, device_id, url, player_id=None, generation=None):
        """Only finite single-item streams can reuse a confirmed stopped offset.

        Flow/group/source routes can start from a new server-side position even
        when their URL is unchanged. Alexa must not additionally skip into them.
        Full MA-side resume/seek behavior still requires live integration tests.
        """
        with self._lock:
            entry = self._active(device_id)
            if (entry and entry["state"] == "stopped"
                    and entry["route"] == "single"
                    and entry["player"] == player_id
                    and entry["generation"] == generation
                    and entry["identity"] == stream_identity(url)):
                return entry["offset"]
            return 0


ledger = PlaybackLedger()
