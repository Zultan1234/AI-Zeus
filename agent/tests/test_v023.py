"""V023 offline tests [SIM]: the fixes from the V022 playtest (2026-11-17). The game's answers are faked here."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zeus23.world23 import Attachments, MapFeatures, Markers, needed_features  # noqa: E402
from zeus23 import ops23  # noqa: E402

PLACES = [["Kavala", "NameCityCapital", [3600, 13000], {"docks": [40, [3500, 12750], 25], "church": [2, [3650, 13100], 900]}],
          ["Terminal", "NameLocal", [14500, 16800], {"airfield": [30, [14450, 16700], 3000], "industry": [5, [14600, 16900], 3000]}],
          ["Gravia", "NameVillage", [14700, 17600], {"church": [1, [14700, 17620], 4000]}],
          ["Pyrgos", "NameCity", [16800, 12700], {"docks": [12, [16700, 12500], 40], "industry": [8, [16900, 12800], 500]}],
          ["Fieldville", "NameVillage", [10000, 10000], {"docks": [2, [10000, 10000], 2000]}]]


def build_ctx():
    os.environ.pop("LOCALAPPDATA", None)
    import zeus_v023
    zeus_v023.install()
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
    ctx = z.build(cfg, Router(cfg, {}, rt._SECRETS, rt.cprint))
    return ctx, cfg


class FakeQ:
    """Stands in for the game: answers the V023 mission calls."""

    def __init__(self):
        self.calls = []
        self.attached = {}
        self.seen = 0

    def __call__(self, expr, spawn=False, timeout=None):
        self.calls.append(expr)
        if "AIZ23_fnc_attach" in expr and "attachments" not in expr:
            a = json.loads("[" + expr.split("[", 1)[1].rsplit("]", 1)[0] + "]")
            self.attached[a[0]] = a[1]
            return {"ok": True, "object": "Supply Box [NATO]", "vehicle": "Offroad", "okey": a[0], "vkey": a[1],
                    "where": a[2] or "bed", "verified": True}
        if "AIZ23_fnc_detach" in expr:
            k = json.loads(expr.split("[", 1)[1].split("]", 1)[0])
            vk = self.attached.pop(k, "")
            return {"ok": True, "object": "Supply Box [NATO]", "vehicle": "Offroad", "okey": k, "vkey": vk}
        if "AIZ23_fnc_attachments" in expr:
            return {"ok": True, "items": [[k, "Supply Box [NATO]", vk, "Offroad", "bed"] for k, vk in self.attached.items()]}
        if "AIZ23_fnc_seen" in expr:
            return {"ok": True, "seen": self.seen}
        if "AIZ23_fnc_vehicleIntel" in expr:
            return {"ok": True, "key": "V56", "vkey": "V56", "pos": [100, 100], "vehicle": "Offroad"}
        if "AIZ11_fnc_mapDraw" in expr or "AIZ11_fnc_mapDelete" in expr:
            return {"ok": True, "drawn": 1}
        if "getPosATL" in expr:
            return [500, 500, 0]
        return {"ok": True}


class TestQueryWrap(unittest.TestCase):
    def test_several_statements_are_run_inside_call(self):
        os.environ.pop("LOCALAPPDATA", None)
        from zeus5.runtime import Bridge
        from zeus22.guard import patch_bridge
        B = patch_bridge(Bridge)
        b = B(tempfile.mkdtemp(), 0.2, dll_dir=None)
        sent = []
        b.send = lambda code, label="", spawn=False: (sent.append(code), 1)[1]
        try:
            b.query('private _u = ["N29"] call AIZ12_fnc_unit; if (isNull _u) then {-1} else {1}', timeout=0.1)
        except Exception:                                  # noqa: BLE001  (no reply comes - only the text matters)
            pass
        self.assertIn('(call {private _u = ["N29"]', sent[0])


class TestWorldRecords(unittest.TestCase):
    def test_attachment_ledger(self):
        a = Attachments()
        a.set("V20", "V8", "Supply Box", "Offroad", "bed")
        self.assertIn("ATTACHED to Offroad (V8), bed", a.line("V20"))
        self.assertIn("CARRIES: Supply Box (V20, bed)", a.line("V8"))
        a.refresh([], keys_asked={"V20"})                  # the game says it is no longer attached
        self.assertEqual(a.line("V20"), "")

    def test_map_features_docks_need_real_piers_by_the_sea(self):
        mf = MapFeatures(Path(tempfile.mkdtemp()) / "f.json")
        mf.store(PLACES, "altis")
        self.assertIn("docks", mf.has("Kavala"))
        self.assertNotIn("docks", mf.has("Fieldville"))    # two piers 2 km from the water are not docks
        self.assertNotIn("docks", mf.has("Terminal"))
        self.assertEqual(mf.resolve("feature:docks@Kavala"), [3500, 12750])
        self.assertIn("feature:docks@Pyrgos", mf.describe("docks", [16000, 13000]).splitlines()[0])
        self.assertTrue(MapFeatures(mf.path).ready)        # cached

    def test_story_words_name_features(self):
        self.assertEqual(needed_features("Meet Nikos at the old Terminal docks"), ["docks"])
        self.assertIn("industry", needed_features("raid the warehouse"))
        self.assertEqual(needed_features("clear the village"), [])

    def test_markers_reuse_one_name_per_purpose_and_subject(self):
        m = Markers()
        n1 = m.name_for("meet", "Nikos")
        m.items[n1] = {"purpose": "meet", "subject": "Nikos", "label": "x", "pos": [1, 1], "t": 0}
        self.assertEqual(m.name_for("meet", "Nikos"), n1)
        self.assertNotEqual(m.name_for("objective", "Nikos"), n1)


class TestOperations(unittest.TestCase):
    def setUp(self):
        mf = MapFeatures(Path(tempfile.mkdtemp()) / "f.json")
        mf.store(PLACES)

        class St:
            def resolve(self, v, a=0, b=0):
                return [15000, 17300] if str(v).upper() == "HQ" else None

        self.ctx = {"state": St()}
        self.v = {"features": mf}

    def test_docks_story_moves_to_a_town_with_docks(self):
        prem = {"title": "The Terminal Ledger", "area": "Terminal", "premise": "a logistics officer at the old Terminal docks",
                "objectives": [{"intent": "Meet Nikos at the docks"}]}
        msg = ops23.fix_area(self.ctx, self.v, prem, ["Terminal", "Gravia", "Pyrgos", "Kavala"])
        self.assertEqual(prem["area"], "Pyrgos")           # nearer to HQ than Kavala
        self.assertIn("moves to Pyrgos", msg)
        self.assertEqual(prem["_features"]["docks"], [16700, 12500])

    def test_elements_go_onto_the_feature_and_extraction_goes_home(self):
        plan = {"phases": [{"elements": [
            {"type": "objective", "name": "Meet Nikos at the docks", "pos": [16900, 13300]},
            {"type": "civilians", "description": "dock workers", "pos": [16950, 13250]},
            {"type": "objective", "name": "Extract to HQ", "pos": [16900, 13300]}]}]}
        notes = ops23.snap_to_features(self.ctx, self.v, plan, "Pyrgos")
        els = plan["phases"][0]["elements"]
        self.assertEqual(els[0]["pos"], [16700, 12500])
        self.assertLess(abs(els[1]["pos"][0] - 16700) + abs(els[1]["pos"][1] - 12500), 80)
        self.assertEqual(els[2]["pos"], [15000, 17300])
        self.assertTrue(notes)

    def test_objectives_pair_by_meaning_not_order(self):
        plan = {"phases": [{"elements": [{"type": "objective", "name": "Detain Vlachos at his truck"},
                                         {"type": "objective", "name": "Meet Nikos and receive the ledger"}]}]}
        prem = {"objectives": [{"id": "O1", "intent": "Meet Nikos and receive the ledger"},
                               {"id": "O2", "intent": "Confront and detain Vlachos"}]}
        out = ops23.pair_objectives(plan, prem)
        self.assertEqual([o["id"] for o in out["objectives"]], ["O2", "O1"])


class TestToolsAndRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.cfg = build_ctx()
        cls.fq = FakeQ()
        cls.ctx["tools"]._q = cls.fq
        cls.v = cls.ctx["v022"]

    def setUp(self):
        from zeus23 import tools23
        self.tools23 = tools23
        tools23.set_turn(self.ctx, None)
        self.fq.seen = 0

    def run_tool(self, name, args, who="director"):
        return self.ctx["tools"].run(name, args, who)

    def test_attach_by_key_is_verified_and_tracked(self):
        out = self.run_tool("attach_object", {"object": "V20", "vehicle": "V8", "where": "bed"})
        self.assertTrue(out.startswith("ATTACHED (verified"), out)
        self.assertIn("V20", self.v["attachments"].line("V8"))
        self.assertIn("attached to Offroad (V8)", self.run_tool("attachments", {"keys": ["V20"]}))
        self.assertIn("DETACHED", self.run_tool("detach_object", {"object": "V20"}))
        self.assertEqual(self.v["attachments"].line("V20"), "")
        self.assertIn("WHICH", self.run_tool("attach_object", {"object": "some crate", "vehicle": "V8"}))

    def test_attach_can_be_repeated(self):
        self.run_tool("attach_object", {"object": "V21", "vehicle": "V8"})
        self.assertTrue(self.run_tool("attach_object", {"object": "V21", "vehicle": "V8"}).startswith("ATTACHED"))

    def test_no_pop_in(self):
        self.tools23.set_turn(self.ctx, {"kind": "event"})
        self.assertIn("no pop-in", self.run_tool("spawn_vehicle", {"what": "offroad", "location": "player:mahdi"}))
        self.fq.seen = 1
        self.assertIn("can see that spot", self.run_tool("place_intel", {"location": "[500,500]", "item": "documents",
                                                                         "text": "x", "title": "t"}))

    def test_a_players_vehicle_is_his(self):
        self.v["delivered"]["V8"] = {"who": "mahdi", "t": time.time()}
        self.tools23.set_turn(self.ctx, {"kind": "chat", "who": "mahdi", "text": "thanks zeus"})
        self.assertIn("did not ask", self.run_tool("replace_vehicle", {"vehicle": "V8", "with": "C_Offroad_01_F"}))
        self.assertIn("did not ask", self.run_tool("delete_object", {"target": "V8", "reason": "x"}))

    def test_a_guide_leads_to_the_destination(self):
        self.assertIn("TO THE DESTINATION", self.run_tool("puppet", {"npc": "N29", "state": "lead", "to": "player:mahdi"}, "chat:npc"))

    def test_intel_in_a_vehicle(self):
        self.tools23.set_turn(self.ctx, {"kind": "chat", "who": "mahdi", "text": "put the documents in the truck"})
        out = self.run_tool("place_intel", {"location": "V56", "item": "documents", "title": "manifest", "text": "eight tankers",
                                            "hidden_in": "taped under the dash"}, "chat:zeus")
        self.assertIn("taped under the dash of the Offroad (V56)", out)
        self.assertTrue(any("AIZ23_fnc_vehicleIntel" in c for c in self.fq.calls))

    def test_marks_and_directions(self):
        self.assertIn("marker 'Meet Nikos'", self.run_tool("mark", {"purpose": "meet", "at": "[100,100]", "label": "Meet Nikos"}))
        out = self.run_tool("directions", {"from": "[0,0]", "to": "[0,1000]", "mark": True})
        self.assertIn("1000 m, heading N", out)
        self.assertIn("route drawn", out)


if __name__ == "__main__":
    unittest.main()
