import pathlib
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
from voice_selection import Candidate, Dialogues, select

A = Candidate("spotify://track/a", "track", "Hello", "Adele", "Spotify")
B = Candidate("spotify://track/b", "track", "Hello", "Lionel Richie", "Spotify")
C = Candidate("radio://station/c", "radio", "Hello", "", "TuneIn")

class SelectionTests(unittest.TestCase):
    def test_equal_titles_require_choice(self):
        result = select("hello", [B, A])
        self.assertEqual(result.status, "choose")
        self.assertEqual(result.candidates, (A, B))

    def test_order_independent_and_exact_deduplication(self):
        self.assertEqual(select("hello", [A, B, A]), select("hello", [B, A]))

    def test_explicit_creator_and_type(self):
        self.assertEqual(select(" HELLO ", [A, B, C], "track", "spotify", "adele").candidates, (A,))
        self.assertEqual(select("Hello", [C, A], "radio").status, "exact")

    def test_no_fuzzy_auto_play(self):
        self.assertEqual(select("Hell", [A]).status, "choose")
        self.assertEqual(select("Hello", [A], provider="Tidal").status, "not_found")

    def test_invalid_and_inconsistent(self):
        self.assertEqual(select("", [A]).status, "invalid")
        self.assertEqual(select("Hello", [A, Candidate(A.uri, "track", "Different")]).status, "inconsistent")

    def test_many_require_refinement(self):
        self.assertEqual(select("Hello", [Candidate(str(i), "track", "Hello", str(i)) for i in range(6)]).status, "refine")

    def test_cross_media_type_ambiguity(self):
        self.assertEqual(select("Hello", [A, C]).status, "choose")


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.d = Dialogues(clock=lambda: self.now)
        self.d.open("bad", "session-a", "target-a", (A, B))
        self.d.open("studio", "session-b", "target-b", (B, A))

    def test_device_session_and_target_isolation(self):
        self.assertIsNone(self.d.choose("bad", "session-b", "target-a", 1))
        self.assertIsNone(self.d.choose("bad", "session-a", "target-b", 1))
        self.assertEqual(self.d.choose("bad", "session-a", "target-a", 2), B)
        self.assertEqual(self.d.choose("studio", "session-b", "target-b", 2), A)

    def test_invalid_number_preserves_dialogue(self):
        for number in [0, 3, True, "1"]:
            self.assertIsNone(self.d.choose("bad", "session-a", "target-a", number))
        self.assertEqual(self.d.choose("bad", "session-a", "target-a", 1), A)
        self.assertIsNone(self.d.choose("bad", "session-a", "target-a", 1))

    def test_expiry_and_cancel(self):
        self.assertFalse(self.d.cancel("bad", "session-b"))
        self.assertTrue(self.d.cancel("bad", "session-a"))
        self.now = 91
        self.assertIsNone(self.d.choose("studio", "session-b", "target-b", 1))

    def test_parallel_claim_is_one_shot(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(lambda _: self.d.choose("bad", "session-a", "target-a", 1), range(32)))
        self.assertEqual(result.count(A), 1)

    def test_capacity_fails_closed(self):
        d = Dialogues(capacity=1)
        self.assertTrue(d.open("a", "s", "t", (A,)))
        self.assertFalse(d.open("b", "s", "t", (B,)))
        self.assertTrue(d.open("a", "s2", "t", (B,)))
        self.assertIsNone(d.choose("a", "s", "t", 1))
