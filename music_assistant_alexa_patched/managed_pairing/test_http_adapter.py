import json
import unittest
from unittest.mock import AsyncMock, Mock

from http_adapter import PairingHTTP
from pairing import PairingRegistry, POLL_INTERVAL, SCOPE


class HTTPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 100
        self.registry = PairingRegistry(clock=lambda: self.now)
        self.admin = AsyncMock(return_value=False)
        self.snapshot = Mock(return_value=[{"domain": "ytmusic", "available": True, "name": "private"}])
        self.adapter = PairingHTTP(self.registry, self.admin, self.snapshot)

    def req(self, data=None, *, secure=True, headers=None, query="", size=100):
        return Mock(secure=secure, host="ma.example", headers=headers or {},
                    query_string=query, content_type="application/json",
                    content_length=size, json=AsyncMock(return_value={} if data is None else data))

    async def test_admin_assets_require_https_and_no_query(self):
        for handler in (self.adapter.admin_page, self.adapter.admin_script):
            for req in (self.req(secure=False), self.req(query="code=anything"),
                        self.req(headers={"Origin": "https://foreign.example"})):
                self.assertEqual((await handler(req)).status, 403)
            result = await handler(self.req())
            self.assertEqual(result.status, 200)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            self.assertIn("frame-ancestors 'none'", result.headers["Content-Security-Policy"])
        self.assertIn(b"ytmusic.status.read", (await self.adapter.admin_page(self.req())).body)
        self.assertIn(b'"/auth/login"', (await self.adapter.admin_script(self.req())).body)
        self.admin.assert_not_called()

    async def test_untrusted_transport(self):
        for req in (self.req(secure=False, headers={"X-Forwarded-Proto": "https"}),
                    self.req(headers={"Origin": "https://other.example"}),
                    self.req(query="secret=x"), self.req(size=4097)):
            result = await self.adapter.start(req)
            self.assertIn(result.status, (400, 403))
        self.assertFalse(self.registry.pending)

    async def test_explicit_admin_and_scope(self):
        start = await self.adapter.start(self.req())
        p = json.loads(start.text)
        self.assertEqual(start.headers["Cache-Control"], "no-store")
        self.assertEqual((await self.adapter.approve(self.req({"user_code": p["user_code"], "confirm_scope": SCOPE}))).status, 403)
        self.admin.return_value = True
        self.assertEqual((await self.adapter.approve(self.req({"user_code": p["user_code"], "confirm_scope": "players.control"}))).status, 403)
        self.assertEqual((await self.adapter.approve(self.req({"user_code": p["user_code"], "confirm_scope": SCOPE}))).status, 200)
        self.now += POLL_INTERVAL
        grant = json.loads((await self.adapter.poll(self.req({"device_secret": p["device_secret"]}))).text)
        self.assertEqual(grant["state"], "connected")
        self.assertEqual((await self.adapter.status(self.req(headers={"Authorization": "Bearer " + grant["capability"]}))).status, 401)
        self.snapshot.assert_not_called()
        result = await self.adapter.status(self.req(headers={"X-Managed-Capability": grant["capability"]}))
        self.assertEqual(json.loads(result.text), {"state": "loaded", "instances": 1, "available": 1, "playback_verified": False})
        self.assertNotIn("private", result.text)
        self.admin.return_value = False
        self.assertEqual((await self.adapter.revoke(self.req({"grant_id": grant["grant_id"]}))).status, 403)
        self.admin.return_value = True
        self.assertEqual((await self.adapter.revoke(self.req({"grant_id": grant["grant_id"]}))).status, 200)
        self.assertEqual((await self.adapter.status(self.req(headers={"X-Managed-Capability": grant["capability"]}))).status, 401)

    async def test_request_cannot_supply_admin(self):
        self.admin.return_value = True
        result = await self.adapter.approve(self.req({"user_code": "ABCDEFGH", "confirm_scope": SCOPE, "administrator": True}))
        self.assertEqual(result.status, 400)


if __name__ == "__main__":
    unittest.main()
