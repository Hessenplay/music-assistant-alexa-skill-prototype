# -*- coding: utf-8 -*-
"""Send player commands to Music Assistant via music_assistant_client.

Next/Previous/StartOver are safe to send unconditionally: MA handles them
at the queue level and reacts by pushing new content via /ma/push-url,
not by speaking a command-like phrase.

Pause/Stop/Resume can echo through Alexa TextCommand. Use forward_transport
for these commands so every currently active member is guarded. Origin
identification remains heuristic until a distinct control protocol exists.
"""

import asyncio
import logging

import aiohttp
from music_assistant_client import MusicAssistantClient
from music_assistant_client.exceptions import (
    CannotConnect,
    ConnectionFailed,
    InvalidServerVersion,
)
from music_assistant_models.errors import MusicAssistantError

from env_secrets import get_env_secret
from transport_guard import guard, active_scope

logger = logging.getLogger(__name__)

SUPPORTED_COMMANDS = ("next", "previous", "start_over", "pause", "stop", "resume")

_COMMAND_TIMEOUT = 3


async def _forward_transport(server_url, token, player_id, command):
    async with aiohttp.ClientSession() as session:
        async with MusicAssistantClient(server_url, session, token=token) as client:
            # Fresh server state, not the client's possibly stale initial cache.
            states = await client.send_command("players/all")
            scope = active_scope(player_id, states)
            if scope is None:
                return "unavailable"
            owner, members = scope
            if guard.reserve(members, command) is None:
                return "duplicate"
            # From this point an exception/timeout does not prove that the server
            # did not receive the command. Keep the reservation until it expires.
            action = {"pause": client.players.pause, "stop": client.players.stop,
                      "resume": client.players.play}[command]
            await action(player_id)
            return "forwarded_group" if owner != player_id or len(members) > 1 else "forwarded"


def forward_transport(player_id, command):
    if not player_id:
        return "unmapped"
    outcome = guard.classify(player_id, command)
    if outcome != "new":
        return outcome
    server_url = get_env_secret("MA_API_URL")
    if not server_url:
        return "unavailable"
    try:
        async def bounded():
            return await asyncio.wait_for(
                _forward_transport(server_url, get_env_secret("MA_API_TOKEN"), player_id, command),
                timeout=_COMMAND_TIMEOUT)
        outcome = asyncio.run(bounded())
        if command == "resume" and outcome == "forwarded":
            # A direct player may already be playing (MA-originated intent),
            # in which case MA sends no new TextCommand. Claim the local action
            # once, but only if an actual echo has not already claimed it.
            return guard.classify(player_id, command)
        return outcome
    except Exception as exc:
        logger.warning("Transport command outcome uncertain: %s", type(exc).__name__)
        return "uncertain"


async def _play_relative_index(client, player_id, offset):
    """Jump the active queue to current_index + offset (clamped to 0).

    MA's own queue/cmd/previous restarts the current track instead of
    going to the prior one once more than 5s have elapsed - always true
    for voice-triggered commands. Fetching the queue and calling
    play_index directly bypasses that heuristic. offset=0 restarts the
    current track (used for AMAZON.StartOverIntent).
    """
    queue = await client.player_queues.get_active_queue(player_id)
    if queue is None or queue.current_index is None:
        raise ValueError(f"No active queue/current track for player {player_id}")
    target_index = max(queue.current_index + offset, 0)
    await client.player_queues.play_index(queue.queue_id, target_index)


async def _send_command(server_url, token, player_id, command):
    async with aiohttp.ClientSession() as session:
        async with MusicAssistantClient(server_url, session, token=token) as client:
            if command == "next":
                await client.players.next_track(player_id)
            elif command == "previous":
                await _play_relative_index(client, player_id, -1)
            elif command == "start_over":
                await _play_relative_index(client, player_id, 0)
            elif command == "pause":
                await client.players.pause(player_id)
            elif command == "stop":
                await client.players.stop(player_id)
            elif command == "resume":
                # Not players.resume(): the alexa provider only overrides
                # play(), which is what speaks the AMAZON.ResumeIntent
                # utterance back into the device.
                await client.players.play(player_id)
            else:
                raise ValueError(f"Unsupported MA command: {command}")


def send_player_command(player_id, command):
    """Send a command to a Music Assistant player. Returns True on success.

    This opens a short-lived connection per call; commands are infrequent
    (voice-triggered), so the connection overhead is not a concern here.
    """
    if command not in SUPPORTED_COMMANDS:
        raise ValueError(f"Unsupported MA command: {command}")

    server_url = get_env_secret("MA_API_URL")
    token = get_env_secret("MA_API_TOKEN")

    if not server_url:
        logger.error("MA_API_URL is not set; cannot send %s command to MA", command)
        return False

    try:
        async def bounded_command():
            await asyncio.wait_for(_send_command(server_url, token, player_id, command),
                                   timeout=_COMMAND_TIMEOUT)
        asyncio.run(bounded_command())
        return True
    except (CannotConnect, ConnectionFailed, InvalidServerVersion, TimeoutError) as e:
        logger.warning("MA control unavailable: %s", type(e).__name__)
        return False
    except MusicAssistantError as e:
        logger.warning("MA rejected %s command: %s", command, type(e).__name__)
        return False
    except Exception as e:
        logger.warning("MA control failed: %s", type(e).__name__)
        return False


async def _physical_alexa_catalog(server_url, token):
    async with aiohttp.ClientSession() as session:
        async with MusicAssistantClient(server_url, session, token=token) as client:
            # connect() authenticates, but only start_listening() populates
            # client.providers and client.players.players. Use explicit RPCs.
            providers = await client.send_command("providers")
            players = await client.send_command("players/all")
            if not isinstance(providers, list) or not isinstance(players, list):
                raise ValueError("Invalid live player catalog")
            ids = {p["instance_id"] for p in providers if p.get("domain") == "alexa"}
            return {
                p["player_id"]: p["name"] for p in players
                if p.get("provider") in ids and p.get("type") == "player"
                and p.get("enabled", True) and p.get("available", True)
                and isinstance(p.get("player_id"), str) and isinstance(p.get("name"), str)
                and not p["player_id"].startswith("ugp_")
            }


def physical_alexa_catalog():
    """Fetch exact physical Alexa IDs. None signals unavailable, not an empty catalog."""
    server_url = get_env_secret("MA_API_URL")
    if not server_url:
        return None
    try:
        async def bounded():
            return await asyncio.wait_for(
                _physical_alexa_catalog(server_url, get_env_secret("MA_API_TOKEN")),
                timeout=_COMMAND_TIMEOUT)
        return asyncio.run(bounded())
    except Exception as exc:
        logger.warning("Alexa player catalog unavailable: %s", type(exc).__name__)
        return None
