"""V028 tests: spread-out layout with leads, budget, truth guards, the general's briefing, voice lines - no game needed."""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from zeus18.store import OpStore as Store  # noqa: E402
from zeus28 import approach28, layout28, ops28, voice28  # noqa: E402

TOWNS = {"Kalithea": [17800, 18200], "Telos": [16200, 17100], "Agios Petros": [19400, 17300], "Rodopoli": [18800, 16600],
         "Gravia": [14500, 17600], "Anthrakia": [16700, 16100]}
HQ = [15190, 17350]


class FakeEnv(layout28.Env):
    def __init__(self, players=1):
        self.hq, self.players, self.towns = HQ, players, list(TOWNS)
        self.used = []
        self.n = 0

    def town_pos(self, name):
        return TOWNS.get(name)

    def sites(self, pos, purpose, n=6, min_m=0, max_m=600):
        out = []
        kinds = {"roadblock": "road", "ambush": "road", "checkpoint": "road", "building": "building", "hostage": "building",
                 "market": "courtyard"}
        for i in range(6):
            self.n += 1
            ang = i * 1.1
            d = min_m + 60 + i * 40
            if d > max_m:
                continue
            out.append({"id": f"X{self.n}", "kind": kinds.get(purpose, "open"), "pos": [pos[0] + d * math.sin(ang), pos[1] + d * math.cos(ang)],
                        "extra": ["", [12, 9], 2, 4 + i, 0, "house"] if kinds.get(purpose) == "building" else 3, "dir": 90})
        return out

    def use(self, sid, by):
        self.used.append(sid)


def lost_parcel(same_town=False):
    return {"title": "Operation Lost Parcel", "type": "rescue", "area": "Kalithea", "premise": "A NATO courier van went off the coast "
            "road; the driver, Corporal Benny Marsh, is missing. The militia want the encryption laptop.",
            "player_goal": "Find Corporal Marsh and bring him home alive.",
            "characters": [{"name": "Kostas Vlachos", "role": "informant", "where_hint": "mends nets at the harbour", "town": "Agios Petros"},
                           {"name": "Benny Marsh", "role": "hostage", "where_hint": "a tired NATO corporal"}],
            "objectives": [{"id": "O1", "intent": "Search the wrecked courier van", "kind": "intel", "town": "Telos", "lead": True,
                            "clue": "the driver's notes name the militia's house", "prereq": []},
                           {"id": "O2", "intent": "Find Kostas Vlachos and win him over", "kind": "meet",
                            "town": "Telos" if same_town else "Agios Petros", "lead": True, "clue": "Kostas saw them drag a soldier off",
                            "prereq": []},
                           {"id": "O3", "intent": "Rescue Benny Marsh from the militia house", "kind": "rescue", "prereq": ["O1", "O2"],
                            "prereq_any": True},
                           {"id": "O4", "intent": "Bring Benny back to HQ", "kind": "extract", "prereq": ["O3"]}]}


def els(plan, ty=None):
    return [e for ph in plan["phases"] for e in ph["elements"] if ty is None or e["type"] == ty]


class TestLayout(unittest.TestCase):
    def test_spread_leads_final(self):
        plan, notes = layout28.build(lost_parcel(), FakeEnv())
        s = plan["sites"]
        self.assertEqual({k: v["town"] for k, v in s.items()}, {"O3": "Kalithea", "O1": "Telos", "O2": "Agios Petros"})
        self.assertGreaterEqual(layout28.site_gaps(plan), 800)
        self.assertEqual(plan["phases"][0]["trigger"], "start")
        final = next(p for p in plan["phases"] if p["name"].startswith("Final"))
        self.assertEqual(final["trigger"], "after_any:O1,O2")
        self.assertEqual(plan["phases"][-1]["trigger"], "after_all:O3")
        for e in els(plan):                                 # measured spots only, no offsets
            self.assertNotIn("offset_m", e)
            self.assertIn("pos", e)

    def test_one_van_with_the_clue_inside(self):
        plan, _ = layout28.build(lost_parcel(), FakeEnv())
        vans = els(plan, "vehicle")
        self.assertEqual(len(vans), 1)
        self.assertEqual(vans[0]["what"], "C_Van_01_box_F")
        self.assertTrue(vans[0]["site"].startswith("site:X"))
        self.assertEqual(vans[0]["intel"]["reveal_pos"], plan["sites"]["O3"]["pos"])
        self.assertIn("Kalithea", vans[0]["intel"]["text"])
        inf = els(plan, "civilians")
        self.assertEqual(len(inf), 1)
        self.assertEqual(inf[0]["informant_name"], "Kostas Vlachos")
        self.assertTrue(inf[0]["_stay"])
        self.assertIn("treated decently", inf[0]["informant_persona"])
        self.assertEqual(len(els(plan, "hostage")), 1)

    def test_final_is_a_building_to_clear(self):
        plan, _ = layout28.build(lost_parcel(), FakeEnv())
        st = els(plan, "stronghold")
        self.assertEqual(len(st), 1)
        self.assertGreaterEqual(st[0]["count"], 5)            # CQB
        self.assertEqual(next(e for e in els(plan, "objective") if e["_for"] == "O3")["kind"], "clear")
        self.assertEqual(len(els(plan, "ambience")), 1)        # one dressing, at the final site only

    def test_budget_solo_and_squad(self):
        solo, _ = layout28.build(lost_parcel(), FakeEnv(1))
        four, _ = layout28.build(lost_parcel(), FakeEnv(4))
        self.assertLessEqual(layout28.enemy_count(solo), 10)
        self.assertGreater(layout28.enemy_count(four), layout28.enemy_count(solo))
        self.assertLessEqual(layout28.enemy_count(four), 22)

    def test_two_leads_in_one_town_are_moved_apart(self):
        plan, notes = layout28.build(lost_parcel(same_town=True), FakeEnv())
        towns = [v["town"] for v in plan["sites"].values()]
        self.assertEqual(len(set(towns)), 3)
        self.assertTrue(any("too close" in n for n in notes))

    def test_leads_listed_for_the_briefing(self):
        plan, _ = layout28.build(lost_parcel(), FakeEnv())
        self.assertEqual([(l["id"], l["kind"]) for l in plan["leads"]], [("O1", "fight"), ("O2", "talk")])

    def test_unchain_undoes_v024(self):
        p = lost_parcel()
        p["objectives"][1]["prereq"] = ["O1"]               # V024 chained it
        p["objectives"][2]["prereq"] = ["O2"]
        ops28.unchain(p)
        self.assertEqual(p["objectives"][1]["prereq"], [])
        self.assertEqual(p["objectives"][2]["prereq"], ["O1", "O2"])
        self.assertTrue(p["objectives"][2]["prereq_any"])


class FakeTools:
    def __init__(self):
        self.calls = []

    def run(self, name, args, who="x"):
        self.calls.append((name, dict(args), who))
        if name == "spawn_vehicle":
            return "Van (Cargo) (C_Van_01_box_F, key V65) spawned EMPTY at [17775, 17830] (site:X1)"
        if name == "place_intel":
            return "intel 'Papers in the van' is now in the glovebox of the Van (V65)"
        if name == "set_objective":
            return f"objective {args['id']} 'x' at [17000, 17500] (grid), kind reach, state enemy"
        return "ok"

    def _q(self, expr, spawn=False, timeout=None):
        if "AIZ28_fnc_hearers" in expr:
            return self.hearers
        return {"ok": True}


class FakeCtl:
    def __init__(self):
        self.store = Store(":memory:")
        self.ctx = {}

    def _hq(self):
        return HQ

    def _trigger_due(self, op, spec):
        return str(spec.get("_trigger")) == "start"

    def evaluate_objectives(self, op):
        pass

    def _step_active(self, op):
        pass


def make_op(ctl, plan=None):
    oid = ctl.store.add_operation("Operation Lost Parcel", {"premise": lost_parcel()})
    ctl.store.update_op(oid, plan=plan or {"_v028": True})
    ctl.store.set_state(oid, "ACTIVE")
    objs = [("O1", [], {"lead": True}, {"type": "search_near", "pos": [16200, 17100], "r": 60}),
            ("O2", [], {"lead": True}, {"type": "talked_to", "name": "Kostas Vlachos"}),
            ("O3", ["O1", "O2"], {"prereq_any": True}, {"type": "hostage_rescued"}),
            ("O4", ["O3"], {}, {"type": "entity_near"})]
    for i, (o, pre, info, succ) in enumerate(objs):
        ctl.store.put_objective(oid, {"id": o, "name": f"task {o}", "prereq": pre, "site": {"pos": [16000 + i, 17000], "plan_objective": f"OBJ{i + 1}"},
                                      "status": "active" if not pre else "pending", "success": succ, "info": info})
    return oid


class TestProgressAndGuards(unittest.TestCase):
    def setUp(self):
        self.ctl = FakeCtl()
        self.oid = make_op(self.ctl)
        self.tools = FakeTools()
        self.ctx = {"controller": self.ctl, "tools": self.tools}

    def test_any_lead_unlocks_the_final_and_frees_the_other(self):
        self.ctl.store.set_objective(self.oid, "O2", "done")
        ops28.any_lead(self.ctl, self.oid)
        objs = {o["id"]: o for o in self.ctl.store.objectives(self.oid)}
        self.assertEqual(objs["O3"]["prereq"], ["O2"])
        self.assertTrue(objs["O1"]["optional"])
        self.assertEqual([o["id"] for o in self.ctl.store.objectives(self.oid)], ["O1", "O2", "O3", "O4"])   # order kept

    def test_after_any_trigger(self):
        ctl = self.ctl
        ops28._progress(self.ctx, ctl)
        op = ctl.store.op(self.oid)
        self.assertFalse(ctl._trigger_due(op, {"_trigger": "after_any:O1,O2"}))
        ctl.store.set_objective(self.oid, "O1", "done")
        self.assertTrue(ctl._trigger_due(op, {"_trigger": "after_any:O1,O2"}))
        self.assertFalse(ctl._trigger_due(op, {"_trigger": "after_all:O1,O2"}))

    def test_only_the_game_completes_a_task(self):
        r = ops28.check(self.ctx, self.ctl, "set_objective", {"id": "O3", "name": "x", "location": "HQ", "state": "captured"}, "chat:hq", {})
        self.assertTrue(r.startswith("REFUSED"))
        r = ops28.check(self.ctx, self.ctl, "set_objective", {"id": "OBJ1", "name": "x", "location": "HQ", "state": "captured"}, "director", {})
        self.assertTrue(r.startswith("REFUSED"))
        self.assertIsNone(ops28.check(self.ctx, self.ctl, "set_objective", {"id": "O3", "name": "x", "location": "HQ", "state": "captured"},
                                      "controller18", {}))

    def test_hq_cannot_close_an_open_operation(self):
        r = ops28.check(self.ctx, self.ctl, "radio", {"message": "Case and Benny are home. Operation Lost Parcel is closed."}, "chat:hq", {})
        self.assertIn("NOT over", r)
        self.assertIsNone(ops28.check(self.ctx, self.ctl, "radio", {"message": "Good work on the notebook."}, "chat:hq", {}))

    def test_a_radio_check_is_not_an_operation_request(self):
        lp = {"t": time.time(), "text": "Hello, Overlord. Do you copy?"}
        self.assertTrue(ops28.check(self.ctx, self.ctl, "request_operation", {"request": "x"}, "chat:hq", lp).startswith("REFUSED"))
        lp = {"t": time.time(), "text": "Overlord, can you make us an operation near Telos?"}
        self.assertIsNone(ops28.check(self.ctx, self.ctl, "request_operation", {"request": "x"}, "chat:hq", lp))

    def test_moving_a_task_moves_its_check(self):
        ops28.sync_objective(self.ctx, self.ctl, {"id": "OBJ1"}, "objective OBJ1 'x' at [17775.0, 17838.0] (vehicle:V65)")
        o = next(o for o in self.ctl.store.objectives(self.oid) if o["id"] == "O1")
        self.assertEqual(o["site"]["pos"], [17775, 17838])
        self.assertEqual(o["success"]["pos"], [17775, 17838])

    def test_story_items_exist_once(self):
        self.ctl.store.put_element(self.oid, {"id": "E1.2", "role": "vehicle", "build": "built", "keys": ["V65"],
                                              "spec": {"type": "vehicle", "word": "van", "intel": {"title": "Papers in the van", "item": "documents"}}})
        self.ctl.store.put_element(self.oid, {"id": "E2.4", "role": "intel", "build": "built", "keys": ["K90"],
                                              "spec": {"type": "intel", "title": "Laptop", "item": "laptop"}})
        cur = self.ctl.store.current_op()
        self.assertIn("already exists", ops28.story_duplicate(self.ctx, self.ctl, cur, "spawn_vehicle",
                                                             {"what": "C_Van_01_box_F", "description": "crashed courier van"}))
        self.assertIn("already exists", ops28.story_duplicate(self.ctx, self.ctl, cur, "place_intel",
                                                             {"title": "Grey case - encryption laptop", "item": "laptop", "text": "x"}))
        self.assertIsNone(ops28.story_duplicate(self.ctx, self.ctl, cur, "spawn_vehicle", {"what": "C_Hatchback_01_F", "description": "a car for mahdi"}))

    def test_story_vehicle_deploy(self):
        out = ops28.deploy_vehicle(self.tools, {"what": "C_Van_01_box_F", "pos": [1, 2], "site": "site:X1", "heading": 90,
                                                "intel": {"title": "Papers in the van", "text": "They took him to Kalithea.", "reveal_pos": [5, 6]}})
        self.assertIn("V65", out)
        pi = next(c for c in self.tools.calls if c[0] == "place_intel")
        self.assertEqual(pi[1]["location"], "V65")
        self.assertEqual(pi[1]["reveals"], [5, 6])

    def test_markers_show_both_leads(self):
        from zeus24 import app24
        ops28._markers(self.ctx, self.ctl)
        items = app24.progress_markers(None, [], None, "")
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0][6].startswith("Lead A"))


class TestBriefingAndApproach(unittest.TestCase):
    def test_general_briefing_keeps_the_secret(self):
        plan, _ = layout28.build(lost_parcel(), FakeEnv())
        b = ops28.general_briefing({"name": "Operation Lost Parcel"}, plan, lost_parcel(), HQ, "General Harlan")
        self.assertIn("WHAT HQ KNOWS", b["text"])
        self.assertIn("Lead A", b["text"])
        self.assertIn("night", b["text"])
        self.assertNotIn("Kalithea", b["text"])            # the final site is not told
        self.assertTrue(all(s.startswith("General Harlan:") for s in b["spoken"]))
        self.assertTrue(all(len(s.split()) <= 22 for s in b["spoken"]))

    def test_time_only_before_leaving(self):
        ctl = FakeCtl()
        make_op(ctl)

        class St:
            def players(self):
                return [{"name": "mahdi", "pos": [15200, 17360]}]
        ok, _ = approach28.at_hq({"state": St()}, ctl)
        self.assertTrue(ok)

        class Far(St):
            def players(self):
                return [{"name": "mahdi", "pos": [17000, 18000]}]
        ok, why = approach28.at_hq({"state": Far()}, ctl)
        self.assertFalse(ok)
        self.assertIn("left HQ", why)

    def test_no_preemptive_ambush_when_quiet(self):
        from zeus12 import commander
        state = {"approach": "stealth"}
        approach28._commander({}, state)
        g = {"alive": 4, "size0": 4, "hidden": True, "dist": 300}
        play, _, why = commander.choose(g, {}, rnd=lambda: 0.0, difficulty=1)
        self.assertIsNone(play)
        state["approach"] = "loud"
        play, _, _ = commander.choose(g, {}, rnd=lambda: 0.0, difficulty=1)
        self.assertEqual(play, "ambush")

    def test_diversions_never_ambush_while_driving(self):
        from zeus25 import travel25
        ops28._diversions({})
        self.assertNotIn("ambush_ahead", travel25.CAR_CARDS)
        self.assertNotIn("ied", travel25.CAR_CARDS)


class TestVoice(unittest.TestCase):
    def test_lines_are_never_cut_mid_phrase(self):
        for full in ["No, friend, I am Yiannis — Kostas is right there, the old man by the wall.",
                     "First: Search the crashed courier van on the coast road and recover the driver's notebook.",
                     "The case is behind the ice crates in the fish warehouse, éla, and your friend is in the shed by the water."]:
            v = voice28.voice_line(full, 14)
            self.assertTrue(v.endswith((".", "!", "?", "...")), v)
            self.assertFalse(v.endswith(("by.", "the drive.", "your.")), v)
        self.assertEqual(voice28.voice_line("Copy, mahdi. Plan's drafted, waiting on a go - stand by. More details follow later.", 14),
                         "Copy, mahdi. Plan's drafted, waiting on a go - stand by.")

    def test_misheard_names(self):
        names = ["Kostas Vlachos", "Benny Marsh", "mahdi"]
        self.assertEqual(voice28.correct_names("Hello, are you Costas?", names), "Hello, are you Kostas?")
        self.assertEqual(voice28.correct_names("Corporal Venny, take it", names), "Corporal Benny, take it")
        self.assertEqual(voice28.correct_names("it costs nothing", names), "it costs nothing")

    def _link(self, hearers):
        from zeus27 import voice27
        tools = FakeTools()
        tools.hearers = hearers
        ctx = {"tools": tools}
        link = voice27.VoiceLink(ctx, {"v027": {}})
        v = voice28.Voice28(ctx, {"v028": {"npc_voice_m": 10}}, link)
        return link, v

    def test_npc_voice_only_near(self):
        link, v = self._link([])
        v.on_tool("npc_say", {"npc": "N28", "message": "The case is behind the crates."}, "Kostas Vlachos (N28) said it; heard by 1 player(s)")
        self.assertEqual(len(link.out), 0)
        link, v = self._link(["mahdi"])
        v.on_tool("npc_say", {"npc": "N28", "message": "The case is behind the ice crates, and your friend is in the shed.",
                              "voice": "Your friend is in the shed by the water."}, "Kostas Vlachos (N28) said it; heard by 1 player(s)")
        it = link.out[-1]
        self.assertEqual(it["to"], ["mahdi"])
        self.assertEqual(it["text"], "Your friend is in the shed by the water.")
        self.assertIn("ice crates", it["full"])

    def test_the_general_has_his_own_voice(self):
        link, v = self._link(None)
        v.on_tool("radio", {"message": "General Harlan: Listen up. A courier van went off the road."}, "radio sent (1 on net)")
        it = link.out[-1]
        self.assertEqual((it["kind"], it["speaker"]), ("npc", "General Harlan"))
        self.assertNotIn("to", it)

    def test_repeat_answered_once(self):
        link, v = self._link(None)
        self.assertFalse(v.is_repeat("mahdi", "Overlord, there is no grey case", "hq"))
        self.assertTrue(v.is_repeat("mahdi", "Overlord, there is no gray case. I can", "hq"))
        self.assertFalse(v.is_repeat("mahdi", "Overlord, we're moving to the shed", "hq"))


class TestOperationFile(unittest.TestCase):
    def test_owner_file_not_rewritten(self):
        from zeus22 import opfile
        ops28._opfile({})
        d = Path(tempfile.mkdtemp())
        p = d / "operation.json"
        p.write_text(json.dumps({"name": "Operation Lost Parcel", "briefing": "the owner's text"}), encoding="utf-8")
        op = opfile.OperationFile(p)
        r = op.update_briefing("Done: everything", "test")
        self.assertIn("not changed", r)
        self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["briefing"], "the owner's text")
        self.assertTrue((d / "operation_live.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)


# ===================================================================== the controller end to end on the fake game (V018 rig)
class TestControllerFlow(unittest.TestCase):
    def setUp(self):
        import fake18 as F
        import test_v018 as t18
        from zeus18 import premise as P
        self.saved = (P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise)
        self.saved_env = ops28.LiveEnv
        ops28.LiveEnv = lambda ctx, ctl, prem, c28: FakeEnv()
        r = t18.Rig(premise=lost_parcel())
        base_run = r.tools.run

        def run(name, args, who="director"):
            if name == "spawn_vehicle":
                k = r.game.key("V", [17775, 17830], "Van (Cargo)", "vehicle")
                return f"Van (Cargo) (C_Van_01_box_F, key {k}) spawned EMPTY at [17775, 17830]"
            if name == "place_intel":
                return "intel 'Papers in the van' is now in the glovebox"
            return base_run(name, args, who)

        r.tools.run = run
        for town, p in TOWNS.items():
            r.state.places.append([town, "NameVillage", p])
        ops28._premise(r.ctl, {})
        ops28._planning(r.ctx, r.ctl, {})
        ops28._progress(r.ctx, r.ctl)
        ops28._deploy(r.ctx, r.ctl)
        self.r, self.F = r, F

    def tearDown(self):
        from zeus18 import premise as P
        P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise = self.saved
        ops28.LiveEnv = self.saved_env

    def test_leads_first_final_after_any_lead(self):
        r = self.r
        from zeus18 import premise as P
        prem, probs = P.clean_premise(lost_parcel(), list(TOWNS))
        self.assertEqual([o.get("town") for o in prem["objectives"][:2]], ["Telos", "Agios Petros"])
        r.ctl.request("file", "operator", "console", "file", premise=dict(prem), approved=True)
        cur = r.ticks(60, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE", r.store.transitions(cur["id"]))
        els_ = r.store.elements(cur["id"])
        built = {e["role"] for e in els_ if e["build"] == "built"}
        self.assertTrue({"vehicle", "civilians", "force", "objective"} <= built, [(e["role"], e["build"], e["why"]) for e in els_])
        self.assertTrue(all(e["build"] == "deferred" for e in els_ if e["role"] in ("hostage", "stronghold")))
        self.assertFalse(any(e["role"] == "set" and e["build"] != "skip" for e in els_))      # no automatic decoration
        objs = {o["id"]: o for o in r.store.objectives(cur["id"])}
        self.assertEqual((objs["O1"]["status"], objs["O2"]["status"], objs["O3"]["status"]), ("active", "active", "pending"))
        # lead A done (the papers in the van were taken) -> the final site is built, lead B becomes optional
        r.store.set_objective(cur["id"], "O1", "done")
        r.ticks(12)
        els_ = r.store.elements(cur["id"])
        self.assertTrue(all(e["build"] == "built" for e in els_ if e["role"] in ("hostage", "stronghold")),
                        [(e["role"], e["build"]) for e in els_])
        objs = {o["id"]: o for o in r.store.objectives(cur["id"])}
        self.assertEqual(objs["O3"]["status"], "active")
        self.assertTrue(objs["O2"]["optional"])
        self.assertEqual(r.store.op(cur["id"])["state"], "ACTIVE")


# ---------------------------------------------------------------------- leave the shared modules as other tests expect them
_SAVED = {}


def setUpModule():
    from zeus12 import commander
    from zeus22 import opfile
    from zeus24 import app24
    from zeus25 import travel25
    from zeus27 import voice27
    _SAVED.update(markers=app24.progress_markers, choose=commander.choose, cards=list(travel25.CAR_CARDS),
                  brief=opfile.OperationFile.update_briefing, cut=voice27.voice_cut)


def tearDownModule():
    from zeus12 import commander
    from zeus22 import opfile
    from zeus24 import app24
    from zeus25 import travel25
    from zeus27 import voice27
    app24.progress_markers, commander.choose = _SAVED["markers"], _SAVED["choose"]
    travel25.CAR_CARDS[:] = _SAVED["cards"]
    opfile.OperationFile.update_briefing, voice27.voice_cut = _SAVED["brief"], _SAVED["cut"]
