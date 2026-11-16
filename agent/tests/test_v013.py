"""V013 tests (no Arma, no API): quick requests during an operation, the armed helicopter, truth gate negation and
dead claims on people only, the promise check, the verifier (group_cleared, ride location), text-only chat replies,
cover-first commander, plans with towns and travel twists, the travel twist deck, town life, V013 tools (sets with
anchor + scatter, guards, one person = one entity, civilian spawns, vehicle state, god-mode repeats) - and static checks
on the V013 mission files."""
import json
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus6 import verifier as V  # noqa: E402
from zeus12 import sets as S  # noqa: E402
from zeus13 import commander13 as C13  # noqa: E402
from zeus13 import life as L  # noqa: E402
from zeus13 import ops13 as O13  # noqa: E402
from zeus13 import quick as Q  # noqa: E402
from zeus13 import truth13 as T13  # noqa: E402
from zeus13.twists13 import TwistDeck13  # noqa: E402
import test_v012 as t12  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
SENT = t12.SENT
MISSION = t12.MISSION
SIT = t12.SIT


def handler_v13(expr):
    SENT.append(expr)
    if "AIZ13_fnc_vehState" in expr:
        return [["V7", "Ifrit", True, False, False, 64, 1, 1, 40, True, 180], ["V8", "Ifrit", True, True, True, 5, 0, 0, 80, False, 220]]
    if "AIZ13_fnc_scatter" in expr:
        return {"ok": True, "key": "C91", "placed": 5, "pos": [16000, 17000]}
    if "AIZ13_fnc_lifeStatus" in expr:
        return [["T_Telos", "normal", "calm", "active", 9, 3, 1, 300]]
    if "AIZ13_fnc_life" in expr:
        return {"ok": True, "id": "T_Telos", "state": "dormant", "level": "normal", "mood": "calm"}
    if "AIZ12_fnc_buildSet" in expr:
        return {"ok": True, "key": "C77", "pos": [17500, 15200], "dir": 75, "objects": 9, "actors": ["N80", "N81"], "group": "P82",
                "shifted": 23, "dropped": [], "scattered": 5}
    if "AIZ8_fnc_spawnUnits" in expr:
        return {"ok": True, "group": "P50", "units": 2, "pos": [16000, 17000]}
    if "apply" in expr and "AIZ10_fnc_grp" in expr:
        return ["N51", "N52"]
    if "AIZ8_fnc_rename" in expr:
        nm = re.findall(r'"([^"]+)"', expr)[1]
        return {"ok": True, "npc": "N51", "name": nm}
    return t12.handler_v12(expr)


class H13(t12.H12):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v13


def ok(out):
    return t12.ok(out)


class FakeBridge:
    def __init__(self, answers=None):
        self.seen, self.answers = [], answers or {}

    def query(self, expr, timeout=5):
        self.seen.append(expr)
        for k, v in self.answers.items():
            if k in expr:
                return v
        return None


class FakeState:
    def __init__(self, players, base=(15170, 17350), places=()):
        self._players, self.base, self.places = players, list(base), list(places)
        import threading
        self._lock = threading.RLock()
        self.state = {}

    def players(self):
        return self._players

    def ensure_places(self):
        return None

    def ready(self):
        return True

    def objectives(self):
        return [{"id": "OBJ1", "state": "active"}]


class FakeMem:
    def __init__(self, op=None):
        self.operation = op
        self.beats = []

    def beat(self, *a):
        self.beats.append(a)


# ===================================================================== quick requests
class TestQuick(unittest.TestCase):
    def make(self, op=True, pos=(17000, 15000)):
        said = []
        ctx = {"state": FakeState([{"name": "mahdi", "pos": list(pos), "alive": True, "side": "WEST"}]),
               "memory": FakeMem({"name": "Op Ember", "area": "Telos", "started": time.time()} if op else None)}
        sc = Q.Shortcut13(ctx, {"admins": []}, log=lambda *a: None)
        sc.radio = lambda who, msg: said.append(msg)
        calls = []
        sc.execute = lambda who, req: (calls.append(req.kind) or True, "OK", "V5")
        return sc, said, calls

    def test_armed_little_bird(self):
        r = Q.parse13("can I get an attack little bird")
        self.assertEqual((r.kind, r.args["model"], r.args.get("armed")), ("vehicle", "AH-9 Pawnee", True))
        self.assertEqual(Q.parse13("give us a heli with rockets please").args["model"], "AH-9 Pawnee")
        self.assertEqual(Q.parse13("can you take us to the objective").args["dest"], "objective")

    def test_before_the_op_as_before(self):
        sc, said, calls = self.make(op=False)
        self.assertTrue(sc.handle("mahdi", "can I get a car please"))
        self.assertEqual(calls, ["vehicle"])

    def test_at_base_during_op_as_before(self):
        sc, said, calls = self.make(op=True, pos=(15200, 17400))
        self.assertTrue(sc.handle("mahdi", "can I get a car please"))
        self.assertEqual(calls, ["vehicle"])

    def test_no_new_vehicle_mid_op(self):
        sc, said, calls = self.make()
        self.assertTrue(sc.handle("mahdi", "can I get a car please"))
        self.assertEqual(calls, [])
        self.assertIn("Negative", said[-1])
        self.assertTrue(sc.handle("mahdi", "send us two soldiers to join me"))
        self.assertEqual(calls, [])

    def test_transport_mid_op_goes_to_the_director(self):
        sc, said, calls = self.make()
        self.assertFalse(sc.handle("mahdi", "can you pick us up and take us to Kavala"))
        self.assertEqual(calls, [])

    def test_ammo_is_a_delayed_drop_and_limited(self):
        sc, said, calls = self.make()
        sc.q["drop_delay_s"] = [0.05, 0.05]
        self.assertTrue(sc.handle("mahdi", "we need ammo resupply"))
        self.assertIn("Supply drop", said[-1])
        time.sleep(0.3)
        self.assertEqual(calls, ["resupply"])
        self.assertTrue(sc.handle("mahdi", "we need ammo resupply"))
        self.assertIn("Negative", said[-1])
        self.assertEqual(calls, ["resupply"])

    def test_admin_skips(self):
        sc, said, calls = self.make()
        sc.cfg["admins"] = ["mahdi"]
        self.assertTrue(sc.handle("mahdi", "can I get a car please"))
        self.assertEqual(calls, ["vehicle"])


# ===================================================================== truth + promises
class FakeReg:
    def __init__(self, rows=(), chars=(), lookup=()):
        import sqlite3
        import threading
        self._lock = threading.Lock()
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.executescript("CREATE TABLE entities (key TEXT, name TEXT, description TEXT, purpose TEXT, kind TEXT, state TEXT, alive INT);"
                               "CREATE TABLE characters (key TEXT, name TEXT, role TEXT, persona TEXT);")
        for r in rows:
            self.con.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?)", r)
        for c in chars:
            self.con.execute("INSERT INTO characters VALUES (?,?,?,?)", c)
        self._lookup = list(lookup)

    def lookup(self, text, limit=4):
        return [h for h in self._lookup if text.lower() in str(h.get("name", "")).lower()]


class TestTruth(unittest.TestCase):
    def gate(self, reg=None, enemies=()):
        world = rt.WorldState()
        world.transports = {}
        sits = {"mahdi": dict(SIT, enemies=list(enemies))}
        return T13.TruthGate13({"eyes": t12.FakeEyes(sits), "state": world, "registry": reg}, {"features": {}})

    def test_negated_lines_pass(self):
        g = self.gate()
        self.assertIsNone(g.check("hq", "Nothing hostile is inbound on you, you're clear.", "mahdi"))
        self.assertIsNone(g.check("hq", "No enemies near you right now.", "mahdi"))
        self.assertIsNotNone(g.check("hq", "Enemy movement behind you!", "mahdi"))

    def test_dead_claims_only_for_people(self):
        reg = FakeReg(lookup=[{"_type": "entity", "kind": "ambience", "key": "C14", "name": "camp", "state": "alive", "alive": None}])
        self.assertIsNone(self.gate(reg).check("hq", "The camp crew's down. Good work.", "mahdi"))
        reg2 = FakeReg(lookup=[{"_type": "entity", "kind": "squad", "key": "P6", "name": "Bravo patrol", "state": "alive", "alive": 3}])
        self.assertIsNotNone(self.gate(reg2).check("hq", "Bravo is down.", "mahdi"))

    def test_promises(self):
        pg = T13.PromiseGuard({"registry": FakeReg(rows=[("P3", "sentries", "guards at the camp", "", "squad", "alive", 2)])}, {"features": {}})
        self.assertIsNotNone(pg.check("Two captives are held at the camp."))
        self.assertIsNone(pg.check("If there are captives, bring them out."))
        self.assertIsNone(pg.check("No sign of captives anywhere."))
        self.assertIsNotNone(pg.check("The mortar pit will wake up when you move."))
        pg2 = T13.PromiseGuard({"registry": FakeReg(chars=[("N52", "Dimitris", "hostage", "a farmer")])}, {"features": {}})
        self.assertIsNone(pg2.check("The hostage is in the back room."))

    def test_promise_check_in_tools(self):
        h = H13()
        try:
            h.ctx["promises"] = T13.PromiseGuard({"registry": FakeReg()}, {"features": {}})
            out = h.tools.run("tell_comms", {"note": "Two captives are held at the camp."}, "director")
            self.assertTrue(out.startswith("REFUSED by the promise check"), out)
            out = h.tools.run("tell_comms", {"note": "The players are moving north."}, "director")
            self.assertTrue(ok(out), out)
        finally:
            h.close()


# ===================================================================== verifier
class TestVerifier13(unittest.TestCase):
    def test_min_zero_means_cleared(self):
        crit, errs = V.normalise([{"type": "group_alive", "group": "P6", "min": 0}], lambda x: [0, 0])
        self.assertEqual(crit[0]["type"], "group_cleared")
        world = rt.WorldState()
        world.transports, world.supports = {}, {}
        world.objectives = lambda: []
        r = V.evaluate({"criteria": crit}, {"items": {"P6": {"exists": True, "alive": 0}}}, world)
        self.assertTrue(r["passed"])
        self.assertIsNone(r["fatal"])

    def test_ride_checked_against_its_dropoff(self):
        crit, errs = V.normalise([{"type": "transport_stage", "transport": "TR1", "stage": "complete", "location": "OBJ"}],
                                 lambda x: [20000, 20000], known={"transport": {"TR1"}})
        world = rt.WorldState()
        world.transports = {"TR1": {"stage": "complete", "reached": ["complete"], "drop_pos": [15170, 17350]}}
        world.supports = {}
        world.objectives = lambda: []
        r = V.evaluate({"criteria": crit}, {"items": {}}, world)
        self.assertFalse(r["passed"])
        self.assertIn("dropoff", r["results"][0]["detail"])


# ===================================================================== chat text-only replies
class TestUnsent(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(z.unsent_reply({"text": "You're facing south, toward the airfield.", "spoke": False, "used": ["sitrep"]}),
                         "You're facing south, toward the airfield.")
        self.assertEqual(z.unsent_reply({"text": "Let me check his sitrep first.", "spoke": False, "used": []}), "")
        self.assertEqual(z.unsent_reply({"text": "Copy that.", "spoke": True, "used": ["radio"]}), "")
        self.assertEqual(z.unsent_reply({"text": "Copy that.", "spoke": False, "used": ["hold"]}), "")
        self.assertEqual(z.unsent_reply(None), "")


# ===================================================================== commander
class TestCommander13(unittest.TestCase):
    def test_cover_instead_of_plain_fight(self):
        g = {"group": "P6", "alive": 8, "size0": 8, "knows": True, "seenAgo": 5, "dist": 200, "hidden": False}
        play, _, why = C13.choose13(g, {}, rnd=lambda: 0.99, difficulty=0.6)
        self.assertEqual(play, "take_cover")
        small = dict(g, alive=3)
        play, _, _ = C13.choose13(small, {}, rnd=lambda: 0.1, difficulty=0.9)
        self.assertNotEqual(play, "bound")
        busy = dict(g, play="take_cover")
        play, _, _ = C13.choose13(busy, {}, rnd=lambda: 0.1, difficulty=0.9)
        self.assertIn(play, ("flank", "bound"))


# ===================================================================== plans
class TestPlan13(unittest.TestCase):
    def test_towns_and_travel_twist(self):
        plan = {"name": "Op", "type": "rescue", "briefing": "go", "towns": [{"town": "Telos", "level": "low", "mood": "fearful", "police": False},
                                                                             {"town": "Kore", "level": "loud"}],
                "phases": [{"name": "Infil", "trigger": "start", "elements": [
                    {"type": "radio", "message": "move out"},
                    {"type": "twist", "card": "ambush_ahead", "on": "travel"}]}]}
        out, warns = O13.validate_plan13(plan, lambda *a, **k: [16000, 17000])
        self.assertEqual(out["towns"][0], {"town": "Telos", "level": "low", "mood": "fearful", "police": False, "market": None, "cars": None})
        self.assertEqual(out["towns"][1]["level"], "normal")
        tw = [e for e in out["phases"][0]["elements"] if e["type"] == "twist"]
        self.assertEqual(tw[0].get("on"), "travel")

    def test_runner_queues_travel_twists(self):
        class Deck:
            def __init__(self):
                self.q = []

            def queue(self, c):
                self.q.append(c)
        d = Deck()
        r = O13.PhaseRunner13.__new__(O13.PhaseRunner13)
        r.deck = d
        ph = {"name": "Infil", "elements": [{"type": "twist", "card": "livestock", "on": "travel"}]}
        import zeus12.ops as o12
        orig = o12.PhaseRunner12.deploy
        o12.PhaseRunner12.deploy = lambda self, ph: ["ok"]
        try:
            res = O13.PhaseRunner13.deploy(r, ph)
        finally:
            o12.PhaseRunner12.deploy = orig
        self.assertEqual(d.q, ["livestock"])
        self.assertTrue(any("waits" in x for x in res))


# ===================================================================== travel twists
class TestTravel(unittest.TestCase):
    def view(self, driving=True):
        return {"sits": [SIT], "op": {"started": time.time() - 3600}, "far": [SIT], "flying": [], "driving": [SIT] if driving else [],
                "contact": [], "hurt": [], "air_transport": [], "op_age_min": 60}

    def test_one_twist_per_trip(self):
        d = TwistDeck13({"memory": None, "state": None}, {"twists": {"level": "normal"}})
        d.rng = lambda: 0.0
        d.last_t = time.time() - 3600
        t0 = time.time()
        self.assertFalse(d.travel_due(self.view(), now=t0))           # the trip just started
        self.assertTrue(d.travel_due(self.view(), now=t0 + 60))
        d.trip["twisted"] = True
        self.assertFalse(d.travel_due(self.view(), now=t0 + 80))
        self.assertFalse(d.travel_due(self.view(driving=False), now=t0 + 300))
        self.assertTrue(d.trip["kind"] == "")
        d.last_t = t0
        self.assertFalse(d.travel_due(self.view(), now=t0 + 400))    # new trip, too soon after the last twist

    def test_cards_for_the_kind(self):
        d = TwistDeck13({"memory": None, "state": None}, {"twists": {"level": "normal", "flat_tire": False}})
        d.trip["kind"] = "car"
        for _ in range(20):
            self.assertIn(d.pick_travel({}), [c for c in O13.TRAVEL_CARDS if c != "flat_tire"])
        d.queue("livestock")
        self.assertEqual(d.pick_travel({}), "livestock")

    def test_checkpoint_ahead_uses_the_road(self):
        calls = []

        class T:
            bridge = FakeBridge({"AIZ13_fnc_aheadRoad": {"ok": True, "pos": [16500, 17100], "dir": 80, "dist": 900, "visible": False}})

            def run(self, name, args, who):
                calls.append((name, args))
                return "checkpoint C9 built at [16500, 17100]"
        d = TwistDeck13({"memory": None, "state": None, "tools": T()}, {"twists": {}})
        d.trip["kind"] = "car"
        ok_, text, line = d.play("checkpoint_ahead", self.view())
        self.assertTrue(ok_)
        self.assertEqual(calls[0][0], "build_set")
        self.assertEqual(calls[0][1]["at"], [16500, 17100])


# ===================================================================== town life
class TestLife(unittest.TestCase):
    def test_set_and_brief(self):
        b = FakeBridge({"AIZ13_fnc_lifeStatus": [["T_Telos", "low", "fearful", "active", 4, 1, 2, 300]],
                        "AIZ13_fnc_life": {"ok": True, "id": "T_Telos", "state": "dormant"}})
        st = FakeState([{"name": "mahdi", "pos": [16000, 17000]}], places=[["Telos", "NameVillage", [16100, 17000]],
                                                                          ["Kore", "NameVillage", [19000, 19000]]])
        life = L.TownLife({"bridge": b, "state": st}, {"life": {"default_level": "low"}})
        out = life.set("Telos", "low", "fearful")
        self.assertIn("Telos: low, fearful; police no, market no", out)
        q = [e for e in b.seen if "AIZ13_fnc_life" in e][-1]
        self.assertIn('"T_Telos"', q)
        self.assertIn('["car_access", "locked"]', q)
        self.assertIn("2 CIVILIANS KILLED", life.brief())
        self.assertTrue(life.set("Nowhere", "low").startswith("NOT_FOUND"))

    def test_operation_defaults_and_auto(self):
        b = FakeBridge({"AIZ13_fnc_life": {"ok": True}})
        st = FakeState([{"name": "mahdi", "pos": [16000, 17000]}], places=[["Telos", "NameVillage", [16100, 17000]],
                                                                          ["Kore", "NameVillage", [30000, 30000]]])
        life = L.TownLife({"bridge": b, "state": st}, {"life": {"default_level": "low"}})
        life.for_operation({"type": "rescue"}, "Telos")
        self.assertEqual((life.towns["Telos"]["level"], life.towns["Telos"]["mood"]), ("low", "fearful"))
        life.tick()
        self.assertNotIn("Kore", life.towns)                       # too far from every player


# ===================================================================== V013 tools
class TestTools13(unittest.TestCase):
    def setUp(self):
        SENT.clear()
        self.h = H13()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_build_set_on_clear_ground_with_scatter(self):
        out = self.t.run("build_set", {"set": "camp", "at": "Telos", "side": "east"}, "director")
        self.assertIn("C77 built", out)
        self.assertIn("moved 23 m to clear ground", out)
        self.assertIn("5 props scattered", out)
        bs = [e for e in SENT if "AIZ12_fnc_buildSet" in e][-1]
        self.assertRegex(bs, r'"open", \["camp", \d+\]\] call AIZ12_fnc_buildSet')

    def test_road_set_keeps_the_road(self):
        self.t.run("build_set", {"set": "checkpoint", "at": "Telos", "side": "east", "scatter": 0}, "director")
        bs = [e for e in SENT if "AIZ12_fnc_buildSet" in e][-1]
        self.assertIn('"road", []] call AIZ12_fnc_buildSet', bs)

    def test_plain_units_are_not_a_mortar_pit(self):
        out = self.t.run("place_units", {"side": "east", "composition": "sentries", "location": "Telos", "posture": "defend",
                                         "description": "mortar pit crew", "reason": "flank support"}, "officer:T2")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn("build_set mortar_pit", out)

    def test_hostages_only_through_hostage_situation(self):
        out = self.t.run("spawn_units", {"what": "C_man_1", "side": "independent", "location": "Telos", "description": "a hostage at the roadblock"},
                         "director")
        self.assertTrue(out.startswith("REFUSED"), out)

    def test_civilian_spawn_becomes_civilians_with_names(self):
        out = self.t.run("spawn_units", {"what": "farmer", "side": "civilian", "count": 1, "location": "Telos", "names": ["Dimitris"],
                                         "description": "a farmer"}, "director")
        self.assertTrue(ok(out), out)
        pg = [e for e in SENT if "AIZ5_fnc_placeGroup" in e][-1]
        self.assertIn("Dimitris", pg)

    def test_one_story_person(self):
        if self.t.reg is None:
            self.skipTest("no registry in the harness")
        self.t.reg.add_character("N52", "Dimitris", "hostage", "farmer", "")
        out = self.t.run("place_units", {"composition": "civilians", "count": 1, "location": "Telos", "names": ["Dimitris"], "reason": "story"}, "director")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn("N52", out)

    def test_lookup_shows_vehicle_state(self):
        r = self.t._q("[[\"V7\",\"V8\"]] call AIZ13_fnc_vehState")
        self.assertEqual(r[0][0], "V7")
        orig = z.ToolsBase.t_lookup
        z.ToolsBase.t_lookup = lambda self, a, who: "vehicle Ifrit [V7]: alive; vehicle Ifrit [V8]: alive"
        try:
            out = self.t.run("lookup", {"text": "Ifrit"}, "chat:hq")
        finally:
            z.ToolsBase.t_lookup = orig
        self.assertIn("CAN'T MOVE (disabled)", out)
        self.assertIn("WEAPONS OUT", out)
        self.assertIn("crew got out", out)

    def test_god_mode_repeats(self):
        a = {"target": "amsid", "mode": "lightning"}
        self.t._tl13.agent = "operator"
        self.assertIsNone(self.t._dup("smite", a))
        self.t._dup_done(True)
        self.assertIsNone(self.t._dup("smite", a))                     # "10 lightning bolts" = 10, not 1
        self.t._tl13.agent = "director"
        self.assertIsNone(self.t._dup("smite", a))
        self.t._dup_done(True)
        self.assertTrue(str(self.t._dup("smite", a)).startswith("REFUSED"))
        self.t._tl13.agent = None

    def test_scatter_and_town_life_tools(self):
        out = self.t.run("scatter_props", {"near": "Telos", "theme": "camp", "count": 4}, "director")
        self.assertIn("scattered 5 camp props", out)
        self.assertIn("INVALID", self.t.run("town_life", {"town": "Telos", "level": "low"}, "director"))
        self.h.ctx["life"] = L.TownLife({"bridge": FakeBridge({"AIZ13_fnc_life": {"ok": True}}),
                                         "state": FakeState([], places=[["Telos", "NameVillage", [16100, 17000]]])}, {})
        self.assertIn("Telos: low", self.t.run("town_life", {"town": "Telos", "level": "low"}, "director"))

    def test_code_voice_without_speaker_skipped(self):
        self.assertTrue(self.t.run("npc_say", {"message": "On it. Stay down."}, "pilot").startswith("skipped"))


# ===================================================================== wiring + config
class TestWiring13(unittest.TestCase):
    def test_tools_roles_config(self):
        for n in ("town_life", "scatter_props"):
            self.assertIn(n, z.T)
            self.assertTrue(hasattr(z.Tools, "t_" + n))
        self.assertIn("civilian", z.T["spawn_units"]["input_schema"]["properties"]["side"]["enum"])
        self.assertIn("V013", z.DIRECTOR_SYS)
        z.DIRECTOR_SYS.format(persona="x")                      # braces escaped
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertEqual(cfg["placement"]["hq_exclusion_m"], 600)
        self.assertEqual(cfg["start_bat"], "no_legacy_start.bat")
        for k in ("quick", "life"):
            self.assertIn(k, cfg)
        self.assertTrue(cfg["features"]["promise_guard"])
        self.assertEqual(z.VERSION, "V020")
        for s in S.sets().values():
            self.assertIn(s["scatter"][0], ("military", "camp", "civil", "farm", "junk"))


# ===================================================================== mission files
@unittest.skipIf(MISSION is None, "mission folder not found")
class TestMission13(unittest.TestCase):
    def read(self, f):
        return (MISSION / f).read_text(encoding="utf-8")

    def test_files_loaded(self):
        self.assertIn('[] execVM "aizeus13_init.sqf";', self.read("init.sqf"))
        init = self.read("aizeus13_init.sqf")
        self.assertIn("aizeus13.sqf", init)
        self.assertIn("aizeus13_life.sqf", init)

    def test_functions_present(self):
        a = self.read("aizeus13.sqf")
        for fn in ("AIZ13_fnc_clearSpot", "AIZ13_fnc_scatter", "AIZ13_fnc_aheadRoad", "AIZ13_fnc_vehState", "AIZ13_fnc_takeCover",
                   "AIZ13_fnc_strandedCar", "AIZ13_fnc_herd", "AIZ13_fnc_wreck", "AIZ13_fnc_flatTire", "AIZ13_fnc_coverPoint"):
            self.assertIn(fn + " = {", a)
        self.assertIn("AIZ12_fnc_buildSet = {", a)                    # the clear-ground wrapper replaces the V012 one
        self.assertIn("AIZ8_fnc_teleport = {", a)
        self.assertIn("AIZ7_fnc_nearbyHelp = {", a)
        life = self.read("aizeus13_life.sqf")
        for fn in ("AIZ13_fnc_life", "AIZ13_fnc_lifeSpawn", "AIZ13_fnc_lifeDespawn", "AIZ13_fnc_lifeStatus", "AIZ13_fnc_lifePanic"):
            self.assertIn(fn + " = {", life)

    def test_precedence_traps(self):
        a = self.read("aizeus13.sqf")
        self.assertNotRegex(a, r"forEach \[[^\]]*\] select")          # forEach [..] select {..} = (forEach ..) select ..

    def test_balanced(self):
        for f in ("aizeus13.sqf", "aizeus13_life.sqf", "aizeus13_init.sqf", "init.sqf"):
            code = re.sub(r'"(?:[^"]|"")*"', '""', rt.strip_sqf_comments(self.read(f)))
            stack, pairs = [], {")": "(", "]": "[", "}": "{"}
            for i, ch in enumerate(code):
                if ch in "([{":
                    stack.append(ch)
                elif ch in ")]}":
                    self.assertTrue(stack and stack[-1] == pairs[ch], f"{f}: unbalanced {ch} near {code[max(0, i - 60):i + 10]!r}")
                    stack.pop()
            self.assertEqual(stack, [], f)


if __name__ == "__main__":
    unittest.main()
