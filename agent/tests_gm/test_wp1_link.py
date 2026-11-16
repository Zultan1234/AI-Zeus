"""WP1 - link and queries [SIM]. T1.2 passive Outbound; T1.3 sequence and resync; T1.4 query round trip, chunks,
late answers; T1.5 modes; T1.7 nothing sent at L0. (T1.1 = ST-3/ST-4 in test_structure.py; T1.6 = test_sqf_lint.)"""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm.link import sqf  # noqa: E402
from gm.link.health import LinkHealth  # noqa: E402
from gm.link.outbound import GateCommand, NotReady, Outbound, QueryCommand  # noqa: E402
from gm.sense.sensing import Sensing  # noqa: E402
from tests_gm.sim_live import Live  # noqa: E402


class TestOutbound(unittest.TestCase):
    def test_constructor_is_passive(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for n, t in (("c_5.sqf", "hint 'old';"), ("inbox.sqf", "[]"), ("probe.sqf", "x")):
                (d / n).write_text(t)
            before = {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in d.iterdir()}
            Outbound(d)
            after = {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in d.iterdir()}
            self.assertEqual(before, after)

    def test_nothing_before_a_heartbeat_then_the_expected_number(self):
        with tempfile.TemporaryDirectory() as td:
            o = Outbound(td)
            with self.assertRaises(NotReady):
                o.send_query(QueryCommand("q-1", "E1", "ping", []))
            o.on_heartbeat(7)
            self.assertEqual(o.send_query(QueryCommand("q-1", "E1", "ping", [])), 7)
            self.assertEqual(o.send_gate(GateCommand("a-1", "E1", "v021-x", 10.0, "remove", ["a-0", True])), 8)
            o.on_heartbeat(8)                                 # behind our own count: keep ours
            self.assertEqual(o.expected_next(), 9)
            o.on_heartbeat(20)                                # ahead (the mission skipped): resynchronise
            self.assertEqual(o.expected_next(), 20)
            files = sorted(p.name for p in Path(td).iterdir())
            self.assertEqual(files, ["c_7.sqf", "c_8.sqf"])
            self.assertIsNotNone(sqf.parse_command((Path(td) / "c_8.sqf").read_text()))

    def test_own_files_removed_after_the_mission_read_them(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "c_3.sqf").write_text("old, not ours")
            o = Outbound(td)
            o.on_heartbeat(4)
            n = o.send_query(QueryCommand("q-1", "E1", "ping", []))
            o.done(3)                                         # not ours: kept
            o.done(n)
            self.assertEqual(sorted(p.name for p in Path(td).iterdir()), ["c_3.sqf"])

    def test_send_text_refuses_anything_but_the_two_forms(self):
        with tempfile.TemporaryDirectory() as td:
            o = Outbound(td)
            o.on_heartbeat(1)
            for bad in ("hint 'x';", "[1,\"a\"] call AIZ21_fnc_gate; hint 'x';", "call compile 'x'"):
                with self.assertRaises(ValueError):
                    o.send_text(bad)


class TestLines(unittest.TestCase):
    def test_chunked_gate_line_reassembled_and_unknown_prefix_flagged(self):
        s = Sensing()
        js = '{"q":"q-1","ok":true,"r":{"items":[' + ",".join(['{"k":"group"}'] * 60) + "]}}"
        parts = [js[i:i + 700] for i in range(0, len(js), 700)]
        out = []
        for i, p in enumerate(parts):
            out += s.feed(f"AIZG_Q q-1 {i} {len(parts)} {p}")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "gate")
        self.assertEqual(len(out[0]["data"]["r"]["items"]), 60)
        self.assertEqual(s.feed("AIZG_WHAT x")[0]["type"], "gate_unknown")

    def test_own_batches_are_not_foreign(self):
        s = Sensing(own_batches=lambda n: n == 4)
        self.assertEqual(s.feed("AIZ5_BEGIN 4")[0]["type"], "own_batch")
        self.assertEqual(s.feed("AIZ5_BEGIN 5")[0]["type"], "foreign_command")
        self.assertEqual(Sensing().feed("AIZ5_BEGIN 4")[0]["type"], "foreign_command")      # WP0 behaviour kept


class TestHealth(unittest.TestCase):
    def test_blind_resync_epoch(self):
        t = [0.0]
        h = LinkHealth({"link": {"blind_gap_s": 20}}, lambda: t[0])
        h.on_gate_hb({"e": "E1", "t": 5})
        self.assertEqual(h.mode, "resync")
        h.resync_done()
        self.assertEqual(h.step(), "normal")
        t[0] = 21
        self.assertEqual(h.step(), "blind")
        h.on_gate_hb({"e": "E1", "t": 30})
        self.assertEqual(h.step(), "resync")
        h.resync_done()
        h.on_gate_hb({"e": "E2", "t": 1})
        self.assertEqual(h.mode, "resync")
        self.assertEqual(h.epoch_changes, 1)
        t[0] = 23
        self.assertAlmostEqual(h.mission_now(), 3.0)


class TestQueriesLive(unittest.TestCase):
    def test_round_trip_and_late_answer_ignored(self):
        L = Live(auto_selftest=False)
        try:
            L.run(60, until=lambda: L.h.levels.current() >= 1 and L.h.health.mode == "normal")
            got = {}
            L.h.qb.ask("ping", [], 10, lambda r: got.setdefault("r", r))
            L.run(5, until=lambda: "r" in got)
            self.assertEqual(got["r"]["e"], L.sim.epoch)
            late = {}
            L.sim.faults["silent"] = True
            L.h.qb.ask("ping", [], 1, lambda r: late.setdefault("r", r))
            L.run(3)
            self.assertIn("r", late)
            self.assertIsNone(late["r"])                      # no answer in time -> None
            L.sim.faults["silent"] = False
        finally:
            L.close()

    def test_a_skipped_query_file_is_sent_again(self):
        """2026-11-16 in game: the mission's heartbeat passed c_73 (a tag_census) without running it."""
        L = Live(auto_selftest=False)
        try:
            L.run(60, until=lambda: L.h.levels.current() >= 1 and L.h.health.mode == "normal")
            got = {}
            L.sim.faults["skip_next_query_file"] = True
            L.h.qb.ask("ping", [], 25, lambda r: got.setdefault("r", r))
            L.run(25, until=lambda: "r" in got)
            self.assertIsNotNone(got.get("r"))
        finally:
            L.close()

    def test_nothing_sent_at_level_0(self):
        L = Live(max_level=0)
        try:
            L.run(120)
            self.assertEqual(list((L.tmp / "bridge").glob("c_*.sqf")), [])
            self.assertEqual(L.h.levels.current(), 0)
            L.h.qb.ask("ping", [], 5, lambda r: None)
            L.run(5)
            self.assertEqual(list((L.tmp / "bridge").glob("c_*.sqf")), [])
        finally:
            L.close()


if __name__ == "__main__":
    unittest.main()
