import unittest
from concurrent.futures import ThreadPoolExecutor

from pairing import PairingRegistry, SCOPE, PAIR_TTL, GRANT_TTL, POLL_INTERVAL


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.registry = PairingRegistry(clock=lambda: self.now)

    def advance(self, amount):
        self.now += amount

    def connect(self):
        p = self.registry.start()
        self.assertEqual(self.registry.approve(p["user_code"], administrator=True)["state"], "approved")
        self.advance(POLL_INTERVAL)
        return p, self.registry.poll(p["device_secret"])

    def test_explicit_approval_required(self):
        p = self.registry.start()
        self.assertEqual(self.registry.approve(p["user_code"], administrator=False)["state"], "forbidden")
        self.advance(POLL_INTERVAL)
        self.assertEqual(self.registry.poll(p["device_secret"])["state"], "pending")
        self.assertEqual(self.registry.approve(p["user_code"], administrator=True)["state"], "approved")
        self.advance(POLL_INTERVAL)
        self.assertEqual(self.registry.poll(p["device_secret"])["state"], "connected")

    def test_human_code_not_a_device_secret(self):
        p = self.registry.start()
        self.registry.approve(p["user_code"], administrator=True)
        self.assertEqual(self.registry.poll(p["user_code"])["state"], "invalid_or_expired")

    def test_expiration(self):
        p = self.registry.start()
        self.advance(PAIR_TTL)
        self.assertEqual(self.registry.approve(p["user_code"], administrator=True)["state"], "invalid_or_expired")
        self.assertEqual(self.registry.poll(p["device_secret"])["state"], "invalid_or_expired")
        _, grant = self.connect()
        self.advance(GRANT_TTL)
        self.assertFalse(self.registry.allows(grant["capability"], SCOPE))

    def test_one_time_exchange(self):
        p, grant = self.connect()
        self.assertEqual(grant["state"], "connected")
        self.assertEqual(self.registry.poll(p["device_secret"])["state"], "invalid_or_expired")
        self.assertNotIn(grant["capability"], repr(self.registry.grants))

    def test_concurrent_redemption(self):
        p = self.registry.start()
        self.registry.approve(p["user_code"], administrator=True)
        self.advance(POLL_INTERVAL)
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(lambda _: self.registry.poll(p["device_secret"]), range(8)))
        self.assertEqual(sum(r["state"] == "connected" for r in result), 1)

    def test_scope_and_redaction(self):
        _, grant = self.connect()
        capability = grant["capability"]
        self.assertTrue(self.registry.allows(capability, SCOPE))
        for scope in ("providers.write", "auth.token.create", "players.control", "google.session"):
            self.assertFalse(self.registry.allows(capability, scope))
        result = self.registry.status(capability, [
            {"domain": "ytmusic", "available": True, "name": "private name"},
            {"domain": "ytmusic", "available": False, "cookie": "private cookie"},
            {"domain": "spotify", "available": True},
        ])
        self.assertEqual(result, {"state": "degraded", "instances": 2, "available": 1, "playback_verified": False})
        self.assertNotIn("private", str(result))

    def test_revocation(self):
        _, grant = self.connect()
        self.assertEqual(self.registry.revoke(grant["grant_id"], administrator=False)["state"], "forbidden")
        self.assertTrue(self.registry.allows(grant["capability"], SCOPE))
        self.registry.revoke(grant["grant_id"], administrator=True)
        self.assertFalse(self.registry.allows(grant["capability"], SCOPE))
        self.assertEqual(self.registry.status(grant["capability"], [])["state"], "unauthorized")

    def test_rate_limit_and_poll_interval(self):
        p = self.registry.start()
        self.assertEqual(self.registry.poll(p["device_secret"])["state"], "slow_down")
        for _ in range(7):
            self.assertEqual(self.registry.start()["state"], "pending")
        self.assertEqual(self.registry.start()["state"], "rate_limited")

    def test_restart_invalidates(self):
        _, grant = self.connect()
        self.assertFalse(PairingRegistry(clock=lambda: self.now).allows(grant["capability"], SCOPE))


if __name__ == "__main__":
    unittest.main()
