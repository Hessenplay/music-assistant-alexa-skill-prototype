import asyncio
import pathlib
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace as NS

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from transport_guard import TransportGuard, active_scope
from skill import ma_control

def state(pid, **kw):
    return {"player_id": pid, "available": True, "enabled": True, **kw}

class TransportTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.guard = TransportGuard(clock=lambda: self.now)
        self.states = [state("Max", group_members=["Bad", "Schlafzimmer", "Kueche"]),
                       state("Bad", active_group="Max"),
                       state("Schlafzimmer", active_group="Max"),
                       state("Kueche")]

    def test_only_active_members_reserved(self):
        self.assertEqual(active_scope("Bad", self.states),
                         ("Max", {"Max", "Bad", "Schlafzimmer"}))
        self.assertEqual(active_scope("Kueche", self.states), ("Kueche", {"Kueche"}))

    def test_group_echo_and_duplicate(self):
        _, members = active_scope("Bad", self.states)
        self.assertIsNotNone(self.guard.reserve(members, "pause"))
        self.assertEqual(self.guard.classify("Schlafzimmer", "pause"), "echo")
        self.assertEqual(self.guard.classify("Schlafzimmer", "pause"), "duplicate")
        self.assertEqual(self.guard.classify("Bad", "pause"), "echo")
        self.assertEqual(self.guard.classify("Kueche", "pause"), "new")

    def test_overlap_atomic_and_other_commands_independent(self):
        self.assertIsNotNone(self.guard.reserve({"Bad", "Schlafzimmer"}, "stop"))
        self.assertIsNone(self.guard.reserve({"Schlafzimmer", "Kueche"}, "stop"))
        self.assertEqual(self.guard.classify("Kueche", "stop"), "new")
        self.assertIsNotNone(self.guard.reserve({"Bad"}, "resume"))

    def test_expiry_and_cancel(self):
        lease = self.guard.reserve({"Bad"}, "pause")
        self.guard.cancel(lease)
        self.assertEqual(self.guard.classify("Bad", "pause"), "new")
        self.guard.reserve({"Bad"}, "pause")
        self.now = 16
        self.assertEqual(self.guard.classify("Bad", "pause"), "new")

    def test_invalid_topology_and_sync_chain(self):
        self.assertIsNone(active_scope("Bad", None))
        self.assertIsNone(active_scope("Bad", [state("Bad", active_group="Missing")]))
        self.assertIsNone(active_scope("Bad", [state("Bad", synced_to="A"), state("A", synced_to="Bad")]))
        chain = [state("Bad", synced_to="Leader"), state("Leader", active_group="Max"), state("Max")]
        self.assertEqual(active_scope("Bad", chain), ("Max", {"Bad", "Leader", "Max"}))

    def test_group_releases_member(self):
        self.states[2].pop("active_group")
        self.assertEqual(active_scope("Schlafzimmer", self.states), ("Schlafzimmer", {"Schlafzimmer"}))

    def test_direct_resume_claimed_once(self):
        async def send(*args):
            self.guard.reserve({"Bad"}, "resume")
            return "forwarded"
        with patch.object(ma_control, "guard", self.guard), patch.object(ma_control, "get_env_secret", return_value="configured"), patch.object(ma_control, "_forward_transport", side_effect=send):
            self.assertEqual(ma_control.forward_transport("Bad", "resume"), "echo")
            self.assertEqual(ma_control.forward_transport("Bad", "resume"), "duplicate")

    def test_timeout_does_not_repeat_dispatch(self):
        async def send(*args):
            self.guard.reserve({"Bad", "Schlafzimmer"}, "pause")
            raise TimeoutError()
        with patch.object(ma_control, "guard", self.guard), patch.object(ma_control, "get_env_secret", return_value="configured"), patch.object(ma_control, "_forward_transport", side_effect=send) as dispatch:
            self.assertEqual(ma_control.forward_transport("Bad", "pause"), "uncertain")
            self.assertEqual(ma_control.forward_transport("Schlafzimmer", "pause"), "echo")
            self.assertEqual(dispatch.call_count, 1)
