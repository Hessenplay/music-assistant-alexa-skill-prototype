"""Exercise HA discovery with a fake Supervisor, no live Home Assistant."""
import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))


def load_integration():
    root = ROOT / "custom_components/music_assistant_alexa_skill"
    package = "_bridge_integration_test"
    stubs = {
        name: types.ModuleType(name)
        for name in (
            "homeassistant", "homeassistant.components",
            "homeassistant.components.http", "homeassistant.components.hassio",
            "homeassistant.components.hassio.handler", "homeassistant.config_entries",
            "homeassistant.core", "homeassistant.helpers",
            "homeassistant.helpers.aiohttp_client",
        )
    }
    stubs["homeassistant.components.http"].HomeAssistantView = type("HomeAssistantView", (), {})
    stubs["homeassistant.config_entries"].ConfigEntry = type("ConfigEntry", (), {})
    stubs["homeassistant.core"].HomeAssistant = type("HomeAssistant", (), {})
    stubs["homeassistant.helpers.aiohttp_client"].async_get_clientsession = Mock()
    supervisor = Mock()
    supervisor.send_command = AsyncMock()
    stubs["homeassistant.components.hassio.handler"].get_supervisor_passthrough_client = Mock(return_value=supervisor)
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            package, root / "__init__.py", submodule_search_locations=[str(root)]
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        spec.loader.exec_module(module)
        return module, supervisor, stubs


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.module, self.supervisor, self.stubs = load_integration()
        self.modules = patch.dict(sys.modules, self.stubs)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.hass = types.SimpleNamespace(data={})

    async def test_cold_restart_resolves_supervisor_client(self):
        self.supervisor.send_command.side_effect = [
            {"data": {"addons": [{"slug": "test_music_assistant", "state": "started"}]}},
            {"data": {"state": "started", "ip_address": "192.0.2.10"}},
        ]
        self.assertEqual(await self.module._ma_stream_base(self.hass), "http://192.0.2.10:8097")
        self.assertEqual(await self.module._ma_stream_base(self.hass), "http://192.0.2.10:8097")
        self.assertEqual(self.supervisor.send_command.await_count, 2)

    async def test_concurrent_discovery_shares_result(self):
        self.supervisor.send_command.side_effect = [
            {"data": {"addons": [{"slug": "test_music_assistant", "state": "started"}]}},
            {"data": {"state": "started", "hostname": "test-music-assistant"}},
        ]
        results = await asyncio.gather(*[self.module._ma_stream_base(self.hass) for _ in range(8)])
        self.assertEqual(results, ["http://test-music-assistant:8097"] * 8)
        self.assertEqual(self.supervisor.send_command.await_count, 2)

    async def test_failed_discovery_does_not_keep_stale_target(self):
        import time
        state = self.hass.data.setdefault(self.module.DOMAIN, {})
        state[self.module._DATA_MA_BASE] = "http://old-ma:8097"
        state[self.module._DATA_MA_CHECKED] = time.monotonic() - 70
        self.supervisor.send_command.return_value = {"data": {"addons": []}}
        self.assertIsNone(await self.module._ma_stream_base(self.hass))
        self.assertNotIn(self.module._DATA_MA_BASE, state)
        self.assertIsNone(await self.module._ma_stream_base(self.hass))
        self.assertEqual(self.supervisor.send_command.await_count, 1)

    async def test_missing_server_has_distinct_http_reason(self):
        from stream_security import sign
        secret = "ab" * 32
        self.hass.data.setdefault(self.module.DOMAIN, {})[self.module._DATA_SECRET] = secret
        path, query = sign(secret, "/single/session/q/item/Room.mp3", "")
        self.supervisor.send_command.return_value = {"data": {"addons": []}}
        request = types.SimpleNamespace(app={"hass": self.hass},
                                        rel_url=types.SimpleNamespace(raw_query_string=query))
        response = await self.module.StreamProxyView()._proxy(request, path, False)
        self.assertEqual(response.status, 503)
        self.assertEqual(response.headers["X-MA-Bridge-Error"], "ma_not_found")
        request.rel_url.raw_query_string = ""
        response = await self.module.StreamProxyView()._proxy(request, path, False)
        self.assertEqual(response.status, 403)
        self.assertEqual(response.headers["X-MA-Bridge-Error"], "unauthorized")


class RegistrationTests(unittest.TestCase):
    def test_registration_recovers_after_startup_failure(self):
        import json
        import os
        from bridge_registration import get_stream_origin, REGISTER_URL, PREFIX
        origin = "https://example.ui.nabu.casa" + PREFIX + "/stream"
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({
            "remote_stream_url": origin,
            "skill_url": origin.removesuffix("/stream"),
        }).encode()
        opener = Mock()
        opener.open.side_effect = [OSError("unavailable"), response]
        with patch.dict(os.environ, {"MA_HOSTNAME": "", "SUPERVISOR_TOKEN": "test-token"}), \
             patch("bridge_registration._last_attempt", -1000.0), \
             patch("bridge_registration.time.monotonic", side_effect=[100.0, 101.0, 116.0]), \
             patch("bridge_registration.stream_secret", return_value="ab" * 32), \
             patch("bridge_registration.build_opener", return_value=opener):
            self.assertEqual(get_stream_origin(), "")
            self.assertEqual(get_stream_origin(), "")
            self.assertEqual(get_stream_origin(), origin)
            self.assertEqual(get_stream_origin(), origin)
            self.assertEqual(opener.open.call_count, 2)
            self.assertEqual(opener.open.call_args.args[0].full_url, REGISTER_URL)
