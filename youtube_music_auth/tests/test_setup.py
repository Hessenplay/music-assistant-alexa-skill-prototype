"""Read-only discovery tests. No network or real authentication."""
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock

path = Path(__file__).resolve().parents[1] / "setup/server.py"
spec = importlib.util.spec_from_file_location("setup_server", path)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

class DiscoveryTests(unittest.TestCase):
    def test_valid(self):
        with patch.object(server.urllib.request, "build_opener") as build:
            res = build.return_value.open.return_value.__enter__.return_value
            res.status = 200
            res.read.return_value = json.dumps({"server_id": "test", "server_version": "2.10.15", "secret": "not returned"}).encode()
            self.assertEqual(server.probe("http://homeassistant:8095"), {"address": "http://homeassistant:8095", "version": "2.10.15", "_server_id": "test", "reported_https": None})
            build.return_value.open.assert_called_once_with("http://homeassistant:8095/info", timeout=2)

    def test_reject_invalid(self):
        with patch.object(server.urllib.request, "build_opener") as build:
            res = build.return_value.open.return_value.__enter__.return_value
            res.status = 200
            for body in (b"{}", b"[]", b"invalid", b"x"*65537):
                res.read.return_value = body
                self.assertIsNone(server.probe("http://homeassistant:8095"))

    def test_unreachable(self):
        with patch.object(server.urllib.request, "build_opener") as build:
            build.return_value.open.side_effect = OSError("offline")
            self.assertIsNone(server.probe("http://homeassistant:8095"))

    def test_po_health(self):
        with patch.object(server.urllib.request, "build_opener") as build:
            res = build.return_value.open.return_value.__enter__.return_value
            res.status = 200
            self.assertTrue(server.po_health()["reachable"])
            build.return_value.open.assert_called_once_with(server.PO_SERVER + "/ping", timeout=2)
            res.status = 503
            self.assertFalse(server.po_health()["reachable"])
            build.return_value.open.side_effect = OSError("offline")
            self.assertFalse(server.po_health()["reachable"])

    def test_discovery_fixed_addresses(self):
        with patch.object(server, "probe", side_effect=lambda addr: {"address": addr, "version": "2.10.15", "_server_id": "test", "reported_https": None} if addr in server.CANDIDATES[:2] else None):
            result = server.discover()
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["addresses"], list(server.CANDIDATES[:2]))
            self.assertNotIn("_server_id", result[0])

    def test_https_origin_validation(self):
        for bad in (None, "http://example.org", "https://u:p@example.org", "https://example.org/path", "https://example.org/?x=1", "https://example.org/#x"):
            self.assertIsNone(server.https_origin(bad))
        self.assertEqual(server.https_origin("https://ma.example.org/"), "https://ma.example.org")

    def test_conflicting_origins(self):
        result = server.group_servers([
            {"address": "http://a", "version": "2.10.15", "_server_id": "test", "reported_https": "https://a.example"},
            {"address": "http://b", "version": "2.10.15", "_server_id": "test", "reported_https": "https://b.example"}
        ])
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["reported_https"])

if __name__ == "__main__":
    unittest.main()
