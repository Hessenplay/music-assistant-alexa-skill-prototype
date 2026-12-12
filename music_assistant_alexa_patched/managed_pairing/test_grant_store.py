from pathlib import Path
import tempfile
import unittest

from grant_store import GrantStore
from pairing import PairingRegistry, POLL_INTERVAL, GRANT_TTL, SCOPE


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "grants"
        self.now = 1000
        self.clock = lambda: self.now

    def registry(self):
        return PairingRegistry(clock=self.clock, store=GrantStore(self.directory, clock=self.clock))

    def issue(self, registry):
        p = registry.start()
        registry.approve(p["user_code"], administrator=True)
        self.now += POLL_INTERVAL
        result = registry.poll(p["device_secret"])
        self.assertEqual(result["state"], "connected")
        return result

    def test_persistence_and_revocation(self):
        g = self.issue(self.registry())
        restarted = self.registry()
        self.assertTrue(restarted.allows(g["capability"], SCOPE))
        self.assertFalse(restarted.allows(g["capability"], "players.control"))
        self.assertEqual(restarted.revoke(g["grant_id"], administrator=False)["state"], "forbidden")
        self.assertTrue(restarted.allows(g["capability"], SCOPE))
        restarted.revoke(g["grant_id"], administrator=True)
        self.assertFalse(self.registry().allows(g["capability"], SCOPE))

    def test_expiry_and_private_store(self):
        g = self.issue(self.registry())
        file = self.directory / "grants.sqlite3"
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertNotIn(g["capability"].encode(), file.read_bytes())
        self.now += GRANT_TTL
        self.assertFalse(self.registry().allows(g["capability"], SCOPE))

    def test_pending_does_not_survive_restart(self):
        r = self.registry()
        p = r.start()
        r.approve(p["user_code"], administrator=True)
        self.now += POLL_INTERVAL
        self.assertEqual(self.registry().poll(p["device_secret"])["state"], "invalid_or_expired")

    def test_reject_insecure_directory(self):
        self.directory.mkdir(mode=0o755)
        self.directory.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.registry()


if __name__ == "__main__":
    unittest.main()
