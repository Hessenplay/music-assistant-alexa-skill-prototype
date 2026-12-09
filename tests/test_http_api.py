"""Exercise the actual mounted Flask APIs without a live MA, Echo or cloud account."""
import base64
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")

from stream_security import sign
from shared_store import store

ORIGIN = "https://example.ui.nabu.casa/api/music_assistant_alexa_skill/stream"
SECRET = "ab" * 32


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as bridge
        cls.bridge = bridge

    def setUp(self):
        self.env = patch.dict(os.environ, {"APP_USERNAME": "test", "APP_PASSWORD": "test-password",
                                          "USE_NABU_CASA": "true", "MA_HOSTNAME": ORIGIN})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = self.bridge.app.test_client()
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"test:test-password").decode()}

    def signed_url(self, url, hostname):
        from urllib.parse import urlsplit, unquote
        p = urlsplit(url)
        path, query = sign(SECRET, unquote(p.path), p.query)
        return hostname + path + "?" + query

    def test_api_auth_and_independent_snapshots(self):
        from skill import util
        from bridge_registration import authorized_audio_url
        raw = "http://ma:8097/single/session/q/item/Room.flac"
        self.assertEqual(self.client.post("/ma/push-url", json={"streamUrl": raw}).status_code, 401)
        self.assertEqual(self.client.get("/alexa/latest-url").status_code, 401)
        with patch.object(util, "replace_ip_in_url", side_effect=self.signed_url), \
             patch("bridge_registration.stream_secret", return_value=SECRET):
            response = self.client.post("/ma/push-url", headers=self.auth, json={"streamUrl": raw, "title": "Room test"})
            self.assertEqual(response.status_code, 200)
            result = self.client.get("/ma/latest-url", headers=self.auth).get_json()
            self.assertEqual(result["player_id"], "Room")
            self.assertIn(".mp3?", result["streamUrl"])
            self.assertTrue(authorized_audio_url(result["streamUrl"], ORIGIN, SECRET))
            self.assertEqual(self.client.post("/alexa/push-url", headers=self.auth, json={"streamUrl": "https://example.invalid/meta", "title": "Metadata"}).status_code, 200)
            self.assertEqual(self.client.get("/ma/latest-url", headers=self.auth).get_json()["title"], "Room test")
            self.assertEqual(self.client.get("/alexa/latest-url", headers=self.auth).get_json()["title"], "Metadata")
            self.assertEqual(self.client.post("/ma/push-url", headers=self.auth, json={"streamUrl": raw, "playerId": "Wrong"}).status_code, 400)

    def test_api_rejects_bad_payloads_and_oversize(self):
        self.assertEqual(self.client.post("/ma/push-url", headers=self.auth, json=["bad"]).status_code, 400)
        self.assertEqual(self.client.post("/ma/push-url", headers=self.auth, json={"streamUrl": 12}).status_code, 400)
        self.assertEqual(self.client.post("/ma/push-url", headers=self.auth, json={"streamUrl": "x"*300000}).status_code, 413)

    def test_skill_without_configured_id_is_rejected(self):
        with patch("app.configured_skill_id", return_value=""):
            self.assertEqual(self.client.post("/", json={}).status_code, 503)

    def test_unsigned_skill_never_accepted(self):
        skill = "amzn1.ask.skill.12345678-1234-1234-1234-123456789abc"
        request = {"version": "1.0", "context": {"System": {"application": {"applicationId": skill}}}, "request": {"type": "LaunchRequest"}}
        with patch("app.configured_skill_id", return_value=skill):
            response = self.client.post("/", json=request)
        self.assertGreaterEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
