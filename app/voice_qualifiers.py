"""Explicit, conservative voice qualifiers; never fuzzy-match a target."""
from dataclasses import dataclass
import re
from voice_selection import normalize

@dataclass(frozen=True)
class Query:
    title: str
    creator: str | None = None
    provider: str | None = None
    room: str | None = None
    podcast: str | None = None
    qualified: bool = False
    group: str | None = None

def parse_query(text, german=True):
    """One free-text Alexa slot; qualifiers always require confirmation.
    
    Reserved separator phrases may occur in titles. Explicit confirmation
    prevents silently playing a stripped title. Use generic unqualified search
    to find titles containing reserved words.
    """
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 200:
        return None
    # Longer markers first. Do not infer a provider/room from a bare noun.
    markers = {"von":"creator", "über":"provider", "aus dem podcast":"podcast", "aus podcast":"podcast", "in der gruppe":"group", "in gruppe":"group", "im raum":"room",
               "in raum":"room", "im":"room", "in der":"room", "in dem":"room"} if german else {
               "by":"creator", "via":"provider", "on provider":"provider", "from podcast":"podcast",
               "in group":"group", "in the group":"group", "in room":"room", "in the":"room", "in":"room"}
    pattern = r"\s+(" + "|".join(re.escape(k) for k in sorted(markers, key=len, reverse=True)) + r")\s+"
    parts = re.split(pattern, text.strip(), flags=re.IGNORECASE)
    title = parts[0].strip()
    values = {}
    for i in range(1,len(parts),2):
        key = markers[normalize(parts[i])]
        value = parts[i+1].strip()
        if not value or key in values or len(value) > 100:
            return None
        values[key] = value
    if not title or ("room" in values and "group" in values):
        return None
    return Query(title, **values, qualified=bool(values))

def exact_target(states, name, allowed):
    """Match only a configured/paired physical player, by exact MA name.
    
    No fuzzy match, no selection by arbitrary raw IDs, no fallback to origin.
    """
    q = normalize(name)
    if not q or not isinstance(states, list):
        return "invalid", None
    matches = {s["player_id"] for s in states if isinstance(s, dict)
               and isinstance(s.get("player_id"), str)
               and s["player_id"] in allowed
               and isinstance(s.get("name"), str)
               and normalize(s["name"]) == q}
    if len(matches) != 1:
        return ("ambiguous" if matches else "not_found"), None
    pid = next(iter(matches))
    if not any(s.get("player_id") == pid and s.get("available", True)
               and s.get("enabled", True) for s in states if isinstance(s, dict)):
        return "unavailable", None
    return "ok", pid


def resolve_named_scope(states, name, allowed, group=False, aliases=None):
    """Resolve explicit names and configured aliases to live scopes only.
    Group alias values refer to the current MA owner ID, not static members.
    Every physical member must be paired; no group creation or splitting.
    """
    from transport_guard import active_scope
    if not isinstance(states, list) or not isinstance(name, str) or not normalize(name):
        return "invalid", None
    q = normalize(name)
    by_id = {s["player_id"]:s for s in states if isinstance(s,dict) and isinstance(s.get("player_id"),str)}
    matches = {pid for pid,s in by_id.items() if isinstance(s.get("name"),str) and normalize(s["name"]) == q}
    if aliases:
        matches.update(pid for alias,pid in aliases.items() if normalize(alias)==q and pid in by_id)
    valid = {}
    for pid in matches:
        if not group:
            if pid in allowed:
                valid[pid] = pid
            continue
        scope = active_scope(pid, states)
        if not scope or scope[0] != pid or len(scope[1]) < 2:
            continue
        physical = scope[1] & set(allowed)
        if len(physical) >= 2 and scope[1] <= (set(allowed) | {pid}):
            valid[pid] = sorted(physical)[0]
    if len(valid) != 1:
        return ("ambiguous" if valid else "not_found"), None
    selected = next(iter(valid.values()))
    s = by_id[selected]
    if not s.get("available",True) or not s.get("enabled",True):
        return "unavailable", None
    return "ok", selected
