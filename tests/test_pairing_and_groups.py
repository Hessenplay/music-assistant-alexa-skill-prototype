import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
import asyncio
import os

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from pairing_challenges import PairingChallenges
from skill import device_mapping, data, ma_control
from shared_store import store


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.challenges = PairingChallenges(clock=lambda: self.now)
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"DEVICE_MAPPING_PATH": self.temp.name + "/mapping.json"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.temp.cleanup)

    def test_explicit_code_one_time(self):
        code = self.challenges.issue("echo-a")
        self.assertEqual(len(code), 6)
        self.assertEqual(code, self.challenges.issue("echo-a"))
        self.assertTrue(self.challenges.redeem(code, "Bad", device_mapping.bind_physical_player))
        self.assertEqual(device_mapping.get_physical_player_for_device("echo-a"), "Bad")
        self.assertFalse(self.challenges.redeem(code, "Küche", device_mapping.bind_physical_player))

    def test_concurrent_devices_do_not_cross(self):
        a = self.challenges.issue("echo-a")
        b = self.challenges.issue("echo-b")
        self.assertNotEqual(a, b)
        self.assertTrue(self.challenges.redeem(b, "Küche", device_mapping.bind_physical_player))
        self.assertTrue(self.challenges.redeem(a, "Bad", device_mapping.bind_physical_player))
        self.assertEqual(device_mapping.load_mapping(), {"echo-a": "Bad", "echo-b": "Küche"})

    def test_expired_code(self):
        code = self.challenges.issue("a")
        self.now = 301
        self.assertFalse(self.challenges.redeem(code, "Bad", device_mapping.bind_physical_player))
        self.assertEqual(device_mapping.load_mapping(), {})

    def test_legacy_group_requires_explicit_repair(self):
        device_mapping.set_player_for_device("a", "ugp_example")
        self.assertIsNone(device_mapping.get_physical_player_for_device("a"))
        self.assertFalse(device_mapping.bind_physical_player("a", "ugp_example"))
        self.assertTrue(device_mapping.bind_physical_player("a", "Bad"))
        self.assertFalse(device_mapping.bind_physical_player("b", "Bad"))
        self.assertEqual(device_mapping.get_physical_player_for_device("a"), "Bad")

    def test_unpaired_context_does_not_get_another_rooms_audio(self):
        store.publish_ma({"streamUrl":"https://example.invalid/single/s/q/i/Bad.mp3"})
        with data.request_scope():
            data.bind_request(None, "de-DE")
            self.assertFalse(data.get_latest()["changed"])
            self.assertEqual(data.info["audioSources"], "")

    def test_active_queue_resolved_at_command_time(self):
        queues = SimpleNamespace(
            get_active_queue=AsyncMock(side_effect=[
                SimpleNamespace(queue_id="ugp_max", current_index=5),
                SimpleNamespace(queue_id="Bad", current_index=2)]),
            play_index=AsyncMock())
        client = SimpleNamespace(player_queues=queues)
        asyncio.run(ma_control._play_relative_index(client, "Bad", -1))
        asyncio.run(ma_control._play_relative_index(client, "Bad", 0))
        self.assertEqual(queues.play_index.await_args_list[0].args, ("ugp_max", 4))
        self.assertEqual(queues.play_index.await_args_list[1].args, ("Bad", 2))

    def test_failed_mapping_does_not_consume_code(self):
        code = self.challenges.issue("a")
        self.assertFalse(self.challenges.redeem(code, "ugp_bad", device_mapping.bind_physical_player))
        self.assertTrue(self.challenges.redeem(code, "Bad", device_mapping.bind_physical_player))
