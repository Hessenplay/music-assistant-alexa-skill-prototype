"""Validate diagnostic anchors against the exact upstream file."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import apply_diagnostics as patch

class DiagnosticTests(unittest.TestCase):
    def test_exact_source_and_instrumentation(self):
        source_root = Path(os.environ["MA_STABLE_SOURCE"])
        before, after = patch.render(source_root)
        self.assertEqual((source_root / patch.RELATIVE).read_bytes(), before.encode())
        self.assertEqual(after.count("Flow audio ready:"), 1)
        self.assertEqual(after.count("Flow source interrupted:"), 1)
        self.assertEqual(after.count("Flow source empty:"), 1)
        self.assertEqual(before.count("continue"), after.count("continue"))
        compile(after, str(patch.RELATIVE), "exec")
