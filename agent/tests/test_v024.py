"""V024 offline tests [SIM]: the fixes from the V023 playtest (2026-11-17). The game's answers are faked here."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zeus23.world23 import MapFeatures  # noqa: E402
from zeus24 import ops24  # noqa: E402
from zeus24.app24 import progress_markers  # noqa: E402

PLACES = [["Gravia", "NameVillage", [14700, 17600], {"industry": [8, [14600, 17650], 4000], "church": [1, [14700, 17620], 4000]}],
          ["Kalithea", "NameVillage", [17800, 20000], {"docks": [9, [17850, 20150], 30]}],
          ["Pyrgos", "NameCity", [16800, 12700], {"docks": [12, [16700, 12500], 40], "industry": [8, [16900, 12800], 500]}],
          ["Agios", "NameVillage", [15400, 17500], {"docks": [5, [15400, 17450], 20]}]]


class St:
    def resolve(self, v, a=0, b=0):
        return [15000, 17300] if str(v).upper() == "HQ" else None


def mf():
    m = MapFeatures(Path(tempfile.mkdtemp()) / "f.json")
    m.store(PLACES)
    return m


class TestArea(unittest.TestCase):
    C24 = {"min_area_m": 2500, "max_area_m": 6000}

    def test_docks_beat_a_warehouse_and_the_story_name_follows(self):
        prem = {"title": "The Grey Case", "area": "Gravia",
                "premise": "A van vanished near the fishing town of Gravia; the case is at the fish warehouse on the docks.",
                "objectives": [{"intent": "Meet Kostas at the edge of the docks in Gravia"}]}
        msg = ops24.fix_area({"state": St()}, {"features": mf()}, prem, ["Gravia", "Kalithea", "Pyrgos", "Agios"], self.C24)
        self.assertEqual(prem["area"], "Kalithea")          # docks, 3.9 km from HQ; Gravia has only industry
        self.assertIn("Kalithea", prem["premise"])
        self.assertNotIn("Gravia", prem["premise"] + prem["objectives"][0]["intent"])
        self.assertIn("moves to Kalithea", msg)

    def test_a_dock_town_too_close_to_hq_is_not_chosen(self):
        prem = {"area": "Agios", "premise": "smugglers at the harbour", "objectives": []}
        ops24.fix_area({"state": St()}, {"features": mf()}, prem, ["Agios", "Kalithea", "Pyrgos"], self.C24)
        self.assertNotEqual(prem["area"], "Agios")          # 450 m from HQ: no journey

    def test_objectives_are_chained(self):
        prem = {"objectives": [{"id": "O1"}, {"id": "O2"}, {"id": "O3", "optional": True}, {"id": "O4"}]}
        ops24.chain(prem)
        self.assertEqual([o.get("prereq") for o in prem["objectives"]], [None, ["O1"], None, ["O2"]])


class TestMap(unittest.TestCase):
    def test_spread_objectives(self):
        class T:
            def _q(self, expr, timeout=None, spawn=False):
                return {"ok": True, "pos": json.loads(re.search(r"\[(\[[^\]]*\])", expr).group(1)), "moved": 5}
        plan = {"phases": [{"elements": [{"type": "objective", "name": "meet", "pos": [1000, 1000]},
                                         {"type": "objective", "name": "case", "pos": [1030, 1010]}]}]}
        notes = ops24.spread_objectives({"tools": T()}, plan, 180)
        a, b = [e["pos"] for e in plan["phases"][0]["elements"]]
        self.assertGreaterEqual(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5, 180)
        self.assertTrue(notes)

    def test_progress_markers_one_objective_and_arrows(self):
        items = progress_markers([0, 0], [[0, 1000]], [1000, 1000], "Take the case")
        names = [i[0] for i in items]
        self.assertEqual(names.count("aiz11_v24_cur"), 1)
        arrows = [i for i in items if i[2] == "mil_arrow"]
        self.assertEqual(len(arrows), 3)                     # 1 grey (done leg) + 2 blue (current leg)
        self.assertEqual({i[3] for i in arrows}, {"ColorGrey", "ColorBlue"})
        self.assertEqual([i for i in arrows if i[3] == "ColorBlue"][0][9], 90)      # pointing east


class FakeQ:
    def __init__(self):
        self.calls = []

    def __call__(self, expr, spawn=False, timeout=None):
        self.calls.append(expr)
        if "AIZ24_fnc_attach " in expr or expr.rstrip().endswith("AIZ24_fnc_attach"):
            return {"ok": True, "object": "Basic Ammo", "vehicle": "Offroad", "okey": "V10", "vkey": "V9", "where": "bed",
                    "offset": [0, -1.2, 0.45], "verified": True, "surface": "ray", "r": 0.5}
        if "AIZ24_fnc_nudge" in expr:
            return {"ok": True, "offset": [0, -1.2, -0.55], "rotate": 0}
        if "AIZ24_fnc_offRoad" in expr:
            return {"ok": True, "pos": [123, 456], "moved": 22}
        if "AIZ11_fnc_mapDraw" in expr or "AIZ11_fnc_mapDelete" in expr:
            return {"ok": True}
        if "AIZ24_fnc_reveal" in expr:
            return {"ok": True, "task": "aiz10_hostage_1"}
        if "AIZ23_fnc_seen" in expr:
            return {"ok": True, "seen": 0}
        if "getPosATL" in expr:
            return [500, 500, 0]
        return {"ok": True}


class TestV024Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("LOCALAPPDATA", None)
        import zeus_v024
        zeus_v024.install()
        import zeus_v020 as z
        from zeus5 import runtime as rt
        from zeus8.models import Router
        cfg = rt.load_config(rt.ROOT / "config.json")
        tmp = Path(tempfile.mkdtemp())
        cfg["mission_dir"] = str(tmp)
        for k in ("db_path", "world_db", "trace_path", "wishlist_path"):
            cfg[k] = str(tmp / (k + ".x"))
        cfg["operations"]["db"] = str(tmp / "ops.db")
        cfg["v022"]["operation_file"] = str(tmp / "operation.json")
        cls.ctx = z.build(cfg, Router(cfg, {}, rt._SECRETS, rt.cprint))
        cls.fq = FakeQ()
        cls.ctx["tools"]._q = cls.fq
        cls.z = z

    def run_tool(self, name, args, who="director"):
        return self.ctx["tools"].run(name, args, who)

    def test_brain_is_v024_and_talks_less(self):
        b = self.ctx["director"]
        self.assertEqual(type(b).__name__, "Brain24")
        self.assertIn("TALK LESS", b.system())
        for n in ("attach_object", "nudge_object", "reveal_person"):
            self.assertIn(n, b.tools_for("order"))
        self.assertFalse(self.ctx["cfg_ref"]["ambient_hints"])

    def test_attach_any_two_with_offset_and_seat(self):
        out = self.run_tool("attach_object", {"object": "V10", "to": "V9", "where": "bed", "check": False})
        self.assertIn("ATTACHED", out)
        self.assertIn("ray", out)
        self.assertIn("AIZ24_fnc_attach", self.fq.calls[-1])
        out = self.run_tool("attach_object", {"object": "V10", "to": "V9", "offset": [0, -1, 0.5], "check": False})
        self.assertIn('"offset"', [c for c in self.fq.calls if "AIZ24_fnc_attach" in c][-1])

    def test_attach_without_camera_says_so(self):
        out = self.run_tool("attach_object", {"object": "V10", "to": "V9", "where": "bed"})
        self.assertIn("only the game's attachedTo is verified", out)

    def test_nudge(self):
        out = self.run_tool("nudge_object", {"object": "V10", "up_cm": -100})
        self.assertIn("-0.55", out)
        self.assertIn("[0, 0, -1]", [c for c in self.fq.calls if "AIZ24_fnc_nudge" in c][-1])

    def test_player_load_action_goes_to_the_brain(self):
        got = []
        b = self.ctx["director"]
        orig = b.push_internal
        b.push_internal = lambda t, *a, **k: got.append(t)
        try:
            self.assertTrue(self.ctx["desk"].attach("mahdi", "I load this crate into the back of the offroad", None))
        finally:
            b.push_internal = orig
        self.assertIn("never a helicopter", got[0])

    def test_scenes_are_moved_off_the_road_but_roadblocks_stay(self):
        inner_calls = []
        import zeus_v020 as z  # noqa: F401
        self.run_tool("build_scene", {"scene": "camp", "location": "[100, 100]"})
        self.assertTrue(any("AIZ24_fnc_offRoad" in c for c in self.fq.calls))
        n = len([c for c in self.fq.calls if "AIZ24_fnc_offRoad" in c])
        self.run_tool("build_scene", {"scene": "roadblock", "location": "[100, 100]"})
        self.assertEqual(len([c for c in self.fq.calls if "AIZ24_fnc_offRoad" in c]), n)
        del inner_calls

    def test_secret_hostage(self):
        tools23 = __import__("zeus23.tools23", fromlist=["x"])
        tools23.set_turn(self.ctx, {"kind": "event"})
        out = self.run_tool("hostage_situation", {"building": "[100,100]", "name": "Benny Marsh"})
        tools23.set_turn(self.ctx, None)
        self.assertIn("SECRET", out)
        self.assertTrue(any("AIZ24_secret = true" in c for c in self.fq.calls))
        self.assertTrue(any("AIZ24_secret = false" in c for c in self.fq.calls))
        self.assertIn("revealed", self.run_tool("reveal_person", {"key": "N58"}))

    def test_at_most_three_of_zeus_own_markers(self):
        for i in range(5):
            self.run_tool("mark", {"purpose": "meet", "at": f"[{100 * i}, 100]", "label": f"m{i}", "subject": f"s{i}"})
        self.assertLessEqual(len(self.ctx["v022"]["markers"].items), 3)

    def test_sqf_strings_use_doubled_quotes(self):
        self.run_tool("place_intel", {"location": "V56", "item": "documents", "title": "Benny's notebook",
                                      "text": 'last page: "Kostas can help"', "hidden_in": "glovebox"}, "chat:zeus")
        call = [c for c in self.fq.calls if "AIZ23_fnc_vehicleIntel" in c][-1]
        self.assertIn('""Kostas can help""', call)
        self.assertNotIn('\\"', call)


class TestPlanShape(unittest.TestCase):
    def test_diversions_required_and_marked_or_not(self):
        from zeus22.opfile import check_plan
        from zeus22.events import EventRunner
        from zeus22.opfile import Plan
        d = {"premise": {"area": "Kalithea", "objectives": [{"id": "O1"}]},
             "events": [{"id": "E1", "kind": "atmosphere", "when": {"after_min": 1}, "what": "x"},
                        {"id": "E2", "kind": "twist", "when": {"after_min": 2}, "what": "x"},
                        {"id": "E3", "kind": "relief", "when": {"after_min": 3}, "what": "x"},
                        {"id": "E4", "kind": "endgame", "when": {"after_min": 4}, "what": "x"}]}
        self.assertIn("diversions", " ".join(check_plan(d)))
        d["events"] += [{"id": "E5", "kind": "diversion", "when": {"after_min": 5}, "what": "a civilian waves", "marker": "none"},
                        {"id": "E6", "kind": "diversion", "when": {"after_min": 6}, "what": "a car on fire", "marker": "question"}]
        self.assertEqual(check_plan(d), [])
        pl = Plan(Path(tempfile.mkdtemp()) / "p.plan.json")
        pl.data = d
        got = []
        r = EventRunner(pl, St(), got.append, clock=lambda: 0.0)
        r.start()
        r.fire(d["events"][4])
        r.fire(d["events"][5])
        self.assertIn("NO marker", got[0])
        self.assertIn("ONE question mark", got[1])


if __name__ == "__main__":
    unittest.main()
