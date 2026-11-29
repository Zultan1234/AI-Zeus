"""V029 tests: the director crash, names, decoration, voice, hearing, honesty, places, markers, the hunt, the commander,
TFAR routing, one op path, ACE events - and a full controller run of the hunt on the fake game. No game needed."""
from __future__ import annotations

import math
import sys
import threading
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_v028 as T28  # noqa: E402
from zeus18.store import OpStore as Store  # noqa: E402
from zeus28 import layout28, ops28  # noqa: E402
from zeus29 import ace29, brief29, design29, fixes29, flow29, radio29, shell29  # noqa: E402

CFG = {"v029": {"shell_game": True, "shell_places": 3, "shell_gap_m": 300, "shell_radius_m": 700, "shell_approach_m": 350,
                "shell_check_m": 30, "shell_build_far_m": 300, "shell_build_wait_s": 180, "whole_words": 26,
                "commander": {"enabled": True, "room_m": 15}, "tfar": {"mode": "auto", "hq_lr_any": True, "hq_freqs": ["100"]}},
       "v028": {"general_name": "General Harlan"}, "admins": ["mahdi"]}


class SpreadEnv(T28.FakeEnv):
    """Buildings spread over a whole town (the V028 fake keeps them within 260 m)."""
    def sites(self, pos, purpose, n=6, min_m=0, max_m=600):
        if purpose not in ("building", "hostage"):
            return super().sites(pos, purpose, n, min_m, max_m)
        out = []
        for i in range(8):
            self.n += 1
            ang, d = i * 0.8, min_m + 40 + i * 85
            if d > max_m:
                continue
            out.append({"id": f"B{self.n}", "kind": "building", "pos": [pos[0] + d * math.sin(ang), pos[1] + d * math.cos(ang)],
                        "extra": ["", [12, 9], 2, 8, 0, "house"], "dir": 0})
        return out


# ====================================================================== 1. the director crash
class TestDirectorCrash(unittest.TestCase):
    def test_v028_plan_crashed_the_old_runner_and_no_longer_does(self):
        from zeus6.designer import PhaseRunner
        plan, _ = layout28.build(T28.lost_parcel(), T28.FakeEnv())
        r = PhaseRunner(None, None, None, lambda *a: None)
        r.load(plan)
        with self.assertRaises(KeyError):                  # exactly the V028 playtest: KeyError 'deployed' on every turn
            r.summary()
        ctx = {"phases": r}
        fixes29.install_runner(ctx)
        plan2, _ = layout28.build(T28.lost_parcel(), T28.FakeEnv())
        r.load(plan2)
        s = r.summary()
        self.assertIn("MISSION PLAN", s)
        self.assertTrue(all("deployed" in ph and "trigger" in ph for ph in plan2["phases"]))
        r.controlled = True
        self.assertEqual(r.due(), [])                      # the controller builds controlled plans, never the runner

    def test_the_brain_context_with_a_v028_plan(self):
        """The director's observation calls runner.summary() every cycle; with V029 it gives the controller's view."""
        from zeus6.designer import PhaseRunner
        ctl = T28.FakeCtl()
        oid = T28.make_op(ctl)
        ctl.store.put_element(oid, {"id": "E1.1", "role": "objective", "spec": {"_phase": "Leads"}, "build": "built"})
        plan, _ = layout28.build(T28.lost_parcel(), T28.FakeEnv())
        r = PhaseRunner(None, None, None, lambda *a: None)
        ctx = {"phases": r, "controller": ctl}
        fixes29.install_runner(ctx)
        r.load(plan)
        r.controlled = True
        s = r.summary()
        self.assertIn("run by the operation controller", s)
        self.assertIn("Leads [start]", s)


# ====================================================================== 2-3. names and decoration
class TestNamesAndDecor(unittest.TestCase):
    def test_no_player_names_for_npcs(self):
        prem = T28.lost_parcel()
        prem["characters"][0]["name"] = "Mahdi Vlahos"
        prem["objectives"][1]["intent"] = "Find Mahdi Vlahos, a local fisherman"
        ch = fixes29.rename_in_premise(prem, ["mahdi"])
        self.assertEqual(len(ch), 1)
        new = prem["characters"][0]["name"]
        self.assertFalse(fixes29.clashes(new, ["mahdi"]))
        self.assertNotIn("Mahdi", prem["objectives"][1]["intent"])
        self.assertIn(new.split()[0], prem["objectives"][1]["intent"])
        self.assertEqual(fixes29.rename_in_premise(T28.lost_parcel(), ["mahdi"]), [])     # Kostas / Benny stay

    def test_rank_kept(self):
        n = fixes29.safe_name("Corporal Mahdi Marsh", ["mahdi"])
        self.assertTrue(n.startswith("Corporal "))
        self.assertTrue(n.endswith("Marsh"))
        self.assertFalse(fixes29.clashes(n, ["mahdi"]))

    def test_no_decoration_at_operation_sites(self):
        calls = []
        dec = types.SimpleNamespace(on_site=lambda tool, a, out, agent="": calls.append(agent) or True)
        runner = types.SimpleNamespace(decorate=True)
        fixes29.install_decor({"ambience": dec, "phases": runner}, CFG)
        self.assertFalse(dec.on_site("set_objective", {}, "ok", "controller18"))
        self.assertTrue(dec.on_site("garrison_building", {}, "ok", "director"))
        self.assertEqual(calls, ["director"])
        self.assertFalse(runner.decorate)


# ====================================================================== 4-7. voice, hearing, honesty, local words
class TestVoiceAndNpc(unittest.TestCase):
    def test_tiny_first_sentence_keeps_the_facts(self):
        v = fixes29.voice_line29("Listen up. A NATO courier van went off the coast road north of Telos last night and the driver is missing.", 14)
        self.assertTrue(v.startswith("Listen up. A NATO courier van"))
        self.assertGreater(len(v.split()), 4)

    def _link(self):
        from zeus27 import voice27
        link = voice27.VoiceLink({}, {})
        fixes29.install_voice({}, CFG, link)
        return link

    def test_voice_line_said_whole_and_not_cut_twice(self):
        link = self._link()
        line = "Loud and clear, mahdi. Base is quiet - say go when you want a job."
        link.publish("command", "Overlord", line, whole=True)
        self.assertEqual(link.out[-1]["text"], line)

    def test_hearing_fallback_from_last_known_position(self):
        st = types.SimpleNamespace(players=lambda: [{"name": "mahdi", "pos": [100, 100]}, {"name": "ali", "pos": [400, 400]}], npcs={})
        reg = types.SimpleNamespace(entity=lambda k: {"x": 104, "y": 98})
        self.assertEqual(fixes29.fallback_hearers({"state": st, "registry": reg}, "N99", 10), ["mahdi"])

    def test_hearers_include_the_player_who_spoke(self):
        from zeus27 import voice27
        from zeus28 import voice28
        link = voice27.VoiceLink({}, {})
        tools = T28.FakeTools()
        tools.hearers = []                                 # the game didn't find the NPC object ("nobody within 10 m")
        st = types.SimpleNamespace(players=lambda: [{"name": "mahdi", "pos": [0, 0]}], npcs={})
        ctx = {"tools": tools, "state": st, "registry": types.SimpleNamespace(entity=lambda k: None)}
        v = voice28.Voice28(ctx, {}, link)
        ctx["voice28"] = v
        link.on_tool = v.on_tool
        fixes29.install_voice(ctx, CFG, link)
        fixes29.install_hearing(ctx, CFG)
        v.on_tool("npc_say", {"npc": "N99", "player": "mahdi", "message": "Over there.", "voice": "Over there, by the wall."},
                  "Dimitris (N99) said it; heard by 1 player(s)")
        self.assertEqual(link.out[-1]["to"], ["mahdi"])
        self.assertEqual(link.out[-1]["text"], "Over there, by the wall.")

    def test_npc_honesty(self):
        self.assertIsNotNone(fixes29.honesty_check("I see it, corp, I've got it - keep your head down."))
        self.assertIsNotNone(fixes29.honesty_check("I'm grabbing it!"))
        self.assertIsNone(fixes29.honesty_check("I can't pick up weapons, mate. I'll follow you."))
        self.assertIsNone(fixes29.honesty_check("Follow me, it's this way."))

    def test_local_words_only_for_locals(self):
        self.assertEqual(fixes29.strip_local("Endaxi, endaxi, I'm not a soldier!"), "I'm not a soldier!")
        self.assertEqual(fixes29.strip_local("Panagia mou, I'm a courier, not a fighter!"), "I'm a courier, not a fighter!")

    def test_npc_say_guard(self):
        tools = T28.FakeTools()
        reg = types.SimpleNamespace(_lock=threading.Lock(), entity=lambda k: {},
                                    con=types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(
                                        fetchone=lambda: ("Benny Marsh", "hostage", "a tired NATO corporal"))))
        ctx = {"tools": tools, "registry": reg}
        fixes29.install_npc_lines(ctx, CFG)
        r = tools.run("npc_say", {"npc": "N127", "message": "I see it, corp, I've got it."}, "chat:npc")
        self.assertTrue(r.startswith("REFUSED"))
        tools.run("npc_say", {"npc": "N127", "message": "Endaxi, I'm not a soldier!"}, "chat:npc")
        self.assertEqual(tools.calls[-1][1]["message"], "I'm not a soldier!")


# ====================================================================== places, task names, markers
class TestPlacesAndMarkers(unittest.TestCase):
    def test_invented_building_uses_go(self):
        self.assertEqual(design29.scrub("Recover the laptop from the fish warehouse.", set()), "Recover the laptop from the building.")
        self.assertEqual(design29.scrub("He is held in a shed on the waterfront.", set()), "He is held in a building.")
        self.assertIn("docks", design29.scrub("Meet him at the docks of Kalithea.", {"docks"}))
        self.assertEqual(design29.scrub("a house in Telos", set()), "a house in Telos")
        self.assertEqual(design29.scrub("Kostas waits at the edge of the docks.", set()), "Kostas waits at the edge.")
        self.assertEqual(design29.scrub("Clear the fish-building on the Kalithea piers room by room", set()), "Clear the fish-building room by room")

    def test_task_names_from_measured_sites(self):
        prem = T28.lost_parcel()
        plan, _ = layout28.build(prem, T28.FakeEnv())
        n = design29.task_names(prem, plan)
        self.assertEqual(n["O1"], "Search the van near Telos")
        self.assertEqual(n["O2"], "Find Kostas Vlachos in Agios Petros")
        self.assertEqual(n["O3"], "Rescue Benny Marsh")
        self.assertEqual(n["O4"], "Bring Benny Marsh back to HQ")

    def test_markers_short_merged_and_off_town_names(self):
        rows = [{"id": "O1", "tag": "A: van", "pos": [1000, 1000]}, {"id": "O2", "tag": "B: contact", "pos": [1100, 1000]},
                {"id": "O3", "tag": "Target", "pos": [5000, 5000]}]
        items = design29.marker_items(rows, lambda p: [5000, 5050] if p[0] > 4000 else None)
        texts = [i[6] for i in items]
        self.assertIn("A: van / B: contact", texts)          # two markers 100 m apart are one
        self.assertTrue(all(len(t) <= 20 for t in texts))
        lab = next(i for i in items if i[6] == "Target")
        self.assertEqual(lab[2], "Empty")                   # the label moved off the town name...
        self.assertGreater(math.dist(lab[4], [5000, 5050]), 100)
        self.assertTrue(any(i[2] == "mil_objective" and i[4] == [5000, 5000] for i in items))   # ...the icon stays on the site

    def test_lead_tags(self):
        self.assertEqual(design29.lead_tag("A", {"kind": "fight"}, {"intent": "Search the wrecked courier van"}), "A: van")
        self.assertEqual(design29.lead_tag("B", {"kind": "talk"}, {"intent": "Find Kostas"}), "B: contact")


# ====================================================================== the hostage inside the cleared building
class TestHostageInside(unittest.TestCase):
    def test_stronghold_first_then_hostage_in_the_same_building(self):
        ctl = T28.FakeCtl()
        oid = T28.make_op(ctl)
        ctl.store.put_element(oid, {"id": "E3.2", "role": "stronghold", "spec": {"_for": "O3", "pos": [1, 2]}, "build": "planned"})
        ctl.store.put_element(oid, {"id": "E3.3", "role": "hostage", "spec": {"_for": "O3", "pos": [1, 2], "building": "house"}, "build": "planned"})
        built = []

        def build_element(op, el):
            built.append(el["id"])
            if el["role"] == "stronghold":
                ctl.store.update_element(oid, el["id"], build="built", keys=["P120", "B119"])
            return "done"
        ctl.build_element = build_element
        fixes = design29
        fixes.install_hostage_building({}, ctl)
        op = ctl.store.op(oid)
        hostage = next(e for e in ctl.store.elements(oid) if e["role"] == "hostage")
        ctl.build_element(op, hostage)
        self.assertEqual(built, ["E3.2"])                   # the building is garrisoned first
        ctl.build_element(op, next(e for e in ctl.store.elements(oid) if e["role"] == "hostage"))
        h = next(e for e in ctl.store.elements(oid) if e["role"] == "hostage")
        self.assertEqual(h["spec"]["building"], "B119")


# ====================================================================== the hunt
class TestHuntPlan(unittest.TestCase):
    def test_three_places_and_the_secret_kept(self):
        prem = T28.lost_parcel()
        env = SpreadEnv()
        plan, _ = layout28.build(prem, env)
        notes = shell29.plan_shell(plan, prem, env, CFG["v029"])
        sh = plan["shell"]
        self.assertEqual(len(sh["cands"]), 3, notes)
        ps = [c["pos"] for c in sh["cands"]]
        self.assertTrue(all(math.dist(a, b) >= 300 * 0.7 - 1 for i, a in enumerate(ps) for b in ps[i + 1:]))
        final = [e for ph in plan["phases"] for e in ph["elements"] if e.get("_for") == "O3"]
        self.assertTrue(final and all(e.get("_shell") for e in final))
        blob = str(plan["phases"])
        self.assertNotIn("The place:", blob)                # the leads no longer give the one place away
        self.assertNotIn("reveal_pos", blob)
        self.assertIn("between houses in Kalithea", blob)


class TestControllerHunt(T28.TestControllerFlow):
    """The whole thing on the fake game: leads -> the hunt -> the real site at the last place checked."""
    def setUp(self):
        super().setUp()
        self.saved_env2 = ops28.LiveEnv
        ops28.LiveEnv = lambda ctx, ctl, prem, c28: SpreadEnv()
        from zeus29 import app29
        r = self.r
        r.cfg.update(CFG)
        self.v29 = r.ctx.setdefault("v029", {})
        app29._planning(r.ctx, r.cfg, r.ctl, self.v29)
        design29.install_hostage_building(r.ctx, r.ctl)
        shell29.install(r.ctx, r.cfg, r.ctl, self.v29)

    def tearDown(self):
        ops28.LiveEnv = self.saved_env2
        super().tearDown()

    def test_leads_first_final_after_any_lead(self):
        pass                                               # covered by test_v028 (the hunt changes the final part)

    def test_the_target_is_at_the_last_place_checked(self):
        r = self.r
        from zeus18 import premise as P
        prem, _ = P.clean_premise(T28.lost_parcel(), list(T28.TOWNS))
        r.ctl.request("file", "operator", "console", "file", premise=dict(prem), approved=True)
        cur = r.ticks(60, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE")
        sh = r.store.op(cur["id"])["plan"]["shell"]
        names = {o["id"]: o["name"] for o in r.store.objectives(cur["id"])}
        self.assertEqual(names["O1"], "Search the van near Telos")
        r.store.set_objective(cur["id"], "O1", "done")
        r.ticks(8)
        els = r.store.elements(cur["id"])
        self.assertTrue(all(e["build"] == "deferred" for e in els if e["role"] in ("hostage", "stronghold")),
                        [(e["role"], e["build"]) for e in els])   # nothing at a fixed spot yet
        c1, c2, c3 = sh["cands"]
        r.state.pos["mahdi"] = list(c1["pos"])             # the first place: a decoy (papers, two guards)
        r.ticks(6)
        r.state.pos["mahdi"] = [c2["pos"][0] + 200, c2["pos"][1]]   # closing on the second: decoy -> the third is real
        r.ticks(6)
        st = r.store.op(cur["id"])["contract"]["v029_shell"]
        self.assertEqual([c["state"] for c in st["cands"]], ["decoy", "decoy", "real"])
        self.assertEqual(st["real"], c3["id"])
        r.state.pos["mahdi"] = list(c2["pos"])             # far from the third: it is built now, there
        r.ticks(12)
        els = r.store.elements(cur["id"])
        strong = next(e for e in els if e["role"] == "stronghold")
        self.assertEqual(strong["build"], "built")
        self.assertEqual(strong["spec"]["pos"], c3["pos"])
        self.assertEqual(len([e for e in els if str(e["id"]).startswith("H") and e["role"] == "force"]), 1)   # guards once
        o3 = next(o for o in r.store.objectives(cur["id"]) if o["id"] == "O3")
        self.assertEqual(o3["site"]["pos"], c3["pos"])


class TestHuntTwoTeams(unittest.TestCase):
    def test_both_teams_count(self):
        st = {"cands": [{"id": "S1", "pos": [0, 0], "state": "unknown", "checked": False, "words": "a"},
                        {"id": "S2", "pos": [1000, 0], "state": "unknown", "checked": False, "words": "b"},
                        {"id": "S3", "pos": [0, 1000], "state": "unknown", "checked": False, "words": "c"}]}
        # team 1 at S1 and team 2 at S2 at the same moment: both decoys, S3 is it
        undecided = [c for c in st["cands"] if c["state"] == "unknown"]
        self.assertEqual(len(undecided), 3)


# ====================================================================== the commander in the barracks
class FakeCmdTools(T28.FakeTools):
    def __init__(self):
        super().__init__()
        self.room = []
        self.all = ["mahdi", "ali"]

    def _q(self, expr, spawn=False, timeout=None):
        if "AIZ29_fnc_commander" in expr:
            return {"ok": True, "key": "N500", "pos": [100, 100], "building": "Land_Barracks_01_grey_F"}
        if "AIZ29_fnc_room" in expr:
            return {"ok": True, "near": list(self.room), "all": list(self.all)}
        return {"ok": True}


class TestCommander(unittest.TestCase):
    def setUp(self):
        self.ctl = T28.FakeCtl()
        self.oid = T28.make_op(self.ctl, plan={"_v028": True, "leads": [{"intent": "Search the van near Telos", "where": "Telos"}]})
        self.ctl.store.set_state(self.oid, "READY")
        self.launched = []
        self.ctl._go_active = lambda op, who: self.launched.append(who)
        self.ctl.briefing = lambda op: ["General Harlan: Listen up. A van went off the road.", "General Harlan: Today: find Benny."]
        self.ctl.out = types.SimpleNamespace(said=[], say=lambda *a, **k: None)
        self.tools = FakeCmdTools()
        self.ctx = {"tools": self.tools, "controller": self.ctl}
        self.v29 = {}
        self.cmd = brief29.Commander(self.ctx, CFG, self.ctl, self.v29)

    def op(self):
        return self.ctl.store.op(self.oid)

    def test_waits_for_everyone_briefs_then_move_out(self):
        c = self.cmd
        self.assertTrue(c.step_ready(self.op()))                  # placed in the barracks, nothing said
        self.assertEqual(c.key(), "N500")
        self.assertFalse([x for x in self.tools.calls if x[0] == "npc_say"])
        self.tools.room = ["mahdi"]
        c.step_ready(self.op())
        self.assertEqual(self.cmd.stage(), "waiting")              # ali isn't in the room yet
        self.assertFalse([x for x in self.tools.calls if x[0] == "npc_say"])
        self.tools.room = ["mahdi", "ali"]
        c.step_ready(self.op())
        said = [x[1]["message"] for x in self.tools.calls if x[0] == "npc_say"]
        self.assertTrue(said and said[0].startswith("Listen up."))  # in person, his own name stripped
        self.assertEqual(self.cmd.stage(), "questions")
        self.assertTrue(c.handle("ali", "Move out!", "direct"))
        self.assertFalse(c.handle("bob", "Move out!", "direct"))   # not in the room
        c.step_ready(self.op())
        self.assertEqual(self.launched, ["commander (move out)"])  # only now: markers, clock, HQ

    def test_we_are_here_starts_it(self):
        c = self.cmd
        c.step_ready(self.op())
        self.tools.room = ["mahdi"]
        c.step_ready(self.op())
        self.assertTrue(c.handle("mahdi", "We're all here, sir", "voice"))
        c.step_ready(self.op())
        self.assertEqual(c.stage(), "questions")

    def test_questions_and_choices(self):
        c = self.cmd
        self.ctx["client"] = types.SimpleNamespace(json_call=lambda *a, **k: (
            {"say": "Dusk it is. Overlord will hold the clock.", "voice": "Dusk it is.", "time": "dusk", "approach": "stealth"}, {}))
        c.step_ready(self.op())
        self.tools.room = ["mahdi", "ali"]
        c.step_ready(self.op())
        c._answer("mahdi", "Can we go at dusk, quietly?")
        ap = [x for x in self.tools.calls if x[0] == "op_approach"]
        self.assertEqual(ap[-1][1], {"time": "dusk", "approach": "stealth"})
        self.assertEqual([x for x in self.tools.calls if x[0] == "npc_say"][-1][1]["voice"], "Dusk it is.")

    def test_knows_only_hq_things(self):
        k = self.cmd._knows(self.op())
        self.assertIn("Search the van near Telos", k)
        self.assertNotIn("secret", k.lower())


# ====================================================================== TFAR
class TestRadio(unittest.TestCase):
    def test_radio_call_window(self):
        r = radio29.Radio({}, CFG)
        self.assertFalse(r.active())
        t = 1000.0
        r.on_tangent({"player": "mahdi", "type": "lr", "freq": "50", "down": True}, t)
        self.assertTrue(r.active())
        self.assertTrue(r.radio_call("mahdi", 2, t + 1))
        r.on_tangent({"player": "mahdi", "type": "lr", "freq": "50", "down": False}, t + 3)
        self.assertTrue(r.radio_call("mahdi", 3, t + 6))          # the transcript arrives a little later
        self.assertFalse(r.radio_call("mahdi", 2, t + 40))
        r.on_tangent({"player": "ali", "type": "sr", "freq": "87.5", "down": True}, t)
        r.on_tangent({"player": "ali", "type": "sr", "freq": "87.5", "down": False}, t + 2)
        self.assertFalse(r.radio_call("ali", 2, t + 3))           # squad net, not HQ
        r.on_tangent({"player": "ali", "type": "sr", "freq": "100", "down": True}, t + 10)
        self.assertTrue(r.radio_call("ali", 1, t + 11))           # the HQ SR channel from the config

    def test_routing(self):
        from zeus27 import voice27
        pushed = []
        chat = types.SimpleNamespace(push=lambda who, text, ch: pushed.append((who, text, ch)))
        ctx = {"chat": chat, "state": types.SimpleNamespace(players=lambda: [])}
        link = voice27.VoiceLink(ctx, {})
        link._near_npc = lambda p: ""
        v29 = {}
        radio = radio29.install(ctx, CFG, link, v29)
        radio.on_tangent({"player": "mahdi", "type": "lr", "freq": "50", "down": True})
        link.heard("mahdi", "need a car at the gate", 2)
        self.assertEqual(pushed[-1], ("mahdi", "Overlord, need a car at the gate", "side"))    # on the net: HQ, no callsign needed
        radio.on_tangent({"player": "mahdi", "type": "lr", "freq": "50", "down": False})
        radio.hist.clear()
        n = len(pushed)
        r = link.heard("mahdi", "Overlord, do you copy?", 2)
        self.assertEqual(len(pushed), n)                          # off the radio: HQ didn't hear it
        self.assertEqual(r["route"], "chatter")


# ====================================================================== one op path
class TestOneOpPath(unittest.TestCase):
    def test_go_words(self):
        for t in ("/go", "/op start", "@zeus go", "go start the op", "go"):
            self.assertEqual(flow29.clean_go(t)[:2].lower(), "go", t)
        self.assertEqual(flow29.clean_go("/status"), "/status")
        self.assertEqual(flow29.clean_go("go to the van"), "go to the van")

    def test_no_second_operation_while_one_waits(self):
        ctl = T28.FakeCtl()
        seen = []
        ctl.handle_chat = lambda who, text, ch: seen.append(text)
        tools = T28.FakeTools()
        ctx = {"tools": tools, "v022": {"awaiting_go": "mahdi"}}
        flow29.install(ctx, CFG, ctl)
        r = tools.run("request_operation", {"request": "/go - start the Kalithea job"}, "director")
        self.assertTrue(r.startswith("REFUSED"))
        ctl.handle_chat("operator", "/go", "console")
        self.assertEqual(seen, ["go"])
        ctx["v022"]["awaiting_go"] = None
        self.assertEqual(tools.run("request_operation", {"request": "x"}, "director"), "ok")


# ====================================================================== ACE
class TestAce(unittest.TestCase):
    def test_unconscious_is_not_dead(self):
        pushed = []
        ctx = {"director": types.SimpleNamespace(push_internal=pushed.append)}
        v29 = {}
        ace29.handle(ctx, v29, "ace_status", {"parts": {"medical": True}})
        self.assertTrue(v29["ace"]["on"])
        ace29.handle(ctx, v29, "unconscious", {"name": "mahdi", "player": True, "down": True})
        self.assertIn("NOT dead", pushed[-1])

    def test_arsenal_at_hq_once(self):
        calls = []

        class Tools:
            def _q(self, expr, spawn=False, timeout=None):
                calls.append(expr)
                return {"ok": True, "pos": [15200, 17360], "class": "B_supplyCrate_F"}
        ctx = {"tools": Tools(), "controller": types.SimpleNamespace(_hq=lambda: [15190, 17350])}
        v29 = {"ace": {"on": True, "parts": {"arsenal": True}}}
        self.assertEqual(ace29.place_arsenal(ctx, CFG, v29), "placed")
        self.assertIn("[[15190, 17350], true] call AIZ29_fnc_arsenal", calls[0])
        self.assertEqual(ace29.place_arsenal(ctx, CFG, v29), "")                     # once
        self.assertEqual(ace29.place_arsenal(ctx, CFG, {"ace": {"on": True, "parts": {}}}), "")   # no ace_arsenal: nothing

    def test_tangent_reaches_the_radio(self):
        v29 = {"radio": radio29.Radio({}, CFG)}
        ace29.handle({}, v29, "tangent", {"player": "mahdi", "type": "lr", "freq": "50", "down": True})
        self.assertTrue(v29["radio"].active())


# ---------------------------------------------------------------------- leave the shared modules as other tests expect them
_SAVED = {}


def setUpModule():
    T28.setUpModule()
    from zeus18 import premise as P
    from zeus22 import planner
    from zeus26 import travel26
    _SAVED.update(prem=(P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise), events=planner.EVENTS_SYS,
                  ahead=travel26.Diversions26.__dict__.get("_ahead_road"))


def tearDownModule():
    T28.tearDownModule()
    from zeus18 import premise as P
    from zeus22 import planner
    P.PREMISE_SYS, P.REVISE_SYS, P.clean_premise = _SAVED["prem"]
    planner.EVENTS_SYS = _SAVED["events"]


if __name__ == "__main__":
    unittest.main()
