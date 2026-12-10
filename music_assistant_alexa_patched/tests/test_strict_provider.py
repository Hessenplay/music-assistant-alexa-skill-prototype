"""Exercise rendered strict provider guards against the pinned source."""
import ast
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import apply_strict_provider as patch

class NotFound(Exception):
    pass

class Invalid(Exception):
    pass

def method(source,name,env):
    node=next(m for n in ast.parse(source).body if isinstance(n,ast.ClassDef)
              for m in n.body if isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef)) and m.name==name)
    node.decorator_list=[]
    mod=ast.Module(body=[ast.ImportFrom(module="__future__",names=[ast.alias(name="annotations")],level=0),node],type_ignores=[])
    ast.fix_missing_locations(mod)
    exec(compile(mod,"<strict-render>","exec"),env)
    return env[name]

class StrictPatchTests(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.changes=patch.render(Path(os.environ["MA_STABLE_SOURCE"]))
        audio=cls.changes[patch.apply_diagnostics.RELATIVE][1]
        controller=cls.changes[patch.apply_recovery.RELATIVE][1]
        env={"time":time,"MediaNotFoundError":NotFound}
        cls.resolve=staticmethod(method(audio,"_get_stream_details",env))
        cls.buffer=staticmethod(method(audio,"_get_audio_buffer",env))
        cls.discover=staticmethod(method(audio,"_discover_alternative_provider_mappings",env))
        cls.capabilities=staticmethod(method(controller,"strict_provider_capabilities",{}))
        cls.strict_play=staticmethod(method(controller,"play_media_strict",{"InvalidDataError":Invalid,"InvalidCommand":Invalid,"QueueOption":NS(REPLACE="replace")}))
        cls.play=staticmethod(method(controller,"play_media",{
            "InvalidDataError":Invalid,"InvalidCommand":Invalid,"MediaNotFoundError":NotFound,
            "MediaType":NS(TRACK="track",RADIO="radio",PODCAST_EPISODE="podcast_episode",ALBUM="album",PLAYLIST="playlist",PODCAST="podcast"),
            "QueueOption":NS(REPLACE="replace"),"parse_uri":AsyncMock(return_value=("track","spotify","1")),
            "_resolve_audio_source_request":AsyncMock(return_value=None)}))

    def test_patch_preserves_diagnostics_and_recovery(self):
        self.assertIn("Flow audio ready:",self.changes[patch.apply_diagnostics.RELATIVE][1])
        self.assertIn("Alexa lost-flow recovery:",self.changes[patch.apply_recovery.RELATIVE][1])
        self.assertFalse(self.capabilities(None)["ready"])

    async def test_experimental_public_strict_command_stays_disabled(self):
        ctrl=NS(strict_provider_capabilities=Mock(return_value={"ready":False}),play_media=AsyncMock())
        with self.assertRaises(Invalid):
            await self.strict_play(ctrl,"a","spotify://track/1","spotify",1)
        ctrl.play_media.assert_not_awaited()

    async def test_strict_public_contract_rejects_wrong_version_and_requires_provider(self):
        ctrl=NS(strict_provider_capabilities=Mock(return_value={"ready":True}),play_media=AsyncMock())
        for version in (True,2,None):
            with self.assertRaises(Invalid):
                await self.strict_play(ctrl,"a","spotify://track/1","spotify",version)
        with self.assertRaises(Invalid):
            await self.strict_play(ctrl,"a","spotify://track/1","",1)
        ctrl.play_media.assert_not_awaited()
        await self.strict_play(ctrl,"a","spotify://track/1","spotify",1)
        ctrl.play_media.assert_awaited_once_with("a","spotify://track/1",option="replace",required_provider="spotify")

    async def test_experimental_legacy_strict_argument_cannot_bypass_gate(self):
        ctrl=NS(_check_player_permission=Mock(),get=Mock(return_value=True),
                _handle_play_media=AsyncMock(),strict_provider_capabilities=Mock(return_value={"ready":False}))
        with self.assertRaises(Invalid):
            await self.play(ctrl,"a","spotify://track/1",option="replace",required_provider="spotify")
        ctrl._handle_play_media.assert_not_awaited()

    async def test_invalid_provider_request_does_not_dispatch(self):
        ctrl=NS(_check_player_permission=Mock(),get=Mock(return_value=True),_handle_play_media=AsyncMock(),
                strict_provider_capabilities=Mock(return_value={"ready":True}),
                mass=NS(music=NS(providers=[NS(domain="spotify",available=True)])))
        for provider in ("Spotify","", "tidal"):
            with self.assertRaises((Invalid,NotFound)):
                await self.play(ctrl,"a","spotify://track/1",option="replace",required_provider=provider)
        ctrl._handle_play_media.assert_not_awaited()

    async def test_ordinary_command_preserves_default(self):
        ctrl=NS(_check_player_permission=Mock(),get=Mock(return_value=True),_handle_play_media=AsyncMock())
        await self.play(ctrl,"a","spotify://track/1",option="replace")
        ctrl._handle_play_media.assert_awaited_once_with("a","spotify://track/1","replace",False,None,None,False,None,required_provider=None)

    async def test_valid_direct_command_passes_requirement(self):
        ctrl=NS(_check_player_permission=Mock(),get=Mock(return_value=True),_handle_play_media=AsyncMock(),
                strict_provider_capabilities=Mock(return_value={"ready":True}),
                mass=NS(music=NS(providers=[NS(domain="spotify",available=True)])))
        await self.play(ctrl,"a","spotify://track/1",option="replace",required_provider="spotify")
        self.assertEqual(ctrl._handle_play_media.call_args.kwargs["required_provider"],"spotify")

    def audio_fixture(self, required):
        spotify=NS(domain="spotify",instance_id="sp")
        tidal=NS(domain="tidal",instance_id="td")
        mappings=[(NS(provider_domain="spotify"),spotify),(NS(provider_domain="tidal"),tidal),
                  (NS(provider_domain="spotify"),tidal)]
        ctrl=NS(mass=NS(get_provider=Mock(side_effect=lambda pid,**kw: {"sp":spotify,"td":tidal}.get(pid)),
                       player_queues=NS(queue_data_or_none=Mock(return_value=None))),
                logger=Mock(),_get_streamdetail_candidates=Mock(return_value=mappings),
                _request_streamdetails=AsyncMock(return_value=None))
        item=NS(extra_attributes={patch.KEY:required} if required is not None else {},
                streamdetails=None,media_item=NS(provider_mappings=[],media_type="track"),name="Hello",
                uri="spotify://track/1",queue_id="a",queue_item_id="item")
        return ctrl,item,mappings

    async def test_only_required_domain_reaches_stream_request(self):
        ctrl,item,mappings=self.audio_fixture("spotify")
        with self.assertRaises(NotFound):
            await self.resolve(ctrl,item,0,False,False,None)
        self.assertEqual(ctrl._request_streamdetails.call_args.args[0],[mappings[0]])

    async def test_exact_instance_rejects_sibling_account_and_mapping(self):
        ctrl,item,_=self.audio_fixture("spotify")
        item.extra_attributes[patch.INSTANCE_KEY]="sp"
        primary=NS(domain="spotify",instance_id="sp")
        sibling=NS(domain="spotify",instance_id="sp2")
        own=NS(provider_domain="spotify",provider_instance="sp")
        other=NS(provider_domain="spotify",provider_instance="sp2")
        ctrl._get_streamdetail_candidates.return_value=[(own,primary),(own,sibling),(other,primary)]
        with self.assertRaises(NotFound):
            await self.resolve(ctrl,item,0,False,False,None)
        self.assertEqual(ctrl._request_streamdetails.call_args.args[0],[(own,primary)])

    async def test_unrestricted_keeps_all_candidates(self):
        ctrl,item,mappings=self.audio_fixture(None)
        with self.assertRaises(NotFound):
            await self.resolve(ctrl,item,0,False,False,None)
        self.assertEqual(ctrl._request_streamdetails.call_args.args[0],mappings)

    async def test_cached_wrong_provider_rejected(self):
        ctrl,item,_=self.audio_fixture("spotify")
        item.streamdetails=NS(provider="td")
        with self.assertRaises(NotFound):
            await self.resolve(ctrl,item,0,False,False,None)
        ctrl._request_streamdetails.assert_not_awaited()

    async def test_resolved_wrong_provider_rejected(self):
        ctrl,item,_=self.audio_fixture("spotify")
        ctrl._request_streamdetails.return_value=NS(provider="td")
        with self.assertRaises(NotFound):
            await self.resolve(ctrl,item,0,False,False,None)

    async def test_alternative_discovery_disabled(self):
        ctrl,item,_=self.audio_fixture("spotify")
        self.assertEqual(await self.discover(ctrl,item,{"sp"},10),set())

    def test_item_marker_before_queue_mutation(self):
        src=self.changes[patch.LOADER][1]
        marker='queue_item.extra_attributes["alexa_required_provider_domain"]'
        self.assertLess(src.index(marker),src.index("# the request resolved in time, so the queue plays for this user from here on"))
        self.assertIn("queue_items: list[QueueItem] = strict_items if strict_items is not None",src)
