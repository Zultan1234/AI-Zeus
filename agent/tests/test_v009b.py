"""V009b: the @AIZeus extension bridge (commands no longer wait for alt-tab) + fallback to the file importer."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zeus_v012 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None


def bridge():
    m, d = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    return rt.Bridge(m, 2, dll_dir=d), m / "aizeus5", d


class TestBridgeModes(unittest.TestCase):
    # V010: the V009b "write both until the mode is known" tests were replaced by tests/test_v010.py (all channels)

    def test_old_heartbeat_without_mode_still_resyncs(self):
        b, _, _ = bridge()
        z.dispatch("AIZ5_HB 40", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertGreaterEqual(b._n, 40)
        self.assertIsNone(b.mode)

    def test_numbering_continues_across_both_folders(self):
        m, d = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (d / "c_77.sqf").write_text("x")
        b = rt.Bridge(m, 2, dll_dir=d)
        self.assertEqual(b._n, 78)


# V010: the stateful V009b extension (init/next/chunks/chunk/done) was replaced; see tests/test_v010.py


if __name__ == "__main__":
    unittest.main()
