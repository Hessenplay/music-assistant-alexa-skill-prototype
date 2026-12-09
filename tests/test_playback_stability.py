import pathlib
import sys
import unittest
from unittest.mock import Mock
import ast

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from shared_store import StreamStore, stream_player_id
from stream_probe import probe_stream
from security import redact_diagnostics


class StabilityTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.store = StreamStore(clock=lambda: self.now)
        self.a = {"streamUrl": "https://example.invalid/single/session/q/item/Max%27s%20Alexa.mp3", "title": "A"}
        self.b = {"streamUrl": "https://example.invalid/api/music_assistant_alexa_skill/stream/ugp/ugp_example.mp3?player_id=Max%20Bad", "title": "B"}

    def test_exact_player_extraction(self):
        self.assertEqual(stream_player_id(self.a["streamUrl"]), "Max's Alexa")
        self.assertEqual(stream_player_id(self.b["streamUrl"]), "Max Bad")
        self.assertEqual(stream_player_id("http://ma:8097/flow/s/q/i/K%C3%BCche.mp3"), "Küche")
        self.assertIsNone(stream_player_id("http://ma:8097/ugp/ugp_a.mp3?player_id=x&player_id=y"))
        self.assertIsNone(stream_player_id("http://ma:8097/private/secret.mp3"))

    def test_isolation_and_ambiguous_unpaired_device(self):
        self.store.publish_ma(self.a)
        self.assertEqual(self.store.select_ma()["title"], "A")
        self.store.publish_ma(self.b)
        self.assertIsNone(self.store.select_ma())
        self.assertEqual(self.store.select_ma("Max's Alexa")["title"], "A")
        self.assertEqual(self.store.select_ma("Max Bad")["title"], "B")
        self.assertIsNone(self.store.select_ma("Unrelated Echo"))
        self.store.publish_alexa({"streamUrl": "https://example.invalid/other", "title": "C"})
        self.assertEqual(self.store.latest_ma()["title"], "B")
        self.assertEqual(self.store.latest_alexa()["title"], "C")
        result = self.store.select_ma("Max Bad")
        result["title"] = "tampered"
        self.assertEqual(self.store.select_ma("Max Bad")["title"], "B")

    def test_unknown_sessions_do_not_overwrite_each_other(self):
        self.store.publish_ma({"streamUrl": "https://example.invalid/unknown/a"})
        self.store.publish_ma({"streamUrl": "https://example.invalid/unknown/b"})
        self.assertIsNone(self.store.select_ma())

    def test_session_age_and_restart(self):
        self.store.publish_ma(self.a)
        self.now = 121
        self.assertIsNone(self.store.select_ma())
        self.assertIsNotNone(self.store.select_ma("Max's Alexa"))
        self.now = 86401
        self.assertIsNone(self.store.select_ma("Max's Alexa"))
        self.assertIsNone(StreamStore().select_ma("Max's Alexa"))

    def test_head_only_closes_response_and_rejects_redirect(self):
        head = Mock()
        response = head.return_value.__enter__ = Mock()
        head.return_value.__exit__ = Mock(return_value=False)
        response.return_value = Mock(status_code=503, headers={"X-MA-Bridge-Error": "ma_not_found"})
        self.assertEqual(probe_stream(self.a["streamUrl"], head), (False, 503, "ma_not_found"))
        head.assert_called_once_with(self.a["streamUrl"], allow_redirects=False, timeout=(2, 3))
        head.return_value.__exit__.assert_called_once()
        response.return_value.status_code = 302
        self.assertFalse(probe_stream(self.a["streamUrl"], head)[0])
        response.return_value.status_code = 200
        response.return_value.headers = {"Content-Type": "audio/flac"}
        self.assertEqual(probe_stream(self.a["streamUrl"], head), (False, 200, "unsupported_codec"))
        response.return_value.headers = {"Content-Type": "audio/mpeg"}
        self.assertTrue(probe_stream(self.a["streamUrl"], head)[0])

    def test_diagnostics_redaction(self):
        p = {"context": {"System": {"apiAccessToken": "secret", "device": {"deviceId": "id"}}},
             "directives": [{"token": "secret", "url": "secret"}], "image": "x?_ma_bridge_sig=y"}
        out = redact_diagnostics(p)
        self.assertEqual(out["context"]["System"]["device"]["deviceId"], "id")
        self.assertNotIn("secret", repr(out))
        self.assertNotIn("_ma_bridge_sig=", repr(out))

    def test_callbacks_do_not_restart_or_enqueue(self):
        tree = ast.parse((ROOT / "app/skill/lambda_function.py").read_text())
        for name in ("PlaybackNearlyFinishedHandler", "PlaybackFailedHandler"):
            node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
            source = ast.unparse(node)
            self.assertNotIn("util.play", source)
            self.assertNotIn(".speak(", source)

    def test_nabu_origin_and_capability(self):
        from bridge_registration import valid_origin, authorized_audio_url
        from stream_security import sign
        from audio_url import normalize_audio_url
        origin = "https://example.ui.nabu.casa/api/music_assistant_alexa_skill/stream"
        secret = "ab" * 32
        path, query = sign(secret, "/single/session/q/item/Max Bad.mp3", "")
        url = origin + path + "?" + query
        self.assertTrue(valid_origin(origin))
        self.assertTrue(authorized_audio_url(url, origin, secret))
        self.assertFalse(authorized_audio_url(url.replace("example.ui.nabu.casa", "other.ui.nabu.casa"), origin, secret))
        self.assertFalse(authorized_audio_url(url.replace(".mp3", ".flac"), origin, secret))
        self.assertFalse(valid_origin("https://example.ui.nabu.casa.evil.invalid/api/music_assistant_alexa_skill/stream"))
        self.assertFalse(authorized_audio_url("https://localhost/private", origin, secret))
        self.assertEqual(normalize_audio_url("https://example.invalid/music.flac"), "https://example.invalid/music.flac")

    def test_request_metadata_is_isolated(self):
        from skill import data
        from shared_store import store
        store.publish_ma(self.a)
        store.publish_ma(self.b)
        with data.request_scope():
            data.bind_request("Max's Alexa", "de-DE")
            data.get_latest()
            self.assertEqual(data.info["primaryText"], "A")
            with data.request_scope():
                data.bind_request("Max Bad", "de-DE")
                data.get_latest()
                self.assertEqual(data.info["primaryText"], "B")
            self.assertEqual(data.info["primaryText"], "A")
        self.assertEqual(data.info["primaryText"], "B")


if __name__ == "__main__":
    unittest.main()
