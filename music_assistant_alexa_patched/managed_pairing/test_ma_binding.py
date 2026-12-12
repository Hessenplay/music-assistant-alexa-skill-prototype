import asyncio
import importlib
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

# Import as a package, as installed in MA. Existing POC tests use flat imports.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from managed_pairing.ma_binding import make_routes


class BindingTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_default(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(make_routes(None), [])

    async def test_admin_context_and_event_loop(self):
        import json
        from managed_pairing.pairing import SCOPE
        middleware = types.ModuleType("music_assistant.controllers.webserver.helpers.auth_middleware")
        middleware.get_authenticated_user = AsyncMock(return_value=Mock(role="user"))
        middleware.is_request_from_ingress_proxy = Mock(return_value=False)
        auth = types.ModuleType("music_assistant_models.auth")
        auth.UserRole = types.SimpleNamespace(ADMIN="admin")
        loop = asyncio.get_running_loop()
        class Mass:
            @property
            def providers(self):
                assert asyncio.get_running_loop() is loop
                return [Mock(domain="ytmusic", available=True), Mock(domain="spotify", available=True)]
        def req(data, headers=None, secure=True):
            return Mock(secure=secure, host="ma.example", headers=headers or {}, query_string="",
                        content_type="application/json", content_length=100,
                        json=AsyncMock(return_value=data))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {
            middleware.__name__: middleware, auth.__name__: auth
        }), patch.dict("os.environ", {"MA_MANAGED_PAIRING_ENABLED": "1"}):
            mass = Mass()
            mass.storage_path = tmp
            routes = {path.rsplit("/", 1)[-1]: handler for _, path, handler in make_routes(Mock(mass=mass))}
            self.assertEqual(set(routes), {"start", "approve", "poll", "status", "revoke", "admin", "admin.js"})
            pending = json.loads((await routes["start"](req({}))).text)
            data = {"user_code": pending["user_code"], "confirm_scope": SCOPE}
            self.assertEqual((await routes["approve"](req(data))).status, 403)
            headers = {"Authorization": "Bearer synthetic"}
            self.assertEqual((await routes["approve"](req(data, headers))).status, 403)
            middleware.get_authenticated_user.return_value = Mock(role="admin")
            middleware.is_request_from_ingress_proxy.return_value = True
            self.assertEqual((await routes["approve"](req(data, headers))).status, 403)
            middleware.is_request_from_ingress_proxy.return_value = False
            self.assertEqual((await routes["approve"](req(data, headers))).status, 200)
            registry = routes["poll"].__self__.registry
            for value in registry.pending.values():
                value.next_poll = 0
            grant = json.loads((await routes["poll"](req({"device_secret": pending["device_secret"]}))).text)
            self.assertEqual(grant["state"], "connected")
            result = await routes["status"](req({}, {"X-Managed-Capability": grant["capability"]}))
            self.assertEqual(json.loads(result.text), {"state":"loaded","instances":1,"available":1,"playback_verified":False})


if __name__ == "__main__":
    unittest.main()
