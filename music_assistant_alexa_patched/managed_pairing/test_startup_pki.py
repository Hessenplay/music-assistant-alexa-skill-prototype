import hashlib
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from managed_pairing_tls import ensure_tls, verify_leaf

class StartupPKITests(unittest.TestCase):
    def test_create_reuse_and_reissue_without_replacing_ca(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"tls"
            cert,key=ensure_tls(root,"172.30.32.5")
            ca=root/"ca.crt"
            verify_leaf(ca,cert,key,"172.30.32.5")
            before={p.name:hashlib.sha256(p.read_bytes()).digest() for p in (ca,root/"ca.key",cert,key)}
            self.assertEqual(root.stat().st_mode & 0o777,0o700)
            for p in (key,root/"ca.key"):
                self.assertEqual(p.stat().st_mode & 0o777,0o600)
            ensure_tls(root,"172.30.32.5")
            self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).digest() for p in (ca,root/"ca.key",cert,key)})
            ensure_tls(root,"172.30.32.6")
            verify_leaf(ca,cert,key,"172.30.32.6")
            self.assertNotEqual(before[cert.name],hashlib.sha256(cert.read_bytes()).digest())
            for p in (ca,root/"ca.key",key):
                self.assertEqual(before[p.name],hashlib.sha256(p.read_bytes()).digest())
            with self.assertRaises(subprocess.CalledProcessError):
                verify_leaf(ca,cert,key,"172.30.32.5")
            (root/"ca.key").unlink()
            with self.assertRaises(OSError):
                ensure_tls(root,"172.30.32.6")
            self.assertEqual(before[ca.name],hashlib.sha256(ca.read_bytes()).digest())
