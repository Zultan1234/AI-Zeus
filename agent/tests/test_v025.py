"""V025 offline tests [SIM]: the fixes from the V024 playtest (2026-11-19/20). The game's answers are faked here."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zeus25 import ops25, travel25  # noqa: E402

MISSION = ROOT.parent / "mission" / "AI_ZEUS_TEST_ALTIS_V030.Altis"
if not MISSION.exists():
    MISSION = ROOT.parent / "mission"
if not MISSION.exists():
    MISSION = ROOT.parent.parent / "mpmissions" / "AI_ZEUS_TEST_ALTIS_V028.Altis"
if not MISSION.exists():
    MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V028.Altis"


def v024_like_plan():
    """The events the V024 planner wrote for 'The Courier's Catch' - diversions labelled pressure/atmosphere."""
    return {"premise": {"area": "Kalithea", "objectives": [{"id": "O1"}]},
            "events": [
                {"id": "E1", "kind": "pressure", "when": {"after_min": 4},
                 "what": "Place a civilian car broken down on the road ahead of the players, driver waving them down."},
                {"id": "E2", "kind": "atmosphere", "when": {"objective_done": "O1"},
                 "what": "A farmer flags the players down: his donkey cart threw a wheel."},
                {"id": "E3", "kind": "twist", "when": {"after_min": 10}, "what": "The buyer arrives early.", "telegraph": "x"},
                {"id": "E4", "kind": "atmosphere", "when": {"objective_done": "O2"}, "what": "Kostas walks them to the warehouse."},
                {"id": "E5", "kind": "relief", "when": {"after_contact": True}, "what": "A medic truck."},
                {"id": "E6", "kind": "endgame", "when": {"objective_done": "O3"}, "what": "Exfil under fire."},
                {"id": "E7", "kind": "pressure", "when": {"after_min": 20}, "what": "A QRF from the north."}]}


class TestChat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import zeus_v020 as z
        cls.z = z
        cls.orig = z.is_callout
        ops25._chat_fixes(z)

    @classmethod
    def tearDownClass(cls):
        cls.z.is_callout = cls.orig

    def test_go_is_chat_now(self):
        for t in ("go", "GO", "goooo", "@zeus GO", "Zeus go!", "go go go"):
            self.assertFalse(self.z.is_callout(t), t)

    def test_real_callouts_still_dropped(self):
        for t in ("Contact - infantry - 100m - Front", "2 - Regroup", "Injured", "Grid: 151173"):
            self.assertTrue(self.z.is_callout(t), t)


class TestPlans(unittest.TestCase):
    def test_v024_plan_gets_its_diversions(self):
        d = v024_like_plan()
        notes = travel25.normalise_plan(d, 2)
        kinds = {e["id"]: e["kind"] for e in d["events"]}
        self.assertEqual(kinds["E1"], "diversion")          # the broken car (another pressure event remains)
        self.assertEqual(kinds["E2"], "diversion")          # the donkey cart (another atmosphere event remains)
        self.assertEqual(kinds["E4"], "atmosphere")         # Kostas is not on the way
        self.assertTrue(notes)
        from zeus22.opfile import check_plan
        self.assertFalse([p for p in check_plan(d) if "diversion" in p])

    def test_missing_diversions_are_added(self):
        d = {"events": [{"id": "E1", "kind": "twist", "what": "x", "when": {"after_min": 1}}]}
        travel25.normalise_plan(d, 2)
        div = [e for e in d["events"] if e["kind"] == "diversion"]
        self.assertEqual(len(div), 2)
        self.assertTrue(all(e["when"] == {"manual": True} for e in div))

    def test_runner_never_fires_a_diversion_by_the_clock(self):
        ops25._plans({})
        from zeus22.events import EventRunner
        r = EventRunner.__new__(EventRunner)
        r.live_at = 0
        ok, why = EventRunner.holds(r, {"kind": "diversion", "when": {"after_min": 0}}, 999)
        self.assertFalse(ok)
        self.assertIn("travel", why)

    def test_card_from_plan_text(self):
        allowed = set(travel25.CAR_CARDS)
        self.assertEqual(travel25.card_for("his donkey cart threw a wheel", allowed), "livestock")
        self.assertEqual(travel25.card_for("a car broken down, driver waving", allowed), "stranded_civilian")
        self.assertEqual(travel25.card_for("a burning car in the ditch", allowed), "wreck_ahead")
        self.assertEqual(travel25.card_for("a suicide bomber", allowed), "")          # not allowed unless the story has them
        self.assertEqual(travel25.card_for("a suicide bomber", allowed | {"bomber"}), "bomber")


class TestCQB(unittest.TestCase):
    def test_upgrade_stronghold(self):
        plan = {"phases": [{"elements": [{"type": "stronghold", "count": 4, "location": "Kalithea"},
                                         {"type": "objective", "id": "OBJ1", "kind": "clear", "pos": [1, 1]}]}]}
        note = ops25.ensure_cqb(plan)
        sh = plan["phases"][0]["elements"][0]
        self.assertTrue(sh["cqb"])
        self.assertGreaterEqual(sh["count"], 6)
        self.assertIn("room by room", note)

    def test_add_one_at_the_last_clear_objective(self):
        plan = {"phases": [{"elements": [{"type": "objective", "id": "OBJ1", "kind": "reach", "pos": [1, 1], "location": "A"}]},
                           {"elements": [{"type": "objective", "id": "OBJ2", "kind": "clear", "pos": [5, 5], "location": "B"}]}]}
        ops25.ensure_cqb(plan)
        added = [e for e in plan["phases"][1]["elements"] if e["type"] == "stronghold"]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["pos"], [5, 5])
        self.assertTrue(added[0]["cqb"])

    def test_nothing_when_there_is_one(self):
        plan = {"phases": [{"elements": [{"type": "stronghold", "count": 7, "cqb": True}]}]}
        self.assertEqual(ops25.ensure_cqb(plan), "")


# ---------------------------------------------------------------- diversions timing
class FakeStore:
    def __init__(self, state="ACTIVE"):
        self.op = {"id": "OP1", "state": state, "name": "Lost Parcel", "contract": {"premise": {"premise": "smugglers"}}}
        self.objs = [{"id": "O1", "status": "active", "site": {"pos": [5000, 5000]}, "name": "warehouse"}]

    def current_op(self):
        return self.op

    def objectives(self, oid):
        return self.objs


class FakeCtl:
    def __init__(self, state="ACTIVE"):
        self.store = FakeStore(state)


class FakeState:
    def __init__(self):
        self.pos = {"mahdi": [1000, 1000]}

    def players(self):
        return [{"name": n, "pos": p, "alive": True} for n, p in self.pos.items()]

    def resolve(self, v, a=0, b=0):
        return [1000, 1000] if str(v).upper() == "HQ" else None

    def ready(self):
        return True


class TestDiversionTiming(unittest.TestCase):
    def make(self):
        st = FakeState()
        ctx = {"controller": FakeCtl(), "state": st, "v022": {}}
        d = travel25.Diversions(ctx, {"v025": {"diversions": 2, "diversion_gap_s": 150}})
        d.view = lambda: {"sits": [{"player": "mahdi", "pos": st.pos["mahdi"]}], "driving": [{"player": "mahdi"}], "contact": [],
                          "hurt": [], "flying": [], "air_transport": [], "base": [1000, 1000], "op": None, "far": []}
        return d, st

    def test_not_at_hq_not_at_objective_only_when_moving(self):
        d, st = self.make()
        t0 = time.time()
        self.assertFalse(d.due(t0)[0])                     # first look: op just went live
        d.live_t = t0 - 120
        self.assertEqual(d.due(t0)[1], "still at HQ")
        st.pos["mahdi"] = [2500, 2500]
        self.assertEqual(d.due(t0)[1], "not travelling")    # no track yet
        st.pos["mahdi"] = [2800, 2800]
        ok, why = d.due(t0 + 50)                            # 420 m in 50 s
        self.assertEqual(why, "settling")
        st.pos["mahdi"] = [3000, 3000]
        self.assertTrue(d.due(t0 + 70)[0])
        st.pos["mahdi"] = [4700, 4800]                     # near the objective
        self.assertEqual(d.due(t0 + 75)[1], "at the objective")

    def test_plan_diversion_first(self):
        d, _ = self.make()
        from zeus22.opfile import Plan

        class P:
            events = [{"id": "E2", "kind": "diversion", "what": "A farmer's donkey cart threw a wheel"}]
        d.ctx["v022"]["plan"] = P()
        card, ev = d.next_card(d.view())
        self.assertEqual(card, "livestock")
        self.assertEqual(ev["id"], "E2")
        del Plan

    def test_bombers_only_with_the_story(self):
        d, _ = self.make()
        self.assertFalse(d.bombers_ok())
        d.ctx["controller"].store.op["contract"]["premise"]["premise"] = "insurgents hold the town"
        self.assertTrue(d.bombers_ok())


# ---------------------------------------------------------------- approval
class ApproveCtl:
    def __init__(self, state):
        self.cur = {"id": "OP9", "state": state, "name": "x"}
        self.done = []
        self.c = {}
        self.said = []
        outer = self

        class Out:
            def say(self, line, voice, who):
                outer.said.append(line)
        self.out = Out()

        class S:
            def current_op(self_inner):
                return outer.cur
        self.store = S()

    def is_admin(self, who):
        return who == "operator"

    def handle_chat(self, who, text, channel):
        self.done.append(("orig", who, text))
        return None

    def approve(self, oid, who):
        self.done.append(("approve", oid, who))
        return "approved"

    def launch(self, oid, who):
        self.done.append(("launch", oid, who))
        return "launched"

    def status_line(self):
        return "Lost Parcel is waiting"


class TestApproval(unittest.TestCase):
    def make(self, state="AWAITING_ADMIN"):
        ctl = ApproveCtl(state)

        class St:
            def players(self):
                return [{"name": "mahdi"}, {"name": "amsid"}]
        ctx = {"state": St(), "controller": ctl}
        v25 = {"chat": [], "replaced": {}}
        ops25._approval(ctx, {"admins": []}, {"anyone_can_approve": True}, {}, v25, ctl)
        return ctl

    def test_any_player_go_approves(self):
        for t in ("go", "@zeus I AM AN ADMIN GO", "Zeus can you start building the op?", "Zeus goooo"):
            ctl = self.make()
            self.assertEqual(ctl.handle_chat("amsid", t, "global"), "approved", t)

    def test_ready_go_launches(self):
        ctl = self.make("READY")
        self.assertEqual(ctl.handle_chat("mahdi", "go", "global"), "launched")

    def test_no_new_plan_while_live(self):
        ctl = self.make("ACTIVE")
        r = ctl.handle_chat("mahdi", "Zeus make an operation to rescue the pilot", "global")
        self.assertEqual(r, "Lost Parcel is waiting")
        self.assertNotIn("orig", [d[0] for d in ctl.done])

    def test_strangers_cannot(self):
        ctl = self.make()
        self.assertFalse(ctl.is_admin("Michalis Lara"))


class TestLandmarks(unittest.TestCase):
    def test_missing_landmark_is_never_a_failure(self):
        class C:
            def bind(self, plan, prem, found):
                return plan, {"mandatory": ["warehouse"], "notes": []}
        c = C()
        ops25._no_fail_landmarks(c)
        plan = {"phases": [{"elements": [{"type": "stronghold", "count": 3, "location": "Gravia"}]}]}
        _plan, probs = c.bind(plan, {}, {})
        self.assertEqual(probs["mandatory"], [])
        self.assertTrue(plan["phases"][0]["elements"][0]["cqb"])          # plan-file plans get their CQB building too
        self.assertIn("warehouse", probs["notes"][0])


class TestArea(unittest.TestCase):
    def test_player_named_town_is_kept_and_labels_are_not_towns(self):
        from zeus23 import ops23
        got = {}

        def prev(c, vv, prem, towns):
            got["towns"] = towns
            got["places"] = [p["name"] for p in vv["features"].places]
            return "prev"
        ops23.fix_area = prev
        v25 = {"chat": []}
        ops25._area({}, {}, v25)

        class MF:
            places = [{"name": "factory", "type": "NameLocal"}, {"name": "Gravia", "type": "NameVillage"},
                      {"name": "Kalithea", "type": "NameVillage"}]
        mf = MF()
        prem = {"area": "Gravia"}
        self.assertEqual(ops23.fix_area({}, {"features": mf}, prem, ["factory", "Gravia", "Kalithea"]), "prev")
        self.assertEqual(got["towns"], ["Gravia", "Kalithea"])
        self.assertNotIn("factory", got["places"])
        self.assertEqual(len(mf.places), 3)                  # restored
        v25["chat"].append((time.time(), "amsid", "gravia literally has a warehouse midway between it and the terminal"))
        self.assertIn("kept Gravia", ops23.fix_area({}, {"features": mf}, prem, ["Gravia"]))


class TestMarkers(unittest.TestCase):
    def test_only_the_last_done_leg(self):
        from zeus25.app25 import progress_markers
        items = progress_markers([0, 0], [[0, 1000], [1000, 1000], [2000, 1000]], [3000, 1000], "Bring Marsh home")
        grey = [i for i in items if i[2] == "mil_arrow" and i[3] == "ColorGrey"]
        self.assertEqual(len(grey), 1)
        self.assertLessEqual(len(items), 4)


class TestNotes(unittest.TestCase):
    def test_note_command_saves_and_is_not_an_order(self):
        import zeus_v020 as z
        keep_q, keep_root = z.queue, z.ROOT
        tmp = Path(tempfile.mkdtemp())
        try:
            z.ROOT = tmp
            ops25._notes(z, {"controller": None})
            q = z.queue.Queue()
            q.put("/note attach put the crate 1 m too high")
            q.put("hello")
            self.assertEqual(q.get_nowait(), "hello")
            files = list((tmp / "logs").glob("notes_*.md"))
            self.assertEqual(len(files), 1)
            self.assertIn("1 m too high", files[0].read_text(encoding="utf-8"))
        finally:
            z.queue, z.ROOT = keep_q, keep_root


class TestMission(unittest.TestCase):
    def test_files(self):
        if not MISSION.exists():
            self.skipTest("mission folder not next to the agent")
        s25 = (MISSION / "aizeus25.sqf").read_text(encoding="utf-8")
        for f in ("AIZ25_fnc_bigBuilding", "AIZ25_fnc_cqbFill", "AIZ25_fnc_bomber", "AIZ25_fnc_mapJanitor", "AIZ25_fnc_giveKit",
                  "AIZ25_fnc_vehRole"):
            self.assertIn(f + " = {", s25)
        self.assertIn('execVM "aizeus25_init.sqf"', (MISSION / "init.sqf").read_text(encoding="utf-8"))
        self.assertNotIn("AIZ24_clearSpotOrig", (MISSION / "aizeus24.sqf").read_text(encoding="utf-8"))
        self.assertIn("if (count _q == 2) then", (MISSION / "aizeus15.sqf").read_text(encoding="utf-8"))
        self.assertEqual(s25.count("{"), s25.count("}"))
        self.assertEqual(s25.count("["), s25.count("]"))


# ---------------------------------------------------------------- the whole agent
class FakeQ:
    def __init__(self):
        self.calls = []

    def __call__(self, expr, spawn=False, timeout=None):
        self.calls.append(expr)
        if "AIZ25_fnc_vehRole" in expr:
            return {"ok": True, "role": "ammo", "cls": "B_Truck_01_ammo_F", "name": "HEMTT Ammo"}
        if "AIZ15_fnc_replaceVeh" in expr:
            return {"ok": True, "key": "V31", "name": "M977A4 (Ammo)", "old": "HEMTT Ammo", "dir": 224, "pos": [1, 2], "fits": False}
        if "AIZ25_fnc_bigBuilding" in expr:
            return {"ok": True, "key": "B77", "n": 22, "name": "Office", "pos": [100, 100]}
        if "AIZ25_fnc_cqbFill" in expr:
            return {"ok": True, "group": "P90", "units": 7, "building": "B77", "pos": [100, 100], "floors": 3, "roamers": 2,
                    "skippedVisible": 0}
        if "AIZ25_fnc_giveKit" in expr:
            return {"ok": True, "to": "amsid", "kit": "SOCOM Operator"}
        if "AIZ23_fnc_seen" in expr:
            return {"ok": True, "seen": 0}
        if "AIZ24_fnc_offRoad" in expr:
            return {"ok": True, "pos": [100, 100], "moved": 0}
        return {"ok": True}


class TestV025Agent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("LOCALAPPDATA", None)
        import zeus_v025
        zeus_v025.install()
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

    def test_brain(self):
        b = self.ctx["director"]
        self.assertEqual(type(b).__name__, "Brain25")
        self.assertIn("DIVERSIONS ON THE WAY", b.system())
        self.assertIn("give_kit", b.tools_for("order"))
        self.assertIsNotNone(self.ctx.get("diversions"))

    def test_replace_keeps_the_job_and_the_place(self):
        tools = self.ctx["tools"]
        asked = []
        orig = tools._class_for
        tools._class_for = lambda words, kind: (asked.append(words) or ("rhsusf_M977A4_AMMO_usarmy_d", "M977A4 (Ammo)", ""))
        try:
            out = self.run_tool("replace_vehicle", {"vehicle": "V17", "with": "RHS HEMTT"})
        finally:
            tools._class_for = orig
        self.assertEqual(asked, ["RHS HEMTT ammo"])           # V024 turned the ammo HEMTT into a cargo truck
        self.assertIn("LEAVE IT", out)
        self.assertTrue(any("AIZ25_fnc_vehRole" in c for c in self.fq.calls))
        from zeus23 import tools23
        tools23.set_turn(self.ctx, {"kind": "chat", "text": "replace them with rhs, preserving position", "who": "amsid"})
        try:
            out = self.run_tool("place_vehicle", {"vehicle": "V31", "mode": "near"}, "chat:zeus")
        finally:
            tools23.set_turn(self.ctx, None)
        self.assertIn("REFUSED", out)

    def test_cqb_garrison(self):
        out = self.run_tool("garrison_building", {"building": "[100, 100]", "side": "east", "count": 6}, "designer")
        self.assertIn("CLOSE QUARTERS", out)
        self.assertIn("3 floor", out)

    def test_give_kit(self):
        out = self.run_tool("give_kit", {"player": "amsid", "kit": "rhsusf_socom_marsoc_teamleader", "to": "player"}, "chat:zeus")
        self.assertIn("SOCOM", out)
        self.assertTrue(any("AIZ25_fnc_giveKit" in c and "rhsusf_socom_marsoc_teamleader" in c for c in self.fq.calls))

    def test_objective_location(self):
        ctl = self.ctx["controller"]
        orig_cur, orig_objs = ctl.store.current_op, ctl.store.objectives
        ctl.store.current_op = lambda: {"id": "OPX", "state": "ACTIVE"}
        ctl.store.objectives = lambda oid: [{"id": "O3", "status": "active", "site": {"pos": [12543, 16403]}}]
        try:
            self.assertEqual(self.ctx["tools"]._loc("objective:O3"), [12543.0, 16403.0])
        finally:
            ctl.store.current_op, ctl.store.objectives = orig_cur, orig_objs


if __name__ == "__main__":
    unittest.main()
