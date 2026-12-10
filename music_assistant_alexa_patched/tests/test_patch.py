"""Exercise the actual upstream provider methods without an Amazon account."""
import ast
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

PATCH = Path(__file__).resolve().parents[1] / "apply_patch.py"
spec = importlib.util.spec_from_file_location("ma_command_patch", PATCH)
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)


def load_methods(source):
    tree = ast.parse(source)
    wanted = {"_resolve_play_command", "play_media", "get_config_entries"}
    nodes = [
        ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
        *[n for n in tree.body if isinstance(n, ast.Assign)
          and any(isinstance(t, ast.Name) and t.id in
                  {"CONF_ALEXA_LANGUAGE", "CONF_ALEXA_PLAY_COMMAND", "ALEXA_LANGUAGE_COMMANDS"}
                  for t in n.targets)],
        *[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted],
        *[method for node in tree.body if isinstance(node, ast.ClassDef)
          for method in node.body if isinstance(method, ast.AsyncFunctionDef)
          and method.name in wanted],
    ]
    module = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
    env = {
        "ConfigEntry": lambda **kwargs: SimpleNamespace(**kwargs),
        "ConfigEntryType": SimpleNamespace(STRING="string"),
        "ConfigValueOption": lambda value: value,
        "PlaybackState": SimpleNamespace(PLAYING="playing"),
        "time": time,
    }
    exec(compile(module, "<upstream-methods>", "exec"), env)
    return env


class PatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ["MA_STABLE_SOURCE"])
        cls.dev_root = Path(os.environ["MA_DEV_SOURCE"])
        cls.stable = patch.render(cls.root, patch.STABLE)
        cls.dev = patch.render(cls.dev_root, patch.DEV)
        cls.source = cls.stable[cls.root / patch.RELATIVE / "__init__.py"][1]
        cls.methods = load_methods(cls.source)

    def test_exact_upstream_sources_and_minimal_file_scope(self):
        for root, changes in ((self.root, self.stable), (self.dev_root, self.dev)):
            self.assertEqual(set(changes), {root / patch.RELATIVE / f
                                          for f in ("__init__.py", "strings.json")})
            for path, (original, modified) in changes.items():
                self.assertEqual(path.read_bytes(), original.encode())
                self.assertNotEqual(original, modified)
            compile(changes[root / patch.RELATIVE / "__init__.py"][1], "provider", "exec")
            strings = json.loads(changes[root / patch.RELATIVE / "strings.json"][1])
            self.assertIn("alexa_play_command", strings["config_entries"])

    def test_resolver_override_and_every_existing_default(self):
        for methods in (self.methods, load_methods(self.dev[self.dev_root / patch.RELATIVE / "__init__.py"][1])):
            resolve = methods["_resolve_play_command"]
            for key, command in methods["ALEXA_LANGUAGE_COMMANDS"].items():
                locale = key.removeprefix("play_audio_")
                for blank in (None, "", "   ", 42):
                    self.assertEqual(resolve(locale, blank), command)
                self.assertEqual(resolve(locale, "  öffne music assistant  "), "öffne music assistant")
            self.assertEqual(resolve("unknown", ""), "ask music assistant to play audio")

    def test_provider_configuration(self):
        for methods in (self.methods, load_methods(self.dev[self.dev_root / patch.RELATIVE / "__init__.py"][1])):
            entries = asyncio.run(methods["get_config_entries"](None))
            field = next(x for x in entries if x.key == patch.KEY)
            self.assertFalse(field.required)
            self.assertEqual(field.default_value, "")
            self.assertEqual(field.type, "string")

    def test_real_stable_play_media_pushes_before_sending_custom_command(self):
        events = []
        async def push(*args, **kwargs):
            events.append(("push", kwargs["json_data"]["streamUrl"]))
        async def command(text):
            events.append(("command", text))
        methods = self.methods
        methods["api_request"] = push
        config = { "alexa_language": "de-DE", patch.KEY: "öffne music assistant" }
        player = SimpleNamespace(
            player_id="Room",
            provider=SimpleNamespace(config=SimpleNamespace(get_value=config.get),
                mass=SimpleNamespace(streams=SimpleNamespace(resolve_stream_url=AsyncMock(
                    return_value="http://ma:8097/single/session/q/item/Room.mp3")))),
            api=SimpleNamespace(run_custom=AsyncMock(side_effect=command)),
            update_state=Mock(),
        )
        media = SimpleNamespace(title="Radio", artist="", album="", image_url="")
        asyncio.run(methods["play_media"](player, media))
        self.assertEqual(events, [
            ("push", "http://ma:8097/single/session/q/item/Room.mp3"),
            ("command", "öffne music assistant"),
        ])
        self.assertEqual(player._attr_playback_state, "playing")
        config[patch.KEY] = ""
        asyncio.run(methods["play_media"](player, media))
        self.assertEqual(events[-1], ("command", "sag music assistant spiele audio"))
        methods["api_request"] = AsyncMock(side_effect=RuntimeError("push failed"))
        player.api.run_custom.reset_mock()
        with self.assertRaises(RuntimeError):
            asyncio.run(methods["play_media"](player, media))
        player.api.run_custom.assert_not_awaited()

    def test_dev_screen_handling_retained(self):
        source = self.dev[self.dev_root / patch.RELATIVE / "__init__.py"][1]
        tree = ast.parse(source)
        player = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AlexaPlayer")
        method = next(n for n in player.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "play_media")
        self.assertTrue(any(isinstance(n, ast.If)
                            and ast.unparse(n.test) == "not screen_handled"
                            and "await self.api.run_custom(command)" in ast.unparse(n)
                            for n in ast.walk(method)))

    def test_unknown_source_fails_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path, (original, _) in self.stable.items():
                dest = root / path.relative_to(self.root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(original.encode())
            py = root / patch.RELATIVE / "__init__.py"
            py.write_bytes(py.read_bytes() + b"\n# modified\n")
            before = py.read_bytes()
            with self.assertRaises(ValueError):
                patch.render(root)
            self.assertEqual(py.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
