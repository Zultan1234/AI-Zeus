"""[SIM] T0.5 and the recipe of D8: migrate/new_version.py and migrate/verify.py on a small synthetic tree.

The real migration of V020P -> V021 was run with the same tool; its own result is checked by verify.py on the
owner's PC (and by ST-9 in test_structure.py). Here every STOP the recipe promises is provoked once.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "migrate"))

import new_version as NV  # noqa: E402
import recipe as R  # noqa: E402
import verify as VF  # noqa: E402

KEY = "sk-unit-test-0123456789abcdefABCDEF"
CFG = {"mission_dir": "C:\\m\\AI_ZEUS_TEST_ALTIS_V020.Altis", "db_path": "zeus_v020.db", "world_db": "world_v020.db",
       "start_bat": "start_v020.bat", "operations": {"db": "ops_v020.db"}}
TEST_LINE = '        self.assertIn("ALTIS_V020", cfg["mission_dir"])\n'


def w(p: Path, data, crlf=False):
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.replace("\n", "\r\n") if crlf else data
        data = data.encode()
    p.write_bytes(data)


class Tree:
    """Agents/{Agent_V020, Agent_V020P}, mpmissions/{V020, V020P} and a living folder, all tiny."""

    def __init__(self):
        self.td = tempfile.TemporaryDirectory()
        t = Path(self.td.name)
        self.agents, self.missions, self.lock, self.living = t / "Agents", t / "mpmissions", t / "lock", t / "living"
        self.lock.mkdir()
        a20, a20p = self.agents / "Agent_V020", self.agents / "Agent_V020P"
        for a in (a20, a20p):
            w(a / "zeus_v020.py", "print('v020')\n")
            w(a / "zeus5" / "runtime.py", "X = 1\n")
            w(a / "README.md", "readme\n")
            w(a / "run_tests.bat", "@echo off\npython -m unittest\n", crlf=True)
            w(a / "tests" / "test_v017.py", "def t(cfg):\n" + TEST_LINE)
        w(a20 / "config.json", json.dumps(CFG))
        w(a20 / "tests" / "test_v012.py", 'MISSION = "AI_ZEUS_TEST_ALTIS_V020.Altis"\n')
        w(a20 / "start_v020.bat", f'set "DEEPSEEK_API_KEY={KEY}"\n', crlf=True)
        w(a20 / "zeus.pid", "4242")
        cp = dict(CFG, mission_dir=CFG["mission_dir"].replace("V020", "V020P"), db_path="zeus_v020p.db",
                  world_db="world_v020p.db", start_bat="start_v020p.bat", operations={"db": "ops_v020p.db"})
        w(a20p / "config.json", json.dumps(cp))
        w(a20p / "tests" / "test_v012.py", 'MISSION = "AI_ZEUS_TEST_ALTIS_V020P.Altis"\n')
        w(a20p / "curator" / "app.py", "x = 1\n")
        w(a20p / "start_v020p.bat", f'@echo off\nrem v020p\nset "DEEPSEEK_API_KEY={KEY}"\npython start_curator.py\n', crlf=True)
        w(a20p / "journal" / "session_1.jsonl", "{}\n")
        m20, m20p = self.missions / "AI_ZEUS_TEST_ALTIS_V020.Altis", self.missions / "AI_ZEUS_TEST_ALTIS_V020P.Altis"
        for m in (m20, m20p):
            w(m / "aizeus13_init.sqf", "// v020\n")
            w(m / "aizeus5" / "probe.sqf", 'diag_log "probe";\n')
        w(m20 / "mission.sqm", "sqm v020\n")
        w(m20 / "init.sqf", '[] execVM "aizeus13_init.sqf";\n')
        w(m20p / "mission.sqm", "sqm v020p with the test scenario\n")
        w(m20p / "init.sqf", 'AIZ13_digIn = false;\nAIZ12_legacyImport = false;\n[] execVM "aizeus13_init.sqf";\n'
                             '[] execVM "aizeus20p_init.sqf";\n')
        w(m20p / "aizeus20p.sqf", "// reports\n")
        w(m20p / "aizeus20p_init.sqf", 'waitUntil {true};\nAIZ13_digIn = false;\nAIZ15_checkOn = false;\n'
                                       'AIZEUS_autoCleanup = false;\ndiag_log "AIZP_SWITCHES";\n')
        w(m20p / "aizeus5" / "c_3.sqf", "hint 'old';\n")
        w(m20p / "aizeus5" / "inbox.sqf", "[]\n")
        shutil.copytree(ROOT / "migrate", self.living / "migrate", ignore=shutil.ignore_patterns("manifest.json", "__pycache__"))
        for f in ("check_v021.bat", "run_tests.bat", "zeus21.json"):
            shutil.copy2(ROOT / f, self.living / f)
        # never ROOT's start_v021.bat: in a deployed agent it holds the real key
        w(self.living / "start_v021.bat", '@echo off\ncd /d "%~dp0"\nset "DEEPSEEK_API_KEY=PASTE-YOUR-KEY-HERE"\n'
                                          'python start_zeus.py %*\npause\n', crlf=True)
        w(self.living / "gm" / "__init__.py", "VERSION = 'test'\n")
        for n in ("aizeus21_init.sqf", "aizeus21_gate.sqf"):              # V021 WP1: the version's own mission files
            w(self.living / "mission" / n, f"// {n}\n")

    def args(self, **over):
        a = dict(from_="Agent_V020P", to="Agent_V021", mission_from="AI_ZEUS_TEST_ALTIS_V020P",
                 mission_to="AI_ZEUS_TEST_ALTIS_V021", frozen_agent="Agent_V020", frozen_mission="AI_ZEUS_TEST_ALTIS_V020",
                 agents_root=str(self.agents), missions_root=str(self.missions), lock_dir=str(self.lock),
                 living_from=str(self.living), record_agents_root=None, record_missions_root=None,
                 no_live_check_reason="unit test", skip_suites="unit test", dry_run=False)
        a.update(over)
        return type("A", (), a)()

    def make(self, **over):
        with redirect_stdout(io.StringIO()) as out:
            try:
                NV.make(self.args(**over))
                return "ok", out.getvalue()
            except NV.Stop as e:
                return str(e), out.getvalue()

    def verify(self) -> tuple[int, str]:
        new = self.agents / "Agent_V021"
        VF.HERE, VF.AGENT = new / "migrate", new          # verify.py as it runs inside the new agent folder
        with redirect_stdout(io.StringIO()) as out:
            rc = VF.main(["--missions-root", str(self.missions), "--skip-structural"])
        return rc, out.getvalue()

    def close(self):
        self.td.cleanup()


class TestRecipe(unittest.TestCase):
    def setUp(self):
        self.t = Tree()

    def tearDown(self):
        VF.HERE, VF.AGENT = ROOT / "migrate", ROOT
        self.t.close()

    def test_the_recipe_and_verify_pass(self):
        res, out = self.t.make()
        self.assertEqual(res, "ok", out)
        new = self.t.agents / "Agent_V021"
        mnew = self.t.missions / "AI_ZEUS_TEST_ALTIS_V021.Altis"
        self.assertFalse((new / "curator").exists())
        self.assertFalse((new / "journal" / "session_1.jsonl").exists())
        self.assertFalse((mnew / "aizeus5" / "c_3.sqf").exists() or (mnew / "aizeus5" / "inbox.sqf").exists())
        self.assertEqual((mnew / "mission.sqm").read_text(), "sqm v020\n")
        cfg = json.loads((new / "config.json").read_text())
        self.assertEqual((cfg["start_bat"], cfg["db_path"]), ("no_legacy_start.bat", "zeus_v021.db"))
        self.assertIn('"AI_ZEUS_TEST_ALTIS_V021.Altis"', (new / "tests" / "test_v012.py").read_text())
        self.assertIn('assertIn("ALTIS_V021"', (new / "tests" / "test_v017.py").read_text())
        bat = (new / "start_v021.bat").read_bytes()
        self.assertEqual(bat.count(KEY.encode()), 1)
        self.assertIn(b"\r\npython start_zeus.py", bat)                       # line endings kept
        man = (new / "migrate" / "manifest.json").read_text()
        self.assertNotIn(KEY, man)
        self.assertNotIn(KEY, out)
        m = json.loads(man)
        self.assertIn("zeus_v020.py", m["frozen"]["agent_files"])
        self.assertNotIn("config.json", m["frozen"]["agent_files"])           # re-pointed, recorded separately
        self.assertIn("config.json", m["repointed"])
        rc, vout = self.t.verify()
        self.assertEqual(rc, 0, vout)
        self.assertNotIn(KEY, vout)

    def test_m1_destination_exists_stops(self):
        (self.t.agents / "Agent_V021").mkdir()
        self.assertTrue(self.t.make()[0].startswith("M1"))

    def test_dry_run_writes_nothing(self):
        res, out = self.t.make(dry_run=True)
        self.assertEqual(res, "ok", out)
        self.assertFalse((self.t.agents / "Agent_V021").exists())
        self.assertFalse((self.t.missions / "AI_ZEUS_TEST_ALTIS_V021.Altis").exists())

    def test_m2_without_evidence_stops_where_processes_cannot_be_seen(self):
        if NV.os.name == "nt":
            self.skipTest("on Windows the processes are checked directly")
        self.assertTrue(self.t.make(no_live_check_reason=None)[0].startswith("M2"))

    def test_m4_unclassified_file_stops(self):
        w(self.t.agents / "Agent_V020P" / "surprise.txt", "?")
        self.assertTrue(self.t.make()[0].startswith("M4"))

    def test_m5_unexplained_change_stops(self):
        w(self.t.agents / "Agent_V020P" / "tests" / "test_v012.py", 'MISSION = "elsewhere"\n')
        self.assertTrue(self.t.make()[0].startswith("M5"))

    def test_m7_changed_inherited_mission_file_stops(self):
        w(self.t.missions / "AI_ZEUS_TEST_ALTIS_V020P.Altis" / "aizeus13_init.sqf", "// edited\n")
        self.assertTrue(self.t.make()[0].startswith("M7"))

    def test_m11_placeholder_key_stops(self):
        w(self.t.agents / "Agent_V020P" / "start_v020p.bat", 'set "DEEPSEEK_API_KEY=PASTE-YOUR-KEY-HERE"\n', crlf=True)
        self.assertTrue(self.t.make()[0].startswith("M11"))

    def test_m11_key_elsewhere_stops(self):
        w(self.t.living / "gm" / "leak.py", f"K = '{KEY}'\n")
        res = self.t.make()[0]
        self.assertTrue(res.startswith("M11"), res)
        self.assertNotIn(KEY, res)

    def test_verify_catches_changes(self):
        self.assertEqual(self.t.make()[0], "ok")
        new = self.t.agents / "Agent_V021"
        for target, label in ((new / "zeus5" / "runtime.py", "frozen agent file"),
                              (self.t.agents / "Agent_V020P" / "README.md", "previous version"),
                              (self.t.agents / "Agent_V020" / "zeus_v020.py", "frozen source"),
                              (self.t.missions / "AI_ZEUS_TEST_ALTIS_V021.Altis" / "aizeus13_init.sqf", "frozen mission file")):
            old = target.read_bytes()
            target.write_bytes(old + b"#")
            rc, out = self.t.verify()
            self.assertEqual(rc, 1, label)
            target.write_bytes(old)
        self.assertEqual(self.t.verify()[0], 0)
        w(new / "notes.txt", KEY)                                             # the key copied somewhere
        rc, out = self.t.verify()
        self.assertEqual(rc, 1)
        self.assertNotIn(KEY, out)
        (new / "notes.txt").unlink()
        w(self.t.agents / "Agent_V020P" / "journal" / "session_2.jsonl", "{}\n")      # V020P run again: runtime only
        self.assertEqual(self.t.verify()[0], 0)

    def test_patterns(self):
        self.assertTrue(R.matches("journal/x.jsonl", R.EXCLUDE))
        self.assertFalse(R.matches("tests_gm/fixtures/journal/x.jsonl.gz", R.EXCLUDE))
        self.assertTrue(R.matches("gm/core/__pycache__/a.pyc", R.EXCLUDE))
        self.assertTrue(R.matches("start_v021.bat", R.EXCLUDE))
        self.assertFalse(R.matches("start_v021.bat", R.LIVING_EXCLUDE))
        self.assertTrue(R.matches("aizeus5/c_12.sqf", R.MISSION_EXCLUDE))
        self.assertFalse(R.matches("aizeus5/probe.sqf", R.MISSION_EXCLUDE))


if __name__ == "__main__":
    unittest.main()
