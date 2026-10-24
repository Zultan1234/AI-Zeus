"""Offline tests for the V006 additions (no Arma, no API).  python -m unittest discover -s tests -v
Uses the same FakeMission idea as the V5 tests: a thread reads the command files and answers like the mission."""
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v009b as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus5.library import SkillLibrary  # noqa: E402
from zeus5.seeds import seed_library  # noqa: E402
from zeus5.skillsmith import SkillSmith  # noqa: E402
from zeus6 import console as zc  # noqa: E402
from zeus6 import persona as zp  # noqa: E402
from zeus6.designer import PhaseRunner, PlanError, validate_plan  # noqa: E402
from zeus6.governor import Governor  # noqa: E402
from zeus6.taskboard import TaskBoard  # noqa: E402
from zeus6.verifier import Verifier, evaluate, normalise  # noqa: E402
from test_v5_regression import FakeMission, PLACES, make_world  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None

STATUS = {"V7": {"exists": True, "kind": "air", "alive": True, "pos": [15400, 17600], "height": 0, "landed": True,
                 "players": [], "name": "UH-80 Ghost Hawk"}}


def handler_v6(expr):
    if "AIZ6_fnc_findSite" in expr:
        purpose = re.search(r'\["(\w+)"', expr).group(1)
        pos = [15400, 17600] if purpose == "lz" else [16800, 18400]
        return {"ok": True, "sites": [{"pos": pos, "distFromCenter": 320, "bearingFromCenter": 40, "buildingsNear": 0,
                                       "enemiesWithin": 0, "onRoad": purpose == "staging", "quality": "good"}]}
    if "AIZ6_fnc_status" in expr:
        keys = re.findall(r'"(\w+)"', expr)
        return {"ok": True, "items": {k: STATUS.get(k, {"exists": True, "kind": "group", "alive": 3, "pos": [16000, 17000]}) for k in keys},
                "players": [{"name": "mahdi", "pos": [15166, 17370], "vehicle": ""}]}
    if "AIZ6_fnc_support" in expr:
        return {"ok": True, "task": "S1", "group": "P9", "vehicle": "V9", "name": "HEMTT Repair", "units": 4, "distance": 1300, "etaSec": 150}
    if "AIZ6_fnc_moveGroup" in expr:
        return {"ok": True, "group": "P3", "mode": "move", "alive": 4, "distance": 600}
    if "AIZ5_fnc_transport" in expr:
        return {"ok": True, "vehicle": "V7", "name": "UH-80 Ghost Hawk", "task": "TR1"}
    if "AIZ5_fnc_findVehicles" in expr:
        return {"ok": True, "vehicles": [{"vehicle": "V7", "name": "UH-80 Ghost Hawk", "pos": [14610, 16790], "side": "EMPTY"}]}
    if "AIZ5_fnc_placeGroup" in expr:
        civ = '"civilian"' in expr
        n = handler_v6.n = getattr(handler_v6, "n", 0) + 1
        return {"ok": True, "group": f"P{n}", "units": 4, "skippedVisible": 0, "pos": [16207, 17297],
                "npcs": [[f"N{n}", "Eleni"]] if civ else []}
    if "AIZ5_fnc_objective" in expr:
        return {"ok": True, "objective": "OBJ1", "state": "enemy", "kind": "clear"}
    if "AIZ5_fnc_context" in expr:
        return {"ok": True, "player": "mahdi", "civilians": [], "enemies": [], "vehicles": [], "objects": []}
    return {"ok": True}


class FakeClient:
    """Scripted model: each call pops the next reply for the agent whose system prompt matches."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.lock = threading.Lock()

    def create(self, model, max_tokens, system, msgs, tools, temperature=None):
        with self.lock:
            self.calls.append({"system": system[:60], "tools": [t["name"] for t in tools], "temperature": temperature,
                               "msgs": json.loads(json.dumps(msgs, default=str))})
            return self.script.pop(0) if self.script else {"content": [], "stop_reason": "end_turn"}

    def json_call(self, model, system, payload, max_tokens, temperature=None):
        self.calls.append({"json": True, "temperature": temperature, "payload": payload})
        return self.plan, {"input_tokens": 10, "output_tokens": 10}


def tu(name, inp, i="t1"):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def reply(*uses):
    return {"content": list(uses), "stop_reason": "tool_use"}


END = {"content": [], "stop_reason": "end_turn"}


class Harness:
    def __init__(self, features=None, client=None):
        self.tmp = tempfile.mkdtemp()
        self.cfg = rt.load_config(Path(self.tmp) / "none.json")
        self.cfg.update({"mission_dir": self.tmp, "query_timeout": 3, "spawn_wait": 2, "skill_wait": 3,
                         "world_db": str(Path(self.tmp) / "world.db"), "batch_window_s": 0.2})
        if features:
            self.cfg["features"].update(features)
        self.world = make_world()
        self.bridge = rt.Bridge(self.tmp, 3)
        self.world.query = lambda e: self.bridge.query(e, timeout=3)
        self.memory = rt.Memory(Path(self.tmp) / "mem.json")
        L = SkillLibrary(Path(self.tmp) / "t.db", Path(self.tmp) / "skills")
        seed_library(L)
        self.client = client or FakeClient([])
        self.ctx = {"state": self.world, "bridge": self.bridge, "memory": self.memory, "library": L, "client": self.client,
                    "trace": rt.ZeusTrace(Path(self.tmp) / "trace.jsonl"), "run_llm": z.run_llm, "consult_answers": {}}
        self.ctx["smith"] = SkillSmith(L, lambda *a: {}, self.cfg, log=lambda *a: None)
        z.wire_v006(self.ctx, self.cfg, Path(self.tmp) / "tasks.json", Path(self.tmp) / "comms.json")
        self.tools = z.Tools(self.ctx, self.cfg)
        self.ctx["tools"] = self.tools
        self.director = z.DirectorAgent(self.ctx, self.cfg)
        self.ctx["director"] = self.director
        self.ctx["refresh_catalog"] = self.director.refresh_catalog
        self.chat = z.ChatAgent(self.ctx, self.cfg)
        self.ctx["chat"] = self.chat
        self.ctx["phases"] = PhaseRunner(self.tools, self.world, self.memory, lambda *a: None)
        self.mission = FakeMission(self.bridge, self.world, handler_v6)
        self.mission.start()
        self.board = self.ctx.get("board")

    def wait_status(self, tid, statuses, timeout=5):
        end = time.time() + timeout
        while time.time() < end:
            t = self.board.get(tid)
            if t and t["status"] in statuses:
                return t
            time.sleep(0.02)
        return self.board.get(tid)

    def close(self):
        self.mission.stop_flag = True


# ===================================================================== 1. API key from start_v009b.bat only
class TestApiKey(unittest.TestCase):
    def test_key_read_from_own_start_bat(self):
        d = Path(tempfile.mkdtemp())
        (d / "start_v009b.bat").write_text('@echo off\r\nset "DEEPSEEK_API_KEY=sk-test-123456"\r\npython zeus_v009b.py\r\n')
        old_root, old_env = rt.ROOT, os.environ.pop("DEEPSEEK_API_KEY", None)
        try:
            rt.ROOT = d
            key, src = rt.load_api_key(rt.load_config(d / "none.json"))
            self.assertEqual(key, "sk-test-123456")
            self.assertIn("start_v009b.bat", src)
        finally:
            rt.ROOT = old_root
            if old_env:
                os.environ["DEEPSEEK_API_KEY"] = old_env

    def test_no_external_key_files(self):
        self.assertEqual(rt.DEFAULT_CONFIG["api_key_fallback_files"], ["start_v009b.bat"])
        self.assertNotIn("Agent_V2", json.dumps(json.loads((ROOT / "config.json").read_text())))

    def test_placeholder_is_not_a_key(self):
        d = Path(tempfile.mkdtemp())
        (d / "start_v009b.bat").write_text('set "DEEPSEEK_API_KEY=PASTE-YOUR-KEY-HERE"\r\n')
        old_root, old_env = rt.ROOT, os.environ.pop("DEEPSEEK_API_KEY", None)
        try:
            rt.ROOT = d
            self.assertIsNone(rt.load_api_key(rt.load_config(d / "none.json"))[0])
        finally:
            rt.ROOT = old_root
            if old_env:
                os.environ["DEEPSEEK_API_KEY"] = old_env


# ===================================================================== 2. console never blocks the agent
class TestConsole(unittest.TestCase):
    def test_frozen_console_does_not_block_cprint(self):
        class Frozen(io.StringIO):
            def write(self, s):
                time.sleep(3)          # like a QuickEdit "Select" window
                return len(s)
        old_out, old_q, old_p = sys.stdout, rt.QUIET, rt.PRINTER
        try:
            rt.QUIET = False
            sys.stdout = Frozen()
            p = zc.AsyncPrinter(tempfile.mkdtemp())
            p.start()
            rt.PRINTER = p
            t0 = time.time()
            for i in range(50):
                rt.cprint("director", f"line {i}")
            self.assertLess(time.time() - t0, 0.5)
            time.sleep(0.2)
            self.assertIn("line 0", Path(p.log_path).read_text())
        finally:
            sys.stdout, rt.QUIET, rt.PRINTER = old_out, old_q, old_p

    def test_disable_quickedit_is_safe_everywhere(self):
        self.assertIsInstance(zc.disable_quickedit(), str)


# ===================================================================== 3. task board
class TestTaskBoard(unittest.TestCase):
    def test_lifecycle_and_comms_view(self):
        b = TaskBoard()
        self.assertFalse(b.promise_backed())
        t = b.create("support", "engineers repair the heli", "player via HQ", ["mahdi"], 10)
        self.assertTrue(b.promise_backed())
        b.set_public(t["id"], "repair truck 900 m out, driving in")
        txt = b.for_prompt("comms")
        self.assertIn("ONLY truth", txt)
        self.assertIn("900 m out", txt)
        b.set_status(t["id"], "done", public="complete (verified)")
        self.assertEqual(b.active_count(), 0)


# ===================================================================== 4. verifier (code, not the model)
class TestVerifier(unittest.TestCase):
    def setUp(self):
        self.w = make_world()
        self.b = TaskBoard()

    def test_vehicle_at_landed_aboard(self):
        t = {"criteria": [{"type": "vehicle_at", "vehicle": "V7", "pos": [15400, 17600], "radius": 60},
                          {"type": "vehicle_landed", "vehicle": "V7"},
                          {"type": "players_aboard", "vehicle": "V7", "players": ["mahdi"]}], "refs": {}}
        st = {"items": {"V7": {**STATUS["V7"], "pos": [15900, 17600]}}, "players": [{"name": "mahdi", "pos": [0, 0]}]}
        r = evaluate(t, st, self.w)
        self.assertFalse(r["passed"])
        self.assertIn("500 m from target", r["public"])
        st["items"]["V7"] = {**STATUS["V7"], "players": ["mahdi"]}
        self.assertTrue(evaluate(t, st, self.w)["passed"])

    def test_destroyed_is_fatal(self):
        t = {"criteria": [{"type": "group_at", "group": "P9", "pos": [100, 100], "radius": 80}], "refs": {}}
        r = evaluate(t, {"items": {"P9": {"exists": True, "alive": 0}}, "players": []}, self.w)
        self.assertIn("wiped out", r["fatal"])

    def test_transport_stage_order(self):
        self.w.transports["TR1"] = {"name": "Ghost Hawk", "stage": "returned", "reached": ["tasked", "at_pickup", "boarded", "complete", "returned"]}
        t = {"criteria": [{"type": "transport_stage", "transport": "TR1", "stage": "complete"}], "refs": {"transport": "TR1"}}
        self.assertTrue(evaluate(t, {"items": {}, "players": []}, self.w)["passed"])

    def test_normalise_resolves_words_and_rejects_junk(self):
        ok, errs = normalise([{"type": "player_at", "player": "mahdi", "location": "Telos"}, {"type": "teleport"},
                              {"type": "group_at", "group": "P1", "location": "Atlantis"}], self.w.resolve)
        self.assertEqual(ok[0]["pos"], [16207, 17297])
        self.assertEqual(len(errs), 2)

    def test_stall_and_deadline_detected(self):
        t = self.b.create("support", "engineers to mahdi", deadline_min=10)
        self.b.set_criteria(t["id"], [{"type": "group_at", "group": "P9", "pos": [15166, 17370], "radius": 60}])
        self.b.set_status(t["id"], "active")
        probs, dones = [], []
        cfg = {"stall_after_s": 60}
        v = Verifier(self.b, self.w, lambda e: {"ok": True, "items": {"P9": {"exists": True, "alive": 3, "pos": [16000, 17370]}}, "players": []},
                     cfg, on_done=lambda t, c: dones.append(t), on_problem=lambda t, r, c: probs.append(r))
        now = time.time()
        v.tick(now)
        v.tick(now + 30)
        self.assertEqual(probs, [])
        v.tick(now + 90)
        self.assertTrue(probs and "stalled" in probs[0], probs)
        self.assertIn("834 m from target", self.b.get(t["id"])["public"])


# ===================================================================== 5. honest comms
class TestHonestComms(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def tearDown(self):
        self.h.close()

    def test_promise_without_task_refused(self):
        out = self.h.tools.run("radio", {"message": "Engineers are right behind you, ETA 2 minutes."}, "chat:hq")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn("ask_director", out)

    def test_plain_talk_allowed_and_promise_after_task(self):
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "Copy that Mahdi, stand by."}, "chat:hq"))
        self.h.board.create("transport", "extract mahdi")
        self.assertIn("radio sent", self.h.tools.run("radio", {"message": "Bird is inbound to you.", "urgent": True}, "chat:hq"))


# ===================================================================== 6. governor
class TestGovernor(unittest.TestCase):
    def test_limits(self):
        cfg = rt.load_config(Path(tempfile.mkdtemp()) / "x.json")
        cfg["governor"].update({"max_active_tasks": 1, "force_actions_per_window": 2, "hint_min_gap_s": 40})
        g, b = Governor(cfg), TaskBoard()
        self.assertIsNone(g.check("assign_task", {}, "director", b))
        b.create("transport", "x")
        self.assertIn("tasks already running", g.check("assign_task", {}, "director", b))
        for _ in range(2):
            self.assertIsNone(g.check("place_units", {}, "director"))
            g.record("place_units", {}, "director")
        self.assertIn("force actions", g.check("place_units", {}, "director"))
        self.assertIsNone(g.check("place_units", {}, "officer:T1"))      # task work was admitted with the task
        self.assertIsNone(g.check("place_units", {}, "designer"))
        g.record("gm_say", {"display": "hint"}, "director")
        self.assertIn("hint", g.check("gm_say", {"message": "x"}, "director"))
        self.assertIsNone(g.check("gm_say", {"message": "x"}, "chat:gm"))    # answers to player actions are never blocked


# ===================================================================== 7-8. where: LZ and staging chosen by code
class TestSpatial(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def tearDown(self):
        self.h.close()

    def test_heli_lands_on_found_lz_not_player_or_town(self):
        out = self.h.tools.run("transport", {"pickup": "player:mahdi", "dropoff": "HQ", "vehicle": "spawn_helicopter",
                                             "reason": "extraction"}, "officer:T1")
        self.assertIn("pickup LZ = site:S1", out)
        cmd = [c for c in self.h.mission.seen if "AIZ5_fnc_transport" in c][-1]
        self.assertIn("[15400, 17600]", cmd)           # the LZ, not the player position
        self.assertNotIn("[15166, 17370]", cmd)
        self.assertIn("S1", self.h.world.sites)
        self.assertEqual(self.h.world.resolve("site:S1"), [15400, 17600])

    def test_find_site_tool(self):
        out = self.h.tools.run("find_site", {"purpose": "lz", "near": "player:mahdi"}, "officer:T1")
        self.assertIn("site:S1 [15400, 17600]", out)
        self.assertIn("NE", out)

    def test_support_drives_in_from_staging_and_reports(self):
        t = self.h.board.create("support", "engineers repair V7")
        out = self.h.tools.run("send_support", {"kind": "engineers", "to": "V7", "reason": "heli damaged"}, f"officer:{t['id']}")
        self.assertIn("HEMTT Repair", out)
        self.assertIn("staging site:", out)
        cmd = [c for c in self.h.mission.seen if "AIZ6_fnc_support" in c][-1]
        self.assertIn("[16800, 18400]", cmd)            # starts on the staging road
        self.assertIn('"V7"', cmd)                      # repair target
        refs = self.h.board.get(t["id"])["refs"]
        self.assertEqual((refs["group"], refs["vehicle"]), ("P9", "V9"))
        sid = refs["support"]
        voices = []
        self.h.chat.push_voice = lambda k, p: voices.append(p["text"])
        ev = json.dumps({"seq": 1, "type": "support", "data": {"task": sid, "stage": "stuck", "note": "blocked road"}})
        z.dispatch(f"AIZ5_EVT 1 0 1 {ev}", self.h.world, self.h.bridge, rt.Assembler(), None, self.h.chat, {})
        self.assertEqual(self.h.world.supports[sid]["stage"], "stuck")
        self.assertTrue(voices and "held up" in voices[0], voices)

    def test_pilot_speaks_on_transport_stage(self):
        self.h.world.transports["TR1"] = {"name": "Ghost Hawk", "stage": "tasked", "callsign": "Hawk 2-1", "eta": 120, "air": True}
        voices = []
        self.h.chat.push_voice = lambda k, p: voices.append(p)
        ev = json.dumps({"seq": 2, "type": "transport", "data": {"task": "TR1", "stage": "at_pickup"}})
        z.dispatch(f"AIZ5_EVT 2 0 1 {ev}", self.h.world, self.h.bridge, rt.Assembler(), None, self.h.chat, {})
        self.assertIn("Hawk 2-1", voices[0]["text"])
        self.assertEqual(voices[0]["identity"], "AirBase")
        self.assertEqual(self.h.world.transport_log["TR1"]["reached"][-1], "at_pickup")


# ===================================================================== 9-10. task officer loop
class TestOfficers(unittest.TestCase):
    def test_assign_plan_act_verify_done(self):
        c = FakeClient([
            reply(tu("find_site", {"purpose": "lz", "near": "player:mahdi"}, "a")),
            reply(tu("transport", {"pickup": "site:S1", "dropoff": "HQ", "vehicle": "spawn_helicopter", "reason": "extract"}, "b"),
                  tu("set_criteria", {"criteria": [{"type": "players_aboard", "vehicle": "V7", "players": ["mahdi"]}]}, "c"),
                  tu("task_note", {"note": "Pickup LZ: open field 320 m NE of you"}, "d")),
            END])
        h = Harness(client=c)
        try:
            voices = []
            h.chat.push_voice = lambda k, p: voices.append((k, p))
            out = h.tools.run("assign_task", {"kind": "transport", "goal": "extract mahdi to HQ by helicopter"}, "director")
            self.assertIn("task T1 assigned", out)
            t = h.wait_status("T1", ("active",))
            self.assertEqual(t["status"], "active", t)
            self.assertEqual(t["plan"], "Pickup LZ: open field 320 m NE of you")
            kinds = {c["type"] for c in t["criteria"]}
            self.assertEqual(kinds, {"players_aboard", "transport_stage"})        # officer's + code default
            self.assertEqual(c.calls[0]["temperature"], h.cfg["temperatures"]["officer"])
            ver = Verifier(h.board, h.world, lambda e: h.bridge.query(e, timeout=3), h.cfg, h.ctx["officers"].done, h.ctx["officers"].problem)
            ver.tick()
            self.assertEqual(h.board.get("T1")["status"], "active")             # nobody aboard yet
            STATUS["V7"]["players"] = ["mahdi"]
            tr = t["refs"]["transport"]
            h.world.transports[tr]["reached"] = ["tasked", "at_pickup", "boarded", "at_dropoff", "complete"]
            h.world.transports[tr]["stage"] = "complete"
            ver.tick()
            self.assertEqual(h.board.get("T1")["status"], "done")
        finally:
            STATUS["V7"]["players"] = []
            h.close()

    def test_problem_retries_then_escalates(self):
        c = FakeClient([reply(tu("move_group", {"group": "P3", "to": "Telos", "mode": "move", "reason": "x"}, "a")), END,
                        reply(tu("move_group", {"group": "P3", "to": "Telos", "mode": "move", "reason": "retry other road"}, "b")), END])
        h = Harness(client=c)
        try:
            internals, voices = [], []
            h.director.push_internal = internals.append
            h.chat.push_voice = lambda k, p: voices.append((k, p["event"]))
            h.tools.run("assign_task", {"kind": "move", "goal": "P3 to Telos"}, "director")
            t = h.wait_status("T1", ("active",))
            self.assertEqual(t["criteria"][0]["type"], "group_at")
            h.ctx["officers"].problem(t, "stalled: no progress", None)
            t = h.wait_status("T1", ("active",))
            self.assertEqual(t["attempts"], 2)
            self.assertIn("stalled", json.dumps(c.calls[2]["msgs"]))            # retry prompt carries the measurement
            h.ctx["officers"].problem(t, "stalled again", None)
            t = h.board.get("T1")
            self.assertEqual(t["status"], "escalated")
            self.assertTrue(any("ESCALATION" in i for i in internals))
            self.assertIn(("task", "escalated"), voices)
        finally:
            h.close()


# ===================================================================== 11. HQ asks command
class TestConsult(unittest.TestCase):
    def test_hq_asks_director_and_gets_real_decision(self):
        c = FakeClient([
            reply(tu("assign_task", {"kind": "support", "goal": "engineers repair V7 near mahdi"}, "a"),
                  tu("answer_comms", {"answer": "Engineers are being sent from the east road.", "decision": "approved"}, "b")),
            END])
        h = Harness(client=c, features={"task_officers": True})
        try:
            h.ctx["officers"]._start = lambda tid, rep: None        # don't run the officer in this test
            out = h.tools.run("ask_director", {"question": "Mahdi needs engineers for the helicopter"}, "chat:hq")
            self.assertTrue(out.startswith("COMMAND APPROVED"), out)
            self.assertIn("task T1", out)
            self.assertIn("answer_comms", c.calls[0]["tools"])
            self.assertEqual(c.calls[0]["temperature"], h.cfg["temperatures"]["consult"])
        finally:
            h.close()

    def test_no_answer_means_no_promise(self):
        h = Harness(client=FakeClient([END]))
        try:
            out = h.tools.run("ask_director", {"question": "can we get air support?"}, "chat:hq")
            self.assertIn("do not promise", out)
        finally:
            h.close()

    def test_role_and_director_tool_sets(self):
        cfg = rt.load_config(Path(tempfile.mkdtemp()) / "x.json")
        self.assertIn("ask_director", z.role_tools("hq", cfg))
        self.assertNotIn("forward_to_zeus", z.role_tools("hq", cfg))
        self.assertNotIn("transport", z.director_tools(cfg))        # must go through a verified task
        self.assertIn("assign_task", z.director_tools(cfg))
        cfg["features"]["task_officers"] = False
        self.assertIn("transport", z.director_tools(cfg))
        cfg["features"]["comms_director_link"] = False
        self.assertIn("forward_to_zeus", z.role_tools("hq", cfg))


# ===================================================================== 12. mission designer
PLAN = {"name": "Operation Olive Branch", "story": "CSAT hold Telos", "briefing": "Overlord to all: Telos is held, clear it.",
        "secrets": ["the officer sleeps in the church"],
        "phases": [
            {"name": "Take Telos", "trigger": "start", "elements": [
                {"type": "objective", "id": "OBJ1", "name": "Telos church", "location": "Telos", "radius": 150, "kind": "clear"},
                {"type": "force", "side": "east", "composition": "squad", "location": "Telos", "posture": "garrison"},
                {"type": "force", "side": "east", "composition": "sentries", "location": "Telos", "offset_m": 250, "offset_bearing": 270, "posture": "hold"},
                {"type": "force", "side": "east", "composition": "fireteam", "location": "Telos", "posture": "patrol", "radius": 250},
                {"type": "civilians", "location": "Telos", "count": 4, "informant_persona": "nervous baker", "informant_knowledge": "8 soldiers in the church"},
                {"type": "objective", "id": "OBJ2", "name": "Ghost", "location": "Atlantis"}]},
            {"name": "Counter-attack", "trigger": "after_objective:OBJ1", "elements": [
                {"type": "force", "side": "east", "composition": "squad", "location": "Telos", "offset_m": 700, "offset_bearing": 90, "posture": "defend"},
                {"type": "radio", "message": "Overlord: enemy QRF moving on Telos from the east!"}]},
            {"name": "Recon", "trigger": "after_minutes:8", "elements": [
                {"type": "objective", "id": "OBJ3", "name": "Athira checkpoint", "location": "Athira", "kind": "clear"}]}]}


class TestDesigner(unittest.TestCase):
    def test_validate(self):
        w = make_world()
        plan, warns = validate_plan(json.loads(json.dumps(PLAN)), w.resolve, 40)
        self.assertEqual(len(plan["phases"]), 3)
        self.assertTrue(any("Atlantis" in x for x in warns))
        self.assertEqual(plan["phases"][2]["elements"][0]["kind"], "reach")     # no defenders -> not an empty clear objective
        self.assertLessEqual(plan["units"], 40)
        with self.assertRaises(PlanError):
            validate_plan({"phases": []}, w.resolve)

    def test_design_operation_deploys_phase_1_then_counter_attack(self):
        c = FakeClient([])
        c.plan = json.loads(json.dumps(PLAN))
        h = Harness(client=c)
        try:
            out = h.tools.run("design_operation", {"area": "Telos", "minutes": 15, "brief": "clear Telos", "difficulty": "normal"}, "director")
            self.assertIn("phase 1 deployed", out)
            self.assertEqual(c.calls[0]["temperature"], h.cfg["temperatures"]["designer"])
            seen = "\n".join(h.mission.seen)
            self.assertEqual(seen.count("AIZ5_fnc_placeGroup"), 4)          # 3 forces + civilians
            self.assertIn("Telos is held", seen)                             # briefing radio
            self.assertEqual(h.memory.operation["name"], "Operation Olive Branch")
            briefed = [n for n in h.world.npcs.values() if "church" in n.get("knowledge", "")]
            self.assertTrue(briefed)
            runner = h.ctx["phases"]
            self.assertEqual(runner.due(), [])
            h.world.skill_snap = {"objectives": [{"id": "OBJ1", "state": "captured", "pos": [16207, 17297]}]}
            n0 = len(h.mission.seen)
            runner.tick()
            self.assertTrue(any("QRF" in s for s in h.mission.seen[n0:]))
            self.assertTrue(runner.plan["phases"][1]["deployed"])
            self.assertFalse(runner.plan["phases"][2]["deployed"])
            runner.tick(time.time() + 9 * 60)
            self.assertTrue(runner.plan["phases"][2]["deployed"])
        finally:
            h.close()


# ===================================================================== 13. persona
class TestPersona(unittest.TestCase):
    def test_hq_is_a_person_with_the_honesty_rule(self):
        cfg = rt.load_config(Path(tempfile.mkdtemp()) / "x.json")
        s = zp.hq_system(cfg, zp.mood({"playersDown": 1}, None))
        self.assertIn("Captain Lena Varga", s)
        self.assertIn("Never say something is coming", s)
        self.assertIn("someone is down", s)
        cfg["features"]["persona"] = False
        self.assertNotIn("Lena", zp.hq_system(cfg, "x"))

    def test_pilot_lines(self):
        self.assertIn("Hawk 2-1", zp.pilot_line("enroute_pickup", "Hawk 2-1", 130))
        self.assertIn("2 minutes", zp.pilot_line("enroute_pickup", "Hawk 2-1", 130))
        self.assertIsNone(zp.pilot_line("returned", "Hawk 2-1"))


# ===================================================================== 14. mission files
class TestMissionV006(unittest.TestCase):
    def test_v006_sqf_balanced_and_loaded(self):
        mdir = None
        for cand in (ROOT.parent / "mission8", ROOT.parent.parent.parent.parent / "Documents" / "Arma 3" / "mpmissions" / "AI_ZEUS_TEST_ALTIS_V006.Altis"):
            if (cand / "aizeus6.sqf").exists():
                mdir = cand
        if mdir is None:
            self.skipTest("mission folder not found next to the agent")
        for f in ("aizeus6.sqf", "aizeus6_init.sqf"):
            s = re.sub(r'"(?:[^"]|"")*"', '""', re.sub(r"//[^\n]*|/\*.*?\*/", "", (mdir / f).read_text(), flags=re.S))
            for a, b in ("()", "[]", "{}"):
                self.assertEqual(s.count(a), s.count(b), f"{f} {a}{b}")
        self.assertIn("aizeus6_init.sqf", (mdir / "init.sqf").read_text())
        s6 = (mdir / "aizeus6.sqf").read_text()
        for fn in ("AIZ6_fnc_status", "AIZ6_fnc_findSite", "AIZ6_fnc_support", "AIZ6_fnc_moveGroup"):
            self.assertIn(fn + " = {", s6)


if __name__ == "__main__":
    unittest.main()
