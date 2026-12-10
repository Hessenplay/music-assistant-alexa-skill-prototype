"""V07/V08 state and failure boundary regressions."""
import pathlib
import sys
import unittest
from unittest.mock import patch, AsyncMock

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"app"))
from voice_selection import Candidate, Dialogues
from skill import ma_search
from voice_playback_claims import PlaybackClaims

A=Candidate("spotify://track/1","track","Hello","Adele","spotify")
B=Candidate("tidal://track/2","track","Hello","Adele","tidal")

class DialogueTests(unittest.TestCase):
    def test_revision_does_not_extend_expiry(self):
        now=[0]
        d=Dialogues(clock=lambda: now[0],ttl=90)
        d.open("a","s","a",(A,))
        old=d.peek("a","s")
        now[0]=89
        self.assertTrue(d.revise("a","s",old,(B,)))
        self.assertFalse(d.revise("a","s",old,(A,)))
        now[0]=90
        self.assertIsNone(d.peek("a","s"))

    def test_cancel_during_search_prevents_reopening(self):
        d=Dialogues()
        d.open("a","s","a",(A,))
        old=d.peek("a","s")
        d.cancel("a","s")
        self.assertFalse(d.revise("a","s",old,(B,)))

    def test_named_exact_not_substring(self):
        d=Dialogues()
        d.open("a","s","a",(A,))
        self.assertEqual(d.consume_named("a","s","creator","Ade")[0],"not_found")
        self.assertEqual(d.consume_named("a","s","creator","ADELE")[2],A)
        self.assertEqual(d.consume_named("a","s","creator","Adele")[0],"missing")

class FailureTests(unittest.TestCase):
    def setUp(self):
        p=patch.object(ma_search,"claims",PlaybackClaims())
        p.start()
        self.addCleanup(p.stop)

    def test_search_timeout_classified(self):
        with patch.object(ma_search,"get_env_secret",return_value="test"), patch.object(ma_search,"_run",new=AsyncMock(side_effect=TimeoutError)):
            self.assertEqual(ma_search.search_media("a","Hello").status,"timeout")

    def test_pre_dispatch_timeout_not_uncertain(self):
        with patch.object(ma_search,"get_env_secret",return_value="test"), patch.object(ma_search,"_run_play",new=AsyncMock(side_effect=TimeoutError)) as run:
            self.assertEqual(ma_search.play_selected("a","a",("a",),A),"timeout")
            run.assert_awaited_once()

    def test_post_dispatch_timeout_uncertain_without_retry(self):
        async def fail(*args):
            args[-1][0]=True
            raise TimeoutError
        with patch.object(ma_search,"get_env_secret",return_value="test"), patch.object(ma_search,"_run_play",new=AsyncMock(side_effect=fail)) as run:
            self.assertEqual(ma_search.play_selected("a","a",("a",),A),"uncertain")
            run.assert_awaited_once()
