import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from playback_ledger import PlaybackLedger, stream_identity

class PlaybackLedgerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.ledger = PlaybackLedger(clock=lambda: self.now)
        self.single = "https://example.invalid/single/session/q/item/Room.mp3"
        self.group = "https://example.invalid/ugp/ugp_room.mp3?player_id=Room"

    def test_tokens_are_unique_even_with_same_url_and_no_secret(self):
        one = self.ledger.issue("a", self.group)
        two = self.ledger.issue("a", self.group)
        self.assertNotEqual(one, two)
        self.assertNotIn("https", one)
        self.assertIsNone(self.ledger.event("a", one, "stopped", 10000))
        self.assertEqual(self.ledger.event("a", two, "started", 0)["reported_ms"], 0)

    def test_independent_devices_and_callbacks(self):
        one = self.ledger.issue("a", self.single)
        two = self.ledger.issue("b", self.single)
        self.assertIsNone(self.ledger.event("b", one, "started", 0))
        self.now = 2.5
        self.assertEqual(self.ledger.event("a", one, "started", 0)["since_directive_ms"], 2500)
        self.ledger.event("a", one, "stopped", 1234)
        self.assertEqual(self.ledger.resume_offset("a", self.single), 1234)
        self.assertEqual(self.ledger.resume_offset("b", self.single), 0)
        self.assertIsNotNone(self.ledger.event("b", two, "started", 0))

    def test_no_resume_offset_for_reused_live_stream(self):
        for url in (self.group, self.single.replace("/single/", "/flow/"),
                    "https://example.invalid/source/s/r/Room.mp3"):
            token = self.ledger.issue("a", url)
            self.ledger.event("a", token, "stopped", 90000)
            self.assertEqual(self.ledger.resume_offset("a", url), 0)

    def test_resume_only_for_same_stopped_single_stream(self):
        token = self.ledger.issue("a", self.single)
        self.ledger.event("a", token, "stopped", 1234)
        self.assertEqual(self.ledger.resume_offset("a", self.single+"?_ma_bridge_sig=redacted"), 1234)
        self.assertEqual(self.ledger.resume_offset("a", self.single.replace("/item/", "/new/")), 0)
        self.ledger.issue("a", self.single)
        self.assertEqual(self.ledger.resume_offset("a", self.single), 0)

    def test_terminal_state_is_not_overwritten(self):
        token = self.ledger.issue("a", self.single)
        self.ledger.event("a", token, "finished", 1234)
        self.assertIsNone(self.ledger.event("a", token, "stopped", 90000))
        self.assertEqual(self.ledger.resume_offset("a", self.single), 0)

    def test_bad_offset_and_expiry(self):
        token = self.ledger.issue("a", self.single)
        self.ledger.event("a", token, "stopped", -1)
        self.assertEqual(self.ledger.resume_offset("a", self.single), 0)
        self.now = 86401
        self.assertIsNone(self.ledger.event("a", token, "started", 0))

    def test_group_member_is_part_of_identity(self):
        self.assertNotEqual(stream_identity(self.group), stream_identity(self.group.replace("Room", "Kitchen")))

    def test_capacity_bounded(self):
        first = self.ledger.issue("first", self.single)
        for i in range(128):
            self.ledger.issue(str(i), self.single)
        self.assertIsNone(self.ledger.event("first", first, "started", 0))
