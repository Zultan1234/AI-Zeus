"""Owner decision 2026-11-16: V020's own tools run inside V021 (gm/v020tools). [SIM] only: the mission simulator does
not run V020's SQF, so the game's answers are written here by hand."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests_gm.sim_live import Live  # noqa: E402


def live_with_v020():
    import gm.config as cconfig
    real = cconfig.load

    def load(path):
        cfg = real(path)
        cfg["sections"]["v020_tools"]["enabled"] = True
        cfg["sections"]["selftest"]["required"] = False
        import tempfile
        cfg["sections"]["v020_tools"]["state_dir"] = tempfile.mkdtemp(prefix="v020_state_")
        return cfg
    cconfig.load = load
    try:
        L = Live(auto_selftest=False)
    finally:
        cconfig.load = real
    return L


class TestV020Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.L = live_with_v020()
        cls.L.run(30, until=lambda: cls.L.h.levels.current() >= 3)

    @classmethod
    def tearDownClass(cls):
        cls.L.close()

    def test_loaded_and_full_level_without_selftest(self):
        self.assertIsNotNone(self.L.s.v20)
        self.assertGreaterEqual(len(self.L.s.v20.names), 100)
        self.assertEqual(self.L.h.levels.current(), 3)
        self.assertTrue(self.L.s.plane.v020_tools)

    def test_a_tool_query_goes_through_our_outbound_and_its_reply_is_ours(self):
        import threading
        L, v = self.L, self.L.s.v20
        got = {}
        th = threading.Thread(target=lambda: got.setdefault("r", v.run_tool("get_player_context", {"player": "mahdi"})))
        th.start()
        for _ in range(40):
            if any("AIZ5_fnc_context" in t for _, t in L.h.out.written):
                break
            th.join(0.05)
        n, text = [w for w in L.h.out.written if "AIZ5_fnc_context" in w[1]][-1]
        qid = text.split('"')[1]
        before = len(L.s.plane.foreign)
        for ln in (f"AIZ5_BEGIN {n}", f"AIZ5_RES {qid} 0 1 " + json.dumps({"name": "mahdi", "pos": [5, 6]}), f"AIZ5_END {n}"):
            L.s.feed(ln)
        th.join(10)
        self.assertIn('"mahdi"', got.get("r", ""))
        self.assertEqual(len(L.s.plane.foreign), before)           # our own tool traffic, not a foreign controller

    def test_an_order_from_the_mind_runs_and_the_player_hears_back(self):
        L = self.L
        calls = []
        L.s.v20.order = lambda order, who, god=False, context="": (calls.append((order, who)) or
                                                                  {"ok": True, "text": "done", "used": ["attach_object"],
                                                                   "outs": [("attach_object", "attached a flag to the quad")]})
        words = []
        L.s.granter.word = lambda ctx, cb: (words.append(ctx), cb("Flag's on your quad."))
        d = {"id": "D-x", "outcome": "ACT", "decided_by": "mind", "trigger": "request_other",
             "line": {"who": "mahdi", "text": "put a flag on my quad", "channel": "global"},
             "intents": [{"verb": "v020_order", "order": "attach a flag to mahdi's quad", "purpose": "asked"}]}
        g = L.s.granter.grant(d, {}, L.clock[0])
        self.assertEqual(g[0]["result"], "sent to the V020 tools")
        self.assertEqual(calls[0][1], "mahdi")
        self.assertTrue(words and "attached a flag" in words[0]["what_happened"][0])
        hist = json.dumps(L.h.memory.card("mahdi"))
        self.assertIn("attach_object", hist)

    def test_validator_accepts_the_new_verb(self):
        from gm.mind.validate import _intent_ok
        self.assertEqual(_intent_ok({"verb": "v020_order", "order": "lightning near mahdi"}), "")
        self.assertNotEqual(_intent_ok({"verb": "v020_order"}), "")


if __name__ == "__main__":
    unittest.main()
