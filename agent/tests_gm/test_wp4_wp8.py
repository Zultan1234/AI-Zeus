"""WP4-WP8 [SIM]: units and orders, voice, packs, the live Desk, creation and population.

WP4  T4.1 order verbs through the gate; T4.2 probes pass / fail / inconclusive; T4.3 run stages incl. stalled;
     T4.4 rest_group restores a recorded route; T4.5 census attribution (an unattributed group drops to L1); T4.6
     order spacing per group.
WP5  T5.1 HQ answers by result kind; T5.2 canary (hidden facts never leak, no absence claims); T5.3 knowledge
     inflows; T5.5 no rendered line counts men; silence gate; post-check.
WP6  T6.1 packs validate and switch on by mod; T6.3 NullTTS receipts; T6.4 rhs classes and faction.
WP7  T7.4 an ACT answer at L2 produces actions; at L0 shadow only, nothing sent; the new verbs validate.
WP8  T8.2 population plan; T8.3 vehicle requests (Zeus says where only after the spawn is committed); T8.4 unit cap.
"""
from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm.desk import intents  # noqa: E402
from gm.mind.calls import Mind  # noqa: E402
from gm.mind.validate import Unavailable, validate_final  # noqa: E402
from gm.packs.loader import Packs  # noqa: E402
from gm.speak import postcheck  # noqa: E402
from gm.speak.adapters.tts_null import NullTTS  # noqa: E402
from gm.speak.listen.chat_in import ChatIn  # noqa: E402
from gm.speak.listen.stt_null import NullSTT  # noqa: E402
from gm.speak.render import Renderer, blur  # noqa: E402
from gm.speak.silence import Silence  # noqa: E402
from gm.world.knowledge import HQKnowledge, InflowRefused  # noqa: E402
from tests_gm.sim_live import Live, ScriptClient, act, chat_line, licensed  # noqa: E402

FAR = [25000.0, 21000.0]
PERSONAS = ROOT / "standing" / "personas.json"


def with_group(L, pos=(25000.0, 21000.0), name="E7"):
    gid = L.sim.add_group(side="east", n=4, pos=pos, name=name,
                          waypoints=[[pos[0] + 100, pos[1]], [pos[0] + 100, pos[1] + 100], [pos[0], pos[1] + 100]])
    L.sim.groups[gid]["cycle"] = True
    L.run(25, until=lambda: L.s.world.group(name) is not None)
    accept_new_groups(L)
    return gid


def accept_new_groups(L):
    """The test placed groups after the census baseline: the agent rightly calls them unattributed (T4.5). Here they
    stand for groups that were there from the start, so the admin accepts them (/level) after one census."""
    L.run(12)
    L.s.plane.unattributed.clear()
    L.h.levels.set_admin(3)
    L.run(2)


# ===================================================================================================== WP4
class TestUnitsAndOrders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.L = licensed(3, population=False)

    @classmethod
    def tearDownClass(cls):
        cls.L.close()

    def test_t41_t44_orders_and_rest_restores_the_route(self):
        L = self.L
        gid = with_group(L, name="E7")
        r = act(L, "set_posture", "t41-posture", group=gid, posture={"behaviour": "aware", "combat_mode": "return_fire", "speed": "full"})
        self.assertEqual(r.state, "committed", r.history)
        post = L.h.ex.posts[gid]
        self.assertEqual(len(post["route"]), 3)                 # recorded before the first order
        r = act(L, "move_group", "t41-move", group=gid, pos=[25300.0, 21000.0], mode="move")
        self.assertEqual(r.state, "committed")
        r = act(L, "patrol_route", "t41-patrol", group=gid, points=[[25300.0, 21200.0], [25400.0, 21300.0]], cycle=True)
        self.assertEqual(r.state, "committed")
        r = act(L, "rest_group", "t44-rest", group=gid, pos=post["pos"], route=post["route"], posture=post["posture"])
        self.assertEqual(r.state, "committed")
        self.assertEqual([w[:2] for w in L.sim.groups[gid]["wps"]], [list(map(float, p)) for p in post["route"]])
        self.assertTrue(L.sim.groups[gid]["cycle"])

    def test_t42_probe_fail_and_t43_stalled(self):
        L = self.L
        gid = with_group(L, pos=(24000.0, 20500.0), name="E8")
        L.sim.groups[gid]["frozen"] = True                      # it will not move: the probe disagrees with "done"
        r = act(L, "move_group", "t42-move", group=gid, pos=[24400.0, 20500.0], mode="move", timeout=200)
        self.assertEqual(r.state, "failed", r.history)
        self.assertIn("not closer", r.history[-1][2])
        L.sim.groups[gid]["frozen"] = False
        r = act(L, "move_group", "t43-move", group=gid, pos=[24400.0, 20500.0], mode="move", timeout=200)
        self.assertEqual(r.state, "committed")
        L.sim.groups[gid]["frozen"] = True
        L.run(80)
        run = L.h.runs.items[r.id]
        self.assertEqual(run.stage, "stalled")
        self.assertIsNone(run.outcome)                           # stalled is a stage, never an outcome

    def test_t45_unattributed_group_drops_to_l1(self):
        L = licensed(3, population=False)
        try:
            L.sim.add_group(side="east", n=3, pos=(20000.0, 19000.0), name="intruder", baseline=False)
            L.run(30)
            self.assertTrue(L.s.plane.unattributed)
            self.assertEqual(L.h.levels.current(), 1)
            r = act(L, "spawn_object", "after-drop", **{"class": "Land_Can_V3_F", "pos": FAR})
            self.assertIn("level", r.get("refused", ""))
        finally:
            L.close()

    def test_t46_order_spacing(self):
        L = self.L
        gid = with_group(L, pos=(23000.0, 20000.0), name="E9")
        a = L.h.ex.submit(intents.make("set_posture", "t46a", "deliberate", group=gid, posture={"speed": "limited"}))
        L.run(40, until=lambda: a.state == "committed")
        b = L.h.ex.submit(intents.make("set_posture", "t46b", "deliberate", group=gid, posture={"speed": "normal"}))
        L.run(10)
        self.assertEqual(b.state, "recorded")                    # held: under 25 s since the last order to this group
        L.run(40, until=lambda: b.state == "committed")
        self.assertEqual(b.state, "committed")


# ===================================================================================================== WP5
class TestVoice(unittest.TestCase):
    def test_t51_hq_answer_kinds(self):
        k = HQKnowledge()
        r = Renderer(PERSONAS, seed=1)
        self.assertIn("Can't confirm", r.hq_answer(k.lookup("enemy_presence", "Telos", 100), "Telos", 100))
        k.add("player_report", 100, place="Telos", content="two trucks", source="mahdi")
        self.assertEqual(k.lookup("enemy_presence", "Telos", 200)["kind"], "reported")
        k.add("released", 300, place="Telos", content="a patrol", source="intercepted radio")
        self.assertEqual(k.lookup("enemy_presence", "Telos", 400)["kind"], "known")
        self.assertEqual(k.lookup("enemy_presence", "Telos", 1400)["kind"], "stale")

    def test_t52_canary_no_leak_no_absence(self):
        L = licensed(2, population=False)
        try:
            for i, pos in enumerate(([16300.0, 17300.0], [17800.0, 18100.0], [14100.0, 18600.0])):
                L.sim.add_group(side="east", n=8, pos=pos, name=f"SECRET{i}")
            accept_new_groups(L)
            L.s.mind = Mind(L.cfg, ScriptClient(), journal=L.s.rec_mind, clock=lambda: L.clock[0])
            L.s.desk.mind = L.s.mind
            L.run(15)
            places = ["Telos", "Kalithea", "Athira", "the north road", "the airfield"]
            for i in range(20):
                L.s.feed(chat_line("mahdi", f"Overlord, any enemy near {places[i % 5]}? ({i})", "side"))
                L.run(4)
            said = [t for v, c, t in getattr(L.sim, "said", []) if v == "hq"]
            self.assertGreaterEqual(len(said), 5)
            for t in said:
                self.assertNotIn("SECRET", t)
                self.assertNotRegex(t.lower(), r"\b(eight|8)\b")
                self.assertTrue("can't confirm" in t.lower() or "nothing new" in t.lower(), t)
                self.assertIsNone(postcheck.ABSENCE.search(t.replace("Can't confirm", "")) if "no eyes" not in t.lower() else None)
        finally:
            L.close()

    def test_t53_inflows(self):
        k = HQKnowledge()
        for ok in ("standing", "player_report", "blue_force", "released", "told"):
            k.add(ok, 1, content="x")
        for bad in ("situation", "census", "build", "gm"):
            with self.assertRaises(InflowRefused):
                k.add(bad, 1, content="x")

    def test_t55_no_line_counts_men(self):
        rng = random.Random(3)
        r = Renderer(PERSONAS, seed=2)
        k = HQKnowledge()
        words = ["men", "soldiers", "guys", "enemies", "infantry", "hostiles"]
        for i in range(300):
            n = rng.choice([str(rng.randint(1, 40)), "two", "five", "twelve", "a dozen"])
            k.add("released", i, place="Telos", content=f"{n} {rng.choice(words)} near the church", source="spies")
            line = r.hq_answer(k.lookup("enemy_presence", "Telos", i), "Telos", i)
            ok, why = postcheck.check("hq", line, "known")
            self.assertTrue(ok, f"{line}: {why}")
        self.assertEqual(blur("12 men"), "a large group")

    def test_postcheck_and_silence(self):
        self.assertFalse(postcheck.check("hq", "Area is clear, no enemy there.", "known")[0])
        self.assertFalse(postcheck.check("hq", "Air support is inbound.", "known")[0])
        self.assertTrue(postcheck.check("hq", "Air support is inbound.", "known", backed_promise=True)[0])
        self.assertFalse(postcheck.check("zeus", "There is a patrol north of you.", "banter")[0])
        s = Silence({"speak": {"same_line_s": 600, "unsolicited_per_10min": 1}})
        self.assertTrue(s.why_drop("hq", "x", False, {"belief": {"contact": 0.8}}, 0))
        self.assertEqual(s.why_drop("hq", "x", True, {"belief": {"contact": 0.8}}, 0), "")
        s.note("hq", "same", False, 0)
        self.assertTrue(s.why_drop("hq", "same", True, {}, 10))
        self.assertTrue(s.why_drop("hq", "other", False, {}, 20))       # budget of 1 spent


# ===================================================================================================== WP6
class TestPacks(unittest.TestCase):
    def test_t61_t64(self):
        p = Packs(["base", "rhs"])
        self.assertEqual([x["id"] for x in p.active], ["base"])
        self.assertEqual(p.class_for_words("a quad please", "west"), "B_Quadbike_01_F")
        self.assertIsNone(p.faction("east", "rhs_faction_msv"))
        self.assertEqual(p.on_mods(["rhs", "cba"]), ["rhs", "base"])
        self.assertEqual(p.class_for_words("car", "east"), "rhs_tigr_msv")
        self.assertEqual(p.faction("east", "rhs_faction_msv"), "rhs_faction_msv")
        self.assertIsNone(p.faction("east", "not_a_faction"))
        self.assertEqual(Packs(["base"]).on_mods(["rhs"]), ["base"])

    def test_t63_null_tts_and_listen(self):
        got = []
        t = NullTTS(interrupt_next=True)
        t.deliver("hq", "one", got.append)
        t.deliver("hq", "one", got.append)
        self.assertEqual(got, ["interrupted", "completed"])
        c = ChatIn()
        c.push({"who": "mahdi", "text": "hi", "channel": "side", "t": 1})
        self.assertEqual(c.poll()[0]["source"], "chat")
        self.assertEqual(NullSTT([{"who": "a", "text": "x"}]).poll()[0]["text"], "x")


# ===================================================================================================== WP7
class TestLiveDesk(unittest.TestCase):
    def test_new_verbs_validate(self):
        ok = {"final": {"read": "r", "decision": "ACT", "intents": [
            {"verb": "patrol_route", "group": "E2", "points": ["Telos", "Kalithea"], "rung": 2},
            {"verb": "spawn_group", "at": "Telos", "size": "team", "rung": 6}]}}
        self.assertEqual(len(validate_final(ok)["intents"]), 2)
        with self.assertRaises(Unavailable):
            validate_final({"final": {"read": "r", "decision": "ACT", "intents": [{"verb": "patrol_route", "group": "E2", "points": ["x"]}]}})

    def _live(self, level, decisions):
        L = licensed(level, population=False) if level else Live(max_level=0, population=False)
        gid = L.sim.add_group(side="east", n=4, pos=(17300.0, 18000.0), name="E2")
        if level:
            accept_new_groups(L)
        L.s.mind = Mind(L.cfg, ScriptClient(decisions), journal=L.s.rec_mind, clock=lambda: L.clock[0])
        L.s.desk.mind = L.s.mind
        return L, gid

    def test_t74_act_at_l2_and_shadow_at_l0(self):
        dec = [{"final": {"read": "quiet drive", "decision": "ACT", "intents": [
            {"verb": "move_group", "group": "E2", "to": "Telos", "purpose": "meet them", "rung": 2,
             "expect": {"observable": "x", "within_s": 300}}]}}]
        L, gid = self._live(2, list(dec))
        try:
            L.run(400, until=lambda: any(r.verb == "move_group" for r in L.h.store.items.values()))
            mv = [r for r in L.h.store.items.values() if r.verb == "move_group"]
            self.assertEqual(len(mv), 1)
            L.run(120, until=lambda: mv[0].state == "committed")
            self.assertEqual(mv[0].state, "committed")
            self.assertEqual(mv[0].params["group"], gid)
        finally:
            L.close()
        L, gid = self._live(0, list(dec))
        try:
            L.run(400)
            self.assertEqual(list((L.tmp / "bridge").glob("c_*.sqf")), [])
            self.assertTrue(any("WOULD ACT" in t for _, t in L.said), L.said[-5:])
        finally:
            L.close()


# ===================================================================================================== WP8
class TestCreate(unittest.TestCase):
    def test_t82_population_plan_and_build(self):
        L = Live(population=True)
        try:
            L.run(1500, until=lambda: L.h.population.items and all(i.status in ("done", "dropped", "skipped")
                                                                      for i in L.h.population.items))
            st = {i.role: i.status for i in L.h.population.items}
            self.assertEqual(st.get("checkpoint"), "skipped")
            self.assertEqual(st.get("garrison"), "done")
            self.assertEqual(st.get("foot_patrol"), "done")
            self.assertEqual(st.get("reserve"), "done")
            for i in L.h.population.items:
                if i.status == "done":
                    g = L.sim.groups.get(i.group) if i.group else None
                    if g:
                        d = min(((g["pos"][0] - p["pos"][0]) ** 2 + (g["pos"][1] - p["pos"][1]) ** 2) ** 0.5 for p in L.sim.players)
                        self.assertGreaterEqual(d, 600)
            self.assertEqual(L.s.plane.unattributed, [])
            self.assertTrue(L.s.plane.verdict()[0].startswith("ISOLATED"))
        finally:
            L.close()

    def test_t83_the_2026_11_16_conversation(self):
        """The owner's first acting session, replayed: a car, a hatchback instead, 'bring it closer', a greeting, an
        operation request and 'what can you do'. Vehicles at base appear in front of the player (owner 2026-11-16),
        the words decide the class, one vehicle per player, and Zeus's other replies are written by the model."""
        L = licensed(3, population=False, players=[{"name": "mahdi", "pos": [15193.0, 17347.0]}])
        cl = ScriptClient()
        try:
            L.s.mind = Mind(L.cfg, cl, journal=L.s.rec_mind, clock=lambda: L.clock[0])
            L.s.desk.mind = L.s.mind
            L.s.granter.word = L.s._ask_word
            L.run(20)
            self.assertEqual(L.s.asmt["phase"], "staging")

            def say(text, wait=30):
                n = len(getattr(L.sim, "said", []))
                L.s.feed(chat_line("mahdi", text, "global"))
                L.run(wait, until=lambda: len(getattr(L.sim, "said", [])) > n)
                L.run(3)
                return [t for v, c, t in L.sim.said[n:] if v == "zeus"]

            out = say("Hi zeus")
            self.assertEqual(len(out), 1)
            self.assertNotIn(out[0], ("Ha. Carry on.", "Noted."))
            out = say("Can you get me a car?")
            vs = [e for e in L.sim.entities.values() if e["k"] == "vehicle"]
            self.assertEqual([v["cls"] for v in vs], ["B_MRAP_01_F"])
            self.assertLess(((vs[0]["pos"][0] - 15193) ** 2 + (vs[0]["pos"][1] - 17347) ** 2) ** 0.5, 20)
            self.assertIn("right in front of you", out[0])
            out = say("Could i get a sports car like a hatchback instead of a quad?")
            vs = [e for e in L.sim.entities.values() if e["k"] == "vehicle"]
            self.assertEqual([v["cls"] for v in vs], ["C_Hatchback_01_sport_F"])        # the car was replaced
            out = say("Dude, im asking you nicely to bring the quad and place it infront of me")
            self.assertEqual(len([e for e in L.sim.entities.values() if e["k"] == "vehicle"]), 1)
            self.assertTrue(out, "alone on the server, a global line is for Zeus")
            out = say("Zeus could you build me an operation please?")
            self.assertTrue(out and "not built" in out[0].lower(), out)
            out = say("What can you do this build?")
            self.assertTrue(out and "vehicle" in out[0].lower(), out)
            self.assertTrue(any(c[0] == "word" for c in cl.calls))
        finally:
            L.close()

    def test_population_never_next_to_the_base(self):
        L = Live(population=True)
        L.sim.places.append(["Terminal", "NameLocal", [15300, 17400]])
        L.s.feed('AIZEUS_WORLD 0 1 {"places":' + __import__("json").dumps([[p[0], p[1], p[2]] for p in L.sim.places]) + "}")
        try:
            L.run(1500, until=lambda: L.h.population.items and all(i.status in ("done", "dropped", "skipped")
                                                                      for i in L.h.population.items))
            places = {i.place for i in L.h.population.items}
            self.assertNotIn("Terminal", places)
            self.assertNotIn("Telos", places)                           # 1.0 km from the base: too close
            for i in L.h.population.items:
                if i.status == "done" and i.group in L.sim.groups:
                    g = L.sim.groups[i.group]
                    self.assertGreater(((g["pos"][0] - 15193) ** 2 + (g["pos"][1] - 17347) ** 2) ** 0.5, 1000)
        finally:
            L.close()

    def test_t84_unit_cap(self):
        L = Live(population=True)
        try:
            L.h.population.max_units = 6
            L.run(1500, until=lambda: L.h.population.items and all(i.status in ("done", "dropped", "skipped")
                                                                      for i in L.h.population.items))
            self.assertLessEqual(L.h.population.gm_units(), 6)
            self.assertTrue(any("max_gm_units" in i.why for i in L.h.population.items))
        finally:
            L.close()


if __name__ == "__main__":
    unittest.main()


class TestPlayerMemory(unittest.TestCase):
    def test_history_survives_a_restart_and_reaches_zeus(self):
        """Owner 2026-11-16: remember conversations per player and answer with the history in mind."""
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="v021_mem_"))
        base = [{"name": "mahdi", "pos": [15193.0, 17347.0]}]

        def session():
            L = licensed(3, population=False, players=[dict(p) for p in base], tmp=tmp)
            cl = ScriptClient()
            L.s.mind = Mind(L.cfg, cl, journal=L.s.rec_mind, clock=lambda: L.clock[0])
            L.s.desk.mind = L.s.mind
            L.s.granter.word = L.s._ask_word
            L.run(15)
            return L, cl

        L, cl = session()
        try:
            for t in ("Hi zeus", "Could i get a hatchback please?"):
                L.s.feed(chat_line("mahdi", t, "global"))
                L.run(30)
            card = L.h.memory.card("mahdi")
            self.assertEqual([x.split("] ", 1)[1].split(":")[0] for x in card["recent"]][:2], ["mahdi", "ZEUS"])
            self.assertIn("was given a hatchback at base", card["facts"])
        finally:
            L.close()
        L, cl = session()                                     # a new session: a new process, the same folder
        try:
            L.s.feed(chat_line("mahdi", "Hi zeus, remember me?", "global"))
            L.run(30)
            words = [c[1] for c in cl.calls if c[0] == "word"]
            self.assertTrue(words)
            hist = words[-1]["history_with_player"]
            self.assertEqual(hist["sessions_together"], 2)
            self.assertTrue(any("earlier session" in x and "hatchback" in x for x in hist["recent"]), hist["recent"])
            self.assertTrue((tmp / "journal" / "players" / "mahdi.json").exists())
            for i in range(25):                                # enough lines for a running summary
                L.s.feed(chat_line("mahdi", f"zeus question number {i}?", "global"))
                L.run(3)
            L.run(20)
            self.assertIn("likes hatchbacks", L.h.memory.get("mahdi")["summary"])
            self.assertIn("prefers hatchbacks", L.h.memory.get("mahdi")["facts"])
        finally:
            L.close()


class TestV020ToolsBatch2(unittest.TestCase):
    """2026-11-16: V020's set pieces and services through the gate (contracts in gm/catalog/verbs)."""

    def test_every_new_verb_commits_and_is_removable(self):
        L = licensed(3, population=False)
        try:
            far, far2 = [25000.0, 21000.0], [24000.0, 20000.0]
            cases = [("qrf", {"from": far2, "pos": far, "size": 6}), ("convoy", {"from": far2, "pos": far, "count": 3}),
                     ("mortar_team", {"pos": far}), ("sniper_team", {"pos": far}), ("vehicle_patrol", {"pos": far}),
                     ("road_ambush", {"pos": far}), ("ied", {"pos": far}), ("minefield", {"pos": far, "count": 5}),
                     ("hvt", {"pos": far, "name": "Colonel"}), ("downed_aircraft", {"pos": far}),
                     ("set_environment", {"hour": 22}), ("player_state", {"player": "mahdi", "action": "heal"}),
                     ("arsenal_box", {"pos": far, "kind": "ammo"})]
            for verb, p in cases:
                r = act(L, verb, f"b2:{verb}", side="east", **p)
                self.assertFalse(isinstance(r, dict), f"{verb}: {r}")
                self.assertEqual(r.state, "committed", f"{verb}: {r.history}")
                if r.products:
                    rr = act(L, "remove", f"b2:rm:{verb}", tag=r.id, unseen_only=True)
                    self.assertEqual(rr.state, "committed", f"remove {verb}: {rr.history}")
            r = L.h.ex.submit(intents.make("player_state", "b2:zeus", "admin", player="mahdi", action="zeus"))
            self.assertIn("only heal", r["refused"])
            r = act(L, "mortar_team", "b2:near", pos=[14700.0, 16800.0])            # next to the player: refused
            self.assertEqual(r.state, "not_executed")
        finally:
            L.close()

    def test_request_other_goes_to_the_model_and_is_answered(self):
        heal = {"final": {"read": "he asks to be healed", "decision": "ACT", "intents": [
            {"verb": "player_state", "player": "mahdi", "action": "heal", "purpose": "heal him", "rung": 1}]}}
        hold = {"final": {"read": "wants an operation", "decision": "HOLD", "hold": {"reason": "operations are not built"}}}
        L = licensed(3, population=False, players=[{"name": "mahdi", "pos": [15193.0, 17347.0]}])
        try:
            cl = ScriptClient([heal, hold])
            L.s.mind = Mind(L.cfg, cl, journal=L.s.rec_mind, clock=lambda: L.clock[0])
            L.s.desk.mind = L.s.mind
            L.s.granter.word = L.s._ask_word
            L.run(15)
            L.s.feed(chat_line("mahdi", "zeus can you heal me, operation style please", "global").replace("operation style", "support"))
            L.run(60)
            self.assertIn(("mahdi", "heal"), getattr(L.sim, "player_states", []))
            n = len(getattr(L.sim, "said", []))
            L.s.feed(chat_line("mahdi", "zeus build me an operation", "global"))
            L.run(60)
            self.assertGreater(len(L.sim.said), n, "an unmet request still gets one answer")
        finally:
            L.close()
