"""B04/B07 regression scenarios; no external playback or cloud traffic."""
import pathlib
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from shared_store import StreamStore
from skill import data
from unittest.mock import patch


class MultiroomTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.store = StreamStore(clock=lambda: self.now)

    def publish(self, player, title, route="single"):
        url = (f"https://example.invalid/ugp/group.mp3?player_id={player}" if route == "ugp"
               else f"https://example.invalid/{route}/s/q/i/{player}.mp3")
        return self.store.publish_ma({"streamUrl": url, "title": title})

    def test_independent_concurrent_radio_and_music(self):
        start = Barrier(2)
        def play(player, title, route):
            snapshot = self.publish(player, title, route)
            with data.request_scope():
                data.bind_request(player, "de-DE")
                start.wait(timeout=5)
                data.get_latest()
                target, version = data.current_target()
                self.assertEqual((target, version), (player, snapshot["version"]))
                self.assertEqual(data.info["primaryText"], title)
                self.assertTrue(self.store.publish_alexa(
                    {"player_id": target, "title": title}, expected_version=version))
        with patch.object(data, "store", self.store):
            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(play, "Bad", "Radio", "flow")
                b = pool.submit(play, "Studio", "Spotify", "single")
                a.result(timeout=10)
                b.result(timeout=10)
        self.assertEqual(self.store.select_alexa("Bad")["title"], "Radio")
        self.assertEqual(self.store.select_alexa("Studio")["title"], "Spotify")
        self.assertIsNone(self.store.select_alexa("Unrelated"))

    def test_old_generation_cannot_publish_after_group_transition(self):
        old = self.publish("Bad", "Solo")
        group = self.publish("Bad", "Group", "ugp")
        other = self.publish("Studio", "Other")
        self.assertTrue(self.store.publish_alexa({"player_id": "Bad", "title": "Group"},
                                                expected_version=group["version"]))
        self.assertFalse(self.store.publish_alexa({"player_id": "Bad", "title": "Solo"},
                                                 expected_version=old["version"]))
        self.assertFalse(self.store.publish_alexa({"player_id": "Bad", "title": "Other"},
                                                 expected_version=other["version"]))
        self.assertEqual(self.store.select_alexa("Bad")["title"], "Group")

    def test_scoped_metadata_expires_and_is_defensive_copy(self):
        self.store.publish_alexa({"player_id": "Bad", "title": "Radio"})
        self.store.select_alexa("Bad")["title"] = "changed"
        self.assertEqual(self.store.select_alexa("Bad")["title"], "Radio")
        self.now = 86401
        self.assertIsNone(self.store.select_alexa("Bad"))
        self.assertIsNone(StreamStore().select_alexa("Bad"))

    def test_unscoped_legacy_metadata_never_leaks_into_player_lookup(self):
        self.store.publish_alexa({"title": "legacy"})
        self.assertEqual(self.store.latest_alexa()["title"], "legacy")
        self.assertIsNone(self.store.select_alexa("Bad"))


if __name__ == "__main__":
    unittest.main()
