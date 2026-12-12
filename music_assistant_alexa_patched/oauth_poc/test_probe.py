import unittest
from unittest.mock import Mock
from probe import probe


class ProbeTests(unittest.TestCase):
    def test_metadata_only(self):
        client = Mock()
        client.get_library_playlists.return_value = [{"title": "private"}]
        client.get_library_songs.return_value = [{"title": "private"}]
        client.search.return_value = []
        self.assertEqual(probe(client), {
            "library_playlists": "ok",
            "library_tracks": "ok",
            "search": "ok",
            "audio_playback": "not_tested",
        })
        client.get_library_playlists.assert_called_once_with(limit=1)
        client.get_library_songs.assert_called_once_with(limit=1)
        client.search.assert_called_once_with("music", filter="songs", limit=1)
        self.assertEqual(len(client.mock_calls), 3)

    def test_redacted_failure(self):
        client = Mock()
        client.get_library_playlists.side_effect = RuntimeError("sensitive synthetic value")
        self.assertEqual(probe(client)["library_playlists"], "failed")
        self.assertNotIn("sensitive", str(probe(client)))


if __name__ == "__main__":
    unittest.main()
