import asyncio
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from managed_pairing.ma_binding import make_routes
from managed_pairing.pairing import SCOPE

class IngressTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_ingress_boundary_and_roles(self):
        middleware = types.ModuleType("music_assistant.controllers.webserver.helpers.auth_middleware")
        middleware.is_request_from_ingress_proxy = Mock(return_value=False)
        user = Mock(role="admin", enabled=True)
        middleware.get_authenticated_user = AsyncMock(return_value=user)
        roles = types.ModuleType("music_assistant.controllers.webserver.helpers.auth_providers")
        roles.get_ha_user_role = AsyncMock(return_value="admin")
        auth = types.ModuleType("music_assistant_models.auth")
        auth.UserRole = types.SimpleNamespace(ADMIN="admin")
        headers = {"Origin":"https://ha.example", "Sec-Fetch-Site":"same-origin",
                   "X-Managed-Approval":"1", "X-Remote-User-ID":"synthetic"}
        def req(data=None, h=None, secure=False, query=""):
            return Mock(secure=secure, host="ha.example", headers=headers if h is None else h,
                        query_string=query, content_type="application/json", content_length=100,
                        json=AsyncMock(return_value={} if data is None else data))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {
            middleware.__name__: middleware, roles.__name__: roles, auth.__name__: auth
        }), patch.dict("os.environ", {"MA_MANAGED_PAIRING_ENABLED":"1","MA_MANAGED_PAIRING_INGRESS_ENABLED":"1"}):
            mass = Mock(storage_path=tmp, providers=[])
            routes = {path: handler for _, path, handler in make_routes(Mock(mass=mass))}
            prefix = "/managed-music/v1"
            ingress = prefix + "/ingress"
            start = routes[prefix + "/start"]
            approve = routes[ingress + "/approve"]
            pending = json.loads((await start(req(h={},secure=True))).text)
            payload = {"user_code": pending["user_code"], "confirm_scope": SCOPE}
            self.assertEqual((await approve(req(payload))).status, 403)
            middleware.get_authenticated_user.assert_not_called()
            middleware.is_request_from_ingress_proxy.return_value = True
            for bad in ({}, {**headers,"Origin":"null"}, {**headers,"Origin":"http://ha.example"},
                        {**headers,"Origin":"https://evil.example"},
                        {**headers,"Sec-Fetch-Site":"cross-site"},
                        {**headers,"Authorization":"Bearer synthetic"},
                        {**headers,"X-Remote-User-ID":""}):
                self.assertEqual((await approve(req(payload,bad))).status,403)
            self.assertEqual(json.loads((await approve(req(payload,{**headers,"Origin":"null"}))).text)["reason"],"origin_mismatch")
            self.assertEqual(json.loads((await approve(req(payload,{**headers,"Sec-Fetch-Site":"cross-site"}))).text)["reason"],"fetch_site")
            self.assertEqual((await approve(req(payload,query="code=x"))).status,400)
            self.assertEqual((await start(req())).status,403)
            roles.get_ha_user_role.return_value = "user"
            self.assertEqual((await approve(req(payload))).status,403)
            self.assertEqual((await routes[ingress+"/admin"](req())).status,403)
            roles.get_ha_user_role.return_value = "admin"
            user.enabled = False
            self.assertEqual((await approve(req(payload))).status,403)
            user.enabled = True
            user.role = "user"
            self.assertEqual((await approve(req(payload))).status,403)
            user.role = "admin"
            roles.get_ha_user_role.side_effect = RuntimeError("unavailable")
            self.assertEqual((await approve(req(payload))).status,403)
            roles.get_ha_user_role.side_effect = None
            self.assertEqual((await approve(req({**payload,"confirm_scope":"players.control"}))).status,403)
            page = await routes[ingress+"/admin"](req())
            self.assertEqual(page.status,200)
            self.assertIn(b'./admin.js',page.body)
            self.assertNotIn(b'type="password"',page.body)
            script = await routes[ingress+"/admin.js"](req())
            self.assertEqual(script.status,200)
            self.assertIn(b'referrerPolicy:"origin"',script.body)
            self.assertIn(b'mode:"same-origin"',script.body)
            self.assertEqual(page.headers['Referrer-Policy'],'no-referrer')
            self.assertEqual((await approve(req(payload))).status,200)
            roles.get_ha_user_role.assert_awaited_with(mass,"synthetic")
            registry = start.__self__.registry
            for pending_item in registry.pending.values():
                pending_item.next_poll = 0
            middleware.is_request_from_ingress_proxy.return_value = False
            grant = json.loads((await routes[prefix+"/poll"](req({"device_secret":pending["device_secret"]},h={},secure=True))).text)
            self.assertEqual(grant["state"],"connected")
            middleware.is_request_from_ingress_proxy.return_value = True
            self.assertEqual((await routes[ingress+"/revoke"](req({"grant_id":grant["grant_id"]}))).status,200)
            self.assertFalse(registry.allows(grant["capability"],SCOPE))
