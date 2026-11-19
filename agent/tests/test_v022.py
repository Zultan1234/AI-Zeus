"""V022 offline tests [SIM]: operation file, plan check, events, HQ knowledge, speech guard, skipped-file resend,
the brain's wiring. Nothing here talks to Arma or a model."""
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

from zeus22.events import EventRunner  # noqa: E402
from zeus22.guard import ASKING  # noqa: E402
from zeus22.hq import HQKnowledge  # noqa: E402
from zeus22.opfile import OperationFile, Plan, check_plan  # noqa: E402


def good_plan():
    return {"premise": {"title": "T", "area": "Kavala", "objectives": [{"id": "O1", "kind": "destroy", "intent": "x"}]},
            "hq_knows": ["weapons cache somewhere in Kavala's harbour district"],
            "events": [{"id": "E1", "kind": "atmosphere", "when": {"after_min": 3}, "what": "fishermen argue at the pier"},
                       {"id": "E2", "kind": "pressure", "when": {"players_near": "Kavala"}, "what": "a technical on the road"},
                       {"id": "E3", "kind": "twist", "when": {"objective_done": "O1"}, "what": "the cache was a decoy"},
                       {"id": "E4", "kind": "relief", "when": {"quiet_min": 5}, "what": "a friendly patrol offers a lift"},
                       {"id": "E5", "kind": "endgame", "when": {"after_contact": True}, "what": "QRF from the east"},
                       {"id": "E6", "kind": "diversion", "when": {"manual": True}, "what": "a civilian flags them down"},
                       {"id": "E7", "kind": "diversion", "when": {"manual": True}, "what": "a burning car", "marker": "question"}]}


class FakeState:
    def __init__(self):
        self.pl = [{"name": "mahdi", "pos": [0, 0], "alive": True}]
        self.tension = {"label": "calm", "contactBearing": "none", "closeHostiles": 0}
        self.places = {"Kavala": [1000, 0], "HQ": [0, 0]}

    def players(self):
        return self.pl

    def resolve(self, v, a=0, b=0):
        return self.places.get(v)

    def snapshot(self):
        return {"tension": self.tension}


class TestOperationFile(unittest.TestCase):
    def test_created_with_defaults_and_briefing_update_is_written_back(self):
        d = Path(tempfile.mkdtemp())
        op = OperationFile(d / "operation.json")
        self.assertTrue((d / "operation.json").exists())
        self.assertIn("briefing", json.loads((d / "operation.json").read_text()))
        op.update_briefing("The cache moved to Sofia.", "twist E3")
        d2 = json.loads((d / "operation.json").read_text())
        self.assertEqual(d2["briefing"], "The cache moved to Sofia.")
        self.assertEqual(d2["briefing_changes"][-1]["why"], "twist E3")
        self.assertIn("HOW ZEUS MUST BEHAVE", op.prompt_block())

    def test_plan_path_from_name(self):
        d = Path(tempfile.mkdtemp())
        op = OperationFile(d / "operation.json")
        self.assertEqual(op.plan_path().name, "operation_night_ferry.plan.json")


class TestPlanCheck(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertEqual(check_plan(good_plan()), [])

    def test_dull_or_unsafe_plans_are_named(self):
        p = good_plan()
        p["events"] = p["events"][:2]
        probs = " ".join(check_plan(p))
        self.assertIn("only 2 events", probs)
        self.assertIn("no twist", probs)
        p = good_plan()
        p["events"][1]["what"] = "mines on the road"
        self.assertIn("without a telegraph", " ".join(check_plan(p)))

    def test_plan_files_round_trip_and_markdown(self):
        d = Path(tempfile.mkdtemp())
        pl = Plan(d / "x.plan.json")
        pl.data = good_plan()
        pl.save()
        self.assertTrue((d / "x.plan.md").exists())
        self.assertIn("| E3 | twist |", (d / "x.plan.md").read_text())
        self.assertEqual(len(Plan(d / "x.plan.json").events), 7)


class TestEvents(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.st = FakeState()
        self.pushed = []
        self.objs = {}
        d = Path(tempfile.mkdtemp())
        self.plan = Plan(d / "p.plan.json")
        self.plan.data = good_plan()
        self.r = EventRunner(self.plan, self.st, self.pushed.append, objectives=lambda: self.objs,
                             clock=lambda: self.now[0], gap_s=60)
        self.r.start()

    def step(self, secs):
        self.now[0] += secs
        return self.r.tick()

    def test_time_trigger_and_gap(self):
        self.assertIsNone(self.step(30))
        e = self.step(200)                       # 3+ min in: E1 (after_min 3)
        self.assertEqual(e["id"], "E1")
        self.assertIn("PLANNED EVENT E1", self.pushed[-1])
        self.assertIsNone(self.step(10))         # gap

    def test_place_objective_quiet_and_contact_triggers(self):
        self.r.mark("E1", "done")
        self.st.pl[0]["pos"] = [900, 0]          # within 400 m of Kavala
        self.assertEqual(self.step(61)["id"], "E2")
        self.r.mark("E2", "done")
        self.objs["O1"] = "done"
        self.assertEqual(self.step(61)["id"], "E3")
        self.r.mark("E3", "done")
        self.st.tension = {"label": "contact", "contactBearing": "N", "closeHostiles": 3}
        self.assertIsNone(self.step(61))          # nothing during a fight
        self.st.tension = {"label": "calm", "contactBearing": "none", "closeHostiles": 0}
        e = self.step(5)
        self.assertEqual(e["id"], "E5")           # a fight just ended -> endgame
        self.r.mark("E5", "done")
        self.assertIsNone(self.step(120))         # not quiet for 5 minutes yet (contact 2 min ago)
        self.assertEqual(self.step(200)["id"], "E4")

    def test_not_done_is_retried_at_most_three_times(self):
        for _ in range(3):
            e = self.step(200)
            self.assertEqual(e["id"], "E1")
            self.r.mark("E1", "not now", done=False)
        self.assertNotEqual((self.step(200) or {}).get("id"), "E1")

    def test_a_new_try_resets_the_events(self):
        self.r.mark("E1", "done")
        self.r.start()
        self.assertFalse(self.plan.events[0]["done"])


class TestHQKnowledge(unittest.TestCase):
    def test_hq_cannot_state_unknown_enemy_facts(self):
        hq = HQKnowledge(sources=["intercepted radio", "locals"])
        hq.reset(["Briefing: a weapons cache in Kavala's harbour"])
        self.assertIn("REFUSED", hq.check("Enemy squad of 8 moving north toward you"))
        self.assertEqual(hq.check("Copy that, proceed to Kavala."), "")
        self.assertEqual(hq.check("Weapons free in town."), "")
        self.assertEqual(hq.check("Negative, no reports of enemy armour."), "")
        self.assertEqual(hq.check("Be advised: the weapons cache is in the harbour of Kavala."), "")

    def test_release_with_allowed_source_and_budget(self):
        hq = HQKnowledge(sources=["intercepted radio"], intel_per_hour=1)
        self.assertIn("REFUSED", hq.release("a truck heads to the port", "drone"))
        self.assertIn("released", hq.release("a truck with gunmen heads to the port", "intercepted radio"))
        self.assertEqual(hq.check("Intercepted radio: a truck with gunmen heading to the port."), "")
        self.assertIn("budget", hq.release("another fact", "intercepted radio"))

    def test_player_reports_become_hq_knowledge(self):
        hq = HQKnowledge()
        hq.player_report("mahdi", "two BTRs at the gas station north of Kavala")
        self.assertEqual(hq.check("Copy, two BTRs at the gas station north of Kavala, stand by."), "")


class TestSpeech(unittest.TestCase):
    def test_zeus_never_asks_command(self):
        for bad in ("Let me check with command.", "I'm asking HQ about that.", "Forwarding this to Zeus.",
                    "Waiting for approval from command.", "I'll run it by the boss."):
            self.assertTrue(ASKING.search(bad), bad)
        for ok in ("Working on it, give me a moment.", "Command wants that bridge taken.", "HQ copies.",
                   "Ask your teammate for a lift."):
            self.assertFalse(ASKING.search(ok), ok)


class TestSkippedFileResend(unittest.TestCase):
    def test_a_file_the_mission_passed_without_running_is_sent_again(self):
        os.environ.pop("LOCALAPPDATA", None)
        from zeus5.runtime import Bridge
        from zeus22.guard import patch_bridge
        B = patch_bridge(Bridge)
        d = Path(tempfile.mkdtemp())
        b = B(str(d), 2.0, dll_dir=None)
        n1 = b.send("hint 'a';")
        n2 = b.send("hint 'b';")
        b.on_marker("BEGIN", n1)
        b.on_marker("END", n1)
        with b._lock:
            b.batches[n2]["sent_t"] = time.time() - 10
        b.resync(n2 + 1)                            # the mission's counter moved past n2: no BEGIN for it
        self.assertIn(n2, b.resent)
        self.assertNotIn(n1, b.resent)


class TestBrainWiring(unittest.TestCase):
    def test_v022_builds_with_one_brain(self):
        os.environ.pop("LOCALAPPDATA", None)
        import zeus_v022
        zeus_v022.install()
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
        ctx = z.build(cfg, Router(cfg, {}, rt._SECRETS, rt.cprint))
        self.assertEqual(type(ctx["director"]).__name__, "Brain")
        self.assertEqual(type(ctx["chat"]).__name__, "ChatAgent22")
        self.assertIsNone(ctx.get("twists"))
        self.assertIsNone(ctx.get("shortcut"))
        tools = ctx["director"].tools_for("order")
        for n in ("gm_say", "radio", "attach_object", "smite", "encounter", "release_intel", "event_done", "look"):
            self.assertIn(n, tools)
        for n in ("forward_to_zeus", "ask_director"):
            self.assertNotIn(n, tools)
        self.assertTrue(ctx["tools"].run("gm_say", {"message": "Let me ask command.", "display": "global"},
                                         "chat:zeus").startswith("REFUSED"))
        self.assertIn("HOW ZEUS MUST BEHAVE", ctx["director"].system())


if __name__ == "__main__":
    unittest.main()
