"""V017 tests (no Arma, no API): a friendlier Zeus voice, replies that always reach the game (after ask_director, and a
final answer round when a chat role ran out of rounds), budget talk kept away from players, locations that accept
V2 / C5 / A4 / bare grids, two looks per player request."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus17 import voice17  # noqa: E402
import test_v016 as t16  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None


class TestVoice(unittest.TestCase):
    def test_friendly_prompt(self):
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertEqual(cfg["persona"], voice17.PERSONA_V17)
        self.assertNotIn("harsh", cfg["persona"].lower())
        self.assertIs(z.v8.ZEUS_TEXT_SYS, voice17.ZEUS_TEXT_SYS)
        sys_txt = z.v8.ZEUS_TEXT_SYS.format(persona=cfg["persona"])
        for w in ("never mean", "budgets", "do it gladly"):
            self.assertIn(w, sys_txt)
        self.assertNotIn("slightly harsh", sys_txt)

    def test_budget_refusal_not_for_players(self):
        src = (ROOT / "zeus_v020.py").read_text(encoding="utf-8")
        self.assertIn("Do NOT mention budgets, cycles or limits", src)


class TestDelivery(unittest.TestCase):
    def test_text_after_ask_director_is_delivered(self):
        t = "nope, cant park it next to the marshall without clipping - its back where it was"
        self.assertEqual(z.unsent_reply({"text": t, "spoke": False, "used": ["ask_director"]}), t)
        self.assertEqual(z.unsent_reply({"text": "Copy.", "spoke": False, "used": ["forward_to_zeus"]}), "")

    def _chat(self, script):
        sent = []

        class T:
            def run(self, name, args, who):
                sent.append((name, args))
                return "shown"
        ctx = {"state": rt.WorldState(), "memory": rt.Memory(Path(tempfile.mkdtemp()) / "m.json", 45), "tools": T()}
        chat = z.ChatAgent(ctx, dict(rt.DEFAULT_CONFIG))
        calls = []

        def fake_run_llm(ctx_, cfg, agent, model, system, user, tools, budget, max_tokens, rounds=4, must_act=False, temperature=None):
            calls.append({"tools": tools, "user": user, "rounds": rounds})
            return script(len(calls))
        old = z.run_llm
        z.run_llm = fake_run_llm
        return chat, sent, calls, old

    def test_final_answer_round_after_running_out(self):
        first = {"text": "", "spoke": False, "used": ["look", "sitrep", "look", "ask_director"],
                 "outs": [("ask_director", "COMMAND INFO: the church is at grid 165171, 250 m north-east")]}
        chat, sent, calls, old = self._chat(lambda n: {"text": "", "spoke": True, "used": ["gm_say"], "outs": []})
        try:
            ok = chat.final_say("zeus", "mahdi", "SYS", "USER", first)
        finally:
            z.run_llm = old
        self.assertTrue(ok)
        self.assertEqual(calls[0]["tools"], ["gm_say"])
        self.assertEqual(calls[0]["rounds"], 0)
        self.assertIn("165171", calls[0]["user"])

    def test_final_round_text_reply_delivered(self):
        first = {"text": "", "spoke": False, "used": ["sitrep"], "outs": [("sitrep", "mahdi in Telos")]}
        chat, sent, calls, old = self._chat(lambda n: {"text": "ur in telos, church is west of u", "spoke": False, "used": [], "outs": []})
        try:
            ok = chat.final_say("hq", "mahdi", "SYS", "USER", first)
        finally:
            z.run_llm = old
        self.assertTrue(ok)
        self.assertEqual(sent[-1][0], "radio")

    def test_no_final_round_when_spoken_or_holding(self):
        chat, sent, calls, old = self._chat(lambda n: {"spoke": True})
        try:
            self.assertFalse(chat.final_say("zeus", "mahdi", "S", "U", {"spoke": True, "used": ["gm_say"]}))
            self.assertFalse(chat.final_say("zeus", "mahdi", "S", "U", {"spoke": False, "used": ["hold"]}))
            self.assertFalse(chat.final_say("zeus", "mahdi", "S", "U", {"spoke": False, "used": []}))
        finally:
            z.run_llm = old
        self.assertEqual(calls, [])


class TestLocations(unittest.TestCase):
    def setUp(self):
        self.h = t16.H16()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_vehicle_key_is_a_location(self):
        self.assertEqual(self.t._loc("V2")[:2], [15192.0, 17361.0])
        out = self.t.run("move_vehicle", {"vehicle": "V3", "to": "open", "near": "V2", "verify": "no"}, "director")
        self.assertNotIn("unknown location", out)

    def test_area_ids_scenes_and_grids(self):
        g = self.h.ctx["ground"]
        g.area = dict(t16.t15.AREA)
        g.scene("C112", dict(t16.t15.INFO))
        self.assertEqual(self.t._loc("A4")[:2], [15200.0, 17372.0])
        self.assertEqual(self.t._loc("C112")[:2], [16031.0, 17391.0])
        p = self.t._loc("161172")
        self.assertAlmostEqual(p[0], 16150, delta=60)
        with self.assertRaises(ValueError):
            self.t._loc("A99")

    def test_two_looks_per_request(self):
        v = self.h.v
        v.player_report("amsid", "what can u see over there?")
        self.assertIsNotNone(v.policy.recently_asked())
        self.t.run("look", {"question": "q1", "at": "V25"}, "chat:zeus")
        self.assertIsNotNone(v.policy.recently_asked())
        out = self.t.run("look", {"question": "church?", "at": "161172"}, "chat:zeus")
        self.assertTrue(out.startswith("[AI camera]"), out)
        self.assertIsNone(v.policy.recently_asked())


class TestWiring17(unittest.TestCase):
    def test_wiring(self):
        self.assertIn("Tools17", [c.__name__ for c in z.Tools.__mro__])
        self.assertEqual(z.VERSION, "V020")
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertIn("ALTIS_V024", cfg["mission_dir"])


if __name__ == "__main__":
    unittest.main()
