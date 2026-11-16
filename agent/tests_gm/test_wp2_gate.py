"""WP2 - the gate [SIM]: D4 §11 G-1...G-15 against gm.sim.mission_sim, the random fault run (T2.2), illegal state
transitions (T2.3) and id uniqueness across restarts (T2.4). Mission-side behaviour is [ARMA] only from self-test B."""
from __future__ import annotations

import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm.act.actions import ActionStore, IllegalTransition  # noqa: E402
from gm.core.ids import ActionIds  # noqa: E402
from gm.desk import intents  # noqa: E402
from tests_gm.sim_live import act, licensed  # noqa: E402

FAR = [25000.0, 21000.0]            # far from the players (they are near [14600, 16800])
OBJ = "Land_Can_V3_F"
TERM = ("committed", "not_executed", "failed", "void", "cancelled")


def spawn(L, purpose, pos=None, **kw):
    return act(L, "spawn_object", purpose, **{"class": OBJ, "pos": pos or FAR}, **kw)


def objects_of(L, rid):
    return [e for e in L.sim.entities.values() if e["tag"] == rid]


class TestGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.L = licensed(3, population=False)

    @classmethod
    def tearDownClass(cls):
        cls.L.close()

    def test_g1_reply_lost_after_running(self):
        L = self.L
        L.sim.faults["drop_next_reply"] = True
        r = spawn(L, "g1")
        self.assertEqual(r.state, "committed", r.history)
        self.assertTrue(any("gate_status" in h[2] for h in r.history))
        self.assertEqual(L.sim.runs_per_id[r.id], 1)
        self.assertEqual(len(objects_of(L, r.id)), 1)

    def test_g2_command_lost_same_id_sent_again(self):
        L = self.L
        L.sim.faults["drop_next_command"] = True
        r = spawn(L, "g2", timeout=200)
        self.assertEqual(r.state, "committed", r.history)
        self.assertTrue(any("sent again" in h[2] for h in r.history))
        self.assertEqual(L.sim.runs_per_id[r.id], 1)

    def test_g3_past_not_after_refused_then_new_id_allowed(self):
        L = self.L
        L.sim.faults["delay_next_command"] = True
        r = spawn(L, "g3", timeout=200)
        self.assertEqual(r.state, "not_executed", r.history)
        self.assertEqual(objects_of(L, r.id), [])
        r2 = spawn(L, "g3")
        self.assertEqual(r2.state, "committed")
        self.assertNotEqual(r.id, r2.id)

    def test_g4_silence_stays_unknown(self):
        L = self.L
        L.sim.faults["silent_gate"] = True
        r = L.h.ex.submit(intents.make("spawn_object", "g4", "admin", **{"class": OBJ, "pos": FAR}))
        L.run(60)
        self.assertEqual(r.state, "unknown")
        dup = L.h.ex.submit(intents.make("spawn_object", "g4", "admin", **{"class": OBJ, "pos": FAR}))
        self.assertEqual(dup.get("duplicate_of"), r.id)       # no new id while unknown
        L.sim.faults["silent_gate"] = False
        L.run(120, until=lambda: r.state in TERM)
        self.assertEqual(r.state, "committed")

    def test_g6_g12_same_id_after_done_replayed_and_busy(self):
        L = self.L
        r = spawn(L, "g6")
        n = len(L.sim.entities)
        L.h.out.send_text(r.text)
        L.run(5)
        self.assertEqual(len(L.sim.entities), n)
        self.assertEqual(L.sim.runs_per_id[r.id], 1)
        # G-12: the mission's world lock is held (here by a raw command, as in the self-test) -> BUSY -> same id later
        from gm.link.outbound import GateCommand
        h = L.h
        h.out.send_gate(GateCommand(h.ids.action(), h.health.epoch, h.ids.controller, h.health.mission_now() + 20,
                                    "selftest_wait", [8.0]))
        L.run(1)
        s2 = h.ex.submit(intents.make("spawn_object", "g12", "admin", **{"class": OBJ, "pos": FAR}))
        L.run(60, until=lambda: s2.state in TERM)
        self.assertEqual(s2.state, "committed", s2.history)
        self.assertTrue(any("BUSY" in x[2] for x in s2.history), s2.history)
        self.assertEqual(L.sim.runs_per_id[s2.id], 1)

    def test_g7_endless_body_aborted(self):
        L = self.L
        r = act(L, "selftest_wait", "g7", lane="selftest", max_s=8)
        self.assertEqual(r.state, "failed")
        self.assertIn("aborted", r.history[-1][2])
        self.assertEqual(L.sim.lock, "")

    def test_g10_creation_in_view_refused(self):
        L = self.L
        r = spawn(L, "g10", pos=[14650.0, 16800.0])
        self.assertEqual(r.state, "not_executed")
        self.assertIn("GUARD:unseen", r.history[-1][2])
        self.assertEqual(objects_of(L, r.id), [])

    def test_g13_failed_creation_swept(self):
        L = self.L
        L.sim.faults["fail_after_create_next"] = True
        r = act(L, "spawn_group", "g13", side="east", size="pair", stance="hold", pos=FAR, radius=30, count=2)
        self.assertEqual(r.state, "failed")
        sweep = [x for x in L.h.store.items.values() if x.purpose == f"sweep:{r.id}"]
        self.assertEqual(len(sweep), 1)
        L.run(60, until=lambda: sweep[0].state in TERM)
        self.assertEqual(sweep[0].state, "committed")
        self.assertFalse([g for g in L.sim.groups.values() if g["tag"] == r.id])

    def test_g14_purpose_slot(self):
        L = self.L
        a = L.h.ex.submit(intents.make("spawn_object", "g14", "admin", **{"class": OBJ, "pos": FAR}))
        b = L.h.ex.submit(intents.make("spawn_object", "g14", "admin", **{"class": OBJ, "pos": FAR}))
        self.assertEqual(b["duplicate_of"], a.id)
        L.run(30, until=lambda: a.state in TERM)

    def test_disabled_and_lane_refused_in_python(self):
        L = self.L
        r = L.h.ex.submit(intents.make("build_set", "bs", "prep", set="checkpoint", pos=FAR))
        self.assertIn("disabled", r["refused"])
        r = L.h.ex.submit(intents.make("set_faction", "sf", "deliberate", side="east", faction="x"))
        self.assertIn("lane", r["refused"])


class TestGateEpochAndRandom(unittest.TestCase):
    def test_g8_g9_g11_and_random_faults(self):
        L = licensed(3, population=False)
        try:
            # G-11: an epoch change voids open actions; nothing is re-sent
            L.sim.faults["silent_gate"] = True
            r = L.h.ex.submit(intents.make("spawn_object", "g11", "admin", **{"class": OBJ, "pos": FAR}))
            L.run(15)
            L.sim.epoch = "E2-sim"
            L.sim.ledger.clear()
            L.sim.claim = ""
            L.sim.faults["silent_gate"] = False
            L.run(30)
            self.assertEqual(r.state, "void")
            self.assertEqual(L.h.levels.current(), 1)          # licences cleared with the epoch
            for s_ in "ABCDE":
                L.h.levels.section_passed(s_, True)
            L.run(30, until=lambda: L.h.health.mode == "normal")
            # T2.2: mixed actions with random lost replies and commands: no duplicates, every one terminal
            rng = random.Random(7)
            recs = []
            for i in range(40):
                if rng.random() < 0.2:
                    L.sim.faults["drop_next_reply"] = True
                if rng.random() < 0.1:
                    L.sim.faults["drop_next_command"] = True
                pos = [24000 + rng.random() * 2000, 20000 + rng.random() * 2000]
                rr = act(L, "spawn_object", f"rnd{i}", timeout=300, **{"class": OBJ, "pos": pos})
                recs.append(rr)
            for rr in recs:
                self.assertIn(rr.state, ("committed", "not_executed"), rr.history)
                self.assertLessEqual(L.sim.runs_per_id.get(rr.id, 0), 1)
                if rr.state == "not_executed":
                    self.assertTrue(any("notAfter" in h[2] or "refused" in h[2] or "expired" in h[2] for h in rr.history))
        finally:
            L.close()


class TestStoreAndIds(unittest.TestCase):
    def test_illegal_transitions_raise(self):
        st = ActionStore()
        it = intents.make("remove", "p", "admin", tag="x")
        r = st.create("a-1", it, ["x", True], "E1")
        with self.assertRaises(IllegalTransition):
            st.move(r.id, "committed", "no")
        st.move(r.id, "sent", "written")
        with self.assertRaises(IllegalTransition):
            st.move(r.id, "sent", "")
        st.move(r.id, "unknown", "no ack")
        st.move(r.id, "not_executed", "status unknown after notAfter")
        with self.assertRaises(IllegalTransition):
            st.move(r.id, "accepted", "late ack")

    def test_ids_unique_across_restarts(self):
        with tempfile.TemporaryDirectory() as td:
            seen = set()
            for _ in range(30):
                ids = ActionIds(td)
                for _ in range(5):
                    a = ids.action()
                    self.assertNotIn(a, seen)
                    seen.add(a)


if __name__ == "__main__":
    unittest.main()
