"""V030 tests: the group budget, the QRF and the road home, find-it-yourselves, road fights and mines, the false guide,
unreliable locals, a fresh story each time - and the whole operation on the fake game. No game needed."""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_v028 as T28  # noqa: E402
import test_v029 as T29  # noqa: E402
from zeus28 import layout28, ops28  # noqa: E402
from zeus29 import shell29  # noqa: E402
from zeus30 import budget30, people30, qrf30, road30, search30, story30  # noqa: E402

CFG = dict(T29.CFG, v030={"players_default": 4, "difficulty": "normal", "qrf": True, "qrf_delay_s": 0, "wave_home": True,
                          "search": True, "search_circle_m": 350, "fight_share": 0.5, "mines_per_op": 1,
                          "false_guide_chance": 1.0, "unreliable_locals": 0.3, "fresh_story": True, "recent_ops": 6})


class Out:
    def __init__(self):
        self.said = []

    def say(self, text, voice="hq", to="all", *a, **k):
        self.said.append((voice, text))


class RecTools(T28.FakeTools):
    def run(self, name, args, who="x"):
        self.calls.append((name, dict(args), who))
        if name == "qrf":
            return f"QRF P{len(self.calls)} left [1,2] in truck V9 for {args['to']}, ETA ~2 min"
        if name == "place_units":
            return "placed group P77: 4 units"
        return "ok"

    def _q(self, expr, spawn=False, timeout=None):
        if "AIZ13_fnc_roadside" in expr:
            return {"ok": True, "left": [100, 100], "right": []}
        return {"ok": True}

    def _loc(self, v):
        if isinstance(v, (list, tuple)):
            return list(v) + [0]
        raise ValueError(v)


# ====================================================================== the budget
class TestBudget(unittest.TestCase):
    def test_players_from_the_request(self):
        self.assertEqual(budget30.requested_players("start the new op, consider it is done for 4 peoeple"), 4)
        self.assertEqual(budget30.requested_players("we're three players tonight"), 3)
        self.assertEqual(budget30.requested_players("mahdi, solo rifleman (RHS)"), 0)
        self.assertEqual(budget30.requested_difficulty("make it harder please"), "hard")

    def test_numbers_for_four(self):
        b = budget30.budget30(4)
        self.assertEqual((b["final_count"], b["qrf"], b["wave_home"], b["lead_guards"]), (13, 10, 6, "fireteam"))
        self.assertGreater(budget30.budget30(4, "hard")["final_count"], b["final_count"])
        self.assertLess(budget30.budget30(1)["final_count"], b["final_count"])

    def test_apply_adds_patrols(self):
        plan, _ = layout28.build(T28.lost_parcel(), T28.FakeEnv(players=4))
        budget30.apply_budget(plan, budget30.budget30(4))
        forces = [e for ph in plan["phases"] for e in ph["elements"] if e["type"] == "force"]
        self.assertTrue(any(e.get("_v030") for e in forces))
        self.assertTrue(all(e["composition"] == "fireteam" for e in forces if str(e.get("description")).startswith("patrol around")))


# ====================================================================== the QRF and the road home
def qrf_rig(players):
    ctl = T28.FakeCtl()
    oid = T28.make_op(ctl, plan={"_v028": True, "budget": budget30.budget30(4), "sites": {"O3": {"town": "Kalithea"}}})
    for o in ctl.store.objectives(oid):
        o["info"] = dict(o["info"], kind={"O3": "rescue", "O4": "extract"}.get(o["id"], "reach"))
        if o["id"] == "O3":
            o["status"], o["site"] = "active", dict(o["site"], pos=[17800, 18200])
        ops28.update_obj(ctl.store, oid, o)
        ctl.store.set_objective(oid, o["id"], "active" if o["id"] == "O3" else o["status"])
    ctl.out = Out()
    tools = RecTools()
    st = types.SimpleNamespace(players=lambda: [{"name": "mahdi", "pos": list(p)} for p in players], objectives=lambda: [])
    ctx = {"tools": tools, "state": st, "controller": ctl}
    return ctl, oid, tools, ctx, st


class TestQrf(unittest.TestCase):
    def test_warn_then_send_from_the_far_side(self):
        pos = [[17700, 18200]]
        ctl, oid, tools, ctx, st = qrf_rig(pos)
        q = qrf30.Qrf(ctx, CFG, {})
        q.tick(ctl, ctl.store.op(oid))
        self.assertIn("Intercepted radio", ctl.out.said[-1][1])
        q.tick(ctl, ctl.store.op(oid))
        sent = [c for c in tools.calls if c[0] == "qrf"]
        self.assertEqual(sum(c[1]["size"] for c in sent), 10)
        for c in sent:
            self.assertGreater(c[1]["from"][0], 17800)      # players are west of the site: the trucks come from the east
            self.assertGreaterEqual(math.dist(c[1]["from"], pos[0]), 700)
        q.tick(ctl, ctl.store.op(oid))
        self.assertEqual(len([c for c in tools.calls if c[0] == "qrf"]), len(sent))   # once

    def test_nothing_while_far(self):
        ctl, oid, tools, ctx, st = qrf_rig([[15000, 17000]])
        qrf30.Qrf(ctx, CFG, {}).tick(ctl, ctl.store.op(oid))
        self.assertEqual(ctl.out.said, [])

    def test_road_home(self):
        ctl, oid, tools, ctx, st = qrf_rig([[16500, 17700]])
        ctl.store.set_objective(oid, "O3", "done")
        ctx["diversions"] = types.SimpleNamespace(_ahead_road=lambda name, d: {"pos": [16000, 17500], "dir": 250})
        qrf30.Qrf(ctx, CFG, {}).tick(ctl, ctl.store.op(oid))
        names = [c[0] for c in tools.calls]
        self.assertIn("build_set", names)
        self.assertIn("place_units", names)
        self.assertIn("checkpoint on your road home", ctl.out.said[-1][1])


# ====================================================================== find it yourselves
class TestSearch(unittest.TestCase):
    def test_circle_contains_the_site_but_is_not_centred_on_it(self):
        for oid in ("O1", "O2", "O7"):
            c = search30.circle_centre(oid, [1000, 1000], 350)
            d = math.dist(c, [1000, 1000])
            self.assertTrue(60 < d < 350, d)
            self.assertEqual(c, search30.circle_centre(oid, [1000, 1000], 350))   # stable

    def test_describe_only_real_things(self):
        s = search30.describe("the 2-storey house", [1000, 1200], "Kalithea", [1000, 1000], {"church": [1050, 1250], "docks": [3000, 3000]})
        self.assertEqual(s, "a 2-storey house on the north side of Kalithea, near the church")

    def test_clues_describe_and_no_exact_reveal(self):
        prem = T28.lost_parcel()
        env = T29.SpreadEnv()
        plan, _ = layout28.build(prem, env)
        search30.plan_clues({}, plan, prem, env)
        blob = json.dumps(plan["phases"])
        self.assertNotIn("reveal_pos", blob)
        self.assertIn("2-storey house", plan["clue_line"])
        self.assertIn("Kalithea", plan["clue_line"])

    def test_small_town_hunt(self):
        class Cramped(T28.FakeEnv):
            def sites(self, pos, purpose, n=6, min_m=0, max_m=600):
                if purpose not in ("building", "hostage"):
                    return super().sites(pos, purpose, n, min_m, max_m)
                out = []
                for i in range(min(n, 40)):
                    ang, d = i * 0.7, 20 + i * 5
                    out.append({"id": f"C{i}", "kind": "building", "pos": [pos[0] + d * math.sin(ang), pos[1] + d * math.cos(ang)],
                                "extra": ["", [10, 10], 2, 8, 0, "house"]})
                return out
        saved = shell29.plan_shell
        try:
            prem = T28.lost_parcel()
            plan, _ = layout28.build(prem, Cramped())
            self.assertEqual(saved(dict(plan), prem, Cramped(), T29.CFG["v029"]), ["hunt: no other building in town - the final site is fixed"])
            search30.better_hunt(shell29, CFG)
            notes = shell29.plan_shell(plan, prem, Cramped(), dict(T29.CFG["v029"], shell_gap_m=180))
            self.assertEqual(len(plan["shell"]["cands"]), 3, notes)
        finally:
            shell29.plan_shell = saved

    def test_markers_circles_and_no_target(self):
        from zeus24 import app24
        ctl = T28.FakeCtl()
        oid = T28.make_op(ctl)
        for o in ctl.store.objectives(oid):
            o["info"] = dict(o["info"], kind={"O3": "rescue", "O4": "extract"}.get(o["id"], "reach"))
            ops28.update_obj(ctl.store, oid, o)
        ctl.store.set_objective(oid, "O3", "active")
        search30.install_markers({}, ctl, {}, CFG)
        items = app24.progress_markers(None, [], None, "")
        self.assertEqual([i[1] for i in items].count("ELLIPSE"), 2)
        self.assertFalse(any(i[6] == "Target" for i in items))
        self.assertFalse(any(i[1] == "ICON" and i[2] == "mil_objective" for i in items))

    def test_npcs_describe_instead_of_pointing(self):
        ctl, oid, tools, ctx, st = qrf_rig([[0, 0]])
        v30 = {}
        search30.install_npc_guard(ctx, ctl, v30)
        r = tools.run("puppet", {"npc": "N5", "state": "lead", "to": [17790, 18190]}, "chat:npc")
        self.assertIn("PART of the way", r)
        r = tools.run("directions", {"from": "N5", "to": [17810, 18200], "mark": True}, "chat:npc")
        self.assertIn("DESCRIBE", r)
        tools.run("directions", {"from": "N5", "to": [17500, 18200], "mark": True}, "chat:npc")
        self.assertFalse(tools.calls[-1][1]["mark"])                 # near it: words only, no marker
        self.assertEqual(tools.run("puppet", {"npc": "N5", "state": "lead", "to": [15000, 17000]}, "chat:npc"), "ok")
        self.assertEqual(tools.run("puppet", {"npc": "N5", "state": "lead", "to": [17790, 18190]}, "director"), "ok")


# ====================================================================== the road
class TestRoad(unittest.TestCase):
    def test_half_fights_and_one_mine_at_most(self):
        import random
        rnd = random.Random(4)
        cards = [road30.pick(True, [], rnd.random, 0.5, 0, 3) for _ in range(400)]
        fights = sum(c in road30.FIGHTS_CAR for c in cards)
        self.assertTrue(150 < fights < 250, fights)
        self.assertNotIn("ied", cards)                               # no mines left
        self.assertNotIn("ied", [road30.pick(True, [], lambda: 0.0, 0.5, 1, 0) for _ in range(5)])   # never the first
        self.assertEqual(road30.pick(True, [], lambda: 0.0, 0.5, 1, 2), "ied")

    def test_ied_signposted_and_announced(self):
        from zeus26 import travel26
        saved = (travel26.Diversions26.next_card, travel26.Diversions26.play)
        try:
            road30.install({}, CFG, {})
            d = travel26.Diversions26.__new__(travel26.Diversions26)
            calls = []
            d._ahead_road = lambda name, dist: {"pos": [500, 500], "dir": 0}
            d._run = lambda name, a: calls.append((name, a)) or "IED T85 (IEDLandSmall_F) at [500, 500]"
            ok, text, line = travel26.Diversions26.play(d, "ied", {"driving": [{"player": "mahdi"}], "sits": []})
            self.assertTrue(ok)
            self.assertTrue(calls[0][1]["marked"])
            self.assertIn("buried", line)
        finally:
            travel26.Diversions26.next_card, travel26.Diversions26.play = saved


# ====================================================================== people
class TestPeople(unittest.TestCase):
    def test_false_guide_and_trap(self):
        prem = T28.lost_parcel()
        env = T29.SpreadEnv()
        plan, _ = layout28.build(prem, env)
        shell29.plan_shell(plan, prem, env, T29.CFG["v029"])
        n = people30.plan_guide({}, plan, prem, env, CFG["v030"], ["mahdi"])
        self.assertTrue(n.startswith("false guide"), n)
        t = plan["trap"]
        secret = [c["pos"] for c in plan["shell"]["cands"]]
        self.assertTrue(all(math.dist(t["trap"], s) >= 400 for s in secret))
        g = [e for e in plan["phases"][0]["elements"] if e.get("_v030_guide")]
        self.assertEqual(len(g), 1)
        self.assertIn("SECRET", g[0]["informant_knowledge"])
        inf = [e for ph in plan["phases"] for e in ph["elements"] if e.get("type") == "civilians" and not e.get("_v030_guide")]
        self.assertIn(t["name"], inf[0]["informant_knowledge"])     # the real informant distrusts him
        self.assertFalse(any("Kostas" == w for w in t["name"].split()))

    def test_the_guide_leads_into_the_trap(self):
        ctl, oid, tools, ctx, st = qrf_rig([[0, 0]])
        ctl.store.update_op(oid, plan={"_v028": True, "trap": {"name": "Spyros Galanis", "town": "Kalithea", "pos": [17700, 18000],
                                                                "trap": [18400, 18700], "comp": "fireteam"}})
        c = dict(ctl.store.op(oid)["contract"], v030_trap={"key": "N61"})
        ctl.store.update_op(oid, contract=c)
        g = people30.Guide(ctx, CFG, ctl, {})
        a = g.on_tool("puppet", {"npc": "N61", "state": "lead", "to": [17800, 18200]})
        self.assertEqual(a["to"], [18400, 18700])
        self.assertTrue(any(c[0] == "place_units" for c in tools.calls))
        n = len(tools.calls)
        g.on_tool("puppet", {"npc": "N61", "state": "lead", "to": [17800, 18200]})
        self.assertEqual(len([c for c in tools.calls[n:] if c[0] == "place_units"]), 0)   # built once
        st.players = lambda: [{"name": "mahdi", "pos": [18350, 18650]}]
        g.tick()
        self.assertEqual(tools.calls[-1][0], "civ_react")

    def test_unreliable_locals(self):
        s = people30.NpcSys("Persona: {npc_persona} {npc_name}")
        people30.NpcSys.share = 0.5
        hits = sum("NOT A RELIABLE" in s.format(npc_name=f"Yannis (npc key N{i})", npc_persona="a baker", npc_knowledge="") for i in range(200))
        self.assertTrue(60 < hits < 140, hits)
        self.assertNotIn("NOT A RELIABLE", s.format(npc_name="Kostas (npc key N1)", npc_persona="the informant", npc_knowledge=""))


# ====================================================================== the story
class TestStory(unittest.TestCase):
    def test_recent_and_fresh(self):
        with tempfile.TemporaryDirectory() as d:
            ops = Path(d) / "Agent_V099" / "operations"
            ops.mkdir(parents=True)
            (ops / "a.plan.json").write_text(json.dumps({"premise": {"title": "Old One", "type": "rescue", "area": "Kalithea",
                                                                     "characters": [{"name": "Kostas Vlachos"}]}}))
            ctl = types.SimpleNamespace(store=types.SimpleNamespace(ops=lambda n: []))
            rec = story30.recent_ops(ctl, 6, root=d)
            self.assertEqual(rec[0]["title"], "Old One")

    def test_fresh_opfile(self):
        from zeus22 import opfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "operation.json"
            p.write_text(json.dumps({"briefing": "x", "zeus_only": ["a fishing town with docks"], "players": "mahdi, solo rifleman"}))
            op = opfile.OperationFile(p)
            ctx = {"v022": {"opfile": op}, "state": types.SimpleNamespace(players=lambda: [{"name": "mahdi"}])}
            story30.fresh_opfile(ctx, CFG, "make us an op for 4 people", "mahdi")
            data = json.loads(p.read_text())
            self.assertEqual(data["zeus_only"], "")
            self.assertTrue(data["players"].startswith("4 players"))
            self.assertTrue((Path(d) / "operation_owner_backup.json").exists())

    def test_no_story_in_the_prompts(self):
        from zeus18 import premise as P
        from zeus22 import planner
        saved = (P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise, planner.EVENTS_SYS)
        try:
            ops28._premise(types.SimpleNamespace(), {})
            self.assertIn("courier van", P.PREMISE_SYS)                  # V028's worked example
            ctl = types.SimpleNamespace(store=types.SimpleNamespace(ops=lambda n: []), _premise_call=lambda s, p: (s, p),
                                        request=lambda *a, **k: None)
            story30.install({"tools": RecTools()}, CFG, ctl, {})
            for text in (P.PREMISE_SYS, P.REVISE_SYS, planner.EVENTS_SYS):
                self.assertNotIn("courier", text)
                self.assertNotIn("Kostas", text)
                self.assertNotIn("one van", text)
            from zeus29 import app29
            self.assertNotIn("Kalithea", app29.V029_RULES)
            sysmsg, payload = ctl._premise_call("SYS", {"REQUEST": "x"})
            self.assertIn("V030 VARIETY", sysmsg)
        finally:
            P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise, planner.EVENTS_SYS = saved

    def test_guards(self):
        tools = RecTools()
        cmd = types.SimpleNamespace(enabled=True, name="General Harlan")
        ctx = {"tools": tools, "v029": {"ace": {"arsenal": [1, 2]}, "commander": cmd}}
        story30._guards(ctx, CFG, None, {})
        self.assertTrue(tools.run("arsenal_box", {"location": "player:mahdi"}, "chat:zeus").startswith("REFUSED"))
        self.assertTrue(tools.run("garrison_building", {"side": "west", "what": "officer", "description": "Base commander and staff"},
                                  "director").startswith("REFUSED"))
        self.assertEqual(tools.run("place_units", {"side": "east", "description": "patrol"}, "director"), "placed group P77: 4 units")


# ====================================================================== the whole operation on the fake game
class TestControllerV030(T29.TestControllerHunt):
    def setUp(self):
        super().setUp()
        r = self.r
        r.cfg.update(CFG)
        self.v30 = r.ctx.setdefault("v030", {})
        r.ctl.out = r.out
        budget30.install(r.ctx, r.cfg, r.ctl, self.v30)
        qrf30.install(r.ctx, r.cfg, r.ctl, self.v30)
        search30.install_found(r.ctx, r.ctl, self.v29, self.v30)

    def test_the_target_is_at_the_last_place_checked(self):
        pass

    def test_hunt_then_qrf(self):
        r = self.r
        from zeus18 import premise as P
        prem, _ = P.clean_premise(T28.lost_parcel(), list(T28.TOWNS))
        r.ctl.request("file for 4 people", "operator", "console", "file", premise=dict(prem), approved=True)
        cur = r.ticks(60, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE")
        sh = r.store.op(cur["id"])["plan"]["shell"]
        r.store.set_objective(cur["id"], "O1", "done")
        r.ticks(8)
        c1, c2, c3 = sh["cands"]
        r.state.pos["mahdi"] = list(c1["pos"])
        r.ticks(6)
        r.state.pos["mahdi"] = [c2["pos"][0] + 200, c2["pos"][1]]
        r.ticks(6)
        r.state.pos["mahdi"] = list(c2["pos"])
        r.ticks(12)
        self.assertNotIn("v030_qrf", r.store.op(cur["id"])["contract"])        # not yet: nobody at the real place
        r.state.pos["mahdi"] = [c3["pos"][0] + 40, c3["pos"][1]]
        r.ticks(4)
        q = r.store.op(cur["id"])["contract"].get("v030_qrf") or {}
        self.assertIn(q.get("stage"), ("warned", "sent", "failed"))
        self.assertIn("Intercepted radio", r.said())
        self.assertTrue(r.store.op(cur["id"])["contract"]["v029_shell"].get("found"))


# ---------------------------------------------------------------------- leave the shared modules as other tests expect them
_SAVED = {}


def setUpModule():
    T29.setUpModule()
    import zeus_v020 as z
    from zeus25 import travel25
    from zeus26 import travel26
    _SAVED.update(budget=layout28.budget, env=ops28.LiveEnv, cards=list(travel25.CAR_CARDS), npc=z.ROLE_SYS["npc"],
                  nc=travel26.Diversions26.next_card, play=travel26.Diversions26.play, shell=shell29.plan_shell)


def tearDownModule():
    T29.tearDownModule()
    import zeus_v020 as z
    from zeus25 import travel25
    from zeus26 import travel26
    layout28.budget, ops28.LiveEnv = _SAVED["budget"], _SAVED["env"]
    travel25.CAR_CARDS[:] = _SAVED["cards"]
    z.ROLE_SYS["npc"] = _SAVED["npc"]
    travel26.Diversions26.next_card, travel26.Diversions26.play = _SAVED["nc"], _SAVED["play"]
    shell29.plan_shell = _SAVED["shell"]


if __name__ == "__main__":
    unittest.main()
