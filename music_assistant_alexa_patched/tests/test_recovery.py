import ast
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

spec = importlib.util.spec_from_file_location("recovery", Path(__file__).resolve().parents[1] / "apply_recovery.py")
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)

class Lock:
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return False

class RecoveryTests(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        before, after = patch.render(Path(os.environ["MA_STABLE_SOURCE"]))
        def methods(source):
            return {m.name: m for n in ast.parse(source).body if isinstance(n, ast.ClassDef)
                    for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
        a, b = methods(before), methods(after)
        for name in ("resume", "play_index", "_lost_flow_stream_restartable", "restart_lost_flow_stream"):
            assert ast.dump(a[name]) == ast.dump(b[name]), name
        node = b["_restart_lost_flow_stream"]
        env = {"MediaType": NS(TRACK="track")}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<recovery>", "exec"), env)
        cls.recover = staticmethod(env[node.name])

    def setUp(self):
        self.queue = NS(current_item=NS(queue_item_id="item", media_type="track"),
            flow_mode=True, ended=False, corrected_elapsed_time=45.2)
        self.player = NS(provider=NS(domain="alexa"))
        self.controller = NS(mass=NS(players=NS(
            get_group_and_player_lock=Mock(return_value=Lock()), get_player=Mock(return_value=self.player))),
            _lost_flow_stream_restartable=Mock(return_value=True),
            _queue_data={"room": NS(queue=self.queue)}, index_by_id=Mock(return_value=0),
            logger=Mock(), play_index=AsyncMock(), resume=AsyncMock())

    async def test_music_restarts_at_zero(self):
        await self.recover(self.controller, "room", "session")
        self.controller.play_index.assert_awaited_once_with("room", "item", 0, False)
        self.controller.resume.assert_not_awaited()

    async def test_stale_session_not_restarted(self):
        self.controller._lost_flow_stream_restartable.return_value = False
        await self.recover(self.controller, "room", "old")
        self.controller.resume.assert_not_awaited()
        self.controller.play_index.assert_not_awaited()

    async def test_other_media_and_players_preserve_upstream(self):
        for media, provider in (("podcast_episode", "alexa"), ("radio", "alexa"),
                                ("track", "sonos"), ("track", "universal_group")):
            self.queue.current_item.media_type = media
            self.player.provider.domain = provider
            await self.recover(self.controller, "room", "session")
        self.assertEqual(self.controller.resume.await_count, 4)
        self.controller.play_index.assert_not_awaited()

    async def test_removed_or_ended_item_uses_upstream(self):
        self.controller.index_by_id.return_value = None
        await self.recover(self.controller, "room", "session")
        self.controller.index_by_id.return_value = 0
        self.queue.ended = True
        await self.recover(self.controller, "room", "session")
        self.assertEqual(self.controller.resume.await_count, 2)
        self.controller.play_index.assert_not_awaited()
