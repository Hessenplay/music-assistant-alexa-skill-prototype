"""Pinned API contract and isolated interaction model regression tests."""
import json
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from music_assistant_models.media_items import SearchResults
from music_assistant_models.enums import MediaType
from skill import ma_search

def item(uri="spotify://track/123", name="Hello", provider="spotify_instance", **kwargs):
    return NS(uri=uri, name=name, provider=provider, artists=[NS(name="Adele")], **kwargs)

class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = NS(
            providers=[NS(instance_id="spotify_instance", domain="spotify")],
            send_command=AsyncMock(return_value=[
                {"player_id": "Bad", "active_group": "Group"},
                {"player_id": "Group"}, {"player_id": "Studio"}]),
            music=NS(search=AsyncMock(return_value=NS(tracks=[item()]))))
    
    async def test_typed_search_targets_active_group_without_mutation(self):
        result = await ma_search._search(self.client, "Bad", "Hello", "track", "spotify")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.target, "Group")
        self.assertEqual(result.candidates[0].creator, "Adele")
        self.client.music.search.assert_awaited_once_with("Hello", media_types=[MediaType.TRACK], limit=25)

    async def test_explicit_provider_does_not_substitute_library(self):
        self.client.music.search.return_value = NS(tracks=[item(provider="library")])
        result = await ma_search._search(self.client, "Bad", "Hello", "track", "spotify")
        self.assertEqual(result.candidates, ())

    async def test_truncation_requires_refinement(self):
        self.client.music.search.return_value = NS(tracks=[item(uri=str(i)) for i in range(25)])
        self.assertEqual((await ma_search._search(self.client, "Bad", "Hello", "track")).status, "refine")

    async def test_missing_target_never_searches(self):
        self.assertEqual((await ma_search._search(self.client, "Missing", "Hello", "track")).status, "target_unavailable")
        self.client.music.search.assert_not_awaited()

    async def test_unavailable_and_unplayable_results_filtered(self):
        self.client.music.search.return_value = NS(tracks=[item(available=False), item(is_playable=False)])
        self.assertEqual((await ma_search._search(self.client, "Bad", "Hello", "track")).candidates, ())

    async def test_episode_is_not_global_search(self):
        self.assertEqual((await ma_search._search(self.client, "Bad", "Hello", "podcast_episode")).status, "unsupported")
        self.client.music.search.assert_not_awaited()

    async def test_actual_pinned_search_results_support_all_global_fields(self):
        self.client.music.search.return_value = SearchResults()
        result = await ma_search._search(self.client, "Bad", "Hello")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.candidates, ())
        self.assertNotIn(MediaType.PODCAST_EPISODE, self.client.music.search.call_args.kwargs["media_types"])

class ModelTests(unittest.TestCase):
    def test_locales_preserve_playback_and_have_single_query_slot(self):
        for locale in ("de-DE", "en-US"):
            model = json.loads((ROOT / "app" / "models" / (locale + ".json")).read_text())
            intents = model["interactionModel"]["languageModel"]["intents"]
            by_name = {i["name"]: i for i in intents}
            self.assertEqual(len(by_name), len(intents))
            for name in ("PlayAudio", "AMAZON.ResumeIntent", "AMAZON.PauseIntent", "AMAZON.StopIntent"):
                self.assertIn(name, by_name)
            for name in ("Track", "Album", "Artist", "Playlist", "Radio", "Podcast", "Media"):
                intent = by_name["Search" + name + "Intent"]
                self.assertEqual(intent["slots"], [{"name": "query", "type": "AMAZON.SearchQuery"}])
                self.assertTrue(all(s.count("{query}") == 1 and s != "{query}" for s in intent["samples"]))
            self.assertEqual(by_name["ChooseMediaIntent"]["slots"], [{"name": "number", "type": "AMAZON.NUMBER"}])
            self.assertIn("CancelMediaSearchIntent", by_name)
