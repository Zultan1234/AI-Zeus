"""[SIM] Moved from V020P tests/test_curator_p3b.py. P3b: the model (Interpret, Deliberate with read-only queries) against a scripted fake model.
No network: the fake replaces the client. Results are simulator results, not Arma results."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent

from gm import config as cconfig  # noqa: E402
from gm.app import Session  # noqa: E402
from gm.act.resolve import resolve_dest
from gm.mind.brief import build_brief
from gm.mind.queries import Queries  # noqa: E402
from gm.core.journal import Journal, read  # noqa: E402
from gm.mind.calls import Mind, clamp_addressee, validate_final  # noqa: E402
from gm.mind.client import ModelClient, ModelError, parse_json_text  # noqa: E402

BASE = [15193, 17347]
E2 = {"id": "2:7", "name": "E2", "side": "EAST", "alive": 4, "pos": [17243, 18042], "knows": 0, "seen": 0,
      "beh": "SAFE", "cm": "YELLOW", "wps": 6}
E3 = {"id": "2:9", "name": "E3", "side": "EAST", "alive": 2, "pos": [18520, 17248], "knows": 0, "seen": 0,
      "veh": "rhs_tigr_sts_msv", "wps": 1}
PLACES = [{"name": "Kalithea", "type": "NameVillage", "pos": [17827, 18129]},
          {"name": "Telos", "type": "NameCity", "pos": [16207, 17297]},
          {"name": "Gravia", "type": "NameCity", "pos": [14480, 17614]}]


def cfg():
    c = cconfig.load(Path("/nonexistent.json"))
    c["mind"]["standing_brief_file"] = str(HERE / "fixtures" / "standing_brief_v020p.json")   # V021: V020P's brief, kept as a fixture
    return c


def player(pos, speed=0, vehicle="", name="mahdi"):
    return {"name": name, "side": "WEST", "pos": list(pos), "speed": speed, "vehicle": vehicle, "air": False,
            "upright": 1.0, "alive": True, "vkind": "land" if vehicle else ""}


def final(**f):
    return "```json\n" + json.dumps({"final": f}) + "\n```"


class FakeClient:
    """Scripted replies. Each reply is a string (the model's text) or an exception to raise."""

    def __init__(self, replies, clock=None, latency=2.0):
        self.replies = list(replies)
        self.calls = []
        self.clock, self.latency = clock, latency

    def json_call(self, system, messages, max_tokens, deadline_s, thinking):
        self.calls.append({"system": system, "messages": [dict(m) for m in messages], "deadline": deadline_s,
                           "thinking": thinking})
        if self.clock is not None:
            self.clock[0] += self.latency
        r = self.replies.pop(0) if self.replies else final(decision="HOLD", read="default", hold={"reason": "x"})
        if isinstance(r, Exception):
            raise r
        return {"obj": parse_json_text(r), "text": r, "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
                "latency_s": self.latency, "cost_usd": 0.0005, "finish": "stop"}


class Control:
    def verdict(self, now=None):
        return ("ISOLATED (every observable item)", [])


class Rig:
    """A Session with an inline fake model, fed with situation reports."""

    def __init__(self, replies, players=None, groups=(E2, E3)):
        self.td = tempfile.TemporaryDirectory()
        self.clock = [5000.0]
        self.j = Journal(Path(self.td.name), "C1-test00")
        self.client = FakeClient(replies, clock=None)
        self.c = cfg()
        self.mind = Mind(self.c, self.client, journal=self.j, clock=lambda: self.clock[0])
        self.s = Session(self.c, self.j, clock=lambda: self.clock[0], mind=self.mind, inline=True)
        self.s.plane.verdict = Control().verdict
        self.s.world.observe({"type": "places", "places": PLACES}, self.clock[0])
        self.players = players or [player([16000, 17700], speed=40, vehicle="B_MRAP_01_F")]
        self.groups = groups
        self.seq = 0

    def report(self, players=None, groups=None):
        self.seq += 1
        self.clock[0] += 10
        data = {"seq": self.seq, "epoch": "E1", "players": players or self.players, "groups": list(groups or self.groups)}
        self.s.feed(f"AIZP_SITUATION {self.seq} 0 1 {json.dumps(data)}")

    def run(self, seconds, **kw):
        for _ in range(int(seconds // 10)):
            self.report(**kw)

    def decisions(self):
        return [r for r in read(self.j.path) if r["kind"] == "decision"]

    def close(self):
        self.j.close()
        self.td.cleanup()


class TestDeliberate(unittest.TestCase):
    def tearDown(self):
        self.r.close()

    def test_hold_with_requested_next_look(self):
        self.r = Rig([final(decision="HOLD", read="quiet drive", hold={"reason": "nothing to add", "waiting_for": "Telos",
                                                                         "next_look_s": 200})])
        self.r.run(130)
        d = [x for x in self.r.decisions() if x["trigger"] == "checkin"][0]
        self.assertEqual((d["outcome"], d["decided_by"]), ("HOLD", "mind"))
        self.assertEqual(d["read"], "quiet drive")
        self.assertEqual(d["next_checkin_in_s"], 200)
        self.assertTrue(self.r.client.calls[0]["thinking"])               # reasoning slot: thinking on
        self.assertEqual(len(self.r.client.calls[0]["messages"]), 1)      # no memory between calls: only the brief

    def test_queries_then_act_resolved_by_python(self):
        intent = {"verb": "move_group", "group": "E2", "to": "Kalithea", "offset": {"m": 600, "dir": "W"},
                  "purpose": "let them meet a patrol on the road", "rung": 2,
                  "expect": {"observable": "contact near the road", "within_s": 300}}
        self.r = Rig(['```json\n{"queries": [{"q": "travel_time", "group": "E2", "to": "players"},'
                      ' {"q": "visible", "place": "E2"}, {"q": "check", "intent": ' + json.dumps(intent) + '}]}\n```',
                      final(decision="ACT", read="long quiet drive", intents=[intent])])
        self.r.run(130)
        d = [x for x in self.r.decisions() if x["trigger"] == "checkin"][0]
        self.assertEqual(d["outcome"], "ACT")
        self.assertEqual(d["result"], "shadow: not executed")
        self.assertIn("of Kalithea", d["intents"][0]["destination"])
        self.assertEqual(d["intents"][0]["vetoes"], [])
        second = self.r.client.calls[1]["messages"][-1]["content"]
        res = json.loads(second)["query_results"]
        self.assertEqual([x["q"] for x in res], ["travel_time", "visible", "check"])
        self.assertTrue(res[2]["allowed"])
        kinds = [r["kind"] for r in read(self.r.j.path)]
        self.assertEqual(kinds.count("model_call"), 2)
        self.assertIn("queries", kinds)

    def test_query_caps(self):
        many = '```json\n{"queries": [' + ", ".join(['{"q": "visible", "place": "Telos"}'] * 7) + ']}\n```'
        self.r = Rig([many, '```json\n{"queries": [{"q": "visible", "place": "Telos"}]}\n```'])
        self.r.run(130)
        d = [x for x in self.r.decisions() if x["trigger"] == "checkin"][0]
        self.assertEqual(d["outcome"], "HOLD")
        self.assertIn("mind_unavailable", d["reason"])
        q = [r for r in read(self.r.j.path) if r["kind"] == "queries"][0]
        self.assertEqual((len(q["asked"]), q["dropped"]), (5, 2))

    def test_broken_late_or_off_schema_answers_are_hold(self):
        for reply, why in [("I think we should wait.", "not JSON"), (ModelError("late: 31 s > 25 s"), "late"),
                           (final(decision="ACT", read="x", intents=[]), "ACT without intents"),
                           (final(decision="ACT", read="x", intents=[{"verb": "run_sqf", "rung": 2}]), "unknown verb"),
                           (final(decision="MAYBE", read="x"), "decision")]:
            self.r = Rig([reply])
            self.r.run(130)
            d = [x for x in self.r.decisions() if x["trigger"] == "checkin"][0]
            self.assertEqual((d["outcome"], d["decided_by"]), ("HOLD", "policy"), why)
            self.assertIn("mind_unavailable", d["reason"], why)
            self.r.close()
        self.r = Rig([])

    def test_vetoed_act_is_recorded_as_hold(self):
        intent = {"verb": "move_group", "group": "E2", "to": "players", "purpose": "push them", "rung": 2}
        self.r = Rig([final(decision="ACT", read="after the fight", intents=[intent])],
                     players=[player([17300, 18000])])
        self.r.report()
        self.r.s.feed(f'AIZ5_EVT 1 0 1 {json.dumps({"type": "player_hit", "data": {"player": "mahdi", "byPlayer": False, "from": "N"}})}')
        self.r.run(120)                                                   # contact, then recovery: one check-in
        d = [x for x in self.r.decisions() if x["trigger"] == "checkin_after_contact"][0]
        self.assertEqual(d["outcome"], "HOLD")
        self.assertEqual(d["decided_by"], "mind, vetoed by desk")
        self.assertIn(1, [v["veto"] for v in d["intents"][0]["vetoes"]])

    def test_mind_declares_stand_down_capped(self):
        self.r = Rig([final(decision="HOLD", read="they are racing", hold={"reason": "let them play"},
                            standdown={"declare": True, "for_s": 900, "why": "racing the MRAP"})])
        self.r.run(140)
        self.assertEqual(self.r.s.asmt["standdown"]["source"], "mind")
        self.r.run(300)
        self.assertNotEqual((self.r.s.asmt.get("standdown") or {}).get("source"), "mind")   # capped at 300 s


class TestPreparedMoves(unittest.TestCase):
    def tearDown(self):
        self.r.close()

    def prep(self, trigger, expiry=600):
        return final(decision="HOLD", read="quiet", hold={"reason": "prepare", "next_look_s": 360},
                     prepared=[{"intent": {"verb": "move_group", "group": "E3", "to": "players",
                                           "offset": {"m": 800, "dir": "away_from_players"}, "purpose": "behind them",
                                           "rung": 2}, "trigger": trigger, "expiry_s": expiry}])

    def test_fires_when_its_trigger_comes_true(self):
        self.r = Rig([self.prep({"type": "quiet_for", "s": 200})])
        self.r.run(250)
        fired = [x for x in self.r.decisions() if x["trigger"] == "prepared_fired"]
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["outcome"], "ACT")
        self.assertTrue(fired[0]["decided_by"].startswith("mind, prepared at D"))

    def test_not_during_stand_down_and_expires(self):
        self.r = Rig([self.prep({"type": "quiet_for", "s": 150}, expiry=300)])
        self.r.run(130)
        self.r.s.command("/fun")
        self.r.run(400)
        kinds = [x["trigger"] for x in self.r.decisions()]
        self.assertEqual(kinds.count("prepared_blocked"), 1)
        self.assertNotIn("prepared_fired", kinds)
        self.assertIn("prepared_expired", kinds)

    def test_at_most_two_and_expiry_capped(self):
        p = json.loads(self.prep({"type": "phase_is", "phase": "contact"}, expiry=5000).split("\n")[1])
        other = json.loads(json.dumps(p["final"]["prepared"][0]))
        other["intent"]["group"] = "E2"                 # two DIFFERENT moves (the same move twice is replaced)
        p["final"]["prepared"] = [p["final"]["prepared"][0], other]
        with self.assertRaises(Exception):
            validate_final({"final": dict(p["final"], prepared=p["final"]["prepared"] * 2)})
        self.r = Rig(["```json\n" + json.dumps(p) + "\n```"])
        self.r.run(130)
        self.assertEqual(len(self.r.s.desk.prepared), 2)
        self.assertTrue(all(x["expires"] - self.r.clock[0] <= 600 for x in self.r.s.desk.prepared))


def interp(addressee, act="question", topic="enemy_presence", conf=0.9, kind="none"):
    return "```json\n" + json.dumps({"addressee": addressee, "act": act, "topic": topic, "about": "behind us",
                                      "request_kind": kind, "mood": "tense", "confidence": conf}) + "\n```"


class TestInterpret(unittest.TestCase):
    def tearDown(self):
        self.r.close()

    def chat(self, who, text, ch, player_=1):
        self.r.s.feed(f"AIZEUS_CHAT {who}|{text}|{ch}|0|{player_}|0")

    def test_question_to_hq_on_side_channel(self):
        self.r = Rig([interp("hq")], players=[player(BASE)])
        self.r.report()
        self.chat("mahdi", "Overlord, anything behind us?", 1)
        d = self.r.decisions()[-1]
        self.assertEqual((d["trigger"], d["outcome"]), ("addressed_hq", "SPEAK"))
        self.assertFalse(self.r.client.calls[0]["thinking"])               # fast slot: thinking off
        self.assertEqual(self.r.client.calls[0]["deadline"], 4.0)

    def test_vehicle_request_at_base_and_in_the_field(self):
        self.r = Rig([interp("zeus", act="request", topic="other", kind="vehicle")], players=[player(BASE)])
        self.r.report()
        self.chat("mahdi", "zeus can i get a quad", 0)
        d = self.r.decisions()[-1]
        self.assertEqual(d["outcome"], "ACT")
        self.assertEqual([i["verb"] for i in d["intents"]], ["spawn_vehicle", "speak"])
        self.r.close()
        # in the field the model decides (owner 2026-11-15): here a short no, with no unasked alternatives
        no = final(decision="ACT", read="driving, wants a quad", intents=[
            {"verb": "speak", "voice": "zeus", "purpose": "short no", "rung": 1}])
        self.r = Rig([interp("zeus", act="request", topic="other", kind="vehicle"), no])
        self.r.report()
        self.chat("mahdi", "zeus can i get a quad", 0)
        d = self.r.decisions()[-1]
        self.assertEqual((d["trigger"], d["outcome"]), ("request_vehicle_field", "ACT"))
        self.assertTrue(d["intents"][0]["reply"])
        text = json.dumps(self.r.client.calls[-1]["messages"])
        self.assertIn("answering_request", text)
        self.assertIn("zeus can i get a quad", text)
        self.assertNotIn("there is one at base", json.dumps(d))

    def test_field_vehicle_after_their_transport_died(self):
        help_ = final(decision="ACT", read="their MRAP was destroyed; long walk", intents=[
            {"verb": "spawn_vehicle", "near": "Kalithea", "kind": "car", "purpose": "a car in the town", "rung": 6},
            {"verb": "speak", "voice": "zeus", "purpose": "search the town", "rung": 1}])
        self.r = Rig([interp("zeus", act="request", topic="other", kind="vehicle"), help_])
        self.r.report()
        self.r.s.desk.last_perceivable = self.r.clock[0]          # the window is used up: a request still passes
        self.chat("mahdi", "zeus our car blew up, anything?", 0)
        d = self.r.decisions()[-1]
        self.assertEqual(d["outcome"], "ACT", d)
        sp = d["intents"][0]
        self.assertTrue(sp["on_request"])
        self.assertEqual(sp["vetoes"], [])
        self.assertIn("Kalithea", sp["destination"])

    def test_spawn_needs_a_request_and_distance(self):
        r = Rig([])
        self.r = r
        r.report()
        a = r.s.asmt
        it = r.s.desk._resolve({"verb": "spawn_vehicle", "near": "Kalithea", "kind": "car"}, r.s.world)
        self.assertIn(0, [v["veto"] for v in r.s.desk.check(it, a, r.s.world, r.clock[0])])
        close = r.s.desk._resolve({"verb": "spawn_vehicle", "near": "players", "kind": "car"}, r.s.world, True)
        self.assertIn(6, [v["veto"] for v in r.s.desk.check(close, a, r.s.world, r.clock[0])])

    def test_no_drone_intel_when_a_player_has_a_drone(self):
        op = dict(player([16000, 17700], speed=40, vehicle="B_MRAP_01_F"), drone=True, role="UAV operator")
        self.r = Rig([], players=[op])
        self.r.report()
        a, w, d = self.r.s.asmt, self.r.s.world, self.r.s.desk
        drone = {"verb": "release_intel", "fact": "x", "source": "drone"}
        radio = {"verb": "release_intel", "fact": "x", "source": "intercepted radio"}
        self.assertIn(7, [v["veto"] for v in d.check(drone, a, w, self.r.clock[0])])
        self.assertNotIn(7, [v["veto"] for v in d.check(radio, a, w, self.r.clock[0])])
        brief = build_brief(w, a, d, self.r.s.standing, self.r.clock[0])
        self.assertNotIn("drone", brief["intel_sources_allowed"])
        self.assertTrue(brief["players"][0]["has_drone"])
        self.assertEqual(brief["players"][0]["role"], "UAV operator")
        self.r.s.world.players[0]["drone"] = False
        self.assertNotIn(7, [v["veto"] for v in d.check(drone, a, w, self.r.clock[0])])

    def test_low_confidence_and_wrong_channel_say_nothing(self):
        self.r = Rig([interp("hq", conf=0.5), interp("hq")], players=[player(BASE)])
        self.r.report()
        self.chat("mahdi", "hmm", 1)
        self.assertEqual(self.r.decisions()[-1]["outcome"], "HOLD")
        n = len(self.r.decisions())
        self.chat("mahdi", "hq do you copy", 0)                          # HQ on global: not answered
        self.assertEqual(len(self.r.decisions()), n)
        self.assertEqual(clamp_addressee({"addressee": "zeus"}, "side")[0], "nobody")

    def test_at10_callouts_and_teammate_chat_never_trigger_a_reply(self):
        self.r = Rig([interp("teammates")], players=[player(BASE)])
        self.r.report()
        self.chat("Hunter 1", "Contact - infantry - 100m - Left", 3, player_=0)
        self.chat("", "CH View Distance: CBA Keybindings activated.", 0, player_=0)
        self.assertEqual(self.r.client.calls, [])                          # callouts never reach Interpret
        self.chat("mahdi", "lol nice shot", 3)
        self.assertEqual(len(self.r.client.calls), 1)
        self.assertEqual([d for d in self.r.decisions() if d["trigger"].startswith("addressed")], [])


class TestBriefAndQueries(unittest.TestCase):
    def test_brief_has_no_coordinates_and_queries_answer_in_words(self):
        r = Rig([])
        try:
            r.report()
            brief = build_brief(r.s.world, r.s.asmt, r.s.desk, r.s.standing, r.clock[0])
            text = json.dumps(brief)
            self.assertNotRegex(text, r"\[\s*\d{4,5}\s*,\s*\d{4,5}\s*\]")
            self.assertNotIn('"pos"', text)
            self.assertIn("Kalithea", text)
            self.assertIn("unconfirmed reports of mines", brief["hq_knows"])
            q = Queries(r.s.world, r.s.desk, r.s.asmt, r.clock[0])
            self.assertGreater(q.answer({"q": "travel_time", "group": "E2", "to": "players"})["estimate_s"], 600)
            self.assertIn("error", q.answer({"q": "run_sqf"}))
            self.assertIn("Telos", " ".join(q.answer({"q": "around", "of": "players", "radius_m": 1000})["places"]))
            pos, where = resolve_dest({"verb": "move_group", "group": "E2", "to": "Kalithea",
                                       "offset": {"m": 300, "dir": "W"}}, r.s.world)
            self.assertEqual(where, "300 m W of Kalithea")
            rest, where = resolve_dest({"verb": "rest_group", "group": "E2"}, r.s.world)
            self.assertEqual(rest, E2["pos"])
        finally:
            r.close()


class TestOneCallInFlightAndStats(unittest.TestCase):
    def test_second_trigger_while_pending_holds(self):
        r = Rig([])
        try:
            r.s.inline = False
            r.s._run = lambda kind, fn, *args: None                         # the model never answers
            r.run(130)
            r.s.command("/fun")
            r.report()
            d = r.decisions()[-1]
            self.assertEqual(d["trigger"], "standdown_start")
            r.run(130)
            held = [x for x in r.decisions() if "already working" in x.get("reason", "")]
            self.assertTrue(held or r.s.desk.in_flight)
            self.assertIn("model ON", r.s.command("/mind"))
        finally:
            r.close()


class TestClientNeverLeaksTheKey(unittest.TestCase):
    def test_error_text_has_no_key(self):
        old = os.environ.get("DEEPSEEK_API_KEY")
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-0123456789abcdef0123"
        try:
            c = ModelClient(url="http://127.0.0.1:9/never")
            with self.assertRaises(ModelError) as cm:
                c.json_call("s", [{"role": "user", "content": "x"}], 10, 2.0, False)
            self.assertNotIn("0123456789abcdef", str(cm.exception))
        finally:
            if old is None:
                os.environ.pop("DEEPSEEK_API_KEY", None)
            else:
                os.environ["DEEPSEEK_API_KEY"] = old

    def test_no_key_is_an_error_not_a_call(self):
        old = os.environ.pop("DEEPSEEK_API_KEY", None)
        try:
            with self.assertRaises(ModelError):
                ModelClient().json_call("s", [], 10, 2.0, False)
        finally:
            if old is not None:
                os.environ["DEEPSEEK_API_KEY"] = old


class TestModelCheckMode(unittest.TestCase):
    def test_without_key_it_says_so_and_calls_nothing(self):
        import subprocess
        env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
        with tempfile.TemporaryDirectory() as td:
            cfgp = Path(td) / "c.json"
            cfgp.write_text(json.dumps({"paths": {"journal_dir": str(Path(td) / "j")}}))     # V021: zeus21.json sections
            p = subprocess.run([sys.executable, str(ROOT / "start_zeus.py"), "--config", str(cfgp), "--model-check"],
                               capture_output=True, text=True, timeout=60, env={**env, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(p.returncode, 1)
            self.assertIn("model OFF", p.stdout)

    def test_with_a_fake_model(self):
        from gm import app
        import gm.mind.client as mc
        saved = (mc.ModelClient, os.environ.get("DEEPSEEK_API_KEY"))
        replies = [interp("hq"), final(decision="HOLD", read="quiet drive", hold={"reason": "wait for Kalithea"})]
        mc.ModelClient = lambda model: FakeClient(replies)
        os.environ["DEEPSEEK_API_KEY"] = "sk-fake-000000000000000"
        try:
            with tempfile.TemporaryDirectory() as td:
                c = cfg()
                c["journal_dir"] = td
                self.assertEqual(app.model_check(c), 0)
                self.assertEqual(c["mind"]["max_rounds"], 2)                      # restored after the check
                kinds = [r["kind"] for f in Path(td).glob("modelcheck_*.jsonl") for r in read(f)]
                self.assertEqual(kinds.count("model_call"), 2)
        finally:
            mc.ModelClient = saved[0]
            if saved[1] is None:
                os.environ.pop("DEEPSEEK_API_KEY", None)
            else:
                os.environ["DEEPSEEK_API_KEY"] = saved[1]


class TestReportShowsModel(unittest.TestCase):
    def test_report_lists_intents_and_cost(self):
        from gm.console.report import build
        intent = {"verb": "move_group", "group": "E2", "to": "Telos", "purpose": "meet them", "rung": 2}
        r = Rig([final(decision="ACT", read="bored", intents=[intent])])
        try:
            r.run(130)
            r.j.close()
            text, rows = build(r.j.path)
            self.assertIn("## Model", text)
            self.assertIn("intent: move_group E2", text)
            self.assertIn("intervention", {x["kind"] for x in rows})
        finally:
            r.td.cleanup()


class TestNoTextCoordinatesInSystemPrompts(unittest.TestCase):
    def test_prompts_are_stable_and_have_no_numbers_like_positions(self):
        from gm.mind.calls import DELIBERATE_SYS, INTERPRET_SYS
        for p in (DELIBERATE_SYS, INTERPRET_SYS):
            self.assertIsNone(re.search(r"\d{4,5}\s*,\s*\d{4,5}", p))
            self.assertIn("ONE JSON object", p)


if __name__ == "__main__":
    unittest.main()


class TestFoundInGame20261115b(unittest.TestCase):
    """Fixes from the first P3b solo session (2026-11-15 evening)."""

    def test_token_counts_are_not_redacted(self):
        from gm.core.journal import scrub
        out = scrub({"usage": {"prompt_tokens": 812, "completion_tokens_details": {"reasoning_tokens": 5}},
                     "api_key": "abc", "token": "xyz"})
        self.assertEqual(out["usage"]["prompt_tokens"], 812)
        self.assertEqual(out["usage"]["completion_tokens_details"], {"reasoning_tokens": 5})
        self.assertEqual(out["api_key"], "***")
        self.assertEqual(out["token"], "***")

    def test_prepared_key(self):
        from gm.desk.desk import _prep_key
        self.assertEqual(_prep_key({"verb": "move_group", "group": "E2", "to": "players"}),
                         _prep_key({"verb": "move_group", "group": "E2", "to": "Telos"}))
        self.assertNotEqual(_prep_key({"verb": "move_group", "group": "E2"}),
                            _prep_key({"verb": "move_group", "group": "E1"}))

    def test_standdown_reason_names_source(self):
        from gm.desk.desk import _standdown_reason
        self.assertIn("model", _standdown_reason({"standdown": {"source": "mind", "evidence": "x"}}))
        self.assertIn("/fun", _standdown_reason({"standdown": {"source": "host marker", "evidence": "/fun"}}))

    def test_prompt_limits_standdown_and_invention(self):
        from gm.mind.calls import DELIBERATE_SYS
        self.assertIn("NOT a reason to stand down", DELIBERATE_SYS)
        self.assertIn("leave the reason open", DELIBERATE_SYS)
        self.assertIn("only if he asked for it or said", DELIBERATE_SYS)

    def test_fun_end_typed_with_a_space_ends_the_fun(self):
        r = Rig([])
        try:
            r.report()
            r.s.command("/fun")
            r.s.command("/fun end")
            marks = [x for x in read(r.j.path) if x["kind"] == "host_marker"]
            self.assertEqual([m["marker"] for m in marks], ["fun", "funend"])
            self.assertIsNone(r.s.assessor.fun_marker)
        finally:
            r.close()

    def test_same_prepared_move_is_replaced_not_doubled(self):
        prep = TestPreparedMoves().prep({"type": "phase_is", "phase": "contact"})
        r = Rig([prep, prep])
        try:
            r.run(130)                                     # first check-in arms it
            r.run(60)                                      # past the 45 s minimum spacing
            r.s.desk.next_checkin = r.clock[0]             # force a second check-in
            r.run(20)
            self.assertEqual(len(r.s.desk.prepared), 1)
            last = [d for d in r.decisions() if d.get("prepared")][-1]
            self.assertTrue(last.get("prepared_replaced"))
        finally:
            r.close()

    def test_brief_says_shadow_and_nothing_was_carried_out(self):
        r = Rig([])
        try:
            r.report()
            r.s.desk.decisions.append({"id": "D9", "trigger": "addressed_zeus", "outcome": "ACT",
                                       "reason": "vehicle", "t": r.clock[0]})
            brief = build_brief(r.s.world, r.s.asmt, r.s.desk, r.s.standing, r.clock[0])
            self.assertTrue(brief["mode"].startswith("SHADOW"))
            self.assertFalse(brief["recent_decisions"][-1]["carried_out"])
        finally:
            r.close()
