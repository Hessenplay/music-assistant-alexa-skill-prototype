"""End-to-end orchestration tests with mocked MA, actual ASK response builder."""
import os
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
from ask_sdk_core.response_helper import ResponseFactory
from skill import lambda_function as skill
from music_assistant_models.enums import QueueOption
from skill import voice_handlers as vh, ma_search
from voice_selection import Candidate, Dialogues
from transport_guard import RequestClaims

A = Candidate("spotify://track/1", "track", "Hello", "Adele", "spotify")
B = Candidate("spotify://track/2", "track", "Hello", "Lionel Richie", "spotify")
C = Candidate("spotify://track/3", "track", "Hello", "Adele", "spotify", "Live")

def request(intent, value="", rid="r1", device="echo", session="s1"):
    slots = {"number" if intent == "ChooseMediaIntent" else "query": NS(value=value)}
    return NS(request_envelope=NS(
        request=NS(intent=NS(name=intent, slots=slots), request_id=rid, locale="de-DE"),
        context=NS(system=NS(device=NS(device_id=device))),
        session=NS(session_id=session)), response_builder=ResponseFactory())

class HandlerTests(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(vh, "dialogues", Dialogues()), patch.object(vh, "request_claims", RequestClaims())):
            p.start()
            self.addCleanup(p.stop)
        self.mapping = patch.object(vh.device_mapping, "get_physical_player_for_device", side_effect=lambda d: {"echo":"Bad","echo2":"Studio"}.get(d))
        self.mapping.start()
        self.addCleanup(self.mapping.stop)
        self.search = patch.object(ma_search, "search_media", return_value=ma_search.SearchResponse("ok", (A,B), "Bad", ("Bad",)))
        self.lookup = self.search.start()
        self.addCleanup(self.search.stop)
        self.play = patch.object(ma_search, "play_selected", return_value="accepted")
        self.dispatch = self.play.start()
        self.addCleanup(self.play.stop)
        self.handler = vh.VoiceSearchHandler()

    def test_ambiguity_does_not_play_until_number(self):
        response = self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.assertFalse(response.should_end_session)
        self.assertIn("Adele", response.output_speech.ssml)
        self.dispatch.assert_not_called()
        response = self.handler.handle(request("ChooseMediaIntent", "2", "r2"))
        self.assertTrue(response.should_end_session)
        self.dispatch.assert_called_once_with("Bad", "Bad", ("Bad",), B)
        self.handler.handle(request("ChooseMediaIntent", "2", "r3"))
        self.assertEqual(self.dispatch.call_count, 1)

    def test_exact_explicit_play_individual(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Bad", ("Bad",))
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.dispatch.assert_called_once_with("Bad", "Bad", ("Bad",), A)

    def test_exact_generic_search_requires_confirmation(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Bad", ("Bad",))
        self.assertFalse(self.handler.handle(request("SearchMediaIntent", "Hello")).should_end_session)
        self.dispatch.assert_not_called()

    def test_exact_group_requires_confirmation(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Group", ("Bad","Group"))
        self.assertFalse(self.handler.handle(request("SearchTrackIntent", "Hello")).should_end_session)
        self.dispatch.assert_not_called()

    def test_invalid_number_reprompts_and_session_isolation(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.assertFalse(self.handler.handle(request("ChooseMediaIntent", "9", "r2")).should_end_session)
        self.handler.handle(request("ChooseMediaIntent", "1", "r3", session="s2"))
        self.handler.handle(request("ChooseMediaIntent", "1", "r4", device="echo2"))
        self.dispatch.assert_not_called()
        self.handler.handle(request("ChooseMediaIntent", "1", "r5"))
        self.dispatch.assert_called_once_with("Bad", "Bad", ("Bad",), A)

    def test_cancel_does_not_play(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.handler.handle(request("CancelMediaSearchIntent", rid="r2"))
        self.handler.handle(request("ChooseMediaIntent", "1", "r3"))
        self.dispatch.assert_not_called()

    def test_builtin_cancel_replay_never_stops_music(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        handler = skill.CancelOrStopIntentHandler()
        with patch.object(skill, "is_intent_name", return_value=lambda h: True), \
             patch.object(skill, "_sync_to_ma_unless_echo") as sync:
            handler.handle(request("AMAZON.CancelIntent", rid="r2"))
            handler.handle(request("AMAZON.CancelIntent", rid="r2"))
            sync.assert_not_called()
        self.handler.handle(request("ChooseMediaIntent", "1", "r3"))
        self.dispatch.assert_not_called()

    def test_duplicate_request_no_second_dispatch(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Bad", ("Bad",))
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.dispatch.assert_called_once()

    def test_changed_device_mapping_rejected(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        with patch.object(vh.device_mapping, "get_physical_player_for_device", return_value="Other"):
            self.handler.handle(request("ChooseMediaIntent", "1", "r2"))
        self.dispatch.assert_not_called()

    def test_versions_disambiguated_and_ssml_escaped(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,C), "Bad", ("Bad",))
        response = self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.assertIn("Live", response.output_speech.ssml)
        self.assertIn("&lt;", vh.say(request("SearchMediaIntent"), "<test>", "<test>").output_speech.ssml)

    def test_qualified_remote_requires_confirmation(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Studio", ("Studio",), "Studio", "Schlafzimmer")
        with patch.object(vh.device_mapping, "load_mapping", return_value={"echo":"Bad","echo2":"Studio"}):
            response = self.handler.handle(request("SearchTrackIntent", "Hello von Adele über Spotify im Schlafzimmer"))
            self.assertFalse(response.should_end_session)
            self.assertIn("Schlafzimmer", response.output_speech.ssml)
            self.dispatch.assert_not_called()
            self.lookup.assert_called_once_with("Bad","Hello","track",provider="Spotify",creator="Adele",
                room="Schlafzimmer",allowed=("Bad","Studio"),podcast=None)
            self.handler.handle(request("ChooseMediaIntent","1","r2"))
        self.dispatch.assert_called_once_with("Studio","Studio",("Studio",),A)

    def test_remote_unpaired_before_choice_rejected(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,), "Studio", ("Studio",), "Studio", "Schlafzimmer")
        with patch.object(vh.device_mapping, "load_mapping", return_value={"echo":"Bad","echo2":"Studio"}):
            self.handler.handle(request("SearchTrackIntent", "Hello im Schlafzimmer"))
        with patch.object(vh.device_mapping, "load_mapping", return_value={"echo":"Bad"}):
            self.handler.handle(request("ChooseMediaIntent","1","r2"))
        self.dispatch.assert_not_called()

    def test_generic_search_preserves_reserved_words_in_title(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (), "Bad", ("Bad",))
        self.handler.handle(request("SearchMediaIntent", "Tanz im Regen"))
        self.lookup.assert_called_once_with("Bad","Tanz im Regen",None)

    def test_repeat_and_reject_do_not_mutate_queue(self):
        first = self.handler.handle(request("SearchTrackIntent", "Hello"))
        repeated = self.handler.handle(request("RepeatMediaChoicesIntent", rid="r2"))
        self.assertEqual(first.output_speech.ssml, repeated.output_speech.ssml)
        self.handler.handle(request("RejectMediaChoicesIntent", rid="r3"))
        self.handler.handle(request("ChooseMediaIntent","1","r4"))
        self.dispatch.assert_not_called()

    def test_named_creator_consumed_once(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.handler.handle(request("ChooseCreatorIntent","Adele","r2"))
        self.handler.handle(request("ChooseCreatorIntent","Adele","r3"))
        self.dispatch.assert_called_once_with("Bad","Bad",("Bad",),A)

    def test_ambiguous_named_creator_keeps_choices(self):
        self.lookup.return_value = ma_search.SearchResponse("ok", (A,C), "Bad", ("Bad",))
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        r = self.handler.handle(request("ChooseCreatorIntent","Adele","r2"))
        self.assertFalse(r.should_end_session)
        self.dispatch.assert_not_called()
        self.handler.handle(request("ChooseLiveVersionIntent",rid="r3"))
        self.dispatch.assert_called_once_with("Bad","Bad",("Bad",),C)

    def test_provider_refinement_keeps_target_and_requires_confirmation(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        tidal = Candidate("tidal://track/4","track","Hello","Adele","tidal")
        self.lookup.return_value = ma_search.SearchResponse("ok",(tidal,),"Bad",("Bad",))
        r = self.handler.handle(request("RefineProviderIntent","Tidal","r2"))
        self.assertFalse(r.should_end_session)
        self.dispatch.assert_not_called()
        self.lookup.assert_called_with("Bad","Hello","track",provider="Tidal",creator=None,
                                       room=None,allowed=(),podcast=None)
        self.handler.handle(request("ChooseMediaIntent","1","r3"))
        self.dispatch.assert_called_once_with("Bad","Bad",("Bad",),tidal)

    def test_provider_refinement_rejects_changed_group(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.lookup.return_value = ma_search.SearchResponse("ok",(A,),"Group",("Bad","Group"))
        self.handler.handle(request("RefineProviderIntent","Spotify","r2"))
        self.handler.handle(request("ChooseMediaIntent","1","r3"))
        self.dispatch.assert_not_called()

    def test_failed_refinement_invalidates_previous_choices(self):
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.lookup.return_value = ma_search.SearchResponse("provider_unavailable")
        self.handler.handle(request("RefineProviderIntent","Tidal","r2"))
        self.handler.handle(request("ChooseMediaIntent","1","r3"))
        self.dispatch.assert_not_called()

    def test_search_timeout_does_not_dispatch(self):
        self.lookup.return_value = ma_search.SearchResponse("timeout")
        r = self.handler.handle(request("SearchTrackIntent","Hello"))
        self.assertIn("zu lange",r.output_speech.ssml)
        self.dispatch.assert_not_called()

    def test_strict_provider_reports_unavailable_without_selection(self):
        from dataclasses import replace
        self.lookup.return_value = ma_search.SearchResponse("ok",(replace(A,required_provider="Spotify"),),"Bad",("Bad",))
        response=self.handler.handle(request("SearchTrackIntent","Hello über Spotify"))
        self.assertTrue(response.should_end_session)
        self.assertIn("verbindlich",response.output_speech.ssml)
        self.handler.handle(request("ChooseMediaIntent","1","r2"))
        self.dispatch.assert_not_called()

    def test_named_group_confirmation(self):
        self.lookup.return_value=ma_search.SearchResponse("ok",(A,),"Group",("Bad","Group","Studio"),"Studio","Haus")
        with patch.object(vh.device_mapping,"load_mapping",return_value={"echo":"Bad","echo2":"Studio"}):
            r=self.handler.handle(request("SearchTrackIntent","Hello in der Gruppe Haus"))
            self.assertFalse(r.should_end_session)
            self.assertIn("Haus",r.output_speech.ssml)
            self.dispatch.assert_not_called()
            self.handler.handle(request("ChooseMediaIntent","1","r2"))
        self.dispatch.assert_called_once_with("Studio","Group",("Bad","Group","Studio"),A)

    def test_truncated_result_never_dispatches(self):
        self.lookup.return_value = ma_search.SearchResponse("refine", (A,), "Bad", ("Bad",))
        self.handler.handle(request("SearchTrackIntent", "Hello"))
        self.dispatch.assert_not_called()

class PlaybackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = NS(send_command=AsyncMock(return_value=[
            {"player_id":"Bad","active_group":"Group"},{"player_id":"Group"},{"player_id":"Studio"}]),
            player_queues=NS(get_active_queue=AsyncMock(return_value=NS(queue_id="Group")),
                             play_media=AsyncMock()))

    async def test_exact_uri_once(self):
        self.assertEqual(await ma_search._play_selected(self.client,"Bad","Group",("Bad","Group"),A),"accepted")
        self.client.player_queues.play_media.assert_awaited_once_with("Group",A.uri,option=QueueOption.REPLACE,radio_mode=False)

    async def test_changed_membership_rejected(self):
        self.client.send_command.return_value.append({"player_id":"Kitchen","active_group":"Group"})
        self.assertEqual(await ma_search._play_selected(self.client,"Bad","Group",("Bad","Group"),A),"target_changed")
        self.client.player_queues.play_media.assert_not_awaited()

    async def test_changed_queue_rejected(self):
        self.client.player_queues.get_active_queue.return_value = NS(queue_id="Studio")
        self.assertEqual(await ma_search._play_selected(self.client,"Bad","Group",("Bad","Group"),A),"target_changed")
        self.client.player_queues.play_media.assert_not_awaited()
