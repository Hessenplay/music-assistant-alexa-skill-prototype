"""V09 overlap and explicit active-group acceptance tests."""
import pathlib
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"app"))
from voice_playback_claims import PlaybackClaims
from voice_qualifiers import parse_query, resolve_named_scope
from voice_selection import Candidate
from skill import ma_search

A=Candidate("spotify://track/a","track","Hello","Adele","spotify")
STATES=[{"player_id":"a","name":"Bad","active_group":"g"},
        {"player_id":"b","name":"Studio","active_group":"g"},
        {"player_id":"g","name":"Haus"},
        {"player_id":"c","name":"Küche"}]

class ScopeTests(unittest.TestCase):
    def test_group_grammar(self):
        q=parse_query("Hello in der Gruppe Haus")
        self.assertEqual((q.title,q.group,q.room),("Hello","Haus",None))
        self.assertEqual(parse_query("Hello in group House",False).group,"House")
        self.assertIsNone(parse_query("Hello im Bad in der Gruppe Haus"))

    def test_live_group_never_uses_static_members(self):
        self.assertEqual(resolve_named_scope(STATES,"Haus",("a","b","c"),True),("ok","a"))
        self.assertEqual(resolve_named_scope(STATES,"Haus",("a","c"),True),("not_found",None))
        self.assertEqual(resolve_named_scope(STATES,"Haus",("a","b"),False),("not_found",None))

    def test_alias_exact_and_collision(self):
        self.assertEqual(resolve_named_scope(STATES,"Badezimmer",("a","b"),aliases={"Badezimmer":"a"}),("ok","a"))
        self.assertEqual(resolve_named_scope(STATES,"Etage",("a","b"),True,{"Etage":"g"}),("ok","a"))
        self.assertEqual(resolve_named_scope(STATES,"Bad",("a","b"),aliases={"Bad":"b"}),("ambiguous",None))
        self.assertEqual(resolve_named_scope(STATES,"Bade",("a","b"),aliases={"Badezimmer":"a"}),("not_found",None))

    def test_alias_validation(self):
        for raw in ('[]','{"Bad":"a","bad":"b"}','{"Bad":42}','{broken'):
            with patch.object(ma_search,"get_env_secret",return_value=raw):
                self.assertIsNone(ma_search.target_aliases())
        with patch.object(ma_search,"get_env_secret",return_value='{"Bad":"a"}'):
            self.assertEqual(ma_search.target_aliases(),{"Bad":"a"})

class ClaimTests(unittest.TestCase):
    def test_atomic_overlapping_admission(self):
        guard=PlaybackClaims()
        with ThreadPoolExecutor(max_workers=8) as pool:
            leases=list(pool.map(lambda _: guard.claim("g",("a","b","g")),range(32)))
        self.assertEqual(sum(x is not None for x in leases),1)
        self.assertIsNone(guard.claim("a",("a",)))
        self.assertIsNotNone(guard.claim("c",("c",)))

    def test_uncertain_cooldown_and_normal_release(self):
        now=[0]
        guard=PlaybackClaims(clock=lambda: now[0],cooldown=15)
        lease=guard.claim("g",("a","b","g"))
        guard.finish(lease,uncertain=True)
        self.assertIsNone(guard.claim("b",("b",)))
        now[0]=15
        lease=guard.claim("b",("b",))
        self.assertIsNotNone(lease)
        guard.finish(lease)
        self.assertIsNotNone(guard.claim("b",("b",)))

    def test_required_provider_never_dispatches_unverified_ma(self):
        item=NS(uri=A.uri,name=A.title,provider="sp",artists=[NS(name="Adele")])
        candidate=ma_search._candidate(item,"track",{"sp":"spotify"},"Spotify")
        self.assertEqual(candidate.required_provider,"Spotify")
        with patch.object(ma_search,"get_env_secret",return_value="test"), patch.object(ma_search,"claims",PlaybackClaims()), patch.object(ma_search,"_run_play",new=AsyncMock(return_value="provider_lock_unsupported")) as run:
            self.assertEqual(ma_search.play_selected("a","a",("a",),candidate),"provider_lock_unsupported")
            run.assert_awaited_once()

    def test_busy_never_calls_server(self):
        guard=PlaybackClaims()
        guard.claim("g",("a","b","g"))
        with patch.object(ma_search,"claims",guard), patch.object(ma_search,"get_env_secret",return_value="test"), patch.object(ma_search,"_run_play",new=AsyncMock()) as run:
            self.assertEqual(ma_search.play_selected("a","a",("a",),A),"busy")
            run.assert_not_awaited()

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_internal_dispatch_also_blocks_required_provider(self):
        from dataclasses import replace
        client=NS(send_command=AsyncMock())
        self.assertEqual(await ma_search._play_selected(client,"a","a",("a",),replace(A,required_provider="spotify")),"provider_lock_unsupported")
        client.send_command.assert_awaited_once_with(ma_search.STRICT_CAPABILITIES)

    async def test_named_group_search(self):
        item=NS(uri=A.uri,name=A.title,provider="sp",artists=[NS(name="Adele")])
        client=NS(providers=[NS(instance_id="sp",domain="spotify")],
            send_command=AsyncMock(return_value=STATES),music=NS(search=AsyncMock(return_value=NS(tracks=[item]))))
        with patch.object(ma_search,"target_aliases",return_value={}):
            r=await ma_search._search(client,"c","Hello","track",allowed=("a","b","c"),group="Haus")
        self.assertEqual((r.status,r.target,r.members,r.physical_player,r.target_name),
                         ("ok","g",("a","b","g"),"a","Haus"))
