"""V05/V06 qualification, remote playback and podcast traversal regression tests."""
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from voice_qualifiers import parse_query, exact_target
from skill import ma_search
from music_assistant_models.enums import MediaType

class QualifierTests(unittest.TestCase):
    def test_german_qualified(self):
        q = parse_query("Hello von Adele über Spotify im Badezimmer")
        self.assertEqual((q.title,q.creator,q.provider,q.room,q.qualified),
                         ("Hello","Adele","Spotify","Badezimmer",True))
    def test_english_qualified(self):
        q = parse_query("Hello by Adele via Spotify in room Bathroom", False)
        self.assertEqual((q.title,q.creator,q.provider,q.room),
                         ("Hello","Adele","Spotify","Bathroom"))
    def test_duplicate_qualifier_rejected(self):
        self.assertIsNone(parse_query("Hello von Adele von Lionel Richie"))
    def test_parent_podcast(self):
        q = parse_query("Jahresrückblick aus dem Podcast Lage der Nation")
        self.assertEqual((q.title,q.podcast),("Jahresrückblick","Lage der Nation"))
    def test_exact_paired_target_only(self):
        states = [{"player_id":"a","name":"Badezimmer"},
                  {"player_id":"b","name":"Bad"}, {"player_id":"c","name":"Badezimmer"}]
        self.assertEqual(exact_target(states,"Badezimmer",("a","b")),("ok","a"))
        self.assertEqual(exact_target(states,"Badezimmer",("a","c")),("ambiguous",None))
        self.assertEqual(exact_target(states,"Bade",("a","b")),("not_found",None))
        self.assertEqual(exact_target(states,"Badezimmer",("b",)),("not_found",None))
        states[0]["available"] = False
        self.assertEqual(exact_target(states,"Badezimmer",("a",)),("unavailable",None))

def item(id, name, provider="sp", **kw):
    return NS(item_id=id, uri=f"{provider}://media/{id}", name=name, provider=provider, **kw)

class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.states = [{"player_id":"a","name":"Studio"},{"player_id":"b","name":"Badezimmer"}]
        self.client = NS(providers=[NS(instance_id="sp",domain="spotify"),NS(instance_id="td",domain="tidal")],
                         send_command=AsyncMock(return_value=self.states),
                         music=NS(search=AsyncMock(return_value=NS(tracks=[
                             item("1","Hello",artists=[NS(name="Adele")]),
                             item("2","Hello",artists=[NS(name="Lionel Richie")]),
                             item("3","Hello","td",artists=[NS(name="Adele")])]))))
    async def test_exact_creator_provider_room(self):
        r = await ma_search._search(self.client,"a","Hello","track","Spotify","Adele","Badezimmer",("a","b"))
        self.assertEqual((r.status,r.target,r.physical_player,r.target_name),("ok","b","b","Badezimmer"))
        self.assertEqual([x.uri for x in r.candidates],["sp://media/1"])
    async def test_provider_not_installed_never_searches(self):
        r = await ma_search._search(self.client,"a","Hello","track","deezer")
        self.assertEqual(r.status,"provider_unavailable")
        self.client.music.search.assert_not_awaited()
    async def test_grouped_room_not_redirected(self):
        self.states[1]["active_group"] = "a"
        r = await ma_search._search(self.client,"a","Hello","track",room="Badezimmer",allowed=("a","b"))
        self.assertEqual(r.status,"room_grouped")
        self.client.music.search.assert_not_awaited()
    async def test_unknown_room_not_redirected(self):
        r = await ma_search._search(self.client,"a","Hello","track",room="Küche",allowed=("a","b"))
        self.assertEqual(r.status,"room_not_found")
        self.client.music.search.assert_not_awaited()
    async def test_episode_traversal(self):
        self.client.music.search.return_value = NS(podcasts=[item("p","Lage der Nation")])
        self.client.music.get_podcast_episodes = AsyncMock(return_value=[item("e","Jahresrückblick"),item("f","Andere Folge")])
        r = await ma_search._search(self.client,"a","Jahresrückblick","podcast_episode",podcast="Lage der Nation")
        self.assertEqual(r.status,"ok")
        self.assertEqual([x.uri for x in r.candidates],["sp://media/e"])
        self.client.music.search.assert_awaited_once_with("Lage der Nation",media_types=[MediaType.PODCAST],limit=25)
        self.client.music.get_podcast_episodes.assert_awaited_once_with("p","sp")
    async def test_ambiguous_podcast_never_traversed(self):
        self.client.music.search.return_value = NS(podcasts=[item("p","Lage der Nation"),item("p2","Lage der Nation","td")])
        self.client.music.get_podcast_episodes = AsyncMock()
        r = await ma_search._search(self.client,"a","Jahresrückblick","podcast_episode",podcast="Lage der Nation")
        self.assertEqual(r.status,"podcast_ambiguous")
        self.client.music.get_podcast_episodes.assert_not_awaited()
