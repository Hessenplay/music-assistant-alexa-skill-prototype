"""Exercise the actual MA command adapter with a mocked websocket client."""
import pathlib
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace as NS

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from skill import ma_control
from transport_guard import TransportGuard


class TransportAdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guard = TransportGuard()
        self.client = NS(
            send_command=AsyncMock(return_value=[
                {"player_id": "Max", "group_members": ["Bad", "Schlafzimmer", "Kueche"]},
                {"player_id": "Bad", "active_group": "Max"},
                {"player_id": "Schlafzimmer", "active_group": "Max"},
                {"player_id": "Kueche"},
            ]),
            players=NS(pause=AsyncMock(), stop=AsyncMock(), play=AsyncMock()))
        context = MagicMock()
        context.__aenter__.return_value = self.client
        context.__aexit__.return_value = False
        for p in (patch.object(ma_control, "guard", self.guard),
                  patch.object(ma_control, "MusicAssistantClient", return_value=context),
                  patch.object(ma_control.aiohttp, "ClientSession", return_value=context)):
            p.start()
            self.addCleanup(p.stop)

    async def test_reserve_active_members_before_group_dispatch(self):
        async def pause(player):
            self.assertEqual(self.guard.classify("Schlafzimmer", "pause"), "echo")
            self.assertEqual(self.guard.classify("Kueche", "pause"), "new")
        self.client.players.pause.side_effect = pause
        outcome = await ma_control._forward_transport("http://ma", "test", "Bad", "pause")
        self.assertEqual(outcome, "forwarded_group")
        self.client.send_command.assert_awaited_once_with("players/all")
        self.client.players.pause.assert_awaited_once_with("Bad")

    async def test_missing_topology_does_not_dispatch(self):
        self.client.send_command.return_value = [{"player_id": "Bad", "active_group": "Missing"}]
        self.assertEqual(await ma_control._forward_transport("http://ma", "test", "Bad", "stop"), "unavailable")
        self.client.players.stop.assert_not_awaited()

    async def test_overlapping_command_does_not_dispatch_twice(self):
        self.guard.reserve({"Bad", "Schlafzimmer"}, "stop")
        self.assertEqual(await ma_control._forward_transport("http://ma", "test", "Bad", "stop"), "duplicate")
        self.client.players.stop.assert_not_awaited()
