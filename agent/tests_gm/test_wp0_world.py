"""[SIM] WP0 step 3: World.apply() and the emit map (V021 D3 §1, §7, §8 "single writer")."""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm.core.journal import Journal, read  # noqa: E402
from gm.world.model import ChatSeen, MarkerSet, Record, SituationSeen  # noqa: E402
from gm.world.state import EMIT, TRANSITIONAL, EmitError, World, allowed  # noqa: E402

SIT = {"seq": 1, "epoch": "E1", "time": 5, "players": [{"name": "m", "side": "WEST", "pos": [1, 2]}],
       "groups": [{"id": "2:1", "name": "E1", "side": "EAST", "alive": 3, "pos": [100, 100]}]}


class TestApply(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.j = Journal(Path(self.td.name), "C1-world00")
        self.w = World(self.j)

    def tearDown(self):
        self.j.close()
        self.td.cleanup()

    def test_journal_first_then_change(self):
        seen = []
        orig = self.w._mutate

        def spy(ch):
            seen.append([r["kind"] for r in read(self.j.path)])     # what is on disk at the moment of the change
            orig(ch)
        self.w._mutate = spy
        self.w.apply(SituationSeen(SIT, 10.0), by="sense")
        self.assertEqual(seen, [["situation"]])
        self.assertEqual(self.w.groups[0]["name"], "E1")
        self.assertEqual(self.w.posts["2:1"], [100, 100])

    def test_component_may_write_only_its_kinds(self):
        with self.assertRaises(EmitError):
            self.w.apply(SituationSeen(SIT, 1.0), by="desk")
        with self.assertRaises(EmitError):
            self.w.apply(Record("decision", {"id": "D1"}), by="sense")
        with self.assertRaises(EmitError):
            self.w.recorder("mind").write("alarm", text="x")
        self.assertEqual(read(self.j.path), [])                       # nothing was journaled by refused changes
        self.w.recorder("desk").write("decision", id="D1")
        self.assertEqual(read(self.j.path)[-1]["kind"], "decision")

    def test_unknown_component_may_write_nothing(self):
        with self.assertRaises(EmitError):
            self.w.apply(Record("alarm", {}), by="handrun")

    def test_frozen_copy_refuses_changes_and_has_no_journal(self):
        self.w.apply(SituationSeen(SIT, 1.0), by="sense")
        f = self.w.frozen_copy()
        self.assertIsNone(f.journal)
        self.assertEqual(f.groups, self.w.groups)
        self.assertIsNot(f.groups, self.w.groups)
        with self.assertRaises(EmitError):
            f.apply(SituationSeen(SIT, 2.0), by="sense")
        with self.assertRaises(EmitError):
            f.observe({"type": "chat", "who": "a", "text": "b", "channel": "global", "is_player": True}, 3.0)

    def test_only_the_owner_thread_changes_the_world(self):
        errs = []

        def other():
            try:
                self.w.apply(MarkerSet("fun", "", 1.0, None), by="desk")
            except EmitError as e:
                errs.append(e)
            self.w.apply(Record("model_call", {"call": "interpret"}), by="mind")   # a record-only change is fine
        t = threading.Thread(target=other)
        t.start()
        t.join()
        self.assertEqual(len(errs), 1)
        self.assertEqual(self.w.markers, [])
        self.assertEqual([r["kind"] for r in read(self.j.path)], ["model_call"])

    def test_chat_record_is_v020ps(self):
        obs = {"type": "chat", "who": "mahdi", "text": "hi", "channel": "side", "is_player": True, "channel_id": "1"}
        self.w.apply(ChatSeen(obs, 4.0), by="sense")
        r = read(self.j.path)[-1]
        self.assertEqual({k: r[k] for k in ("kind", "who", "text", "channel", "is_player")},
                         {"kind": "chat", "who": "mahdi", "text": "hi", "channel": "side", "is_player": True})

    def test_world_without_journal_still_checks_the_map(self):
        w = World()
        w.observe({"type": "situation", "data": SIT}, 1.0)
        self.assertEqual(len(w.players), 1)
        with self.assertRaises(EmitError):
            w.observe({"type": "situation", "data": SIT}, 1.0, by="assess")


class TestEmitMap(unittest.TestCase):
    def test_d3_table(self):
        """The rows of D3 §7, exactly."""
        self.assertEqual(EMIT["sense"], {"situation", "census", "tags", "event", "chat", "status", "gate_hb", "epoch"})
        self.assertEqual(EMIT["act"], {"action", "run", "probe", "envelope", "selftest", "fault"})
        self.assertEqual(EMIT["speak"], {"speech_intent", "speech_dropped", "utterance", "knowledge"})
        self.assertEqual(EMIT["control"], {"control", "alarm", "mode"})
        self.assertEqual(EMIT["app"], {"session_start", "session_end", "console", "snapshot"})

    def test_transitional_kinds_are_listed_and_few(self):
        n = sum(len(v) for v in TRANSITIONAL.values())
        self.assertLessEqual(n, 20)
        self.assertFalse(allowed("speak", "decision"))
        self.assertTrue(allowed("control", "census"))      # V020P's ControlPlane journals the census (WP4 moves it)


if __name__ == "__main__":
    unittest.main()
