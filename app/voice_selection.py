"""Deterministic media selection. No network calls, queue mutations or AI."""
from dataclasses import dataclass, replace
from time import monotonic
from threading import RLock
import unicodedata

MEDIA_TYPES = frozenset({"track", "album", "artist", "playlist", "radio", "podcast", "podcast_episode"})
MAX_CHOICES = 5


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@dataclass(frozen=True)
class Candidate:
    uri: str
    media_type: str
    title: str
    creator: str = ""
    provider: str = ""
    version: str = ""
    required_provider: str = ""


@dataclass(frozen=True)
class Selection:
    status: str
    candidates: tuple[Candidate, ...] = ()


def select(query: str, candidates, media_type=None, provider=None, creator=None):
    """Only an unambiguous exact match is automatic. Incomplete searches
    must be rejected by the caller before invoking this function."""
    q = normalize(query)
    if not q or (media_type is not None and media_type not in MEDIA_TYPES):
        return Selection("invalid")
    unique = {}
    for c in candidates:
        if not c.uri or not c.title or c.media_type not in MEDIA_TYPES:
            continue
        if media_type and c.media_type != media_type:
            continue
        if provider and normalize(c.provider) != normalize(provider):
            continue
        if creator and normalize(c.creator) != normalize(creator):
            continue
        key = (c.media_type, c.uri)
        if key in unique and unique[key] != c:
            return Selection("inconsistent")
        unique[key] = c
    exact = [c for c in unique.values() if normalize(c.title) == q]
    # Do not silently substitute fuzzy or similar titles, including a sole result.
    pool = exact or list(unique.values())
    ranked = tuple(sorted(pool, key=lambda c: (normalize(c.title), normalize(c.creator),
                                                 c.media_type, normalize(c.provider), c.uri)))
    if not ranked:
        return Selection("not_found")
    if len(exact) == 1:
        return Selection("exact", ranked)
    if len(ranked) > MAX_CHOICES:
        return Selection("refine")
    return Selection("choose", ranked)


@dataclass(frozen=True)
class Dialogue:
    session_id: str
    target: str
    candidates: tuple[Candidate, ...]
    expires: float
    members: tuple[str, ...] = ()
    physical_player: str = ""
    origin_player: str = ""
    target_name: str = ""
    query: object = None
    media_type: str | None = None


class Dialogues:
    """Bounded, process-local, per-device dialogues. One-shot selection."""
    def __init__(self, clock=monotonic, ttl=90, capacity=128):
        self.clock, self.ttl, self.capacity = clock, ttl, capacity
        self.lock = RLock()
        self.pending = {}

    def _prune(self):
        now = self.clock()
        self.pending = {k: v for k, v in self.pending.items() if v.expires > now}

    def open(self, device_id, session_id, target, candidates, members=(), physical_player="", origin_player="", target_name="", query=None, media_type=None):
        with self.lock:
            self._prune()
            candidates = tuple(candidates)
            if not device_id or not session_id or not target or not 1 <= len(candidates) <= MAX_CHOICES:
                return False
            if device_id not in self.pending and len(self.pending) >= self.capacity:
                return False
            self.pending[device_id] = Dialogue(session_id, target, candidates, self.clock() + self.ttl, tuple(members), physical_player, origin_player or physical_player, target_name, query, media_type)
            return True

    def peek(self, device_id, session_id):
        with self.lock:
            self._prune()
            d = self.pending.get(device_id)
            return d if d and d.session_id == session_id else None

    def revise(self, device_id, session_id, expected, candidates, query=None):
        """Replace only the still-current dialogue; never extend its lifetime."""
        with self.lock:
            self._prune()
            d = self.pending.get(device_id)
            candidates = tuple(candidates)
            if d is not expected or not d or d.session_id != session_id or not 1 <= len(candidates) <= MAX_CHOICES:
                return False
            self.pending[device_id] = replace(d, candidates=candidates, query=query if query is not None else d.query)
            return True

    def consume_named(self, device_id, session_id, field, value):
        """Exact field match only. Multiple matches require another number."""
        with self.lock:
            d = self.peek(device_id, session_id)
            if not d:
                return "missing", None, None
            if field not in {"creator", "version", "title"} or not isinstance(value, str) or not normalize(value):
                return "invalid", d, None
            matches = tuple(c for c in d.candidates if normalize(getattr(c, field)) == normalize(value))
            if len(matches) != 1:
                return "ambiguous" if matches else "not_found", d, None
            del self.pending[device_id]
            return "selected", d, matches[0]

    def choose(self, device_id, session_id, target, number):
        with self.lock:
            self._prune()
            d = self.pending.get(device_id)
            if not d or d.session_id != session_id or d.target != target:
                return None
            if type(number) is not int or not 1 <= number <= len(d.candidates):
                return None
            del self.pending[device_id]
            return d.candidates[number - 1]

    def consume(self, device_id, session_id, number):
        """Atomically consume the original selection, retaining its target snapshot."""
        with self.lock:
            self._prune()
            d = self.pending.get(device_id)
            if not d or d.session_id != session_id:
                return "missing", None, None
            if type(number) is not int or not 1 <= number <= len(d.candidates):
                return "invalid", d, None
            del self.pending[device_id]
            return "selected", d, d.candidates[number - 1]

    def cancel(self, device_id, session_id):
        with self.lock:
            self._prune()
            d = self.pending.get(device_id)
            if d and d.session_id == session_id:
                del self.pending[device_id]
                return True
            return False
