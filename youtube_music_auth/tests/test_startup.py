"""Offline tests using only synthetic passwords and temporary files."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

APP = Path(__file__).resolve().parents[1]
ENTRY = APP / "rootfs/usr/local/bin/ytmusic-entrypoint"

class StartupTests(unittest.TestCase):
    def run_entry(self, config=None, raw=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            options = root / "options.json"
            if raw is not None:
                options.write_text(raw)
            elif config is not None:
                options.write_text(json.dumps(config))
            entry = root / "entry"
            entry.write_text(ENTRY.read_text().replace("/data/options.json", str(options)))
            env = dict(os.environ)
            env.pop("WEB_AUTHENTICATION_PASSWORD", None)
            return subprocess.run(
                ["sh", str(entry), "sh", "-c",
                 'test "${#WEB_AUTHENTICATION_PASSWORD}" -ge 16 && printf READY'],
                capture_output=True, text=True, env=env, timeout=10,
            )

    def test_valid(self):
        dummy = "synthetic-password-for-testing"
        result = self.run_entry({"WEB_AUTHENTICATION_PASSWORD": dummy})
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "READY")
        self.assertNotIn(dummy, result.stderr)

    def test_invalid(self):
        for value in (None, "", "short", 1234567890123456,
                      "!secret unresolved_reference", "invalid\npassword-test"):
            with self.subTest(value=value):
                result = self.run_entry({"WEB_AUTHENTICATION_PASSWORD": value})
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("READY", result.stdout)

    def test_missing_and_malformed(self):
        for result in (self.run_entry(), self.run_entry({}),
                       self.run_entry(raw="invalid JSON")):
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("READY", result.stdout)

if __name__ == "__main__":
    unittest.main()
