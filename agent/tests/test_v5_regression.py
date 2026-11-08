"""Offline tests for AI Zeus V5 (no Arma, no API).   python -m unittest discover -s tests -v
A FakeMission thread plays the role of mission 004: it reads the command files the Bridge writes,
answers queries the way the SQF functions do, and emits BEGIN/END markers through dispatch()."""
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zeus_v016 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus5.library import SkillLibrary  # noqa: E402
from zeus5.seeds import seed_library  # noqa: E402
from zeus5.skillsmith import SkillSmith, check_request  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None

PLACES = [["Telos", "NameVillage", [16207, 17297]], ["Kavala", "NameCityCapital", [3560, 13000]],
          ["Athira", "NameCity", [14000, 18700]]]


def make_world():
    w = rt.WorldState()
    w.state = {"playerCount": 1, "players": [{"name": "mahdi", "pos": [15166, 17370], "grid": "151173", "damage": 0}]}
    w.places = PLACES
    w.base = [14600, 16800]
    return w


class FakeMission(threading.Thread):
    """Executes nothing; pattern-matches the command text and replies like mission 004 would."""

    def __init__(self, bridge, world, handler):
        super().__init__(daemon=True)
        self.bridge, self.world, self.handler = bridge, world, handler
        self.asm, self.n, self.stop_flag = rt.Assembler(), 1, False
        self.seen = []

    def emit(self, line):
        z.dispatch(line, self.world, self.bridge, self.asm, None, None, {})

    def run(self):
        while not self.stop_flag:
            f = self.bridge.dir / f"c_{self.n}.sqf"
            if not f.exists():
                time.sleep(0.01)
                continue
            code = f.read_text()
            self.seen.append(code)
            n = self.n
            self.n += 1
            self.emit(f"AIZ5_BEGIN {n}")
            m = re.search(r'\["(Q\d+_\d+)", \((.*)\)\] call AIZ5_fnc_reply;', code, re.S)
            if m:
                val = self.handler(m.group(2))
                if val == "SCRIPT_ERROR":
                    self.emit("Error in expression <bad>")
                elif val is not None:
                    js = json.dumps(val)
                    parts = [js[i:i + 50] for i in range(0, len(js), 50)] or [""]
                    for i, p in enumerate(parts):
                        self.emit(f"AIZ5_RES {m.group(1)} {i} {len(parts)} {p}")
            self.emit(f"AIZ5_END {n}")
            if "AIZ5_DONE" in code:
                self.emit(f"AIZ5_DONE {n}")


def default_handler(expr):
    if "AIZ5_fnc_placeGroup" in expr:
        civ = '"civilian"' in expr
        return {"ok": True, "group": "P1", "units": 4, "skippedVisible": 0, "pos": [16207, 17297],
                "npcs": [["N2", "Yannis Petrakis"]] if civ else []}
    if "AIZ5_fnc_objective" in expr:
        return {"ok": True, "objective": "OBJ1", "state": "enemy", "kind": "clear"}
    if "AIZ5_fnc_findVehicles" in expr:
        return {"ok": True, "vehicles": [{"vehicle": "V7", "name": "UH-80 Ghost Hawk", "pos": [14610, 16790], "side": "EMPTY"}]}
    if "AIZ5_fnc_transport" in expr:
        return {"ok": True, "vehicle": "V7", "name": "UH-80 Ghost Hawk", "task": "TR1"}
    if "AIZ5_fnc_context" in expr:
        return {"ok": True, "player": "mahdi", "civilians": [{"npc": "N2", "name": "Yannis Petrakis", "dist": 6, "dir": "front"}],
                "enemies": [], "vehicles": [], "objects": []}
    if "AIZ5_fnc_attach" in expr:
        return {"ok": False, "code": "TOO_HEAVY", "object": "Cargo crate", "mass": 900}
    if "broken" in expr:
        return "SCRIPT_ERROR"
    return {"ok": True}


class Harness:
    def __init__(self, handler=default_handler):
        self.tmp = tempfile.mkdtemp()
        self.cfg = dict(rt.DEFAULT_CONFIG)
        self.cfg.update({"mission_dir": self.tmp, "query_timeout": 3, "spawn_wait": 2, "skill_wait": 3})
        self.world = make_world()
        self.bridge = rt.Bridge(self.tmp, 3)
        self.memory = rt.Memory(Path(self.tmp) / "mem.json")
        L = SkillLibrary(Path(self.tmp) / "t.db", Path(self.tmp) / "skills")
        seed_library(L)
        self.ctx = {"state": self.world, "bridge": self.bridge, "memory": self.memory, "library": L,
                    "trace": rt.ZeusTrace(Path(self.tmp) / "trace.jsonl")}
        self.ctx["smith"] = SkillSmith(L, lambda *a: {}, self.cfg, log=lambda *a: None)
        self.tools = z.Tools(self.ctx, self.cfg)
        self.ctx["tools"] = self.tools
        self.director = z.DirectorAgent(self.ctx, self.cfg)
        self.ctx["director"] = self.director
        self.ctx["refresh_catalog"] = self.director.refresh_catalog
        self.mission = FakeMission(self.bridge, self.world, handler)
        self.mission.start()

    def close(self):
        self.mission.stop_flag = True


# ===================================================================== routing (the V4 "HQ answers everything" bug)
class TestRouting(unittest.TestCase):
    CIV = {"civilians": [{"npc": "N2", "name": "Yannis", "dist": 6}]}
    FAR = {"civilians": [{"npc": "N2", "name": "Yannis", "dist": 35}]}

    def test_direct_goes_to_nearby_civilian(self):
        role, npc = z.route("direct", "hello, seen any soldiers?", self.CIV, 15)
        self.assertEqual((role, npc["npc"]), ("npc", "N2"))

    def test_direct_with_nobody_near(self):
        self.assertEqual(z.route("direct", "hello?", self.FAR, 15)[0], "nobody")

    def test_side_group_command_vehicle_are_radio(self):
        for ch in ("side", "group", "command", "vehicle"):
            self.assertEqual(z.route(ch, "HQ, request extraction", self.CIV, 15)[0], "hq")

    def test_global_is_zeus(self):
        self.assertEqual(z.route("global", "zeus can we get night?", self.CIV, 15)[0], "gm")

    def test_asterisk_action_is_gm_on_any_channel(self):
        for ch in ("direct", "side", "global"):
            self.assertEqual(z.route(ch, "*search the desk for intel*", self.CIV, 15)[0], "gm")


# ===================================================================== locations (V4: objective landed at player position)
class TestLocations(unittest.TestCase):
    def setUp(self):
        self.w = make_world()

    def test_town_names(self):
        self.assertEqual(self.w.resolve("Telos"), [16207, 17297])
        self.assertEqual(self.w.resolve("place:telos"), [16207, 17297])

    def test_other_refs(self):
        self.assertEqual(self.w.resolve("player:mahdi"), [15166, 17370])
        self.assertEqual(self.w.resolve("HQ"), [14600, 16800])
        self.assertEqual(self.w.resolve("grid:162172"), [16250, 17250])
        self.assertEqual(self.w.resolve("Telos", 100, 90), [16307, 17297])
        self.assertIsNone(self.w.resolve("Atlantis"))

    def test_places_near_sorted(self):
        near = self.w.places_near([16000, 17300], 2)
        self.assertEqual(near[0][1], "Telos")


# ===================================================================== memory / operation clock
class TestMemory(unittest.TestCase):
    def test_time_limit_parsed_and_order_lifecycle(self):
        m = rt.Memory(Path(tempfile.mkdtemp()) / "m.json")
        oid = m.add_order("set up an operation in Telos, it must only last 15 minutes")
        self.assertEqual(m.open_orders()[0]["time_limit_min"], 15)
        m.order_progress(oid, "place_units")
        self.assertIn("marked done", m.complete_order(oid, "ok"))
        self.assertEqual(m.open_orders(), [])

    def test_operation_warning_then_time_up(self):
        h = Harness()
        try:
            op = h.memory.start_operation("Op Olive", "Telos", 15, "clear Telos")
            op["deadline"] = time.time() + 100
            self.assertIn("3 minutes", h.director._operation_clock())
            self.assertIsNone(h.director._operation_clock())
            op["deadline"] = time.time() - 1
            self.assertIn("TIME UP", h.director._operation_clock())
            op["deadline"] = time.time() - 300
            h.director._operation_clock()
            self.assertIsNone(h.memory.operation)          # auto-closed
        finally:
            h.close()


# ===================================================================== bridge + tools against the fake mission
class TestTools(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def tearDown(self):
        self.h.close()

    def test_query_roundtrip_chunked(self):
        r = self.h.bridge.query("[\"mahdi\"] call AIZ5_fnc_context")
        self.assertTrue(r["ok"])
        self.assertEqual(r["civilians"][0]["npc"], "N2")

    def test_script_error_detected_fast(self):
        t0 = time.time()
        r = self.h.bridge.query("broken")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"], "script error")
        self.assertLess(time.time() - t0, 2)

    def test_place_units_uses_town_coordinates(self):
        out = self.h.tools.run("place_units", {"side": "east", "composition": "squad", "location": "Telos",
                                               "posture": "garrison", "reason": "objective defenders"})
        self.assertIn("placed group P1", out)
        self.assertIn("[16207, 17297]", self.h.mission.seen[-1])
        self.assertIn("P1", self.h.world.placed)

    def test_civilians_register_npcs(self):
        self.h.tools.run("place_units", {"composition": "civilians", "location": "Telos", "count": 4, "reason": "town life"})
        self.assertIn("N2", self.h.world.npcs)
        self.assertIn("briefed", self.h.tools.run("brief_npc", {"npc": "N2", "knowledge": "4 soldiers in the church"}))
        self.assertEqual(self.h.world.npcs["N2"]["knowledge"], "4 soldiers in the church")

    def test_objective_at_town_not_player(self):
        out = self.h.tools.run("set_objective", {"id": "OBJ1", "name": "Telos church", "location": "Telos", "kind": "clear"})
        self.assertIn("[16207, 17297]", out)
        self.assertNotIn("15166", self.h.mission.seen[-1])

    def test_unknown_location_is_invalid_not_player_pos(self):
        out = self.h.tools.run("set_objective", {"id": "OBJ2", "name": "x", "location": "Atlantis"})
        self.assertTrue(out.startswith("INVALID"), out)

    def test_transport_nearest_helicopter_to_hq(self):
        out = self.h.tools.run("transport", {"pickup": "player:mahdi", "dropoff": "HQ", "vehicle": "nearest_helicopter",
                                             "reason": "extraction"})
        self.assertIn("UH-80 Ghost Hawk", out)
        cmd = self.h.mission.seen[-1]
        self.assertIn('"V7"', cmd)
        self.assertIn("[15166, 17370]", cmd)
        self.assertIn("[14600, 16800]", cmd)
        self.assertEqual(len(self.h.world.transports), 1)

    def test_transport_spawn_heli_uses_heli_class(self):
        self.h.tools.run("transport", {"pickup": "player:mahdi", "dropoff": "Telos", "vehicle": "spawn_helicopter", "reason": "insert"})
        self.assertIn("B_Heli_Transport_01_F", self.h.mission.seen[-1])

    def test_attach_too_heavy_code(self):
        # V011: attach is ruled by code (mass vs people); never claims success without a vehicle/object in the facts
        self.assertFalse(self.h.tools.run("attach_object", {"player": "mahdi"}).startswith("ATTACHED"))

    def test_duplicates_and_bad_enums_refused(self):
        a = {"message": "Move to Telos", "side": "west"}
        self.assertIn("radio sent", self.h.tools.run("radio", a))
        self.assertTrue(self.h.tools.run("radio", a).startswith("REFUSED"))
        self.assertTrue(self.h.tools.run("place_units", {"composition": "army", "location": "Telos", "reason": "x"}).startswith("INVALID"))

    def test_quotes_are_escaped(self):
        self.h.tools.run("gm_say", {"message": 'He said "hi"', "display": "hint"})
        self.assertIn('"He said ""hi"""', self.h.mission.seen[-1])


# ===================================================================== agent loop
class FakeClient:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def create(self, model, max_tokens, system, msgs, tools, temperature=None):
        self.calls.append({"msgs": json.loads(json.dumps(msgs, default=str)), "tools": [t["name"] for t in tools]})
        return self.script.pop(0) if self.script else {"content": [], "stop_reason": "end_turn"}


def tu(name, inp, i="t1"):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


class TestAgentLoop(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def tearDown(self):
        self.h.close()

    def test_nudged_when_ending_without_action(self):
        c = FakeClient([{"content": [{"type": "text", "text": "I will set it up."}], "stop_reason": "end_turn"},
                        {"content": [tu("radio", {"message": "Op Olive is a go"})], "stop_reason": "tool_use"},
                        {"content": [], "stop_reason": "end_turn"}])
        self.h.ctx["client"] = c
        z.run_llm(self.h.ctx, self.h.cfg, "director", "m", "sys", "obs", z.DIRECTOR_TOOLS, 8, 3000, rounds=4, must_act=True)
        self.assertGreaterEqual(len(c.calls), 2)
        self.assertIn("Act NOW", json.dumps(c.calls[1]["msgs"]))
        self.assertTrue(any("AIZ5_fnc_radio" in s for s in self.h.mission.seen))

    def test_observation_budget(self):
        self.h.cfg["observe_budget"] = 1
        c = FakeClient([{"content": [tu("get_player_context", {"player": "mahdi"}, "a"), tu("find_vehicles", {"kind": "helicopter"}, "b")],
                         "stop_reason": "tool_use"}, {"content": [], "stop_reason": "end_turn"}])
        self.h.ctx["client"] = c
        z.run_llm(self.h.ctx, self.h.cfg, "director", "m", "sys", "obs", z.DIRECTOR_TOOLS, 8, 3000)
        self.assertIn("REFUSED: observation budget", json.dumps(c.calls[1]["msgs"]))

    def test_role_tool_sets(self):
        self.assertNotIn("place_units", z.ROLE_TOOLS["hq"])
        self.assertIn("forward_to_zeus", z.ROLE_TOOLS["hq"])
        self.assertIn("attach_object", z.ROLE_TOOLS["gm"])
        self.assertNotIn("forward_to_zeus", z.DIRECTOR_TOOLS)

    def test_forward_to_zeus_creates_order(self):
        out = self.h.tools.run("forward_to_zeus", {"request": "extraction to HQ for mahdi"}, "chat:hq")
        self.assertIn("order O1", out)
        self.assertEqual(self.h.memory.open_orders()[0]["from"], "player request")


class TestDirectorObservation(unittest.TestCase):
    def test_obs_has_places_operation_and_empty_objective_warning(self):
        h = Harness()
        try:
            h.memory.start_operation("Op Olive", "Telos", 15, "clear Telos")
            h.world.skill_snap = {"objectives": [{"id": "OBJ1", "name": "Church", "state": "enemy", "kind": "clear",
                                                  "enemiesInside": 0, "maxEnemiesSeen": 0, "pos": [16207, 17297]}]}
            o = h.director.obs()
            self.assertIn("Telos", o.split("PLACES")[1][:200])
            self.assertIn("OPERATION Op Olive", o)
            self.assertIn("min left", o)
            self.assertIn("EMPTY: place enemies there", o)
            self.assertIn("HQ (base) at [14600, 16800]", o)
        finally:
            h.close()


# ===================================================================== dispatch
class TestDispatch(unittest.TestCase):
    def test_chat_channels_and_orders(self):
        h = Harness()
        try:
            got = []

            class C:
                def push(self, *a):
                    got.append(a)
            asm = rt.Assembler()
            z.dispatch("AIZEUS_CHAT mahdi|hello there|5", h.world, h.bridge, asm, h.director, C(), {})
            z.dispatch("AIZEUS_CHAT mahdi|HQ need exfil|1", h.world, h.bridge, asm, h.director, C(), {})
            z.dispatch("AIZEUS_CHAT mahdi|@zeus build an op in Telos|0", h.world, h.bridge, asm, h.director, C(), {})
            self.assertEqual(got, [("mahdi", "hello there", "direct"), ("mahdi", "HQ need exfil", "side")])
            self.assertEqual(len(h.memory.open_orders()), 1)
        finally:
            h.close()

    def test_transport_events_update_support(self):
        h = Harness()
        try:
            h.world.transports["TR1"] = {"name": "Ghost Hawk", "stage": "tasked", "pickup": "x", "dropoff": "HQ"}
            ev = json.dumps({"seq": 1, "type": "transport", "data": {"task": "TR1", "stage": "at_pickup"}})
            z.dispatch(f"AIZ5_EVT 1 0 1 {ev}", h.world, h.bridge, rt.Assembler(), None, None, {})
            self.assertEqual(h.world.transports["TR1"]["stage"], "at_pickup")
        finally:
            h.close()


# ===================================================================== skill rules still hold (V4)
class TestSkillRules(unittest.TestCase):
    def test_builtins_cover_v5_tools(self):
        d = tempfile.mkdtemp()
        L = SkillLibrary(Path(d) / "t.db", Path(d) / "skills")
        seed_library(L)
        for name, purpose, use in [("spawn_civilians_in_town", "populate a town with civilians", "place_units"),
                                   ("helicopter_extraction", "extract players with a helicopter", "transport"),
                                   ("announce_message", "tell players something on radio chat", None)]:
            r = check_request({"name": name, "purpose": purpose, "parameters": [{"name": "pos", "type": "position"}]}, L)
            self.assertEqual(r["reason"], "BUILTIN_EXISTS", (name, r))
            if use:
                self.assertEqual(r["use"], use)
        r = check_request({"name": "announce_and_spawn", "purpose": "x", "parameters": [{"name": "m", "type": "string"}]}, L)
        self.assertEqual(r["reason"], "COMPOUND")


# ===================================================================== mission 004 SQF sanity
class TestMissionFiles(unittest.TestCase):
    def test_sqf_balanced(self):
        mdir = ROOT.parent / "mission8"
        files = list(mdir.glob("*.sqf")) if mdir.exists() else []
        if not files:
            self.skipTest("mission files not next to the agent")
        for f in files:
            s = re.sub(r'"(?:[^"]|"")*"', '""', re.sub(r"//[^\n]*|/\*.*?\*/", "", f.read_text(), flags=re.S))
            for a, b in ("()", "[]", "{}"):
                self.assertEqual(s.count(a), s.count(b), f"{f.name} {a}{b}")


if __name__ == "__main__":
    unittest.main()
