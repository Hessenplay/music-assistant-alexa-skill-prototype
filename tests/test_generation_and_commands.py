"""B05/B06 regression tests for stale directives and duplicate command delivery."""
import os
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from playback_ledger import PlaybackLedger
from shared_store import StreamStore
from transport_guard import RequestClaims
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
from skill import data, util, lambda_function as skill

URL = "https://example.invalid/single/session/q/item/Bad.mp3"


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.store = StreamStore()
        self.ledger = PlaybackLedger()

    def test_same_url_new_generation_never_inherits_offset(self):
        token = self.ledger.issue("echo", URL, player_id="Bad", generation=1)
        self.ledger.event("echo", token, "stopped", 12345)
        self.assertEqual(self.ledger.resume_offset("echo", URL, "Bad", 1), 12345)
        self.assertEqual(self.ledger.resume_offset("echo", URL, "Bad", 2), 0)
        self.assertEqual(self.ledger.resume_offset("echo", URL, "Studio", 1), 0)

    def test_current_generation_claim_is_player_scoped(self):
        old = self.store.publish_ma({"streamUrl": URL})
        other = self.store.publish_ma({"streamUrl": URL.replace("Bad", "Studio")})
        issue = Mock()
        self.assertFalse(self.store.issue_if_current("Bad", other["version"], issue))
        self.assertTrue(self.store.issue_if_current("Bad", old["version"], issue))
        issue.assert_called_once()

    def test_new_push_during_probe_cannot_create_stale_directive(self):
        self.store.publish_ma({"streamUrl": URL})
        response = MagicMock()
        def probe(_):
            self.store.publish_ma({"streamUrl": URL.replace("/item/", "/new/")})
            return True, 200, None
        with patch.object(data, "store", self.store), patch.object(util, "store", self.store), \
             patch.object(util, "ledger", self.ledger), \
             patch.object(util, "get_ma_hostname", return_value="https://example.invalid"), \
             patch.object(util, "replace_ip_in_url", side_effect=lambda url, host: url), \
             patch.object(util, "probe_stream", side_effect=probe), \
             patch.dict("os.environ", {"USE_NABU_CASA": "false", "SKIP_URL_VALIDATION": "false"}):
            with data.request_scope():
                data.bind_request("Bad", "de-DE")
                data.get_latest()
                util.play(URL, 0, None, response, device_id="echo")
        response.add_directive.assert_not_called()
        self.assertIsNone(self.store.select_alexa("Bad"))

    def test_valid_directive_records_generation_and_metadata(self):
        snap = self.store.publish_ma({"streamUrl": URL, "title": "test"})
        response = MagicMock()
        with patch.object(data, "store", self.store), patch.object(util, "store", self.store), \
             patch.object(util, "ledger", self.ledger), \
             patch.object(util, "get_ma_hostname", return_value="https://example.invalid"), \
             patch.object(util, "replace_ip_in_url", side_effect=lambda url, host: url), \
             patch.dict("os.environ", {"USE_NABU_CASA": "false", "SKIP_URL_VALIDATION": "true"}):
            with data.request_scope():
                data.bind_request("Bad", "de-DE")
                data.get_latest()
                util.play(URL, 0, None, response, device_id="echo")
        directive = response.add_directive.call_args.args[0]
        self.assertEqual(directive.audio_item.stream.offset_in_milliseconds, 0)
        result = self.ledger.event("echo", directive.audio_item.stream.token, "started", 0)
        self.assertEqual(result["generation"], snap["version"])
        self.assertEqual(self.store.select_alexa("Bad")["ma_version"], snap["version"])


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.claims = RequestClaims()
        self.claim_patch = patch.object(skill, "request_claims", self.claims)
        self.claim_patch.start()
        self.addCleanup(self.claim_patch.stop)

    def request(self, rid, device="echo", intent="AMAZON.NextIntent"):
        return NS(
            request_envelope=NS(request=NS(request_id=rid, locale="de-DE", intent=NS(name=intent)),
                                context=NS(system=NS(device=NS(device_id=device)))),
            attributes_manager=NS(request_attributes={"_": lambda x: x}),
            response_builder=MagicMock())

    def test_duplicate_next_request_does_not_skip_twice(self):
        handler = skill.NextOrPreviousIntentHandler()
        with patch.object(skill.device_mapping, "get_physical_player_for_device", return_value="Bad"), \
             patch.object(skill.ma_control, "send_player_command", return_value=True) as send:
            handler.handle(self.request("r1"))
            handler.handle(self.request("r1"))
            handler.handle(self.request("r2"))
        self.assertEqual(send.call_count, 2)

    def test_hardware_play_delegates_to_ma_without_local_group_replay(self):
        handler = skill.PlayCommandHandler()
        req = self.request("r1")
        with patch.object(skill.device_mapping, "get_physical_player_for_device", return_value="Bad"), \
             patch.object(skill.ma_control, "forward_transport", return_value="forwarded_group") as send, \
             patch.object(skill.util, "play") as play:
            handler.handle(req)
            handler.handle(req)
        send.assert_called_once_with("Bad", "resume")
        play.assert_not_called()

    def test_request_claims_bounded_and_distinct(self):
        now = [0]
        claims = RequestClaims(clock=lambda: now[0], ttl=10, capacity=2)
        self.assertTrue(claims.claim("a", "1"))
        self.assertFalse(claims.claim("a", "1"))
        self.assertTrue(claims.claim("b", "1"))
        self.assertFalse(claims.claim("a", "2"))
        now[0] = 11
        self.assertTrue(claims.claim("a", "2"))


if __name__ == "__main__":
    unittest.main()
