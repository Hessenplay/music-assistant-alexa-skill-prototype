import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

path = Path(__file__).resolve().parents[1] / "setup/manager.py"
spec = importlib.util.spec_from_file_location("manager", path)
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


class ManagedAuthTests(unittest.TestCase):
    def test_https_origin_only(self):
        for bad in (None, "http://ma.example", "https://a:b@ma.example",
                    "https://ma.example/api", "https://ma.example?x=1",
                    "https://ma.example/#x", "https://ma.example:99999",
                    "https://ma.example\\x", "https://ma.example\n"):
            self.assertIsNone(manager.validate_origin(bad))
        self.assertEqual(manager.validate_origin("https://ma.example:8095/"),
                         "https://ma.example:8095")

    def test_unconfigured_never_sends_request(self):
        with patch.object(manager.urllib.request, "build_opener") as build:
            self.assertEqual(manager.provider_health("", "")["state"], "not_configured")
            self.assertEqual(manager.provider_health("http://ma.example", "synthetic")["state"], "invalid_configuration")
            self.assertEqual(manager.provider_health("https://ma.example", "synthetic\n")["state"], "invalid_configuration")
            build.assert_not_called()

    def test_only_read_command_and_no_secret_in_output(self):
        with patch.object(manager.urllib.request, "build_opener") as build:
            res = build.return_value.open.return_value.__enter__.return_value
            res.status = 200
            res.read.return_value = json.dumps([
                {"domain": "ytmusic", "available": True, "name": "private name"},
                {"domain": "ytmusic", "available": False, "token": "private"},
                {"domain": "spotify", "available": True}
            ]).encode()
            result = manager.provider_health("https://ma.example", "synthetic")
            self.assertEqual(result, {"state": "degraded", "instances": 2, "available": 1})
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, "https://ma.example/api")
            self.assertEqual(json.loads(req.data)["command"], "providers")
            self.assertEqual(json.loads(req.data)["args"], {})
            self.assertEqual(req.get_header("Authorization"), "Bearer synthetic")
            self.assertIsInstance(build.call_args.args[1], manager.NoRedirect)
            self.assertIsNone(build.call_args.args[1].redirect_request(None))
            self.assertNotIn("private", str(result))

    def test_error_and_malformed_response(self):
        with patch.object(manager.urllib.request, "build_opener") as build:
            opener = build.return_value
            for status, expected in ((401, "authorization_required"), (403, "authorization_required"), (302, "unreachable")):
                opener.open.side_effect = HTTPError("https://ma.example", status, "private", {}, None)
                self.assertEqual(manager.provider_health("https://ma.example", "synthetic"), {"state": expected})
            opener.open.side_effect = None
            res = opener.open.return_value.__enter__.return_value
            res.status = 200
            for raw in (b"{}", b"[1]", b"x" * (manager.MAX_RESPONSE + 1)):
                res.read.return_value = raw
                self.assertEqual(manager.provider_health("https://ma.example", "synthetic")["state"], "invalid_response")

    def test_health_state_not_playback_claim(self):
        mgr = manager.HealthManager(lambda: [{"address": "http://ma"}],
                                    lambda: {"reachable": True},
                                    config=lambda: ("", ""))
        self.assertEqual(mgr.status()["state"], "starting")
        mgr.check()
        self.assertEqual(mgr.status()["state"], "ma_authorization_required")
        self.assertFalse(mgr.status()["playback_verified"])
        with patch.object(manager, "provider_health", return_value={"state": "loaded", "instances": 1, "available": 1}):
            mgr.check()
            self.assertEqual(mgr.status()["state"], "provider_loaded")
            self.assertFalse(mgr.status()["playback_verified"])
        mgr.discover = lambda: (_ for _ in ()).throw(RuntimeError("private"))
        mgr.check()
        self.assertEqual(mgr.status()["state"], "check_failed")
        self.assertNotIn("private", str(mgr.status()))

    def test_transitions_and_freshness(self):
        mgr = manager.HealthManager(lambda: [{"address": "http://ma"}],
                                    lambda: {"reachable": True},
                                    config=lambda: ("", ""), interval=10)
        mgr.check()
        mgr.check()
        result = mgr.status()
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["consecutive_checks"], 2)
        self.assertEqual(result["next_action"], "authorize_ma_status")
        result["servers"].clear()
        self.assertEqual(len(mgr.status()["servers"]), 1)
        mgr.po_health = lambda: {"reachable": False}
        mgr.check()
        self.assertEqual(mgr.status()["next_action"], "check_po_service")
        self.assertEqual(len(mgr.status()["events"]), 2)
        self.assertEqual(mgr.status()["consecutive_checks"], 1)
        with patch.object(manager.time, "monotonic", return_value=mgr.last_checked_monotonic + 31):
            self.assertTrue(mgr.status()["stale"])

    def test_configuration_no_other_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "options.json"
            p.write_text(json.dumps({"MA_STATUS_URL": "https://ma.example", "MA_STATUS_TOKEN": "synthetic", "WEB_AUTHENTICATION_PASSWORD": "private"}))
            self.assertEqual(manager.configuration(p), ("https://ma.example", "synthetic"))
            p.write_text("invalid")
            self.assertEqual(manager.configuration(p), ("", ""))


if __name__ == "__main__":
    unittest.main()
