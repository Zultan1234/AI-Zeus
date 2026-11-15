"""V018 tests (offline, no Arma, no API): the operation controller end to end in a fake game, and one regression test
per failure seen in real playtests. Every test here is MOCKED - none of it was observed inside Arma."""
import json
import re
import threading
import types
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus11.mapdraw import layout  # noqa: E402
from zeus18 import binding as B  # noqa: E402
from zeus18 import premise as P  # noqa: E402
from zeus18.bundles import LEGACY, director_bundle  # noqa: E402
from zeus18.comms import ClaimGuard, Outbox, where_text  # noqa: E402
from zeus18.controller import OperationController  # noqa: E402
from zeus18.store import OpStore  # noqa: E402
from zeus18.vision18 import Inspector, check_line, parse_look  # noqa: E402
import fake18 as F  # noqa: E402
import test_v016 as t16  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"


class Rig:
    """Controller + store + outbox on the fake game."""
    def __init__(self, premise=None, plan=None, cfg_ops=None, db=None):
        self.game = F.FakeGame()
        self.state = F.FakeState(self.game)
        self.tools = F.FakeTools(self.game, self.state, plan or F.designer_plan)
        self.client = F.FakeClient(premise or F.PREMISE)
        self.runner = F.FakeRunner(self.game, self.state)
        self.cfg = {"admins": ["mahdi"], "operations": dict({"tick_s": 0.01, "roster_every_s": 0}, **(cfg_ops or {}))}
        self.ctx = {"state": self.state, "tools": self.tools, "client": self.client, "phases": self.runner, "ground": None,
                    "mapdraw": types.SimpleNamespace(markers={}, _lock=threading.Lock())}
        self.db = db or ":memory:"
        self.store = OpStore(self.db)
        self.out = Outbox(self.ctx, self.store)
        self.ctl = OperationController(self.ctx, self.cfg, self.store, self.out)
        self.ctx["controller"] = self.ctl
        self.ctx["claimguard"] = ClaimGuard(self.ctx)

    def ticks(self, n=30, until=None):
        for _ in range(n):
            self.ctl.tick()
            self.out.flush()
            cur = self.store.current_op()
            if until and (cur is None or cur["state"] in until):
                break
        return self.store.current_op()

    def said(self):
        return " | ".join(m for _, m, _ in self.tools.said)

    def op(self):
        return self.store.ops(1)[0]


# ===================================================================== the whole workflow
class TestEndToEnd(unittest.TestCase):
    def test_chat_request_is_built_and_runs(self):
        r = Rig()
        reply = r.ctl.handle_chat("mahdi", "can you make us an op with a hostage rescue", "global")
        self.assertIn("putting an operation together", reply)
        self.assertEqual(len(r.store.open_requests()), 1)                       # durable, before anything else happens
        r.out.flush()
        self.assertIn("putting an operation together", r.said())                # the ack was delivered with a receipt
        r.ticks(5, until={"AWAITING_ADMIN"})
        self.assertEqual(r.op()["state"], "AWAITING_ADMIN")
        self.assertIn("Say 'go'", r.said())
        self.assertEqual(r.game.deploys, [])                                    # nothing built before the admin says go
        r.ctl.handle_chat("mahdi", "go", "global")
        cur = r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE", r.store.transitions(cur["id"]))
        # every message persisted was delivered
        self.assertTrue(all(m["state"] == "delivered" for m in r.store.messages()))
        # objectives progress from real events, then debrief + campaign outcome
        r.state.pos["mahdi"] = list(F.CHURCH)
        r.ctl.on_event("hostage_rescued", {"name": "Yannis Doukas", "key": "N103"})
        r.ticks(2)
        objs = {o["id"]: o["status"] for o in r.store.objectives(cur["id"])}
        self.assertEqual(objs["O1"], "done")
        self.assertEqual(objs["O2"], "active")
        r.state.pos["mahdi"] = list(F.HQ)                                       # the players alone at HQ are not enough
        r.ticks(2)
        self.assertEqual({o["id"]: o["status"] for o in r.store.objectives(cur["id"])}["O2"], "active")
        hostage = next(e for e in r.store.elements(cur["id"]) if e["role"] == "hostage")
        r.game.objs[hostage["keys"][0]]["pos"] = list(F.HQ)                     # the same living hostage reaches HQ
        r.ticks(3)
        self.assertEqual(r.op()["state"], "ARCHIVED")
        self.assertEqual(r.store.outcomes()[0]["result"], "success")
        self.assertEqual(r.store.request(r.store._all("SELECT id FROM requests")[0]["id"])["status"], "SUCCEEDED")

    def test_operation_file_skips_the_question(self):
        r = Rig()
        prem, approved, probs = P.load_file(ROOT / "operations" / "general_rescue.json")
        self.assertFalse(probs)
        rid, ack = r.ctl.request("file", "operator", "console", "file", premise=dict(prem), approved=True)
        self.assertIn("building the operation now", ack)
        cur = r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE", r.store.transitions(cur["id"]))
        self.assertEqual(r.client.calls, [])                                     # the file's premise was used, no model call

    def test_admin_changes_the_idea(self):
        r = Rig()
        r.ctl.handle_chat("mahdi", "make an op", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        self.assertIsNone(r.ctl.handle_chat("mahdi", "lol amsid stop shooting me", "global"))     # banter is not a change
        self.assertEqual(r.op()["revision"], 1)
        r.ctl.handle_chat("mahdi", "make it at night with more enemies please", "global")
        self.assertIn("(revised)", r.op()["name"])
        self.assertEqual(r.op()["revision"], 2)
        self.assertEqual(r.op()["state"], "AWAITING_ADMIN")

    def test_non_admin_cannot_approve(self):
        r = Rig()
        r.ctl.handle_chat("amsid", "make us a mission", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        self.assertIsNone(r.ctl.handle_chat("amsid", "go", "global"))
        self.assertEqual(r.op()["state"], "AWAITING_ADMIN")
        r.ctl.handle_chat("mahdi", "yes", "global")
        self.assertEqual(r.op()["state"], "PLANNING")

    def test_cancel_and_queue(self):
        r = Rig()
        r.ctl.handle_chat("mahdi", "make an op", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        _rid, ack = r.ctl.request("another mission please", "amsid", "global")
        self.assertIn("queued", ack)
        r.ctl.handle_chat("mahdi", "cancel the op", "global")
        self.assertEqual(r.store.ops(5)[-1]["state"], "CANCELLED")
        r.ticks(2)
        nxt = r.store.current_op()
        self.assertIn(nxt["state"], ("DRAFT", "AWAITING_ADMIN"))                  # the queued request starts next
        self.assertEqual(nxt["contract"]["requested_by"], "amsid")


# ===================================================================== regressions from real playtests
class TestPlaytestFailures(unittest.TestCase):
    def build(self, **kw):
        r = Rig(**kw)
        r.ctl.request("rescue op", "mahdi", "global", approved=False)
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        cur = r.ticks(40, until={"ACTIVE", "FAILED"})
        return r, cur

    def test_v016_op_accepted_but_never_executed(self):
        """V016 21:44: consult 'approved' an op and queued nothing. Now the consult hands it to the durable queue."""
        r = Rig()
        r.ctx["replying"] = {"who": "mahdi"}

        class D:
            ctx = r.ctx
            _consults = 0
        out = z.DirectorAgent.consult(D(), "mahdi asks for a proper operation with transport and a diversion")
        self.assertIn("recorded in the operation queue", out)
        self.assertEqual(r.store.open_requests()[0]["source"], "consult")
        cur = r.ticks(5, until={"AWAITING_ADMIN"})
        self.assertEqual(cur["state"], "AWAITING_ADMIN")

    def test_church_briefing_pointing_to_houses(self):
        r, cur = self.build()
        hostage = next(e for e in r.store.elements(cur["id"]) if e["role"] == "hostage")
        self.assertEqual(hostage["spec"]["pos"][:2], F.CHURCH)                   # moved onto the REAL church
        self.assertEqual(hostage["spec"]["bound"]["kind"], "church")
        o1 = r.store.objectives(cur["id"])[0]
        self.assertIn("church", o1["site"]["desc"])

    def test_no_church_flexible_word_is_dropped(self):
        r = Rig()
        r.game.landmarks = [["house", F.HOUSES, "Land_House", 8, "L1"]]
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        cur = r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE")
        plan = cur["plan"]
        self.assertNotIn("church", plan["briefing"].lower())
        self.assertNotIn("church", " ".join(r.ctl.briefing(cur)).lower())

    def test_mandatory_church_missing_fails_honestly(self):
        prem = dict(F.PREMISE, mandatory=["church"])
        r = Rig(premise=prem)
        r.game.landmarks = []
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        r.ticks(20, until={"FAILED", "ACTIVE"})
        op = r.op()
        self.assertEqual(op["state"], "FAILED")
        self.assertIn("church", op["reason"])
        self.assertEqual(r.tools.plan_calls, 2)                                  # replanned once, then said so
        self.assertIn("couldn't set the operation up", r.said())

    def test_named_characters_are_created_and_ghosts_removed(self):
        r, cur = self.build()
        els = r.store.elements(cur["id"])
        inf = [e for e in els if e["spec"].get("informant_name") == "Nikos Pappas"]
        self.assertTrue(inf and inf[0]["verify"] == "verified")                  # added as a REAL person and checked
        hostage = next(e for e in els if e["role"] == "hostage")
        self.assertEqual(r.game.objs[hostage["keys"][0]]["name"], "Yannis Doukas")   # game named him Petros -> fixed
        self.assertNotIn("Marek", cur["plan"]["briefing"])                       # the baker who never existed
        self.assertNotIn("Marek", " ".join(r.ctl.briefing(cur)))

    def test_missing_marker_never_announced(self):
        r, cur = self.build()
        g = r.ctx["claimguard"]
        self.assertTrue(r.ctl.markers_verified())
        self.assertIsNone(g.check("Objective is marked on your map.", "chat:hq"))
        r.game.markers.clear()                                                  # the marker is gone in the game
        for m in r.ctl.marker_names.values():
            m["verified"] = 0
        self.assertFalse(r.ctl.markers_verified())
        self.assertTrue(str(g.check("Church is marked on your map now.", "chat:hq")).startswith("REFUSED"))
        self.assertIsNone(g.check("It's not on your map yet - 300 m east of you.", "chat:hq"))

    def test_mandatory_marker_near_another_is_moved_not_skipped(self):
        specs, notes = layout([{"kind": "objective", "pos": [100, 100], "text": "Obj"}], False, "op18", 1, 6, 80.0, existing=[[105, 100]])
        self.assertEqual(len(specs), 1)
        self.assertIn("moved", " ".join(notes))
        specs, notes = layout([{"kind": "rally", "pos": [100, 100], "text": "R"}], False, "op18", 1, 6, 80.0, existing=[[105, 100]])
        self.assertEqual(specs, [])

    def test_duplicate_spawn_after_timeout_is_reconciled(self):
        r = Rig()
        r.game.busy_once = {"hostage"}                                          # spawns, but the bridge answer times out
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        cur = r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE")
        self.assertEqual(sum(1 for ty, _ in r.game.deploys if ty == "hostage"), 1)   # never a second hostage
        job = next(j for j in r.store.jobs(cur["id"]) if j["tool"] == "hostage")
        self.assertEqual(job["status"], "reconciled")

    def test_restart_recovery(self):
        db = str(Path(tempfile.mkdtemp()) / "ops.db")
        r = Rig(db=db)
        r.game.busy_once = {"hostage"}
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        for _ in range(30):
            r.ctl.tick()
            if any(j["status"] == "sent" for j in r.store.jobs(r.op()["id"])):
                break
        self.assertTrue(any(j["status"] == "sent" for j in r.store.jobs(r.op()["id"])))
        # the agent restarts: a new controller on the same file, same game
        r2 = Rig(db=db)
        r2.game, r2.state = r.game, r.state
        r2.ctx.update({"state": r.state, "phases": r.runner})
        r2.tools.game = r.game
        r2.tools.state = r.state
        r2.runner = r.runner
        cur = r2.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(cur["state"], "ACTIVE")
        self.assertEqual(cur["revision"], r.op()["revision"])
        self.assertEqual(sum(1 for ty, _ in r.game.deploys if ty == "hostage"), 1)

    def test_player_reconnect_keeps_identity(self):
        r = Rig()
        r.ctl.refresh_roster()
        first = r.store.players()[0]
        r.game.players = []
        r.ctl.refresh_roster()
        self.assertFalse(r.store.players()[0]["connected"])
        r.game.players = [dict(F.FakeGame().players[0], role="Helicopter Pilot", pilot_slot=True)]
        r.ctl.refresh_roster()
        p = r.store.players()[0]
        self.assertTrue(p["connected"])
        self.assertEqual(p["first_seen"], first["first_seen"])
        self.assertIn("pilot_slot", p["caps"])
        self.assertEqual(len(r.store.players()), 1)

    def test_route_change_deferred_phase_waits(self):
        plan = F.designer_plan({})
        plan["phases"][1]["trigger"] = "players_near"
        plan["phases"][1]["trigger_pos"] = [16300, 17300]
        r = Rig(plan=lambda a: json.loads(json.dumps(plan)))
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        cur = r.ticks(40, until={"ACTIVE"})
        r.state.pos["mahdi"] = [14500, 17700]                                   # they went the other way
        r.ticks(5)
        self.assertNotIn("stronghold", [ty for ty, _ in r.game.deploys])
        r.state.pos["mahdi"] = [16250, 17280]
        r.ticks(5)
        self.assertIn("stronghold", [ty for ty, _ in r.game.deploys])
        self.assertEqual(cur["state"], "ACTIVE")

    def test_beats_not_at_hq_or_before_ready(self):
        r = Rig()
        self.assertTrue(r.ctl.beats_allowed()[0] is False)                      # players at HQ
        r.ctl.request("rescue op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.state.pos["mahdi"] = [16000, 17000]
        ok, why = r.ctl.beats_allowed()
        self.assertFalse(ok)
        self.assertIn("awaiting", why)

    def test_main_clue_npc_dies_fallback(self):
        prem = dict(F.PREMISE, objectives=[{"id": "O1", "intent": "Learn where he is held", "kind": "intel", "prereq": []},
                                           {"id": "O2", "intent": "Free the teacher", "kind": "rescue", "prereq": []}])
        r = Rig(premise=prem)
        r.ctl.request("op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        cur = r.ticks(40, until={"ACTIVE"})
        r.ctl.on_event("killed", {"name": "Nikos Pappas", "key": "N104"})
        r.ticks(4)
        self.assertIn(("intel", None), [(ty, None) for ty, _ in r.game.deploys])
        self.assertIn("kept notes", r.said())
        r.ctl.on_event("intel_found", {"key": "K1"})
        r.ticks(2)
        self.assertEqual({o["id"]: o["status"] for o in r.store.objectives(cur["id"])}["O1"], "done")

    def test_faction_policy_no_silent_substitution(self):
        r = Rig()
        pol = r.ctl._faction_policy({"factions": {"enemy": "rhs russian"}}, {"FACTIONS": ["CSAT (east)", "NATO (west)"]})
        self.assertNotIn("east", pol["apply"])
        self.assertIn("not loaded", pol["note"])
        pol = r.ctl._faction_policy({"factions": {}}, {"FACTIONS": ["Russia (MSV) (east)", "RHS US Army (west)"]})
        self.assertEqual(pol["apply"], {"east": "rhs russian", "west": "rhs us army"})

    def test_failed_rename_adopts_the_real_name_not_a_second_person(self):
        r = Rig()
        r.game.hostage_default_name = "Petros Ioannou"
        orig = r.tools.run

        def run(name, args, who="director"):
            if name == "brief_npc":
                return "FAILED: rename did not take"            # the rename never happens in this game
            return orig(name, args, who)
        r.tools.run = run
        r.ctl.request("op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        r.ticks(60, until={"ACTIVE", "FAILED"})
        op = r.op()
        self.assertEqual(op["state"], "ACTIVE")
        self.assertEqual(sum(1 for ty, _ in r.game.deploys if ty == "hostage"), 1)
        o1 = r.store.objectives(op["id"])[0]
        self.assertEqual(o1["success"]["name"], "Petros Ioannou")
        r.ctl.on_event("hostage_rescued", {"name": "Petros Ioannou"})
        r.ticks(2)
        self.assertEqual(r.store.objectives(op["id"])[0]["status"], "done")

    def test_ready_needs_verified_parts(self):
        r = Rig()
        orig = r.runner.deploy

        def deploy(ph):
            if ph["elements"][0]["type"] == "hostage":
                return ["hostage: hostage N999 held in a house"]          # claims success, nothing exists in the game
            return orig(ph)
        r.runner.deploy = deploy
        r.ctl.request("op", "mahdi", "global")
        r.ticks(5, until={"AWAITING_ADMIN"})
        r.ctl.approve(r.op()["id"], "mahdi")
        r.ticks(60, until={"ACTIVE", "FAILED"})
        op = r.op()
        self.assertEqual(op["state"], "FAILED")
        self.assertIn("hostage", op["reason"])
        self.assertNotIn("briefed", op["contract"])                              # no briefing for an op that isn't there
        self.assertFalse(any("ready" in m.lower() for m in r.said().split(" | ")))


class TestToolsOnRealHarness(unittest.TestCase):
    """The real Tools class (all mixins) on the V016 fake mission."""
    def setUp(self):
        self.h = t16.H16()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_water_tower_is_not_denied(self):
        self.h.ctx["ground"].scene("C112", dict(t16.t15.INFO))
        out = self.t.run("lookup", {"text": "water tower"}, "chat:hq")
        self.assertNotIn("NOT IN REGISTRY", out)
        self.assertIn("water tower", out.lower())

    def test_parking_fail_must_be_fixed_and_relation_framed(self):
        store = OpStore(":memory:")
        self.h.ctx["inspector"] = Inspector(self.h.ctx, store)
        self.h.v._ask_cam = lambda text, b64: {"verdict": "issues", "summary": "the offroad is inside the wall",
                                                 "issues": [{"problem": "clipping"}]}
        out = self.t.run("place_vehicle", {"vehicle": "V25", "mode": "near", "near": "V2", "expect": "next to the Marshall"}, "director")
        self.assertIn("CAMERA CHECK FAIL", out)
        self.assertIn("FIX IT", out)
        insp = store._all("SELECT * FROM inspections")
        self.assertEqual(json.loads(insp[0]["targets"]), ["V2", "V25"])          # both vehicles are in the frame

    def test_unusable_view_is_unknown_not_absence(self):
        store = OpStore(":memory:")
        self.h.ctx["inspector"] = Inspector(self.h.ctx, store)
        calls = []

        def ask(text, b64):
            calls.append(text)
            return {"verdict": "cannot_see", "summary": "too far to tell"}
        self.h.v._ask_cam = ask
        out = self.t.run("place_vehicle", {"vehicle": "V25", "mode": "near"}, "director")
        self.assertIn("CAMERA CHECK UNKNOWN", out)
        self.assertIn("NOT evidence", out)
        self.assertEqual(len(calls), 2)                                          # one reframe, then UNKNOWN stays

    def test_cached_inspection_and_invalidation(self):
        store = OpStore(":memory:")
        insp = Inspector(self.h.ctx, store)
        self.h.ctx["inspector"] = insp
        n = []
        self.h.v._ask_cam = lambda t, b: (n.append(1), {"verdict": "ok", "summary": "fine"})[1]
        self.h.v.policy.play_gap_s = 0
        a = insp.inspect(["V25"], "is it parked?", purpose="operator")
        b = insp.inspect(["V25"], "is it parked?", purpose="operator")
        self.assertEqual(a["result"], "PASS")
        self.assertTrue(b["cached"])
        self.assertEqual(len(n), 1)

    def test_distant_pickup_told_and_no_duplicate_helicopter(self):
        # a helicopter for mahdi just returned unused -> a second request reuses it
        with self.h.world._lock:
            self.h.world.transport_log = {"TR1": {"vehicle": "V30", "passengers": ["mahdi"], "stage": "failed", "t": time.time(), "air": True}}
        h = self.h
        base = h.mission.handler
        h.mission.handler = lambda e: ({"ok": True, "items": {"V30": {"exists": True, "alive": True, "crew": 2, "kind": "air"}}}
                                       if "AIZ6_fnc_status" in e and "V30" in e else base(e))
        out = self.t.run("transport", {"pickup": "player:mahdi", "dropoff": "Telos", "vehicle": "spawn_helicopter", "passengers": ["mahdi"],
                                        "reason": "insertion"},
                         "officer:T1")
        sent = [e for e in t16.t12.SENT if "AIZ5_fnc_transport" in e]
        self.assertTrue(sent and '"V30"' in sent[-1], (out, sent[-1:] if sent else None))

    def test_marker_claim_refused_without_controller_marker(self):
        store = OpStore(":memory:")
        ctl = OperationController(self.h.ctx, self.h.cfg, store, Outbox(self.h.ctx, store))
        self.h.ctx["controller"] = ctl
        self.h.ctx["claimguard"] = ClaimGuard(self.h.ctx)
        store.add_operation("Op", {})
        out = self.t.run("radio", {"message": "Marker's on your map now - old church."}, "chat:hq")
        self.assertTrue(out.startswith("REFUSED"), out)

    def test_design_operation_goes_to_the_queue(self):
        store = OpStore(":memory:")
        ctl = OperationController(self.h.ctx, self.h.cfg, store, Outbox(self.h.ctx, store))
        self.h.ctx["controller"] = ctl
        out = self.t.run("design_operation", {"area": "Telos", "brief": "rescue a teacher"}, "director")
        self.assertIn("OPERATION REQUEST", out)
        self.assertEqual(len(store.open_requests()), 1)
        out2 = self.t.run("design_operation", {"area": "Telos", "brief": "again"}, "director")
        self.assertTrue(out2.startswith("REFUSED"))


class TestChatAndConsole(unittest.TestCase):
    def test_fast_path_sends_op_requests_to_the_controller(self):
        r = Rig()
        ctx = dict(r.ctx, memory=rt.Memory(Path(tempfile.mkdtemp()) / "m.json", 45), desk=None, shortcut=None)
        ctx["state"] = rt.WorldState()
        chat = z.ChatAgent(ctx, dict(rt.DEFAULT_CONFIG))
        self.assertTrue(chat.fast_path("mahdi", "yo zeus make us an operation pls", "global"))
        self.assertEqual(len(r.store.open_requests()), 1)

    def test_console_go_approves(self):
        r = Rig()
        r.ctl.request("make an op", "operator", "console")
        r.ticks(5, until={"AWAITING_ADMIN"})

        class D:
            ctx = r.ctx
            cfg = {"admins": []}
            memory = None
        oid = z.DirectorAgent.push_directive(D(), "go")
        self.assertEqual(oid, "OP")
        self.assertEqual(r.op()["state"], "PLANNING")

    def test_reply_survives_tool_budget_exhaustion(self):
        """V016 22:26: four tool calls, no answer. The final answer round still speaks (V017), and op requests never
        depend on the model at all (V018 fast path)."""
        first = {"text": "", "spoke": False, "used": ["look", "sitrep", "look", "ask_director"],
                 "outs": [("ask_director", "COMMAND: operation request R1 recorded")]}
        sent = []

        class T:
            def run(self, name, args, who):
                sent.append(name)
                return "shown"
        ctx = {"state": rt.WorldState(), "memory": rt.Memory(Path(tempfile.mkdtemp()) / "m.json", 45), "tools": T()}
        chat = z.ChatAgent(ctx, dict(rt.DEFAULT_CONFIG))
        old = z.run_llm
        z.run_llm = lambda *a, **k: {"text": "", "spoke": True, "used": ["gm_say"], "outs": []}
        try:
            self.assertTrue(chat.final_say("zeus", "mahdi", "S", "U", first))
        finally:
            z.run_llm = old


class TestPieces(unittest.TestCase):
    def test_op_request_words(self):
        for s in ("make us an op", "can you create a fun mission", "set up an operation for us", "i want a mission"):
            self.assertTrue(P.is_op_request(s), s)
        for s in ("the op was fun", "where is the objective", "give us a car"):
            self.assertFalse(P.is_op_request(s), s)

    def test_premise_cleaning(self):
        p, probs = P.clean_premise({"area": "telos", "characters": [{"name": "Nikos"}, {"name": "nikos"}],
                                    "objectives": [{"id": "o2", "kind": "rescue", "prereq": ["O9"]}]}, ["Telos", "Gravia"])
        self.assertEqual(p["area"], "Telos")
        self.assertEqual(len(p["characters"]), 1)
        self.assertEqual(p["objectives"][0]["prereq"], [])
        self.assertTrue(any("duplicate" in x for x in probs))

    def test_story_people(self):
        txt = "The cell runs Telos. Talk to Marek at the market. Father Kostas built the church in 1890."
        self.assertEqual(B.unbound_meetable(txt, set(), {"Telos"}), ["Marek"])
        self.assertEqual(B.unbound_meetable(txt, {"Marek"}, {"Telos"}), [])

    def test_where_text_one_reference(self):
        self.assertEqual(where_text([100, 420], [100, 100], "mahdi"), "320 m north of mahdi")

    def test_parse_look(self):
        self.assertEqual(parse_look("[AI camera] ok: fine")[0], "PASS")
        self.assertEqual(parse_look("[AI camera] issues: clipping")[0], "FAIL")
        self.assertEqual(parse_look("[AI camera] cannot_see: too far")[0], "UNKNOWN")
        self.assertEqual(parse_look("camera not used: in a fight")[0], "UNKNOWN")
        self.assertIn("NOT evidence", check_line({"result": "UNKNOWN", "summary": "x"}))

    def test_store_fts_or_fallback(self):
        s = OpStore(":memory:")
        s.add_note("playbook", "Rescue with a redundant clue", "informant plus documents fallback")
        self.assertEqual(s.search_notes("hostage rescue informant", "playbook")[0]["title"], "Rescue with a redundant clue")

    def test_facts_keep_sources_apart(self):
        s = OpStore(":memory:")
        s.add_fact("OP1", "N7", "alive", True, "observed")
        s.add_fact("OP1", "N7", "alive", False, "belief")
        s.add_fact("OP1", "N7", "alive", False, "observed")
        live = s.facts("OP1", "N7")
        self.assertEqual(sorted((f["source"], f["value"]) for f in live), [("belief", False), ("observed", False)])

    def test_idempotent_job_key(self):
        s = OpStore(":memory:")
        a = s.add_job("OP1", "E1", "OP1:r1:E1:v1", "hostage", {})
        b = s.add_job("OP1", "E1", "OP1:r1:E1:v1", "hostage", {})
        self.assertEqual(a["id"], b["id"])

    def test_bundles_are_small_and_hide_legacy(self):
        allowed = z.director_tools(dict(rt.DEFAULT_CONFIG, features=dict(rt.DEFAULT_CONFIG["features"])))
        follow = director_bundle({}, allowed, "followup")
        order = director_bundle({}, allowed, "order")
        self.assertLessEqual(len(follow), 26)
        self.assertLess(len(order), len(allowed))
        self.assertFalse(set(order) & LEGACY)
        self.assertEqual(director_bundle({"tools": {"legacy": True}}, allowed, "order"), allowed)


class TestMission18(unittest.TestCase):
    def read(self, f):
        return (MISSION / f).read_text(encoding="utf-8")

    def test_loaded_and_functions(self):
        init = self.read("init.sqf")
        self.assertGreater(init.index("aizeus18_init"), init.index("aizeus16_init"))
        s = self.read("aizeus18.sqf")
        for k in ("AIZ18_fnc_keySeq", "AIZ18_fnc_keysSince", "AIZ18_fnc_landmarks", "AIZ18_fnc_markers", "AIZ18_fnc_entities", "AIZ18_fnc_roster"):
            self.assertIn(k, s)

    def test_boarding_waits_while_walking(self):
        s = self.read("aizeus5_forces.sqf")
        self.assertIn('["waiting"', s)
        self.assertIn("_lim = (_lim + 60) min 720", s)
        self.assertIn('if (_aboard > 0) then { ["boarded"', s)

    def test_balanced(self):
        for f in ("aizeus18.sqf", "aizeus18_init.sqf", "aizeus5_forces.sqf"):
            code = re.sub(r'"(?:[^"]|"")*"', '""', rt.strip_sqf_comments(self.read(f)))
            stack, pairs = [], {")": "(", "]": "[", "}": "{"}
            for ch in code:
                if ch in "([{":
                    stack.append(ch)
                elif ch in pairs:
                    self.assertTrue(stack and stack.pop() == pairs[ch], f)
            self.assertFalse(stack, f)


class TestWiring18(unittest.TestCase):
    def test_wiring(self):
        self.assertIn("Tools18", [c.__name__ for c in z.Tools.__mro__])
        self.assertEqual(z.VERSION, "V020")
        for n in ("request_operation", "operation_status"):
            self.assertIn(n, z.T)
            self.assertIn(n, z.ROLE_TOOLS["zeus"])
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertTrue(cfg["operations"]["confirm_premise"])
        self.assertIn("ALTIS_V020", cfg["mission_dir"])
        self.assertTrue((ROOT / "zeus18" / "playbooks.json").exists())


if __name__ == "__main__":
    unittest.main()
