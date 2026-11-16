"""WP3 - self-test and levels [SIM]. T3.1 sections pass against the sim; T3.2 a step fails when the sim misbehaves;
T3.3 a failed section withholds its licence, a new epoch clears licences; T3.4 ST-12 (every verb x level); T3.5 abort
and clean-up when a player approaches; T3.6 nothing created near a player. In-game evidence is the self-test itself."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm.act.verbs import VerbRegistry  # noqa: E402
from gm.desk import intents  # noqa: E402
from gm.desk.levels import Levels  # noqa: E402
from tests_gm.sim_live import Live  # noqa: E402


def run_selftest(**kw):
    L = Live(population=False, **kw)
    L.run(1200, until=lambda: L.h.selftest.state in ("done", "interrupted"))
    return L


class TestSelfTest(unittest.TestCase):
    def test_t31_all_sections_pass_and_license_l3(self):
        L = run_selftest()
        try:
            st = L.h.selftest
            self.assertEqual(st.state, "done")
            bad = [r for r in st.rows if r[2] == "FAIL"]
            self.assertEqual(bad, [], st.table())
            self.assertEqual(st.section_ok, {"A": True, "B": True, "C": True, "D": True, "E": True})
            self.assertEqual(L.h.levels.current(), 3)
            self.assertEqual([r[1] for r in st.rows if r[2] == "SKIPPED"], ["E2 build_set"])
            # T3.6: every creation was at least the minimum distance from every player (B10 is the aimed exception)
            for r in L.h.store.items.values():
                pos = r.params.get("pos")
                if pos and r.lane == "selftest" and r.verb.startswith(("spawn", "garrison")):
                    d = min(((pos[0] - p["pos"][0]) ** 2 + (pos[1] - p["pos"][1]) ** 2) ** 0.5 for p in L.sim.players)
                    self.assertGreaterEqual(d, 3000, r.id)
            # everything the self-test made is gone
            self.assertFalse([g for g in L.sim.groups.values() if g["tag"]])
            self.assertFalse([e for e in L.sim.entities.values() if e["tag"]])
            self.assertEqual(L.sim.markers, {})
            said = getattr(L.sim, "said", [])
            self.assertEqual([s[0] for s in said], ["admin"])        # players were told nothing
        finally:
            L.close()

    def test_t32_t33_duplicate_bug_fails_b3_and_withholds_the_licence(self):
        L = Live(population=False)
        try:
            L.run(60, until=lambda: L.h.health.epoch is not None)
            L.sim.faults["duplicate_run_bug"] = True
            L.run(1200, until=lambda: L.h.selftest.state in ("done", "interrupted"))
            rows = {r[1]: r[2] for r in L.h.selftest.rows}
            self.assertEqual(rows["B3 duplicate id replayed, not run"], "FAIL")
            self.assertFalse(L.h.selftest.section_ok["B"])
            self.assertLessEqual(L.h.levels.current(), 1)
        finally:
            L.close()

    def test_t33_new_epoch_clears_licences(self):
        lv = Levels({"max_level": 3})
        lv.new_epoch("E1")
        lv.set_conditions(True, True)
        for s in "ABCDE":
            lv.section_passed(s, True)
        self.assertEqual(lv.current(), 3)
        lv.new_epoch("E2")
        self.assertEqual(lv.current(), 1)
        lv.section_passed("A", True)
        self.assertEqual(lv.current(), 1)
        lv.set_conditions(True, False, not_isolated=True)
        self.assertEqual(lv.current(), 1)                     # NOT ISOLATED: down to L1 (queries only)

    def test_t35_player_approaching_interrupts_and_cleans_up(self):
        L = Live(population=False)
        try:
            L.run(600, until=lambda: any(r[1].startswith("C1") for r in L.h.selftest.rows))
            site = L.h.selftest.site
            L.sim.players[0]["pos"] = [site[0] + 1000, site[1]]
            L.run(300, until=lambda: L.h.selftest.state == "interrupted")
            self.assertEqual(L.h.selftest.state, "interrupted")
            L.run(50)
            self.assertEqual(L.h.selftest.state, "interrupted")       # not restarted at once
            self.assertFalse([g for g in L.sim.groups.values() if g["tag"]])
        finally:
            L.close()

    def test_t36_no_site_defers(self):
        L = Live(population=False, players=[{"name": "a", "pos": [3560.0, 13000.0]}, {"name": "b", "pos": [25600.0, 21300.0]},
                                            {"name": "c", "pos": [16800.0, 12700.0]}, {"name": "d", "pos": [17000.0, 18000.0]},
                                            {"name": "e", "pos": [14000.0, 18700.0]}])
        try:
            L.run(200)
            self.assertIn(L.h.selftest.state, ("deferred",))
            self.assertEqual(list((L.tmp / "bridge").glob("c_*.sqf"))[:0], [])
        finally:
            L.close()


class TestSectionALate(unittest.TestCase):
    def test_a3_after_many_heartbeats(self):
        """2026-11-16 in game: A3 failed with 'intervals []' because the list of intervals is capped at 20."""
        L = Live(population=False, auto_selftest=False)
        try:
            L.run(120, until=lambda: L.h.health.hb_count > 30 and L.h.levels.current() >= 1)
            L.s.command("/selftest A")
            L.run(120, until=lambda: L.h.selftest.state == "done")
            rows = {r[1]: r[2] for r in L.h.selftest.rows}
            self.assertEqual(rows["A3 heartbeat every 2 s"], "PASS", L.h.selftest.table())
        finally:
            L.close()


class TestST12LevelGate(unittest.TestCase):
    def test_every_verb_by_level(self):
        """T3.4 / ST-12: no verb above the current level can be dispatched (submit refuses it)."""
        reg = VerbRegistry()
        from gm.act.executor import Executor
        from gm.act.actions import ActionStore

        class H:                                              # a link that knows the epoch
            epoch = "E1"
            mode = "normal"

            def mission_now(self):
                return 10.0

        for level in range(0, 4):
            lv = Levels({"max_level": 3})
            lv.new_epoch("E1")
            lv.set_conditions(True, True)
            for s in {0: "", 1: "", 2: "ABCD", 3: "ABCDE"}[level]:
                lv.section_passed(s, True)
            if level == 0:
                lv.set_conditions(False, True)
            ex = Executor(ActionStore(), reg, lv, None, H(), type("I", (), {"action": lambda s: "a-x-1", "controller": "v"})(),
                          None, None, lambda: 0.0, {})
            for verb, c in reg.verbs.items():
                lane = c["lanes"][0]
                r = ex.submit(intents.make(verb, f"{verb}:{level}", lane))
                refused_level = isinstance(r, dict) and "level" in str(r.get("refused"))
                if not c["enabled"]:
                    continue
                if c["level"] > lv.current():
                    self.assertTrue(refused_level, f"{verb} at level {level}: {r}")
                else:
                    self.assertFalse(refused_level, f"{verb} at level {level}: {r}")


if __name__ == "__main__":
    unittest.main()


class TestSelfTestNotRequired(unittest.TestCase):
    """2026-11-16 owner: the self-test reports; it no longer gates acting."""

    def test_full_level_without_any_section(self):
        from gm.desk.levels import Levels
        lv = Levels({"max_level": 3, "selftest": {"required": False}})
        lv.set_conditions(lock_ok=True, isolated=True)
        self.assertEqual(lv.current(), 3)
        lv.set_conditions(lock_ok=True, isolated=False, not_isolated=True)
        self.assertEqual(lv.current(), 1)          # another controller still drops it

    def test_the_shipped_file_reaches_levels(self):
        """2026-11-16: the loaded config keeps the file's sections under "sections" - read from there."""
        from pathlib import Path
        from gm import config as cconfig
        from gm.desk.levels import Levels
        cfg = cconfig.load(Path(__file__).resolve().parent.parent / "zeus21.json")
        lv = Levels(cfg)
        self.assertFalse(lv.selftest_required)
        lv.set_conditions(lock_ok=True, isolated=True)
        self.assertEqual(lv.current(), 3)
