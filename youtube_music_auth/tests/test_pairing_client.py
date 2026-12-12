import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "setup"))
from pairing_client import Client, SCOPE, request

ORIGIN = "https://ma.example"
SECRET = "a" * 43
GRANT = "b" * 43
GID = "c" * 32


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "private"
        self.now = 100
        self.calls = []
        self.approved = False
        self.revoked = False
        self.client = Client(self.directory, self.call, lambda: self.now)

    def call(self, origin, action, body, capability=None):
        self.calls.append((origin, action, body, capability))
        if action == "start":
            return {"state":"pending", "scope":SCOPE,"device_secret":SECRET,"user_code":"ABCDEFGH"}
        if action == "poll":
            self.assertEqual(body, {"device_secret":SECRET})
            return {"state":"connected","scope":SCOPE,"capability":GRANT,"grant_id":GID,"expires_in":86400} if self.approved else {"state":"pending"}
        if action == "status":
            self.assertEqual(capability, GRANT)
            return {"state":"authorization_required"} if self.revoked else {"state":"loaded","instances":1,"available":1,"private":"not returned"}
        raise AssertionError(action)

    def connect(self):
        self.client.start(ORIGIN)
        self.now += 5
        self.approved = True
        return self.client.poll()

    def test_explicit_origin_and_pending_redaction(self):
        self.assertEqual(self.client.start("http://ma.example")["state"], "invalid_configuration")
        self.assertEqual(self.calls, [])
        p = self.client.start(ORIGIN)
        self.assertEqual(p["user_code"], "ABCDEFGH")
        self.assertNotIn(SECRET, str(p))
        self.assertEqual(self.client.poll()["state"], "pending")
        self.assertEqual(len(self.calls), 1)
        self.now += 5
        self.assertEqual(self.client.poll()["state"], "pending")

    def test_persistent_grant_and_status_redaction(self):
        result = self.connect()
        self.assertEqual(result["state"], "connected")
        self.assertNotIn(GRANT, str(result))
        self.assertEqual(self.client.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        client = Client(self.directory, self.call, lambda:self.now)
        self.assertEqual(client.view()["state"], "connected")
        self.assertEqual(client.health(), {"state":"loaded","instances":1,"available":1})
        self.assertEqual(client.start("https://other.example")["state"], "disconnect_first")
        self.revoked = True
        self.assertEqual(client.health(), {"state":"authorization_required"})
        client.disconnect()
        self.assertFalse(client.path.exists())
        self.assertIsNone(client.health())

    def test_expiry(self):
        self.client.start(ORIGIN)
        self.now += 301
        self.assertEqual(self.client.poll()["state"], "invalid_or_expired")
        self.connect()
        self.now += 86400
        before = len(self.calls)
        self.assertEqual(self.client.health(), {"state":"authorization_required"})
        self.assertEqual(len(self.calls), before)

    def test_reject_broad_grant(self):
        self.client.start(ORIGIN)
        self.now += 5
        self.client.call = lambda *args: {"state":"connected","scope":"players.control","capability":GRANT,"grant_id":GID,"expires_in":86400}
        self.assertEqual(self.client.poll()["state"], "invalid_response")
        self.assertFalse(self.client.path.exists())

    def test_https_transport(self):
        with patch("pairing_client.urllib.request.build_opener") as build:
            self.assertEqual(request("http://ma.example","status",{},GRANT)["state"],"invalid_configuration")
            self.assertEqual(request(ORIGIN,"poll",{},GRANT)["state"],"invalid_configuration")
            build.assert_not_called()
            res = build.return_value.open.return_value.__enter__.return_value
            res.read.return_value = b'{"state":"loaded"}'
            request(ORIGIN,"status",{},GRANT)
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, ORIGIN+"/managed-music/v1/status")
            self.assertEqual(req.get_header("X-managed-capability"), GRANT)
            self.assertIsNone(build.call_args.args[1].redirect_request(None))


if __name__ == "__main__":
    unittest.main()
