"""Read-only search adapter for the pinned MA client (1.5.1).

Global search is a bounded provider result, not proof of exhaustive catalog
coverage. Explicit provider filters must not fall back to another provider.
"""
import asyncio
import logging
import json
from dataclasses import dataclass

import aiohttp
from music_assistant_client import MusicAssistantClient
from music_assistant_models.enums import MediaType, QueueOption
from env_secrets import get_env_secret
from voice_selection import Candidate, MEDIA_TYPES, normalize
from transport_guard import active_scope
from voice_qualifiers import exact_target, resolve_named_scope
from voice_playback_claims import claims

logger = logging.getLogger(__name__)
SEARCH_TIMEOUT = 4
SEARCH_LIMIT = 25
FIELDS = {
    "track": "tracks", "album": "albums", "artist": "artists",
    "playlist": "playlists", "radio": "radio", "podcast": "podcasts",
}


@dataclass(frozen=True)
class SearchResponse:
    status: str
    candidates: tuple[Candidate, ...] = ()
    target: str | None = None
    members: tuple[str, ...] = ()
    physical_player: str | None = None
    target_name: str | None = None


def target_aliases():
    """Optional admin-supplied JSON alias -> MA player ID; invalid config fails closed."""
    raw = get_env_secret("VOICE_TARGET_ALIASES")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or len(data)>128:
            return None
        seen = set()
        for key,value in data.items():
            if not isinstance(key,str) or not normalize(key) or len(key)>100 or not isinstance(value,str) or not value or len(value)>256:
                return None
            if normalize(key) in seen:
                return None
            seen.add(normalize(key))
        return data
    except (ValueError,TypeError):
        return None


def _provider_names(client):
    return {p.instance_id: p.domain for p in client.providers}


def _creator(item):
    artists = getattr(item, "artists", None)
    if artists:
        return ", ".join(a.name for a in artists if getattr(a, "name", None))
    for key in ("publisher", "owner", "author"):
        value = getattr(item, key, None)
        if isinstance(value, str) and value:
            return value
    podcast = getattr(item, "podcast", None)
    return getattr(podcast, "name", "") or ""


def _candidate(item, media_type, providers, explicit_provider):
    uri = getattr(item, "uri", None)
    title = getattr(item, "name", None)
    provider_id = getattr(item, "provider", "")
    domain = providers.get(provider_id, provider_id)
    if not isinstance(uri, str) or not uri or not isinstance(title, str) or not title:
        return None
    if not getattr(item, "available", True) or not getattr(item, "is_playable", True):
        return None
    # Library objects can resolve to multiple streaming providers. Do not
    # treat a library URI as proof that an explicitly requested provider plays.
    if explicit_provider and (not domain or normalize(domain) != normalize(explicit_provider)):
        return None
    return Candidate(uri, media_type, title, _creator(item), domain or "", getattr(item, "version", "") or "", explicit_provider or "")


async def _search(client, physical_player, query, media_type=None, provider=None, creator=None, room=None, allowed=(), podcast=None, group=None):
    if not physical_player or not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
        return SearchResponse("invalid")
    if media_type is not None and media_type not in MEDIA_TYPES:
        return SearchResponse("invalid")
    if media_type == "podcast_episode" and not podcast:
        return SearchResponse("unsupported")
    if podcast and media_type != "podcast_episode":
        return SearchResponse("invalid")
    fields = {k: v for k, v in FIELDS.items() if not media_type or k == media_type}
    types = []
    for key in fields:
        try:
            types.append(MediaType(key))
        except ValueError:
            return SearchResponse("unsupported")
    states = await client.send_command("players/all")
    if room or group:
        aliases = target_aliases()
        if aliases is None:
            return SearchResponse("alias_invalid")
        status, chosen = resolve_named_scope(states, group or room, allowed, group=bool(group), aliases=aliases)
        if status != "ok":
            return SearchResponse(("group_" if group else "room_") + status)
        physical_player = chosen
    scope = active_scope(physical_player, states)
    if scope is None:
        return SearchResponse("target_unavailable")
    owner, members = scope
    # An explicitly named room means that room only, not its current group.
    if room and (owner != physical_player or len(members) != 1):
        return SearchResponse("room_grouped")
    target_name = next((p.get("name") for p in states if p.get("player_id") == owner), None)
    providers = _provider_names(client)
    if provider and normalize(provider) not in {normalize(v) for v in providers.values() if v}:
        return SearchResponse("provider_unavailable")
    if media_type == "podcast_episode":
        return await _episode_search(client, query, podcast, provider, creator, providers,
                                     owner, members, physical_player, target_name)
    result = await client.music.search(query.strip(), media_types=types, limit=SEARCH_LIMIT)
    candidates = []
    truncated = False
    for kind, field in fields.items():
        items = getattr(result, field, None)
        if items is None:
            return SearchResponse("unsupported")
        if len(items) >= SEARCH_LIMIT:
            truncated = True
        for item in items:
            c = _candidate(item, kind, providers, provider)
            if c is not None:
                names = [a.name for a in (getattr(item, "artists", None) or []) if getattr(a, "name", None)]
                if creator and normalize(creator) not in {normalize(n) for n in [c.creator, *names] if n}:
                    continue
                candidates.append(c)
    return SearchResponse("refine" if truncated else "ok", tuple(candidates), owner, tuple(sorted(members)), physical_player, target_name)


async def _episode_search(client, query, podcast, provider, creator, providers,
                          owner, members, physical_player, target_name):
    """Pinned client exposes episode traversal, not global episode search."""
    result = await client.music.search(podcast, media_types=[MediaType.PODCAST], limit=SEARCH_LIMIT)
    parents = getattr(result, "podcasts", None)
    if parents is None:
        return SearchResponse("unsupported")
    if len(parents) >= SEARCH_LIMIT:
        return SearchResponse("refine")
    exact = {}
    for item in parents:
        candidate = _candidate(item, "podcast", providers, provider)
        if candidate and normalize(candidate.title) == normalize(podcast):
            exact[candidate.uri] = item
    if len(exact) != 1:
        return SearchResponse("podcast_ambiguous" if exact else "podcast_not_found")
    parent = next(iter(exact.values()))
    item_id = getattr(parent, "item_id", None)
    provider_id = getattr(parent, "provider", None)
    if not item_id or not provider_id:
        return SearchResponse("unsupported")
    episodes = await client.music.get_podcast_episodes(item_id, provider_id)
    if len(episodes) > 5000:
        return SearchResponse("refine")
    candidates = []
    for item in episodes:
        candidate = _candidate(item, "podcast_episode", providers, provider)
        if candidate is None or normalize(query) not in normalize(candidate.title):
            continue
        if creator and normalize(candidate.creator) != normalize(creator):
            continue
        candidates.append(candidate)
    return SearchResponse("ok", tuple(candidates), owner, tuple(sorted(members)),
                          physical_player, target_name)


async def _run(server_url, token, *args):
    async with aiohttp.ClientSession() as session:
        async with MusicAssistantClient(server_url, session, token=token) as client:
            return await _search(client, *args)


def search_media(physical_player, query, media_type=None, provider=None, creator=None, room=None, allowed=(), podcast=None, group=None):
    server = get_env_secret("MA_API_URL")
    if not server:
        return SearchResponse("unavailable")
    try:
        async def bounded():
            return await asyncio.wait_for(_run(server, get_env_secret("MA_API_TOKEN"),
                physical_player, query, media_type, provider, creator, room, allowed, podcast, group), timeout=SEARCH_TIMEOUT)
        return asyncio.run(bounded())
    except TimeoutError:
        return SearchResponse("timeout")
    except Exception as exc:
        # Never log spoken queries, tokens or provider response bodies.
        logger.warning("Voice search unavailable: %s", type(exc).__name__)
        return SearchResponse("unavailable")


async def _play_selected(client, physical_player, target, members, candidate, dispatch=None):
    """Revalidate the original topology immediately before dispatch.

    Never substitute a different URI or queue, or retry uncertain mutations.
    MA has no atomic topology-check-and-play API; a server-side race remains.
    """
    if not physical_player or not target or not members or not isinstance(candidate, Candidate):
        return "invalid"
    # MA 2.10.15 may resolve a provider URI to a merged library item and
    # discover alternate streams on capacity failure. No strict API exists.
    if candidate.required_provider:
        return "provider_lock_unsupported"
    scope = active_scope(physical_player, await client.send_command("players/all"))
    if scope is None or scope[0] != target or tuple(sorted(scope[1])) != tuple(members):
        return "target_changed"
    queue = await client.player_queues.get_active_queue(physical_player)
    if queue is None or queue.queue_id != target:
        return "target_changed"
    if dispatch is not None:
        dispatch[0] = True
    await client.player_queues.play_media(target, candidate.uri, option=QueueOption.REPLACE,
                                          radio_mode=False)
    return "accepted"


async def _run_play(server, token, *args):
    async with aiohttp.ClientSession() as session:
        async with MusicAssistantClient(server, session, token=token) as client:
            return await _play_selected(client, *args)


def play_selected(physical_player, target, members, candidate):
    if isinstance(candidate, Candidate) and candidate.required_provider:
        return "provider_lock_unsupported"
    server = get_env_secret("MA_API_URL")
    if not server:
        return "unavailable"
    lease = claims.claim(target, members)
    if lease is None:
        return "busy"
    dispatch = [False]
    outcome = "unavailable"
    try:
        async def bounded():
            return await asyncio.wait_for(_run_play(server, get_env_secret("MA_API_TOKEN"),
                physical_player, target, members, candidate, dispatch), timeout=4)
        outcome = asyncio.run(bounded())
    except Exception as exc:
        logger.warning("Voice playback error: %s", type(exc).__name__)
        outcome = "uncertain" if dispatch[0] else ("timeout" if isinstance(exc, TimeoutError) else "unavailable")
    finally:
        claims.finish(lease, uncertain=outcome == "uncertain")
    return outcome
