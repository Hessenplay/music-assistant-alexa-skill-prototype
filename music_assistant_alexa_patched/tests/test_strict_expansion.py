"""SP03/SP05: test actual rendered finite container resolver and account restrictions."""
import os
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from dataclasses import dataclass

import apply_strict_provider as patch
from test_strict_provider import method, NotFound, Invalid

MT=NS(TRACK="track", RADIO="radio", PODCAST_EPISODE="podcast_episode",
      ALBUM="album", PLAYLIST="playlist", PODCAST="podcast")

@dataclass(frozen=True)
class Mapping:
    item_id: str
    provider_domain: str = "spotify"
    provider_instance: str = "sp"
    available: bool = True

def media(id,kind="track",available=True, mappings=None,position=1):
    return NS(item_id=id,media_type=kind,available=available,is_dynamic=False,
              provider_mappings={Mapping(id)} if mappings is None else mappings,
              disc_number=1,track_number=position,position=position)

class Provider:
    def __init__(self):
        self.domain="spotify"
        self.instance_id="sp"
        self.available=True
        self.get_track=AsyncMock()
        self.get_radio=AsyncMock()
        self.get_podcast_episode=AsyncMock()
        self.get_album=AsyncMock(return_value=media("album","album"))
        self.get_playlist=AsyncMock()
        self.get_podcast=AsyncMock()
        self.get_album_tracks=AsyncMock()
        self.get_playlist_tracks=AsyncMock()
        self.episodes=[]

    async def get_podcast_episodes(self,id):
        for episode in self.episodes:
            yield episode

class ExpansionTests(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.changes=patch.render(Path(os.environ["MA_STABLE_SOURCE"]))
        loader=cls.changes[patch.LOADER][1]
        cls.user=Mock(return_value=None)
        cls.parse=AsyncMock(return_value=("album","sp","album"))
        env={"MediaType":MT,"deepcopy":deepcopy,"MusicProvider":Provider,
             "parse_uri":cls.parse,"get_current_user":cls.user,
             "MediaNotFoundError":NotFound,"InvalidDataError":Invalid,
             "is_dynamic_source":lambda x:x.is_dynamic}
        cls.source=staticmethod(method(loader,"_strict_source",env))
        cls.expand=staticmethod(method(loader,"_strict_expand",env))
        cls.autoplay=staticmethod(method(loader,"_fill_autoplay_tracks",{}))

    def setUp(self):
        self.provider=Provider()
        self.ctrl=NS(mass=NS(get_provider=Mock(return_value=self.provider),
                             music=NS(providers=[self.provider],get_resume_position=AsyncMock(return_value=(False,1234)))),
                     _media_resolver=NS(_set_episode_resume_point=AsyncMock()))
        self.user.return_value=None
        self.parse.return_value=("album","sp","album")

    async def test_exact_album_uri_does_not_use_library(self):
        item,provider=await self.source(self.ctrl,"sp://album/album","spotify")
        self.assertIs(provider,self.provider)
        self.assertEqual(item.item_id,"album")
        self.provider.get_album.assert_awaited_once_with("album")

    async def test_user_provider_filter_and_no_account_substitute(self):
        self.user.return_value=NS(provider_filter=["different"])
        with self.assertRaises(NotFound):
            await self.source(self.ctrl,"sp://album/album","spotify")
        self.user.return_value=None
        self.parse.return_value=("album","other_sp","album")
        with self.assertRaises(NotFound):
            await self.source(self.ctrl,"other_sp://album/album","spotify")
        self.provider.get_album.assert_not_awaited()

    async def test_domain_only_uri_requires_unique_permitted_account(self):
        self.parse.return_value=("album","spotify","album")
        other=Provider()
        other.instance_id="sp2"
        self.ctrl.mass.music.providers.append(other)
        with self.assertRaises(Invalid):
            await self.source(self.ctrl,"spotify://album/album","spotify")
        self.provider.get_album.assert_not_awaited()
        other.get_album.assert_not_awaited()
        self.user.return_value=NS(provider_filter=["sp"])
        _,p=await self.source(self.ctrl,"spotify://album/album","spotify")
        self.assertIs(p,self.provider)

    async def test_album_order_and_original_objects_unchanged(self):
        m1=media("one",position=1,mappings={Mapping("one"),Mapping("one","tidal","td")})
        m2=media("two",position=2)
        self.provider.get_album_tracks.return_value=[m2,m1]
        result=await self.expand(self.ctrl,media("album","album"),self.provider,None,False)
        self.assertEqual([x.item_id for x in result],["one","two"])
        self.assertEqual(result[0].provider_mappings,{Mapping("one")})
        self.assertEqual(len(m1.provider_mappings),2)

    async def test_mixed_or_unavailable_batch_rejected(self):
        for bad in (media("missing",available=False),
                    media("other",mappings={Mapping("other","tidal","td")}),
                    media("sibling",mappings={Mapping("sibling","spotify","sp2")})):
            self.provider.get_album_tracks.return_value=[media("one"),bad]
            with self.assertRaises(NotFound):
                await self.expand(self.ctrl,media("album","album"),self.provider,None,False)

    async def test_playlist_pagination_preserves_duplicates_and_order(self):
        self.provider.get_playlist_tracks.side_effect=[[media("a"),media("b")],[media("a")],[]]
        r=await self.expand(self.ctrl,media("playlist","playlist"),self.provider,None,False)
        self.assertEqual([x.item_id for x in r],["a","b","a"])
        self.assertEqual(self.provider.get_playlist_tracks.await_count,3)

    async def test_podcast_resume_preserves_provider(self):
        self.provider.episodes=[media("two","podcast_episode",position=2),media("one","podcast_episode",position=1)]
        self.ctrl.mass.music.get_resume_position.side_effect=[(True,0),(False,1234)]
        r=await self.expand(self.ctrl,media("pod","podcast"),self.provider,"user",False)
        self.assertEqual([x.item_id for x in r],["two"])
        self.assertEqual(r[0].resume_position_ms,1234)

    async def test_strict_tail_prevents_autoplay(self):
        ctrl=NS(get=Mock(return_value=NS(autoplay_enabled=True)),
                _queue_data={"a":NS(items=[NS(extra_attributes={patch.KEY:"spotify"})])})
        await self.autoplay(ctrl,"a")

    def test_strict_items_skip_hydration(self):
        self.assertIn('and queue_item.extra_attributes.get("alexa_required_provider_domain") is None):',
                      self.changes[patch.LOADER][1])
