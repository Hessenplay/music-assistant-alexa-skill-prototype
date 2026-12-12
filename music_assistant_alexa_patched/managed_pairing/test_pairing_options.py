import importlib.util
from pathlib import Path
import tempfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import unittest

spec = importlib.util.spec_from_file_location("pairing_options", Path(__file__).resolve().parents[1] / "managed_pairing_options.py")
options = importlib.util.module_from_spec(spec)
spec.loader.exec_module(options)

class PairingOptionsTests(unittest.TestCase):
    def test_disabled_clears_all_pairing_environment(self):
        env = dict.fromkeys(options.KEYS, "unexpected")
        env["OTHER"] = "preserved"
        self.assertEqual(options.configure({}, env), {"OTHER":"preserved"})
        self.assertEqual(options.configure({"managed_pairing_enabled":"true"}, env), {"OTHER":"preserved"})

    def test_private_explicit_bind_and_certificate_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o700)
            cert, key = root / "server.crt", root / "server.key"
            cert.write_text("test-only")
            key.write_text("test-only")
            key.chmod(0o600)
            cfg = {"managed_pairing_enabled":True,"managed_pairing_bind":"172.30.32.1"}
            env = options.configure(cfg, {"OTHER":"preserved"}, root)
            self.assertEqual(env["MA_MANAGED_DEVICE_BIND"],"172.30.32.1")
            self.assertEqual(env["MA_MANAGED_DEVICE_PORT"],"8449")
            self.assertEqual(env["MA_MANAGED_DEVICE_KEY"],str(key))
            self.assertEqual(env["MA_MANAGED_PAIRING_INGRESS_ENABLED"],"1")
            for bad in ("", "0.0.0.0", "127.0.0.1", "224.0.0.1", "some-host"):
                with self.assertRaises(ValueError):
                    options.configure({**cfg,"managed_pairing_bind":bad},{},root)
            key.chmod(0o644)
            with self.assertRaises(ValueError):
                options.configure(cfg,{},root)
            key.unlink()
            key.symlink_to(cert)
            with self.assertRaises(ValueError):
                options.configure(cfg,{},root)
            key.unlink()
            key.write_text("test-only")
            key.chmod(0o600)
            root.chmod(0o755)
            with self.assertRaises(ValueError):
                options.configure(cfg,{},root)
