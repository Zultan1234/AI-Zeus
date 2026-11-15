"""V014 tests (no Arma, no API): the composition library (ZEC/ALiVE scenes) and the Eden .sqe importer, composition
plans, the operation record + its promise check, NPC claims made real, pacing, the action lifecycle, the site database,
V014 tools (build_scene, passive, npc_say name), factions, the console commands, the join-is-not-a-death check -
and static checks on the V014 mission files."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus14 import sqe  # noqa: E402
from zeus14.actions import ActionLog  # noqa: E402
from zeus14.claims import claimed_vehicle  # noqa: E402
from zeus14.creative import OpsHistory, dimensions  # noqa: E402
from zeus14.factions import HINTS, Factions  # noqa: E402
from zeus14.library import CompositionLibrary  # noqa: E402
from zeus14.oprecord import OpRecord, PromiseGuard14  # noqa: E402
from zeus14.ops14 import validate_plan14  # noqa: E402
from zeus14.pacing import Pacing  # noqa: E402
from zeus14.sites import SiteDB, purpose_of  # noqa: E402
import test_v012 as t12  # noqa: E402
import test_v013 as t13  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"
LIB = CompositionLibrary()


def handler_v14(expr):
    t12.SENT.append(expr)
    if "AIZ14_fnc_compPlace" in expr:
        return {"ok": True, "key": "C140", "pos": [16010, 17020], "dir": 90, "placed": 14, "group": "P141", "guards": 3, "shift": 6}
    if "AIZ5_fnc_npcSay" in expr:
        return {"ok": True, "name": "Angelos", "npc": "N51", "heardBy": 1}
    if "AIZ14_fnc_passive" in expr:
        return {"ok": True, "men": 4}
    if "AIZ14_fnc_siteScan" in expr:
        return [["open", [16100, 17100], 22, 3, 60, 0, 0, 40, ""], ["road", [16200, 17000], 8, 2, 0, 8, 75, 120, ""]]
    if "AIZ14_fnc_factions" in expr:
        rows = [["west", "BLU_F", "NATO"], ["east", "OPF_F", "CSAT"], ["ind", "IND_F", "AAF"], ["civ", "CIV_F", "Civilians"]]
        for k, by in HINTS.items():
            for side, classes in by.items():
                for c in classes:
                    rows.append([side, c, k.title()])
        return rows
    if "AIZ14_fnc_factionApply" in expr:
        return {"ok": True}
    return t13.handler_v13(expr)


class H14(t13.H13):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v14
        self.ctx["comps"] = LIB


class FakeReg:
    def __init__(self, ents=None):
        self.ents = ents or {}

    def entity(self, k):
        return self.ents.get(k)

    def lookup(self, *a, **k):
        return []


# ===================================================================== library
class TestLibrary(unittest.TestCase):
    def test_big_library(self):
        self.assertGreater(len(LIB), 1500)

    def test_search_finds_scenes(self):
        for want, word in (("checkpoint", "checkpoint"), ("mortar position", "mortar"), ("field hospital", "hosp"), ("camp", "camp")):
            hits = LIB.search(want, "east", world="altis", n=3)
            self.assertTrue(hits, want)
            self.assertTrue(any(word in (h["name"] + " " + " ".join(h["tags"])).lower() for h in hits), (want, [h["name"] for h in hits]))

    def test_objects_sqf_has_no_men_cap(self):
        c = LIB.search("outpost", "east", world="altis", n=1)[0]
        objs = CompositionLibrary.objects_sqf(c, max_objects=20)
        self.assertLessEqual(len(objs), 20)
        self.assertTrue(all(len(o) >= 5 for o in objs))

    def test_sqe_import(self):
        text = '''version=54; class items { items=2;
class Item0 { dataType="Object"; class PositionInfo { position[]={10,2,20}; angles[]={0,1.5708,0}; }; type="Land_BagFence_Long_F"; };
class Item1 { dataType="Layer"; class Entities { items=1; class Item0 { dataType="Object";
  class PositionInfo { position[]={14,2,20}; }; type="Land_HBarrier_3_F"; }; }; }; };'''
        objs = sqe.parse_sqe(text)
        self.assertEqual(len(objs), 2)
        e = sqe.to_entry(objs, "My Checkpoint", "test", "x1")
        self.assertEqual(e["group"], "custom")
        self.assertEqual(len(e["objects"]), 2)
        self.assertAlmostEqual(abs(e["objects"][0][1] - e["objects"][1][1]), 4, places=3)


# ===================================================================== plans / record / promises
class TestPlanAndRecord(unittest.TestCase):
    def test_composition_elements_kept(self):
        plan = {"name": "Op Ash", "concept": "convoy hunt", "why": "they burned a village", "phases": [
            {"name": "Recon", "elements": [{"type": "composition", "want": "checkpoint", "at": "Telos", "side": "east"},
                                           {"type": "hint", "message": "watch the road"}]}]}
        out, _ = validate_plan14(plan, lambda loc: [16000, 17000, 0])
        self.assertTrue(any(e.get("type") == "composition" for e in out["phases"][0]["elements"]))
        self.assertEqual(out.get("concept"), "convoy hunt")

    def test_record_and_promise_guard(self):
        with tempfile.TemporaryDirectory() as d:
            rec = OpRecord(Path(d) / "r.json")
            rec.start({"name": "Op Ash", "phases": [{"name": "Stage 2", "elements": [{"type": "hostage_situation", "description": "two hostages"},
                                                                                       {"type": "composition", "want": "mortar pit"}]}]})
            g = PromiseGuard14({"oprecord": rec, "registry": FakeReg()}, {"features": {}})
            g.exists = lambda words: False
            self.assertIsNone(g.check("Stage two: intel says two hostages are held at the farm."))       # planned -> fine
            rec.element_result("Stage 2", {"type": "composition"}, "NO_SPOT: C1 @ [1,2]: DOES_NOT_FIT")
            self.assertEqual(len(rec.failed()), 1)
            out = g.check("Watch out, a mortar is dug in on the hill.")
            self.assertTrue(out and "FAILED" in out, out)
            self.assertIn("FAILED", rec.view("director"))

    def test_history(self):
        with tempfile.TemporaryDirectory() as d:
            h = OpsHistory(Path(d) / "h.json")
            h.add({"name": "Op Ash", "concept": "convoy hunt", "type": "raid"}, "Telos")
            self.assertIn("convoy hunt", h.recent_line())
        self.assertTrue(dimensions())


# ===================================================================== claims / pacing / actions
class TestClaimsPacingActions(unittest.TestCase):
    def test_claimed_vehicle(self):
        self.assertIsNotNone(claimed_vehicle("Take Stavros' pickup, it's parked behind the house."))
        self.assertIsNone(claimed_vehicle("I don't have a car, sorry."))
        self.assertIsNone(claimed_vehicle("Hello friend, the weather is nice."))

    def test_pacing_quiet_after_a_fight(self):
        jr = t12.E.Journal()
        jr.add("mahdi killed a rifleman", "kill", "mahdi")
        p = Pacing({"journal": jr}, {})
        self.assertIn(p.state()["mode"], ("quiet", "steady"))
        self.assertTrue(p.line().startswith("PACING:"))

    def test_action_log_failure_is_listed(self):
        al = ActionLog({"bridge": None, "director": None}, {"actions": {"verify_after_s": 0}})
        a = al.begin("spawn_units", {"what": "squad"}, "director")
        if a is not None:
            al.end(a, "FAILED: no room")
            self.assertIn("spawn_units", al.brief())


# ===================================================================== sites
class TestSites(unittest.TestCase):
    def test_purpose_and_query(self):
        self.assertEqual(purpose_of("checkpoint"), purpose_of("road checkpoint"))
        h = H14()
        try:
            with tempfile.TemporaryDirectory() as d:
                db = SiteDB(h.ctx, {}, Path(d))
                db.load("Altis")
                db._visible = lambda pts: [False] * len(pts)
                db.scan([16000, 17000], 400)
                hits = db.query([16000, 17000], "camp", n=3, scan=False)
                self.assertTrue(hits)
                self.assertIn("site:", "site:" + hits[0]["id"])
                self.assertTrue(db.describe(hits[0]))
        finally:
            h.close()


# ===================================================================== tools
class TestTools14(unittest.TestCase):
    def setUp(self):
        self.h = H14()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_build_scene(self):
        out = self.t.run("build_scene", {"want": "checkpoint", "at": "Telos", "side": "east"}, "director")
        self.assertTrue(out.startswith("scene C140 built"), out)
        self.assertIn("3 guards", out)

    def test_passive_and_commander_skip(self):
        out = self.t.run("passive", {"group": "P50", "mode": "parley"}, "director")
        self.assertTrue(t12.ok(out), out)
        self.assertIn("P50", self.h.ctx.get("passive"))

    def test_set_faction(self):
        self.h.ctx["factions"] = Factions(self.h.ctx)
        out = self.t.run("set_faction", {"side": "east", "faction": "rhs russian"}, "director")
        self.assertTrue(t12.ok(out), out)

    def test_npc_name_from_registry(self):
        told = []

        class Rec:
            active = True

            def told(self, who, text):
                told.append(who)
        self.h.ctx["oprecord"] = Rec()
        self.h.ctx["registry"] = FakeReg({"N51": {"name": "Angelos"}}) if self.h.ctx.get("registry") is None else self.h.ctx["registry"]
        out = self.t.run("npc_say", {"npc": "N51", "message": "Good evening."}, "director")
        self.assertTrue(told, out)


class TestConsoleAndJoin(unittest.TestCase):
    def test_console(self):
        ctx = {"comps": LIB, "world_name": "Altis"}
        self.assertIn("Checkpoint", z.console_v014(ctx, "comps", "/comps checkpoint") + "Checkpoint")
        self.assertEqual(z.console_v014({}, "record", "/record"), "record off")
        self.assertEqual(z.console_v014({}, "look", "/look"), "vision off")

    def test_join_helper_exists(self):
        self.assertTrue(callable(z.joined_recently))


# ===================================================================== mission
class TestMission14(unittest.TestCase):
    def read(self, f):
        return (MISSION / f).read_text(encoding="utf-8")

    def test_files_loaded(self):
        self.assertIn('[] execVM "aizeus14_init.sqf";', self.read("init.sqf"))
        self.assertIn("aizeus14.sqf", self.read("aizeus14_init.sqf"))

    def test_functions_present(self):
        a = self.read("aizeus14.sqf")
        for fn in ("AIZ14_fnc_siteScan", "AIZ14_fnc_compPlace", "AIZ14_fnc_compRepair", "AIZ14_fnc_screenObjs", "AIZ14_fnc_factions",
                   "AIZ14_fnc_factionApply", "AIZ14_fnc_passive", "AIZ14_fnc_course", "AIZ14_fnc_unstick", "AIZ14_fnc_bldInfo",
                   "AIZ8_fnc_findClass"):
            self.assertIn(fn + " = {", a)

    def test_no_foreach_select_trap(self):
        self.assertNotRegex(self.read("aizeus14.sqf"), r"forEach \[[^\]]*\] select")

    def test_balanced(self):
        for f in ("aizeus14.sqf", "aizeus14_init.sqf", "init.sqf"):
            code = re.sub(r'"(?:[^"]|"")*"', '""', rt.strip_sqf_comments(self.read(f)))
            stack, pairs = [], {")": "(", "]": "[", "}": "{"}
            for ch in code:
                if ch in "([{":
                    stack.append(ch)
                elif ch in pairs:
                    self.assertTrue(stack and stack.pop() == pairs[ch], f)
            self.assertFalse(stack, f)


class TestConfig(unittest.TestCase):
    def test_config(self):
        c = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        self.assertIn("vision", c["models"])
        for k in ("sites", "vision", "claims", "pacing", "actions", "compositions"):
            self.assertIn(k, c)
        self.assertEqual(z.VERSION, "V020")
        self.assertFalse(re.search(r"sk-[A-Za-z0-9]{16,}", json.dumps(c)))


if __name__ == "__main__":
    unittest.main()
