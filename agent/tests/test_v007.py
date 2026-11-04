"""Offline tests for the V007 fixes from the first V006 playtest (no Arma, no API)."""
import json
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v013 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus6 import persona as zp  # noqa: E402
from zeus6.designer import validate_plan  # noqa: E402
from zeus6.governor import Governor  # noqa: E402
from zeus6.verifier import evaluate, normalise  # noqa: E402
from test_v5_regression import make_world  # noqa: E402
import test_v006 as t6  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None

CTX7 = {"ok": True, "player": "mahdi", "civilians": [], "enemies": [], "vehicles": [], "objects": [],
        "soldiers": [{"npc": "N40", "name": "Cpl. Hansen", "side": "WEST", "friendly": True, "dist": 5, "role": "Rifleman",
                      "group": "P25", "medic": False, "captive": False, "inPlayerGroup": False},
                     {"npc": "N41", "name": "Ivanov", "side": "EAST", "friendly": False, "dist": 30, "role": "Rifleman",
                      "group": "P30", "captive": False}]}


def handler_v7(expr):
    if "AIZ7_fnc_context" in expr:
        return CTX7
    if "AIZ7_fnc_nearbyHelp" in expr:
        tid = re.findall(r'"(H\d+)"', expr)[0]
        return {"ok": True, "task": tid, "group": "P25", "unit": "N40", "name": "Cpl. Hansen", "role": "Rifleman", "dist": 60, "etaSec": 35}
    if "AIZ7_fnc_encounter" in expr:
        return {"ok": True, "kind": "broken_vehicle", "pos": [15800, 17900], "npcs": [["N50", "Petros"]], "group": ""}
    if "AIZ7_fnc_markers" in expr:
        return {"ok": True, "markers": [{"text": "the hill", "type": "o_inf", "color": "ColorOPFOR", "pos": [16010, 18330]},
                                        {"text": "", "type": "mil_dot", "color": "ColorBlack", "pos": [100, 100]}]}
    return t6.handler_v6(expr)


class H(t6.Harness):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v7


# ===================================================================== 1. verifier: no more duplicate medic
class TestVerifierV7(unittest.TestCase):
    def test_bad_stage_and_bad_id_rejected(self):
        w = make_world()
        ok, errs = normalise([{"type": "support_stage", "support": "S1", "stage": "staging"},
                              {"type": "support_stage", "support": "medic", "stage": "done"},
                              {"type": "support_stage", "support": "S1", "stage": "done"}], w.resolve, {"support": {"S1"}})
        self.assertEqual(len(ok), 1)
        self.assertIn("staging", errs[0])
        self.assertIn("'medic'", errs[1])

    def test_code_checks_are_the_authority(self):
        w = make_world()
        w.supports["S1"] = {"name": "medic team", "stage": "done", "reached": ["tasked", "enroute", "arrived", "working", "done"]}
        t = {"refs": {"support": "S1"}, "criteria": [
            {"type": "support_stage", "support": "S1", "stage": "done", "source": "default"},
            {"type": "player_at", "player": "mahdi", "pos": [0, 0], "radius": 10}]}          # officer extra check that can't be met
        self.assertTrue(evaluate(t, {"items": {}, "players": [{"name": "mahdi", "pos": [15166, 17370]}]}, w)["passed"])


# ===================================================================== 2. no overloading
class TestNoOverload(unittest.TestCase):
    def test_duplicate_request_answers_with_status(self):
        h = H()
        try:
            h.ctx["officers"]._start = lambda tid, rep: None
            out1 = h.tools.run("assign_task", {"kind": "reinforce", "goal": "one west fireteam QRF to mahdi"}, "consult:1")
            self.assertIn("task T1 assigned", out1)
            out2 = h.tools.run("assign_task", {"kind": "reinforce", "goal": "send a fireteam to mahdi, he asks again"}, "consult:2")
            self.assertTrue(out2.startswith("ALREADY: task T1"), out2)
            out3 = h.tools.run("assign_task", {"kind": "support", "goal": "medic to mahdi"}, "consult:3")
            self.assertIn("task T2 assigned", out3)
            out4 = h.tools.run("assign_task", {"kind": "support", "goal": "engineers repair V7"}, "consult:4")
            self.assertIn("task T3 assigned", out4)                           # different kind of support is fine
        finally:
            h.close()

    def test_friendly_limit_and_consult_counts(self):
        cfg = rt.load_config(Path(t6.tempfile.mkdtemp()) / "x.json")
        g = Governor(cfg)
        for _ in range(2):
            self.assertIsNone(g.check("send_support", {}, "officer:T1"))
            g.record("send_support", {}, "officer:T1")
        self.assertIn("friendly elements", g.check("place_units", {"side": "west"}, "officer:T2"))
        self.assertIsNone(g.check("place_units", {"side": "east"}, "officer:T2"))
        self.assertIsNone(g.check("place_units", {"side": "west"}, "designer"))
        g.record("encounter", {}, "director")
        self.assertIn("encounter", g.check("encounter", {}, "director"))
        for _ in range(5):
            g.record("zeus_action", {}, "consult:3")
        self.assertIn("force actions", g.check("zeus_action", {}, "director"))

    def test_consult_and_officer_prompts_say_less(self):
        self.assertIn("GRANT ONLY WHAT WAS ASKED", z.CONSULT_ADDON)
        from zeus6.officer import OFFICER_SYS, OFFICER_TOOLS
        self.assertIn("nearby_help", OFFICER_TOOLS)
        self.assertIn("ONLY if nearby_help answers NO_FRIENDLY_NEAR", OFFICER_SYS)


# ===================================================================== 3. nearby help
class TestNearbyHelp(unittest.TestCase):
    def test_nearest_friendly_helps_and_speaks(self):
        h = H()
        try:
            t = h.board.create("support", "patch up mahdi")
            out = h.tools.run("nearby_help", {"player": "mahdi", "need": "heal", "reason": "wounded"}, f"officer:{t['id']}")
            self.assertIn("Cpl. Hansen", out)
            hid = h.board.get(t["id"])["refs"]["support"]
            self.assertTrue(hid.startswith("H"))
            self.assertTrue(h.world.supports[hid]["nearby"])
            voices = []
            h.chat.push_voice = lambda k, p: voices.append((k, p))
            ev = json.dumps({"seq": 3, "type": "support", "data": {"task": hid, "stage": "arrived"}})
            z.dispatch(f"AIZ5_EVT 3 0 1 {ev}", h.world, h.bridge, rt.Assembler(), None, h.chat, {})
            self.assertEqual(voices[0][0], "npc")
            self.assertEqual(voices[0][1]["npc"], "N40")
            ok, errs = normalise([{"type": "support_stage", "support": hid, "stage": "done"}], h.world.resolve,
                                 {"support": set(h.world.supports)})
            self.assertEqual(errs, [])
        finally:
            h.close()


# ===================================================================== 4. any AI hears direct chat
class TestDirectChatAnyone(unittest.TestCase):
    def test_route(self):
        self.assertEqual(z.route("direct", "how are you doing?", CTX7, 15)[0:2], ("soldier", CTX7["soldiers"][0]))
        far_enemy = {"soldiers": [CTX7["soldiers"][1]]}
        self.assertEqual(z.route("direct", "hey", far_enemy, 40)[0], "nobody")     # enemy at 30 m does not chat
        close_enemy = {"soldiers": [{**CTX7["soldiers"][1], "dist": 6}]}
        self.assertEqual(z.route("direct", "drop it", close_enemy, 15)[0], "soldier")
        civ = {"civilians": [{"npc": "N2", "name": "Yannis", "dist": 4}], "soldiers": CTX7["soldiers"]}
        self.assertEqual(z.route("direct", "hello", civ, 15)[1]["npc"], "N2")          # nearest person answers

    def test_soldier_answers_with_soldier_tools(self):
        c = t6.FakeClient([t6.reply(t6.tu("npc_say", {"npc": "N40", "message": "Doing alright, sir."})), t6.END])
        h = H(client=c)
        try:
            h.chat.handle("mahdi", "Hello pilots, how are you doing today?", "direct")
            self.assertIn("soldier_order", c.calls[0]["tools"])
            self.assertIn("Cpl. Hansen", c.calls[0]["system"] + json.dumps(c.calls[0]["msgs"]))
            self.assertTrue(any("AIZ5_fnc_npcSay" in x and "N40" in x for x in h.mission.seen))
        finally:
            h.close()


# ===================================================================== 5. encounters + markers
class TestEncountersMarkers(unittest.TestCase):
    def test_encounter_registers_people_with_knowledge(self):
        h = H()
        try:
            out = h.tools.run("encounter", {"kind": "broken_vehicle", "location": "Telos", "knowledge": "saw trucks heading to the hill"},
                              "director")
            self.assertIn("Petros", out)
            self.assertIn("trucks", h.world.npcs["N50"]["knowledge"])
        finally:
            h.close()

    def test_markers_are_locations_and_in_obs(self):
        h = H()
        try:
            self.assertEqual(h.world.resolve("marker:the hill"), [16010, 18330])
            self.assertEqual(h.world.resolve("marker:enemy"), [16010, 18330])
            self.assertIn("PLAYER MAP MARKERS: 'the hill' o_inf", h.director.obs())
        finally:
            h.close()

    def test_designer_adds_en_route_encounter_on_long_trips(self):
        w = make_world()
        plan, warns = validate_plan(json.loads(json.dumps(t6.PLAN)), w.resolve, 40, route_from=[12000, 15000], route_to=[16207, 17297])
        last = plan["phases"][-1]
        self.assertEqual(last["elements"][0]["type"], "encounter")
        self.assertEqual(last["trigger_radius"], 900)
        plan2, _ = validate_plan(json.loads(json.dumps(t6.PLAN)), w.resolve, 40, route_from=[16000, 17200], route_to=[16207, 17297])
        self.assertFalse(any(e["type"] == "encounter" for ph in plan2["phases"] for e in ph["elements"]))


# ===================================================================== 6. quiet radio
class TestQuietRadio(unittest.TestCase):
    def setUp(self):
        self.h = H()

    def tearDown(self):
        self.h.close()

    def test_word_cap(self):
        long = " ".join(["word"] * 45)
        # V011: an over-long line is trimmed and sent, not refused (refusals made HQ go silent in the V010 playtest)
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": long}, "chat:hq"))
        self.assertLessEqual(len(self.h.mission.seen[-1].split("word")), 32)

    def test_gap_between_unsolicited_calls_and_urgent(self):
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "Overlord, all stations, op is live."}, "director"))
        self.assertIn("net was used", self.h.tools.run("radio", {"message": "Reminder, watch the east."}, "director"))
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "TIME UP, RTB.", "urgent": True}, "director"))

    def test_answering_a_player_two_calls_max(self):
        self.h.ctx["replying"] = {"t": time.time(), "calls": 0, "who": "mahdi"}
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "Copy, stand by."}, "chat:hq"))
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "Medic team tasked."}, "chat:hq"))
        self.assertIn("2 calls", self.h.tools.run("radio", {"message": "Also, watch your six."}, "chat:hq"))

    def test_silence_in_contact(self):
        self.h.world.state["nearestHostile"] = 60
        self.assertIn("in contact", self.h.tools.run("radio", {"message": "How's it going out there?"}, "director"))

    def test_pilots_and_gm_cap(self):
        for m in ("Hawk 2-1, wheels up.", "Hawk 2-1, on the ground."):
            self.assertIn("radio sent", self.h.tools.run("radio", {"message": m}, "pilot"))
        self.assertIn("shown", self.h.tools.run("gm_say", {"message": " ".join(["x"] * 50)}, "chat:gm"))     # V011: trimmed

    def test_persona_short_calm_pinned_callsign(self):
        s = zp.hq_system(self.h.cfg, "steady")
        self.assertIn('ALWAYS "Overlord"', s)
        self.assertIn("NEVER more than 30", s)
        self.assertEqual(self.h.cfg["temperatures"]["hq"], 0.9)


# ===================================================================== 7. fewer task announcements
class TestTaskVoices(unittest.TestCase):
    def test_only_escalations_and_player_requests(self):
        h = H()
        try:
            got = []
            h.chat.push_voice = lambda k, p: got.append(p["event"])
            h.director.push_internal = lambda *a: None
            t = h.board.create("move", "P3 to Telos", requested_by="operator/director")
            z._on_task_event(h.ctx, h.board.get(t["id"]), "retry", "stalled")
            z._on_task_event(h.ctx, h.board.get(t["id"]), "done", "")
            self.assertEqual(got, [])
            t2 = h.board.create("custom", "mark the hill", requested_by="player via HQ")
            z._on_task_event(h.ctx, h.board.get(t2["id"]), "done", "")
            z._on_task_event(h.ctx, h.board.get(t2["id"]), "escalated", "x")
            self.assertEqual(got, ["done", "escalated"])
        finally:
            h.close()


# ===================================================================== 8. mission files
class TestMissionV007(unittest.TestCase):
    def test_v007_sqf(self):
        mdir = next((c for c in (ROOT.parent / "mission8", ROOT.parent / "mission") if (c / "aizeus7.sqf").exists()), None)
        if mdir is None:
            self.skipTest("mission folder not next to the agent")
        for f in ("aizeus7.sqf", "aizeus7_init.sqf"):
            s = re.sub(r'"(?:[^"]|"")*"', '""', re.sub(r"//[^\n]*|/\*.*?\*/", "", (mdir / f).read_text(), flags=re.S))
            for a, b in ("()", "[]", "{}"):
                self.assertEqual(s.count(a), s.count(b), f"{f} {a}{b}")
        self.assertIn("aizeus7_init.sqf", (mdir / "init.sqf").read_text())
        s7 = (mdir / "aizeus7.sqf").read_text()
        for fn in ("AIZ7_fnc_context", "AIZ7_fnc_nearbyHelp", "AIZ7_fnc_encounter", "AIZ7_fnc_markers"):
            self.assertIn(fn + " = {", s7)


if __name__ == "__main__":
    unittest.main()
