"""V026 offline tests [SIM]: the fixes from the V025 playtest (2026-11-20). The game's answers are faked here."""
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

from zeus26 import app26, objectives26, travel26  # noqa: E402

MISSION = ROOT.parent / "mission" / "AI_ZEUS_TEST_ALTIS_V030.Altis"
if not MISSION.exists():
    MISSION = ROOT.parent / "mission"
if not MISSION.exists():
    MISSION = ROOT.parent.parent / "mpmissions" / "AI_ZEUS_TEST_ALTIS_V028.Altis"
if not MISSION.exists():
    MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V028.Altis"


class TestNames(unittest.TestCase):
    def test_first_name_finds_the_character(self):
        self.assertEqual(objectives26.who_in("Meet Kostas at the edge of the docks", ["Benny Marsh", "Kostas Vlachos"]), "Kostas Vlachos")
        self.assertEqual(objectives26.who_in("Clear the fish warehouse", ["Kostas Vlachos"]), "")


class TestJumps(unittest.TestCase):
    def test_respawn_and_teleport_do_not_count(self):
        j = objectives26.Jumps()
        t = 1000.0
        j.update([{"name": "mahdi", "pos": [17800, 18100]}], t)
        j.update([{"name": "mahdi", "pos": [15190, 17350]}], t + 5)       # respawned at HQ
        self.assertFalse(j.ok("mahdi", t + 10))
        self.assertTrue(j.ok("mahdi", t + 200))
        j.update([{"name": "amsid", "pos": [0, 0]}], t)
        j.update([{"name": "amsid", "pos": [0, 150]}], t + 10)             # driving
        self.assertTrue(j.ok("amsid", t + 11))


# ---------------------------------------------------------------- the task checks
class Store:
    def __init__(self, objs):
        self.objs = objs
        self.facts = []

    def objectives(self, oid):
        return [dict(o) for o in self.objs]

    def set_objective(self, oid, i, status):
        for o in self.objs:
            if o["id"] == i:
                o["status"] = status

    def add_fact(self, *a):
        self.facts.append(a)

    def elements(self, oid):
        return []


class Out:
    def __init__(self):
        self.said = []

    def say(self, line, *a, **k):
        self.said.append(line)


class Ctl:
    def __init__(self, objs, true_types=()):
        self.store = Store(objs)
        self.out = Out()
        self.true_types = set(true_types)
        self.debriefed = None

    def _hq(self):
        return [15000, 17000]

    def _pred(self, p, op):
        return (p or {}).get("type") in self.true_types

    def _events(self, t):
        return []

    def _activate_fallback(self, op, o):
        pass

    def _debrief(self, op, how):
        self.debriefed = how


def obj(i, status="pending", prereq=(), pos=(17000, 18000), succ="intel_found", optional=False):
    return {"id": i, "name": f"task {i}", "status": status, "prereq": list(prereq), "site": {"pos": list(pos)},
            "success": {"type": succ}, "failure": {}, "fallbacks": [], "optional": optional, "info": {}}


class TestEvaluate(unittest.TestCase):
    def test_waiting_tasks_are_not_checked(self):
        ctl = Ctl([obj("O1", "active", succ="x"), obj("O3", prereq=["O2"]), obj("O2", prereq=["O1"], succ="x")], {"intel_found"})
        objectives26.evaluate(ctl, {"id": "OP"})
        st = {o["id"]: o["status"] for o in ctl.store.objs}
        self.assertEqual(st["O3"], "pending")                # V025: "Recover the grey case: done" from the van's notebook
        self.assertFalse(ctl.out.said)

    def test_home_only_after_the_rest(self):
        ctl = Ctl([obj("O2", "active", succ="x"), obj("O4", "active", pos=(15050, 17020), succ="players_near")], {"players_near"})
        objectives26.evaluate(ctl, {"id": "OP"})
        self.assertEqual(ctl.store.objs[1]["status"], "active")
        ctl.store.objs[0]["status"] = "done"
        objectives26.evaluate(ctl, {"id": "OP"})
        self.assertEqual(ctl.store.objs[1]["status"], "done")
        self.assertEqual(ctl.debriefed, "success")


class Reg:
    def __init__(self):
        self.ents = {"V48": {"x": 17169, "y": 18743, "state": "alive"}, "K31": {"x": 17827, "y": 18116, "state": "alive"},
                     "N33": {"x": 17827, "y": 18129, "state": "alive"}}
        self.met = {}

    def entity(self, k):
        return self.ents.get(k)

    def lookup(self, t, n=4):
        return [{"_type": "character", "key": "N33", "name": "Kostas Vlachos"}] if t.lower() in ("kostas", "vlachos", "kostas vlachos") else []

    def near(self, pos, r, kinds=None):
        import math
        return [e for e in self.ents.values() if math.dist(pos, [e["x"], e["y"]]) <= r]


class EvCtl:
    def __init__(self, events):
        self.events = events

    def _events(self, t):
        return [e for e in self.events if e["type"] == t]


class TestChecks(unittest.TestCase):
    def test_intel_must_be_near_the_task(self):
        ctx = {"registry": Reg()}
        notebook = {"type": "intel_found", "data": {"key": "V48", "title": "Benny's notebook", "text": "Kostas at the harbour"}}
        p = {"type": "search_near", "pos": [17782, 18055], "r": 250, "words": "Recover the grey case from the fish warehouse"}
        self.assertFalse(objectives26.searched_near(ctx, EvCtl([notebook]), {"id": "OP"}, p))
        p_van = {"type": "search_near", "pos": [17169, 18743], "r": 250, "words": "Search the abandoned van"}
        self.assertTrue(objectives26.searched_near(ctx, EvCtl([notebook]), {"id": "OP"}, p_van))

    def test_meet_needs_a_talk(self):
        ctx = {"registry": None}
        talk = {"type": "action_done", "data": {"kind": "talk", "name": "Kostas Vlachos", "by": "mahdi"}}
        self.assertFalse(objectives26.talked(ctx, EvCtl([]), "Kostas Vlachos"))
        self.assertTrue(objectives26.talked(ctx, EvCtl([talk]), "Kostas Vlachos"))

    def test_predicates(self):
        ctl = type("C", (), {})()
        ctl._predicates = lambda *a: ({"type": "orig"}, {}, [])
        ctl._pred = lambda p, op: False
        ctl._hq = lambda: [15000, 17000]
        ctl.evaluate_objectives = None

        class S:
            def current_op(self):
                return {"id": "OP", "contract": {"premise": {"characters": [{"name": "Kostas Vlachos"}]}}}
        ctl.store = S()
        objectives26.install({"controller": ctl}, {}, {})
        succ, fail, _ = ctl._predicates({"kind": "reach", "intent": "Meet Kostas at the edge of the docks"}, None, [], [15000, 17000], [17889, 18232])
        self.assertEqual(succ, {"type": "talked_to", "name": "Kostas Vlachos"})
        self.assertEqual(fail["type"], "character_dead")
        succ, _f, _ = ctl._predicates({"kind": "intel", "intent": "Recover the grey case"}, None, [], [15000, 17000], [17782, 18055])
        self.assertEqual(succ["type"], "search_near")
        succ, _f, _ = ctl._predicates({"kind": "reach", "intent": "Get back to HQ"}, None, [], [15000, 17000], [15000, 17000])
        self.assertEqual(succ["type"], "orig")


class TestEventWords(unittest.TestCase):
    def test_zone_capture_is_not_done(self):
        got = []
        d = type("D", (), {})()
        d.push_internal = lambda t, *a, **k: got.append(t)
        ctl = type("C", (), {})()

        class S:
            def current_op(self):
                return {"id": "OP"}

            def objectives(self, oid):
                return [{"id": "O4", "name": "Bring the grey case back to HQ", "status": "active", "success": {"type": "players_near"}}]
        ctl.store = S()
        objectives26._event_words({"director": d}, ctl)
        d.push_internal("EVENT: objective Bring the grey case back to HQ: enemy -> captured - react")
        self.assertIn("NOT the task done", got[0])


# ---------------------------------------------------------------- journeys
class TestLeg(unittest.TestCase):
    def test_half_way_and_two_on_long_ones(self):
        leg = travel26.Leg("O1", [0, 0], [0, 2200], 1)
        self.assertFalse(leg.due(1500))
        self.assertTrue(leg.due(1050))
        long = travel26.Leg("O2", [0, 0], [0, 3000], 2)
        self.assertEqual([int(m) for m in long.marks], [1950, 900])


class FStore:
    def __init__(self):
        self.op = {"id": "OP1", "state": "ACTIVE", "name": "x", "contract": {"premise": {}}}
        self.objs = [{"id": "O1", "status": "active", "site": {"pos": [0, 2200]}, "name": "van"}]

    def current_op(self):
        return self.op

    def objectives(self, oid):
        return self.objs


class FState:
    def __init__(self):
        self.pos = [0, 0]

    def players(self):
        return [{"name": "mahdi", "pos": list(self.pos), "alive": True}]

    def resolve(self, v, *a):
        return [0, 0]

    def ready(self):
        return True


class TestJourney(unittest.TestCase):
    def test_fires_half_way_whatever_the_road(self):
        st = FState()
        ctl = type("C", (), {})()
        ctl.store = FStore()
        d = travel26.Diversions26({"controller": ctl, "state": st, "v022": {}}, {"v025": {}, "v026": {}})
        d.view = lambda: {"sits": [{"player": "mahdi", "pos": st.pos}], "driving": [{"player": "mahdi"}], "contact": [], "hurt": [], "flying": []}
        t = 1000.0
        self.assertFalse(d.due(t)[0])                        # the journey is measured: 2200 m
        self.assertEqual(int(d.leg.len), 2200)
        st.pos = [400, 900]                                  # a side road, 1.3 km out
        self.assertFalse(d.due(t + 40)[0])
        st.pos = [300, 1200]                                 # past half way (rem ~1.04 km), still approaching
        ok, why = d.due(t + 60)
        self.assertTrue(ok, why)
        self.assertLessEqual(d.max_ahead, 900)
        st.pos = [0, 1700]
        d.leg.fired = 0
        self.assertEqual(d.due(t + 80)[1], "too close to the task")


# ---------------------------------------------------------------- map
class TestMap(unittest.TestCase):
    def test_arrows_from_the_last_task_turned_right(self):
        items = app26.progress_markers([0, 0], [[0, 1000]], [1000, 1000], "Meet Kostas")
        arrows = [i for i in items if i[2] == "mil_arrow"]
        self.assertEqual(len(arrows), 2)
        self.assertTrue(all(a[9] == 90 for a in arrows))     # east
        self.assertEqual(len(app26.progress_markers([0, 0], [], [1000, 1000], "first")), 1)   # nothing from HQ / players


class TestMission(unittest.TestCase):
    def test_files(self):
        if not MISSION.exists():
            self.skipTest("mission folder not next to the agent")
        s = (MISSION / "aizeus26.sqf").read_text(encoding="utf-8")
        for f in ("AIZ11_fnc_mapDraw", "AIZ26_fnc_bedY", "AIZ26_fnc_seat", "AIZ26_fnc_skill", "AIZ26_fnc_paint", "AIZ26_fnc_ambient",
                  "AIZ26_fnc_talkAction"):
            self.assertIn(f + " = {", s)
        self.assertIn("_m setMarkerDir _dir;", s)
        self.assertIn("EntityCreated", s)
        self.assertEqual(s.count("{"), s.count("}"))
        self.assertEqual(s.count("["), s.count("]"))
        self.assertIn('execVM "aizeus26_init.sqf"', (MISSION / "init.sqf").read_text(encoding="utf-8"))
        s24 = (MISSION / "aizeus24.sqf").read_text(encoding="utf-8")
        self.assertIn("AIZ26_fnc_bedY", s24)
        self.assertIn("AIZ26_fnc_seat", s24)
        self.assertIn("_o allowDamage false;", s24)


# ---------------------------------------------------------------- the whole agent
class FakeQ:
    def __init__(self):
        self.calls = []

    def __call__(self, expr, spawn=False, timeout=None):
        self.calls.append(expr)
        if "AIZ26_fnc_paint" in expr:
            if '"white"' in expr:
                return {"ok": True, "painted": "", "looks": ["Tan", "Black"]}
            return {"ok": True, "painted": "Black", "looks": ["Tan", "Black"]}
        if "AIZ23_fnc_seen" in expr:
            return {"ok": True, "seen": 1}
        if "AIZ5_fnc_spawnVeh" in expr or "spawnVehicle" in expr:
            return {"ok": True}
        return {"ok": True}


class TestV026Agent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("LOCALAPPDATA", None)
        import zeus_v026
        zeus_v026.install()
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
        cfg["v026"]["ambience"] = False
        cls.ctx = z.build(cfg, Router(cfg, {}, rt._SECRETS, rt.cprint))
        cls.fq = FakeQ()
        cls.ctx["tools"]._q = cls.fq

    def run_tool(self, name, args, who="director"):
        return self.ctx["tools"].run(name, args, who)

    def test_brain_and_runner(self):
        self.assertEqual(type(self.ctx["director"]).__name__, "Brain26")
        self.assertIn("A TASK IS DONE ONLY WHEN", self.ctx["director"].system())
        self.assertIsInstance(self.ctx["diversions"], travel26.Diversions26)

    def test_no_route_lines(self):
        self.assertIn("REFUSED", self.run_tool("mark", {"purpose": "route", "at": "[100, 100]", "label": "x", "subject": "x"}))

    def test_paint(self):
        t = self.ctx["tools"]
        self.assertIn("NOT white", app26._paint(t, {"description": "a white van"}, "Van (X, key V48) spawned EMPTY"))
        self.assertIn("PAINTED: Black", app26._paint(t, {"description": "a black van"}, "Van (X, key V48) spawned EMPTY"))
        self.assertIn("don't name its colour", app26._paint(t, {"description": "a van"}, "Van (X, key V48) spawned EMPTY"))


if __name__ == "__main__":
    unittest.main()
