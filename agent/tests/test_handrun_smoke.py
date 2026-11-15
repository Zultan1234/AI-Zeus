"""[SIM] Step 0.5 hand-run smoke tool against a simulated mission. These results are simulator results, not Arma
results. The simulated mission follows AIZ3_fnc_runAction as read in aizeus3_core.sqf: a finished id is answered
ALREADY_DONE and never run again; a failed id may run again; qActionStatus reports exists/status/attempt/outputs."""
from __future__ import annotations

import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from curator.journal import Journal, read  # noqa: E402
from handrun import smoke_move as sm  # noqa: E402

E2_POS = [17243, 18042]


class FakeMission:
    def __init__(self, journal_path):
        self.jp = journal_path
        self.ledger = {}
        self.executions = 0
        self.action_sends = 0
        self.queries = 0
        self.drop_next_command = False
        self.drop_next_reply = False
        self.busy = False
        self.group_found = True
        self.players = [{"name": "mahdi", "pos": [15193, 17347]}]
        self.players_answer = True
        self.actions = {}
        self.pos = list(E2_POS)
        self.dest = None
        self.recorded_before_send = []

    # --- Bridge interface used by the tool
    def send(self, text, label=""):
        m = re.match(r'^\["([^"]+)", "handrun_move", 1, \{', text)
        assert m, text[:80]
        aid = m.group(1)
        self.action_sends += 1
        recs = read(self.jp)
        self.recorded_before_send.append(any(r.get("kind") == "action_state" and r.get("state") == "recorded"
                                             and r.get("action") == aid for r in recs))
        if self.drop_next_command:
            self.drop_next_command = False
            return 100 + self.action_sends
        a = self.ledger.get(aid)
        if a and a["status"] in ("done", "cleaned"):
            rec = {"event": "reject", "action": aid, "code": "ALREADY_" + a["status"].upper()}
        elif self.busy:
            rec = {"event": "reject", "action": aid, "code": "BUSY", "busy": "X"}
        else:
            a = a or {"attempt": 0}
            a["attempt"] += 1
            self.executions += 1
            dm = re.search(r'\["dest", \[(\d+), (\d+)\]\]', text)
            self.dest = [int(dm.group(1)), int(dm.group(2))]
            if self.group_found:
                a.update(status="done", outputs={"group": "P7", "move": {"ok": True, "group": "P7"}}, error=[])
            else:
                a.update(status="failed", outputs={}, error=["SMOKE", "GROUP_NOT_FOUND", "no group", ""])
            self.ledger[aid] = a
            rec = {"event": "end", "action": aid, "status": a["status"], "attempt": a["attempt"],
                   "outputs": a["outputs"], "error": a["error"]}
        if self.drop_next_reply:
            self.drop_next_reply = False
        else:
            self.actions[aid] = rec
        return 100 + self.action_sends

    def wait_action(self, aid, timeout):
        return self.actions.pop(aid, None)

    def query(self, expr, timeout=None):
        self.queries += 1
        if "AIZ6_fnc_status" in expr:
            if expr.startswith("[[]]"):
                return {"ok": True, "items": {}, "players": self.players} if self.players_answer else {"ok": False, "error": "no reply"}
            key = re.search(r'\[\["([^"]+)"\]\]', expr).group(1)
            if self.dest is not None and self.executions:
                d = math.dist(self.pos, self.dest)
                if d > 0:
                    k = min(1.0, 40 / d)
                    self.pos = [round(self.pos[0] + (self.dest[0] - self.pos[0]) * k), round(self.pos[1] + (self.dest[1] - self.pos[1]) * k)]
            return {"ok": True, "items": {key: {"exists": True, "kind": "group", "alive": 4, "pos": list(self.pos), "speed": 5}},
                    "players": self.players}
        if "AIZ3_fnc_qActionStatus" in expr:
            aid = re.search(r'\["([^"]+)"\]', expr).group(1)
            a = self.ledger.get(aid)
            if not a:
                return {"ok": True, "action": aid, "exists": False}
            return {"ok": True, "action": aid, "exists": True, "status": a["status"], "attempt": a["attempt"],
                    "outputs": a["outputs"], "error": a["error"]}
        raise AssertionError("unexpected query " + expr)


class FakeFeeder:
    def __init__(self, clock):
        st = {"mission": "AI_ZEUS_TEST_ALTIS_V020P", "epoch": "E1-1",
              "switches": {"digIn": False, "unitCheck": False, "autoCleanup": False, "legacyImport": False}}
        self.status = (st, clock())
        self.hb = (5, clock())
        self.census = ({"groups": [{"name": "E2", "id": "2:7", "alive": 4, "wps": 6, "pos": list(E2_POS)},
                                   {"name": "E1", "id": "2:5", "alive": 7, "wps": 1, "pos": [17868, 18148]}]}, clock())
        self.mission = "AI_ZEUS_TEST_ALTIS_V020P"
        self.begins = {}


class Clock:
    def __init__(self):
        self.t = 5000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.j = Journal(Path(self.td.name), "C20261115000000-abc123", prefix="handrun")
        self.m = FakeMission(self.j.path)
        self.f = FakeFeeder(self.clock)
        self.out = []
        self.answer = True

    def tearDown(self):
        self.j.close()
        self.td.cleanup()

    def tool(self):
        return sm.SmokeMove(dict(sm.DEFAULTS), self.j, self.m, self.f, confirm=lambda p: self.answer,
                            say=self.out.append, clock=self.clock, sleep=self.clock.sleep)

    def states(self):
        return [r["state"] for r in read(self.j.path) if r["kind"] == "action_state"]


class TestHappyPath(Base):
    def test_one_order_recorded_before_send_runs_once_and_is_seen_moving(self):
        out = self.tool().run()
        self.assertEqual(out, "committed")
        self.assertEqual(self.m.executions, 1)
        self.assertEqual(self.m.action_sends, 1)
        self.assertEqual(self.m.recorded_before_send, [True])
        self.assertEqual(self.states(), ["recorded", "sent", "reported", "committed"])
        rec = next(r for r in read(self.j.path) if r.get("state") == "recorded")
        self.assertIn("call AIZ3_fnc_runAction", rec["command"])
        self.assertIn('"E2"', rec["command"])

    def test_destination_is_toward_the_village_and_bounded(self):
        d = sm.destination(E2_POS, [17827, 18129], 300)
        self.assertAlmostEqual(math.dist(E2_POS, d), 300, delta=1.5)
        self.assertEqual(sm.destination([0, 0], [100, 0], 300), [100, 0])


class TestLostMessages(Base):
    def test_lost_reply_is_unknown_then_resolved_by_status_not_by_resending(self):
        self.m.drop_next_reply = True
        out = self.tool().run()
        self.assertEqual(out, "committed")
        self.assertEqual(self.m.executions, 1)
        self.assertEqual(self.m.action_sends, 1)
        st = self.states()
        self.assertEqual(st[:3], ["recorded", "sent", "unknown"])
        self.assertIn("reported", st)
        self.assertNotIn("failed", st)

    def test_lost_command_stays_unknown_forever_and_nothing_is_resent(self):
        self.m.drop_next_command = True
        out = self.tool().run()
        self.assertEqual(out, "unknown")
        self.assertEqual(self.m.action_sends, 1)            # no second send, no new id
        self.assertEqual(self.m.executions, 0)
        self.assertEqual(self.states(), ["recorded", "sent", "unknown"])
        self.assertNotIn("failed", self.states())
        self.assertTrue(any("Do NOT send a new order" in o for o in self.out))
        self.assertGreaterEqual(self.clock.t - 5000, sm.DEFAULTS["status_for_s"])   # waited ten times longer: still unknown


class TestSameIdAgain(Base):
    def test_resend_same_id_is_answered_already_done_and_does_not_run(self):
        t = self.tool()
        self.assertEqual(t.run(), "committed")
        rec = next(r for r in read(self.j.path) if r.get("state") == "recorded")
        out = self.tool().resend_same(rec["action"], rec["command"])
        self.assertEqual(out, "dedup_ok")
        self.assertEqual(self.m.executions, 1)
        self.assertEqual(self.m.action_sends, 2)

    def test_status_only_sends_no_order(self):
        self.tool().status_only("HR-X-1")
        self.assertEqual(self.m.action_sends, 0)


class TestEvidenceOutcomes(Base):
    def test_mission_reported_failure_is_failed_with_its_reason(self):
        self.m.group_found = False
        self.assertEqual(self.tool().run(), "failed")
        self.assertEqual(self.states()[-1], "failed")

    def test_busy_is_not_executed(self):
        self.m.busy = True
        self.assertEqual(self.tool().run(), "not_executed")
        self.assertEqual(self.m.executions, 0)


class TestNothingSentUnlessSafe(Base):
    def assert_refused(self, contains):
        self.assertEqual(self.tool().run(), "refused")
        self.assertEqual(self.m.action_sends, 0)
        self.assertEqual(self.states(), [])
        self.assertTrue(any(contains in o for o in self.out), self.out)

    def test_player_near_the_group(self):
        self.m.players = [{"name": "mahdi", "pos": [17300, 18000]}]
        self.assert_refused("players too close")

    def test_player_near_the_destination(self):
        dest = sm.destination(E2_POS, [17827, 18129], 300)
        self.m.players = [{"name": "mahdi", "pos": [dest[0] + 500, dest[1]]}]
        self.assert_refused("players too close")

    def test_wrong_mission(self):
        st = dict(self.f.status[0], mission="AI_ZEUS_TEST_ALTIS_V020")
        self.f.status = (st, self.clock())
        self.assert_refused("not the V020P")

    def test_stale_status(self):
        self.clock.t += 30
        self.f.hb = (5, self.clock())
        self.assert_refused("old")

    def test_switch_on(self):
        st = json.loads(json.dumps(self.f.status[0]))
        st["switches"]["digIn"] = True
        self.f.status = (st, self.clock())
        self.assert_refused("switches")

    def test_no_heartbeat(self):
        self.f.hb = None
        self.assert_refused("heartbeat")

    def test_no_e2_in_census(self):
        self.f.census = ({"groups": [{"name": "E1", "alive": 7, "pos": [1, 1]}]}, self.clock())
        self.assert_refused("callsign E2")

    def test_players_unreadable(self):
        self.m.players_answer = False
        self.assert_refused("player positions")

    def test_host_says_no(self):
        self.answer = False
        self.assertEqual(self.tool().run(), "cancelled")
        self.assertEqual(self.m.action_sends, 0)
        self.assertEqual(self.states(), [])


class TestCommandLine(unittest.TestCase):
    """[SIM] The real entry point on throwaway folders, with no mission running: it must refuse WITHOUT building
    V020's Bridge (which would write to the mission's command folder), write its journal and release its lock."""

    def test_refuses_before_touching_any_command_folder(self):
        import builtins
        from curator import config as cconfig
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            for d in ("rpt", "mission", "agents"):
                (td / d).mkdir()
            (td / "rpt" / "a.rpt").write_text("x\n")
            cfg = cconfig.load(Path("/nonexistent.json"))
            cfg.update(rpt_dir=str(td / "rpt"), mission_dir=str(td / "mission"), agents_root=str(td / "agents"),
                       lock_path=str(td / "lock" / "curator.lock"), journal_dir=str(td / "journal"))
            old_load, old_input, old_wait = cconfig.load, builtins.input, sm.DEFAULTS["precheck_wait_s"]
            cconfig.load = lambda *a, **k: cfg
            builtins.input = lambda p: (_ for _ in ()).throw(AssertionError("asked although nothing is ready"))
            sm.DEFAULTS["precheck_wait_s"] = 1
            try:
                self.assertEqual(sm.main([]), 0)
            finally:
                cconfig.load, builtins.input, sm.DEFAULTS["precheck_wait_s"] = old_load, old_input, old_wait
            self.assertFalse((td / "mission" / "aizeus5").exists(), "nothing written to the command folder")
            self.assertEqual(list((td / "lock").glob("*.lock")), [], "lock released")
            kinds = [r["kind"] for r in read(next((td / "journal").glob("handrun_*.jsonl")))]
            self.assertIn("precheck_refused", kinds)
            self.assertNotIn("bridge", kinds)


class TestOneIdPerPurpose(Base):
    def test_unresolved_order_blocks_a_new_one_until_status_resolves_it(self):
        self.m.drop_next_command = True
        self.assertEqual(self.tool().run(), "unknown")
        aid = next(r["action"] for r in read(self.j.path) if r.get("state") == "recorded")
        self.assertEqual(sm.open_actions(Path(self.td.name), "E2"), [aid])
        self.assertEqual(sm.open_actions(Path(self.td.name), "E3"), [])
        # the mission later reports it (here: it did run after all) -> resolved, no longer blocks
        self.m.ledger[aid] = {"status": "done", "attempt": 1, "outputs": {}, "error": []}
        self.tool().status_only(aid)
        self.assertEqual(sm.open_actions(Path(self.td.name), "E2"), [])

    def test_committed_order_does_not_block(self):
        self.assertEqual(self.tool().run(), "committed")
        self.assertEqual(sm.open_actions(Path(self.td.name), "E2"), [])


class TestResendAfterRestart(unittest.TestCase):
    """[SIM] The mission forgets action ids when it restarts. A same-id re-send after a restart must be refused."""

    def test_resend_refused_when_epoch_changed(self):
        import builtins
        from curator import config as cconfig
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            jd = td / "journal"
            old = Journal(jd, "C1-aaaaaa", prefix="handrun")
            old.write("action_state", action="HR-C1-aaaaaa-1", state="recorded", command="[...]",
                      plan={"callsign": "E2", "epoch": "E-OLD"})
            old.close()
            for d in ("rpt", "mission", "agents"):
                (td / d).mkdir()
            (td / "rpt" / "a.rpt").write_text("x\n")
            cfg = cconfig.load(Path("/nonexistent.json"))
            cfg.update(rpt_dir=str(td / "rpt"), mission_dir=str(td / "mission"), agents_root=str(td / "agents"),
                       lock_path=str(td / "lock" / "curator.lock"), journal_dir=str(jd))
            saved = (cconfig.load, builtins.input, sm.Feeder.__init__, sm.DEFAULTS["precheck_wait_s"])
            clock = Clock()

            def fake_feeder_init(self):
                FakeFeeder.__init__(self, __import__("time").time)
                self.status = (dict(self.status[0], epoch="E-NEW"), __import__("time").time())
                self.bridge = None
                self.feed = lambda line: None
            cconfig.load = lambda *a, **k: cfg
            builtins.input = lambda p: (_ for _ in ()).throw(AssertionError("must refuse before asking"))
            sm.Feeder.__init__ = fake_feeder_init
            sm.DEFAULTS["precheck_wait_s"] = 1
            sent, built = [], []
            import zeus5.runtime as rt
            real_bridge = rt.Bridge

            class NoSend:
                def __init__(self, *a, **k):
                    built.append(1)
                    self._n, self.dll_dir = 1, None
                    import threading
                    self._lock = threading.Lock()

                def resync(self, *a):
                    pass

                def send(self, *a, **k):
                    sent.append(a)
            rt.Bridge = NoSend
            try:
                self.assertEqual(sm.main(["--resend-same-id", "HR-C1-aaaaaa-1"]), 0)
            finally:
                cconfig.load, builtins.input, sm.Feeder.__init__, sm.DEFAULTS["precheck_wait_s"] = saved
                rt.Bridge = real_bridge
            self.assertEqual(sent, [])
            self.assertFalse(built, "refused before building the Bridge")
            recs = [r for f in jd.glob("handrun_*.jsonl") for r in read(f)]
            self.assertTrue(any(r.get("reason") == "epoch changed since the recorded action" for r in recs))
            del clock


class TestFixedBody(unittest.TestCase):
    def test_body_only_finds_keys_and_moves(self):
        code = re.sub(r'"[^"]*"', '""', sm.BODY)
        for bad in ("createUnit", "createVehicle", "createGroup", "deleteVehicle", "setPos", "remoteExec", "hint",
                    "sideChat", "globalChat", "systemChat", "spawn", "execVM", "compile"):
            self.assertIsNone(re.search(rf"\b{bad}\b", code), bad)
        self.assertIn("AIZ6_fnc_moveGroup", sm.BODY)
        self.assertIn("AIZ3_fnc_out", sm.BODY)

    def test_command_is_the_v020_action_format(self):
        sys.path.insert(0, str(ROOT))
        t = sm.SmokeMove(dict(sm.DEFAULTS), None, None, None, confirm=lambda p: False)
        txt = t.command_text("HR-C1-1", {"callsign": "E2", "dest": [1, 2]})
        self.assertTrue(txt.startswith('["HR-C1-1", "handrun_move", 1, {'))
        self.assertTrue(txt.rstrip().endswith("call AIZ3_fnc_runAction;"))
        self.assertIn('[["callsign", "E2"], ["dest", [1, 2]]]', txt)


class TestFeeder(unittest.TestCase):
    def test_lines_reach_the_bridge_and_prechecks(self):
        class B:
            def __init__(self):
                self.calls = []

            def __getattr__(self, n):
                return lambda *a: self.calls.append((n, a))
        f = sm.Feeder()
        f.bridge = B()
        f.feed("AIZ5_HB 12 dll")
        f.feed("AIZ5_BEGIN 12")
        f.feed('AIZ3_ACT HR-1 0 1 {"event":"begin","action":"HR-1"}')
        f.feed('AIZ3_ACT HR-1 0 1 {"event":"end","action":"HR-1","status":"done"}')
        f.feed('AIZ5_RES Q1_5 0 1 {"ok":true}')
        f.feed("AIZ5_GAP 11")
        names = [c[0] for c in f.bridge.calls]
        self.assertEqual(names, ["resync", "on_marker", "on_action", "on_action", "on_reply", "resend"])
        self.assertEqual(f.hb[0], 12)
        self.assertIn("HR-1", f.begins)


if __name__ == "__main__":
    unittest.main()
