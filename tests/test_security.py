import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from security import credentials_match, matches_skill, trusted_ingress
from stream_security import sign, verify

class SecurityTests(unittest.TestCase):
    def test_skill_binding(self):
        skill = "amzn1.ask.skill.12345678-1234-1234-1234-123456789abc"
        body = {"context": {"System": {"application": {"applicationId": skill}}}}
        self.assertTrue(matches_skill(body, skill))
        self.assertFalse(matches_skill(body, ""))
        self.assertFalse(matches_skill(body, "different"))
        self.assertFalse(matches_skill({}, skill))
        body["session"] = {"application": {"applicationId": "other"}}
        self.assertFalse(matches_skill(body, skill))

    def test_credentials_fail_closed(self):
        self.assertFalse(credentials_match("", "", "", ""))
        self.assertFalse(credentials_match("user", "bad", "user", "good"))
        self.assertTrue(credentials_match("user", "good", "user", "good"))

    def test_ingress_peer(self):
        env = {"REMOTE_ADDR": "192.168.1.1", "HTTP_X_INGRESS_PATH": "/api/hassio_ingress/fake", "HTTP_X_FORWARDED_FOR": "172.30.32.2"}
        self.assertFalse(trusted_ingress(env))
        env["REMOTE_ADDR"] = "172.30.32.2"
        self.assertTrue(trusted_ingress(env))

    def test_stream_scope_and_expiry(self):
        secret = "ab" * 32
        path, query = sign(secret, "/flow/player/track", "a=1&b=2", now=1000)
        self.assertEqual(verify(secret, path, query, now=1001), (path, "a=1&b=2"))
        self.assertIsNone(verify(secret, path, query.replace("a=1", "a=2"), now=1001))
        self.assertIsNone(verify(secret, "/flow/other/track", query, now=1001))
        self.assertIsNone(verify(secret, path, "a=1", now=1001))
        self.assertIsNone(verify(secret, path, query, now=87401))
        self.assertIsNone(verify("cd"*32, path, query, now=1001))
        self.assertIsNone(verify(secret, "/api/private", query, now=1001))
        with self.assertRaises(ValueError):
            sign(secret, "/flow/../private", "", now=1000)

    def test_status_checks_use_local_endpoints(self):
        import ast
        source = (ROOT / "app/endpoints/status.py").read_text()
        self.assertNotIn("request.host_url", source)
        tree = ast.parse(source)
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_local_api_url"]
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(isinstance(node.args[0], ast.Constant) and node.args[0].value in ("/ma/latest-url", "/alexa/latest-url") for node in calls))

    def test_authorization_url_selection(self):
        from setup_helpers import find_ask_authorization_url
        endpoint = "https://example.ui.nabu.casa/api/music_assistant_alexa_skill"
        valid = "https://www.amazon.com/ap/oa?client_id=example&response_type=code"
        self.assertIsNone(find_ask_authorization_url(["Received endpoint=" + endpoint]))
        self.assertIsNone(find_ask_authorization_url(["[ASK] https://www.amazon.com.evil.example/ap/oa?client_id=example&response_type=code"]))
        self.assertEqual(find_ask_authorization_url(["Received endpoint=" + endpoint, "[ASK] " + valid]), valid)

    def test_proxy_requires_and_forwards_sha256_signature(self):
        import ast
        tree = ast.parse((ROOT / "custom_components/music_assistant_alexa_skill/__init__.py").read_text())
        fn = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "_forward_skill")
        checks = [node.args[0].value for node in ast.walk(fn)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "get" and isinstance(node.func.value, ast.Attribute)
                  and node.func.value.attr == "headers" and node.args
                  and isinstance(node.args[0], ast.Constant)]
        self.assertIn("Signature-256", checks)
        self.assertIn("SignatureCertChainUrl", checks)
        self.assertNotIn("Signature", checks)
        tuples = [tuple(item.value for item in node.elts)
                  for node in ast.walk(fn) if isinstance(node, ast.Tuple)
                  and all(isinstance(item, ast.Constant) for item in node.elts)]
        self.assertIn(("Signature-256", "SignatureCertChainUrl", "Content-Type"), tuples)

    def test_single_stream_scope(self):
        secret = "ab" * 32
        path, query = sign(secret, "/single/session/queue/item/player.mp3", "", now=1000)
        self.assertEqual(verify(secret, path, query, now=1001), (path, ""))
        self.assertIsNone(verify(secret, "/single/session/queue/item/other.mp3", query, now=1001))
        self.assertIsNone(verify(secret, path, "", now=1001))
        self.assertIsNone(verify(secret, "/api/private", query, now=1001))

    def test_speech_handlers_do_not_disclose_stream_metadata(self):
        import ast
        tree = ast.parse((ROOT / "app/skill/lambda_function.py").read_text())
        for name in ("HelpIntentHandler", "CatchAllExceptionHandler"):
            node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
            source = ast.unparse(node)
            self.assertNotIn("util.audio_data", source)
            self.assertNotIn("data.HELP_MSG", source)
            self.assertIn("_speech", source)

    def test_normalize_audio_before_signing(self):
        from audio_url import normalize_audio_url
        from urllib.parse import urlsplit, unquote
        original = "http://192.0.2.1:8097/single/session/K%C3%BCche/item/K%C3%BCche.flac?x=1"
        normalized = normalize_audio_url(original)
        self.assertEqual(normalized, original.replace(".flac", ".mp3"))
        parsed = urlsplit(normalized)
        secret = "ab" * 32
        path, query = sign(secret, unquote(parsed.path), parsed.query, now=1000)
        self.assertEqual(verify(secret, unquote(path), query, now=1001), (path, "x=1"))
        self.assertIsNone(verify(secret, unquote(path).replace(".mp3", ".flac"), query, now=1001))
        signed_flac = original + "&_ma_bridge_sig=" + "a" * 64
        self.assertEqual(normalize_audio_url(signed_flac), signed_flac)
        self.assertNotIn(".flac", (ROOT / "app/skill/data.py").read_text())
        self.assertIn("_rewrite_url(normalize_audio_url(raw), audio=True)", (ROOT / "app/music_assistant_api/ma_routes.py").read_text())

    def test_universal_group_stream_scope(self):
        secret = "ab" * 32
        path, query = sign(secret, "/ugp/ugp_example.mp3", "player_id=member", now=1000)
        self.assertEqual(verify(secret, path, query, now=1001), (path, "player_id=member"))
        self.assertIsNone(verify(secret, path, query.replace("member", "other"), now=1001))
        self.assertIsNone(verify(secret, "/ugp/ugp_other.mp3", query, now=1001))
        for bad in ("/ugp/private", "/ugp/ugp_example.mp3/extra", "/ugp/ugp_example.txt", "/ugp/../private"):
            with self.assertRaises(ValueError):
                sign(secret, bad, "", now=1000)

    def test_supervisor_discovery_uses_lazy_accessor(self):
        import ast
        tree = ast.parse((ROOT / "custom_components/music_assistant_alexa_skill/__init__.py").read_text())
        fn = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                  and node.name == "_discover_ma_stream_base")
        self.assertTrue(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                            and node.func.id == "get_supervisor_passthrough_client"
                            for node in ast.walk(fn)))

    def test_proxy_signer_matches(self):
        self.assertEqual((ROOT/"app/stream_security.py").read_bytes(),
                         (ROOT/"custom_components/music_assistant_alexa_skill/stream_security.py").read_bytes())

if __name__ == "__main__":
    unittest.main()
