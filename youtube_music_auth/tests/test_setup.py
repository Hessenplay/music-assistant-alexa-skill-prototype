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
            self.assertEqual(server.probe("http://homeassistant:8095"), {"address": "http://homeassistant:8095", "version": "2.10.15"})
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
        with patch.object(server, "probe", side_effect=lambda addr: {"address": addr} if addr == server.CANDIDATES[0] else None):
            self.assertEqual(server.discover(), [{"address": server.CANDIDATES[0]}])

if __name__ == "__main__":
    unittest.main()
