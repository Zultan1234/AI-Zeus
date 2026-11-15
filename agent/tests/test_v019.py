"""V019 tests (offline, mocked): the failures in the first V018 session (9 Nov 2026, console_20261108_235225.log)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus18 import premise as P  # noqa: E402
import fake18 as F  # noqa: E402
import test_v016 as t16  # noqa: E402
from test_v018 import Rig  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
BAKERY = dict(F.PREMISE, title="The Baker's Ledger", premise="A courier is held in the back of a bakery in Telos.",
              mandatory=["bakery", "back room", "bakery house"])


def to_waiting(r, text="make us an op", who="mahdi"):
    r.ctl.handle_chat(who, text, "global")
    r.ticks(5, until={"AWAITING_ADMIN", "FAILED"})
    return r.op()


class TestV018SessionFailures(unittest.TestCase):
    def test_bakery_is_not_a_mandatory_landmark(self):
        """23:55: 'the story needs bakery and there is none near the area' - a bakery is a dressed ordinary house."""
        r = Rig(premise=BAKERY)
        op = to_waiting(r)
        self.assertEqual(op["contract"]["premise"]["mandatory"], [])
        self.assertIn("bakery", op["contract"]["premise"]["flexible_places"])
        r.ctl.handle_chat("mahdi", "Ok, i agree go", "global")
        r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(r.op()["state"], "ACTIVE", r.op()["reason"])

    def test_real_landmark_can_still_be_mandatory(self):
        p, _ = P.clean_premise(dict(F.PREMISE, mandatory=["church", "bakery"]), ["Telos"])
        self.assertEqual(p["mandatory"], ["church"])

    def test_model_call_budget_is_per_operation(self):
        """00:00: every op after the second failed at once with 'too many model calls while drafting'."""
        r = Rig()
        for i in range(4):
            op = to_waiting(r, f"make us an op number {i}")
            self.assertEqual(op["state"], "AWAITING_ADMIN", op["reason"])
            r.ctl.cancel(op["id"], "mahdi", "test")

    def test_status_question_is_not_a_new_request(self):
        """00:00: 'Status check on mahdi's requested operation' created a new (failing) operation."""
        for s in ("Status check on mahdi's requested operation - where is it at?", "is the op ready yet?",
                  "what's happening with the mission, is it stuck?"):
            self.assertFalse(P.is_op_request(s), s)
        self.assertTrue(P.is_op_request("make us another operation"))

    def test_status_after_a_failure_is_never_empty(self):
        """00:00: operation_status returned '' and Zeus guessed."""
        r = Rig(premise=dict(F.PREMISE, mandatory=["church"]))
        r.game.landmarks = []
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ticks(20, until={"FAILED"})
        self.assertEqual(r.op()["state"], "FAILED")
        line = r.ctl.last_line()
        self.assertIn("failed", line)
        self.assertIn("retry", line)
        self.assertTrue(r.ctl.view("hq"))

    def test_change_after_failure_retries_from_the_last_idea(self):
        """23:57: 'use an existing house as the bakery' went to a consult that 'approved' a bakery nobody built."""
        r = Rig(premise=dict(F.PREMISE, mandatory=["church"]))
        r.game.landmarks = []
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ticks(20, until={"FAILED"})
        r.game.landmarks = [["church", F.CHURCH, "Land_Church", 9, "L1"]]
        reply = r.ctl.handle_chat("mahdi", "use an existing house in Telos for the teacher instead", "global")
        self.assertIn("putting an operation together", reply)
        op = r.ticks(5, until={"AWAITING_ADMIN"})
        self.assertEqual(op["state"], "AWAITING_ADMIN")
        self.assertTrue(any("CHANGE_REQUEST" in c[2] for c in r.client.calls))      # revised, not drafted from scratch
        self.assertEqual(op["contract"]["premise"]["mandatory"], [])

    def test_retry_word(self):
        r = Rig(premise=dict(F.PREMISE, mandatory=["church"]))
        r.game.landmarks = []
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ticks(20, until={"FAILED"})
        self.assertIsNotNone(r.ctl.handle_chat("mahdi", "retry", "global"))
        self.assertIn(r.store.current_op()["state"], ("DRAFT", "AWAITING_ADMIN"))
        self.assertIsNone(r.ctl.handle_chat("amsid", "retry", "global"))           # only approvers

    def test_consult_after_failure_goes_to_the_queue(self):
        r = Rig(premise=dict(F.PREMISE, mandatory=["church"]))
        r.game.landmarks = []
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ticks(20, until={"FAILED"})
        r.ctx["replying"] = {"who": "mahdi"}

        class D:
            ctx = r.ctx
            _consults = 0
        out = z.DirectorAgent.consult(D(), "mahdi wants the teacher held in an existing house in Telos instead of the church")
        self.assertIn("redone with that change", out)
        out = z.DirectorAgent.consult(D(), "Status check on mahdi's operation - where is it at?")
        self.assertIn("COMMAND STATUS", out)

    def test_outbox_is_not_blocked_by_the_duplicate_guard(self):
        """00:06: 'outbox: message NOT delivered after 3 tries: REFUSED: identical gm_say already done'."""
        h = t16.H16()
        try:
            a = {"message": "Got it - I'm putting an operation together.", "display": "global"}
            self.assertEqual(h.tools.run("gm_say", dict(a), "comms18"), "shown")
            self.assertEqual(h.tools.run("gm_say", dict(a), "comms18"), "shown")
        finally:
            h.close()

    def test_operation_status_tool_text(self):
        h = t16.H16()
        try:
            from zeus18.comms import Outbox
            from zeus18.controller import OperationController
            from zeus18.store import OpStore
            store = OpStore(":memory:")
            h.ctx["controller"] = OperationController(h.ctx, h.cfg, store, Outbox(h.ctx, store))
            self.assertIn("No operation has been requested", h.tools.run("operation_status", {}, "chat:zeus"))
        finally:
            h.close()


class TestWiring19(unittest.TestCase):
    def test_version(self):
        self.assertEqual(z.VERSION, "V020")
        import json
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertIn("ALTIS_V020", cfg["mission_dir"])
        self.assertEqual(cfg["operations"]["db"], "ops_v020p.db")


if __name__ == "__main__":
    unittest.main()


class TestV019Session(unittest.TestCase):
    def test_optional_element_types_store_cleanly(self):
        """9 Nov 00:25: TypeError int(None) in put_element for a 'force' element - the op hung in PLANNING."""
        from zeus18.store import OpStore
        s = OpStore(":memory:")
        s.put_element("OP1", {"id": "E1", "role": "force", "spec": {}, "required": None})
        self.assertFalse(s.elements("OP1")[0]["required"])
        plan = F.designer_plan({})
        plan["phases"][0]["elements"].append({"type": "force", "side": "east", "composition": "squad", "pos": [16300, 17300]})
        plan["phases"][0]["elements"].append({"type": "encounter", "kind": "refugees", "pos": [15800, 17300]})
        r = Rig(plan=lambda a: plan)
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ticks(40, until={"ACTIVE", "FAILED"})
        self.assertEqual(r.op()["state"], "ACTIVE", r.op()["reason"])

    def test_repeated_internal_error_fails_the_op_loudly(self):
        r = Rig()
        to_waiting(r)
        r.ctl.handle_chat("mahdi", "go", "global")
        r.ctl._step_planning = lambda op: (_ for _ in ()).throw(TypeError("boom"))
        r.ctl.c["tick_s"] = 0.001
        import threading
        t = threading.Thread(target=r.ctl.run, daemon=True)
        t.start()
        import time
        for _ in range(200):
            if r.op()["state"] == "FAILED":
                break
            time.sleep(0.01)
        r.ctl.stop()
        self.assertEqual(r.op()["state"], "FAILED")
        self.assertIn("internal error", r.op()["reason"])
        r.out.flush()
        self.assertIn("retry", r.said())
