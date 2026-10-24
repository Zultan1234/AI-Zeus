"""V009b: the @AIZeus extension bridge (commands no longer wait for alt-tab) + fallback to the file importer."""
import ctypes
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zeus_v009b as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None


def bridge():
    m, d = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    return rt.Bridge(m, 2, dll_dir=d), m / "aizeus5", d


class TestBridgeModes(unittest.TestCase):
    def test_unknown_mode_writes_both_then_only_the_one_the_mission_reads(self):
        b, mdir, ddir = bridge()
        n1 = b.send("hint 'a'", "x")
        self.assertTrue((mdir / f"c_{n1}.sqf").exists() and (ddir / f"c_{n1}.sqf").exists())
        z.dispatch("AIZ5_BRIDGE dll C:/x", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b.mode, "dll")
        n2 = b.send("hint 'b'", "x")
        self.assertTrue((ddir / f"c_{n2}.sqf").exists())
        self.assertFalse((mdir / f"c_{n2}.sqf").exists())

    def test_files_mode_cleans_the_extension_folder(self):
        b, mdir, ddir = bridge()
        b.send("hint 'a'", "x")
        z.dispatch("AIZ5_HB 5 files", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b.mode, "files")
        self.assertEqual(list(ddir.glob("c_*.sqf")), [])
        self.assertGreaterEqual(b._n, 5)                       # resync still works
        n = b.send("hint 'b'", "x")
        self.assertTrue((mdir / f"c_{n}.sqf").exists())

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


def find_extension():
    """Linux test build, or the real DLL on Windows."""
    if os.name == "nt":
        for p in [ROOT.parent / "@AIZeus" / "aizeus_x64.dll", ROOT / "aizeus_x64.dll"]:
            if p.exists():
                return ctypes.CDLL(str(p))
        return None
    so = Path(tempfile.gettempdir()) / "aizeus_test.so"
    src = ROOT.parent / "mod_aizeus" / "src" / "aizeus_ext.c"
    if not src.exists():
        src = ROOT / "mod_src" / "aizeus_ext.c"
    if not src.exists() or os.system(f"gcc -O2 -shared -fPIC -o '{so}' '{src}' 2>/dev/null") != 0:
        return None
    return ctypes.CDLL(str(so))


class TestExtensionEndToEnd(unittest.TestCase):
    """Python writes commands, the extension reads them like the mission's EachFrame loop does."""

    def test_agent_to_extension(self):
        d = tempfile.mkdtemp()
        os.environ["AIZEUS_BRIDGE_DIR"] = d
        lib = find_extension()
        if lib is None:
            self.skipTest("extension not available here")

        def call(s, size=10240):
            buf = ctypes.create_string_buffer(size)
            lib.RVExtension(buf, size, s.encode())
            return buf.value.decode("utf-8")

        try:
            b = rt.Bridge(Path(tempfile.mkdtemp()), 2, dll_dir=d)
            (Path(d) / "c_3.sqf").write_text("stale from last session")
            self.assertTrue(call("init").startswith("OK|"))
            self.assertEqual(call("next|1"), "-1")             # stale command was removed, never executed
            b.set_mode("dll")
            big = "x = 1; // note\n" + "y = \"äöü\";" * 3000
            sent = [b.send(big, "big"), b.send("hint 'two'", "small")]
            seq, got = 1, []
            for _ in range(3):                                 # the mission's poll loop
                n = int(call(f"next|{seq}"))
                if n < 0:
                    break
                c = int(call(f"chunks|{n}"))
                code = "".join(call(f"chunk|{i}") for i in range(c))
                call(f"done|{n}")
                seq = n + 1
                got.append((n, code))
            self.assertEqual([n for n, _ in got], sent)
            self.assertIn('y = "äöü";' * 10, got[0][1])
            self.assertNotIn("// note", got[0][1])
            self.assertNotIn("// big", got[0][1])
            self.assertEqual(list(Path(d).glob("c_*.sqf")), [])
        finally:
            os.environ.pop("AIZEUS_BRIDGE_DIR", None)


if __name__ == "__main__":
    unittest.main()
