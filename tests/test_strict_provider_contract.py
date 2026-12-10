"""SP06: strict capability and command boundary regression coverage."""
import pathlib
import sys
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"app"))
from skill import ma_search as m
from voice_selection import Candidate
from music_assistant_models.errors import MusicAssistantError

CAP={"contract":1,"ready":True,"mode":"provider_domain_and_instance",
     "command":m.STRICT_COMMAND,"media_types":["track","album"]}
A=Candidate("spotify_test://track/a","track","Hello","Adele","spotify",required_provider="Spotify")

class ContractTests(unittest.IsolatedAsyncioTestCase):
    def client(self,cap=CAP):
        async def send(command,**kwargs):
            if command==m.STRICT_CAPABILITIES:
                return cap
            if command=="players/all":
                return [{"player_id":"a"}]
            if command==m.STRICT_COMMAND:
                return None
            raise AssertionError(command)
        return NS(send_command=AsyncMock(side_effect=send),
                  player_queues=NS(get_active_queue=AsyncMock(return_value=NS(queue_id="a")),
                                   play_media=AsyncMock()))

    def test_strict_contract_rejects_bad_shapes(self):
        for cap in (None, [], {}, dict(CAP,ready=False),dict(CAP,ready=1),
                    dict(CAP,contract=True),dict(CAP,contract=2),
                    dict(CAP,mode="provider_domain"),dict(CAP,command="player_queues/play_media"),
                    dict(CAP,media_types=["artist"]),dict(CAP,media_types="track")):
            self.assertEqual(m.validate_strict_capability(cap),())
        self.assertEqual(m.validate_strict_capability(CAP),("album","track"))

    async def test_old_server_rejects_without_mutation(self):
        c=self.client()
        c.send_command.side_effect=MusicAssistantError("Unknown command")
        flag=[False]
        self.assertEqual(await m._play_selected(c,"a","a",("a",),A,flag),"provider_lock_unsupported")
        self.assertFalse(flag[0])
        c.player_queues.play_media.assert_not_awaited()

    async def test_experimental_server_rejects_without_mutation(self):
        c=self.client(dict(CAP,ready=False))
        self.assertEqual(await m._play_selected(c,"a","a",("a",),A),"provider_lock_unsupported")
        c.send_command.assert_awaited_once_with(m.STRICT_CAPABILITIES)

    async def test_ready_server_uses_only_new_command(self):
        c=self.client()
        flag=[False]
        self.assertEqual(await m._play_selected(c,"a","a",("a",),A,flag),"accepted")
        self.assertTrue(flag[0])
        c.send_command.assert_awaited_with(m.STRICT_COMMAND,queue_id="a",media=A.uri,
                                          required_provider="spotify",contract=1)
        c.player_queues.play_media.assert_not_awaited()

    async def test_ready_but_media_type_not_supported(self):
        c=self.client()
        self.assertEqual(await m._play_selected(c,"a","a",("a",),replace(A,media_type="artist")),
                         "provider_lock_unsupported")
        c.send_command.assert_awaited_once_with(m.STRICT_CAPABILITIES)

    async def test_changed_scope_never_dispatches(self):
        c=self.client()
        self.assertEqual(await m._play_selected(c,"a","b",("a","b"),A),"target_changed")
        self.assertEqual(c.send_command.await_count,2)
        c.player_queues.play_media.assert_not_awaited()

    async def test_failed_strict_command_never_falls_back(self):
        c=self.client()
        async def send(command,**kwargs):
            if command==m.STRICT_CAPABILITIES: return CAP
            if command=="players/all": return [{"player_id":"a"}]
            raise MusicAssistantError("Rejected")
        c.send_command.side_effect=send
        flag=[False]
        with self.assertRaises(MusicAssistantError):
            await m._play_selected(c,"a","a",("a",),A,flag)
        self.assertTrue(flag[0])
        self.assertEqual(c.send_command.await_count,3)
        c.player_queues.play_media.assert_not_awaited()

    def test_domain_uri_retains_known_provider_instance(self):
        item=NS(uri="spotify://track/a",name="Hello",provider="spotify_test")
        strict=m._candidate(item,"track",{"spotify_test":"spotify"},"Spotify")
        normal=m._candidate(item,"track",{"spotify_test":"spotify"},None)
        self.assertEqual(strict.uri,"spotify_test://track/a")
        self.assertEqual(normal.uri,"spotify://track/a")

    def test_search_selection_requires_advertised_type(self):
        self.assertFalse(m.strict_selection_supported(m.SearchResponse("ok",(A,)),(A,)))
        self.assertTrue(m.strict_selection_supported(m.SearchResponse("ok",(A,),strict_media_types=("track",)),(A,)))
