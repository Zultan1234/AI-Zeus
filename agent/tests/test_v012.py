"""V012 tests (no Arma, no API): eyes (sitrep, journal, truth gate, ambient gate), puppet controller tool, names at spawn,
HQ exclusion and AA relocation, helicopter helipads, one transport per pickup, intel on tables, sets with people,
poses, commander rules, structured operations + content check, twist deck, clean memory + dropped topics, mission
check - and static checks on the V012 mission files (the two V011 script errors, the legacy importer, the new files)."""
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
from zeus12 import commander as C  # noqa: E402
from zeus12 import eyes as E  # noqa: E402
from zeus12 import ops as O  # noqa: E402
from zeus12 import sets as S  # noqa: E402
from zeus12.memory12 import Memory12, TopicGuard  # noqa: E402
from zeus12.twists import TwistDeck  # noqa: E402
import test_v011 as t11  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
SENT = []


def _mission_dir():
    for p in (ROOT.parent / "AI_ZEUS_TEST_ALTIS_V021.Altis", ROOT.parent / "mission"):
        if (p / "aizeus12.sqf").exists():
            return p
    try:
        cfg = json.loads((ROOT / "config.json").read_text())
        p = Path(cfg["mission_dir"])
        if (p / "aizeus12.sqf").exists():
            return p
    except Exception:  # noqa: BLE001
        pass
    return None


MISSION = _mission_dir()

SIT = {"ok": True, "player": "mahdi", "pos": [15190, 17340], "where": "in Telos", "ground": "built-up", "indoors": False, "building": "",
       "vehicle": "", "role": "on foot", "stance": "stand", "activity": "standing still", "facing": "east", "looksAt": "open ground / sky",
       "health": "unhurt", "ammo": "plenty", "enemies": [], "enemiesSeeHim": 0,
       "vehicles": [{"key": "V3", "name": "HEMTT", "dist": 12, "status": "empty, parked", "landed": True}], "recent": []}


def handler_v12(expr):
    SENT.append(expr)
    if "AIZ12_fnc_placeFor" in expr:
        kind = re.search(r'\["(\w+)"', expr).group(1)
        r = {"ok": True, "kind": kind, "pos": [17500, 15200], "dir": 75, "report": f"{kind} spot 2400 m from HQ, out of the players' sight"}
        if kind == "lz":
            r.update(pos=[15200, 17300], helipad=False, report="open flat ground")
        if kind == "intel":
            r.update(table="T88", inside=True)
        return r
    if "AIZ12_fnc_buildSet" in expr:
        return {"ok": True, "key": "C77", "pos": [17500, 15200], "dir": 75, "objects": 9, "actors": ["N80", "N81"], "group": "P82"}
    if "AIZ12_fnc_puppetStatus" in expr:
        return {"ok": True, "state": "lead", "moved": 4, "speed": 3, "dist": 40, "inVehicle": ""}
    if "AIZ12_fnc_puppet" in expr:
        st = re.findall(r'"(\w+)"', expr)[1]
        return {"ok": True, "npc": "N35", "name": "Yannis", "state": st, "player": "mahdi", "vehicle": ""}
    if "AIZ12_fnc_pose" in expr:
        return {"ok": True, "units": 2, "style": "guard"}
    if "AIZ12_fnc_play" in expr:
        return {"ok": True, "group": "P41", "play": re.findall(r'"(\w+)"', expr)[1], "units": 4}
    if "AIZ12_fnc_sitreps" in expr:
        return {"ok": True, "players": [SIT]}
    if "AIZ12_fnc_sitrep" in expr:
        return SIT
    if "AIZ12_fnc_scanArea" in expr:
        return {"ok": True, "hq": [15170, 17350], "helipads": [[[15300, 17400], 0, True]], "airfields": [], "roads": [[[15400, 17300], 90, "ROAD"]],
                "hills": [], "open": [], "buildings": {"house": 12}, "military": [], "tables": []}
    if "AIZ9_fnc_intel" in expr:
        return {"ok": True, "key": "K90", "pos": [16100, 17200], "where": "on a table indoors"}
    if "AIZ5_fnc_placeGroup" in expr:
        names = re.search(r',\s*(\[[^\[\]]*\])\]\s*call AIZ5_fnc_placeGroup', expr)
        got = json.loads(names.group(1)) if names else []
        nm = got[0] if got and isinstance(got[0], str) else "Petros"
        return {"ok": True, "group": "P36", "units": 1, "skippedVisible": 0, "npcs": [["N35", nm]], "pos": [16201, 17010]}
    return t11.handler_v11(expr)


class H12(t11.H11):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v12
        self.ctx["journal"] = E.Journal()
        self.ctx["topics"] = TopicGuard()
        self.ctx["puppets"] = {}
        self.cfg.setdefault("puppet", {})["confirm_s"] = 0
        self.world.base = [15170, 17350]
        self.world.ensure_base = lambda: [15170, 17350]


def ok(out):
    return not str(out).startswith(("REFUSED", "INVALID", "FAILED", "NOT", "UNKNOWN", "NO_", "tool error"))


# ===================================================================== eyes
class FakeEyes:
    def __init__(self, sits):
        self.sits = sits

    def get(self, name=None, max_age=12):
        return dict(self.sits) if name is None else self.sits.get(name, {})


class TestEyes(unittest.TestCase):
    def gate(self, sits, transports=None):
        world = rt.WorldState()
        world.transports = transports or {}
        return E.TruthGate({"eyes": FakeEyes(sits), "state": world}, {"features": {}})

    def test_no_invented_enemies(self):
        g = self.gate({"mahdi": SIT})
        self.assertIsNotNone(g.check("zeus", "hostile behind u and one on ur right", "mahdi"))
        self.assertIsNotNone(g.check("ambient", "Something shifts in the brush behind you right", "mahdi"))
        self.assertIsNone(g.check("zeus", "nice shot bro", "mahdi"))
        near = dict(SIT, enemies=[{"dist": 120, "dir": "east", "known": False, "heSees": False, "seesHim": False}])
        self.assertIsNone(self.gate({"mahdi": near}).check("hq", "Enemies close, right of you.", "mahdi"))

    def test_hovering_helicopter_is_not_wheels_down(self):
        g = self.gate({"mahdi": SIT}, {"TR1": {"air": True, "stage": "at_pickup", "note": "NOT on the ground yet", "name": "UH-80 Ghost Hawk"}})
        self.assertIsNotNone(g.check("hq", "Ghost Hawk is wheels down at the LZ now", "mahdi"))
        g2 = self.gate({"mahdi": SIT}, {"TR1": {"air": True, "stage": "at_pickup", "note": "on the ground", "name": "UH-80"}})
        self.assertIsNone(g2.check("hq", "Ghost Hawk is wheels down at the LZ now", "mahdi"))

    def test_ambient_gate(self):
        now = time.time()
        self.assertEqual(E.ambient_gate(SIT, 0, now), "mood")
        close = dict(SIT, enemies=[{"dist": 90, "dir": "west", "known": False, "heSees": False}])
        self.assertEqual(E.ambient_gate(close, 0, now), "danger:west")
        self.assertEqual(E.ambient_gate(close, now - 60, now), "none")          # 10-minute gap
        fight = dict(SIT, enemies=[{"dist": 200, "dir": "west", "known": True}])
        self.assertEqual(E.ambient_gate(fight, 0, now), "none")

    def test_sitrep_text_says_parked_not_enemy(self):
        t = E.render_sitrep(SIT)
        self.assertIn("empty, parked", t)
        self.assertIn("no enemies within 800 m", t)
        v = E.player_view(SIT)
        self.assertEqual(v["enemies_he_knows"], "none")

    def test_journal(self):
        j = E.Journal()
        j.add("mahdi killed Qasim Adel with MX 6.5 mm, 85 m, headshot, he never saw it coming", "kill", "mahdi")
        self.assertIn("headshot", j.render(60))
        self.assertEqual(len(j.recent(60, player="mahdi")), 1)


# ===================================================================== tools
class TestTools12(unittest.TestCase):
    def setUp(self):
        SENT.clear()
        self.h = H12()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_names_reach_the_mission(self):
        out = self.t.run("place_units", {"composition": "civilians", "count": 1, "location": "Telos", "names": ["Yannis"],
                                         "posture": "wander", "reason": "story"}, "director")
        self.assertIn("N35=Yannis", out)
        pg = [e for e in SENT if "AIZ5_fnc_placeGroup" in e][-1]
        self.assertIn('["Yannis"]', pg)

    def test_named_from_description(self):
        out = self.t.run("place_units", {"composition": "civilians", "count": 1, "location": "Telos",
                                         "description": "An old Greek villager named Yannis who thanks the players", "reason": "story"}, "director")
        self.assertIn("Yannis", out)

    def test_hostiles_not_next_to_hq(self):
        out = self.t.run("place_units", {"side": "east", "composition": "fireteam", "location": "HQ", "reason": "x"}, "director")
        self.assertTrue(out.startswith("REFUSED"), out)
        out2 = self.t.run("place_units", {"side": "east", "composition": "fireteam", "location": "HQ", "reason": "attack on the base"}, "director")
        self.assertFalse(out2.startswith("REFUSED: fireteam would be"), out2)

    def test_aa_team_moved_to_a_ridge(self):
        out = self.t.run("spawn_units", {"what": "O_Soldier_AA_F", "count": 2, "location": "HQ", "side": "east", "reason": "AA hits the heli"}, "director")
        self.assertIn("moved to a ridge", out)

    def test_puppet_confirms_movement(self):
        out = self.t.run("puppet", {"npc": "N35", "state": "lead", "to": "[16239, 17030]", "player": "mahdi"}, "chat:npc")
        self.assertTrue(out.startswith("MOVING"), out)
        self.assertTrue(self.h.ctx["puppets"]["N35"]["moving"])

    def test_npc_cannot_promise_without_moving(self):
        out = self.t.run("npc_say", {"npc": "N50", "message": "Endaxi, I'll walk ahead of you, keep your rifle down", "player": "mahdi"}, "chat:npc")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.t.run("puppet", {"npc": "N50", "state": "lead", "to": "[16239, 17030]", "player": "mahdi"}, "chat:npc")
        self.h.ctx["puppets"]["N50"] = {"state": "lead", "t": time.time(), "moving": True}
        out2 = self.t.run("npc_say", {"npc": "N50", "message": "I'll walk ahead of you", "player": "mahdi"}, "chat:npc")
        self.assertFalse(out2.startswith("REFUSED"), out2)

    def test_one_transport_per_pickup(self):
        with self.h.world._lock:
            self.h.world.transports["TR1"] = {"vehicle": "V55", "name": "UH-80", "stage": "at_pickup", "passengers": ["mahdi"], "air": True}
        out = self.t.run("transport", {"passengers": ["mahdi"], "pickup": "player:mahdi", "dropoff": "HQ", "vehicle": "spawn_helicopter",
                                       "reason": "x"}, "officer:T6")
        self.assertTrue(out.startswith("REFUSED"), out)
        out2 = self.t.run("move_vehicle", {"vehicle": "V55", "to": "helipad", "player": "mahdi", "reason": "land it"}, "consult:1")
        self.assertTrue(out2.startswith("REFUSED"), out2)

    def test_heli_for_players_gets_a_helipad(self):
        out = self.t.run("spawn_vehicle", {"what": "AH-6M", "location": "player:mahdi", "crew": "none"}, "director")
        self.assertTrue(any("AIZ12_fnc_buildSet" in e and "field_helipad" in e for e in SENT), out)

    def test_build_set_checkpoint(self):
        out = self.t.run("build_set", {"set": "checkpoint", "at": "Telos", "side": "east"}, "director")
        self.assertIn("C77 built", out)
        bs = [e for e in SENT if "AIZ12_fnc_buildSet" in e][-1]
        self.assertIn("Land_BarGate_F", bs)
        self.assertIn('"actor"', bs)
        self.assertIn('"manned"', bs)

    def test_intel_on_a_table(self):
        out = self.t.run("place_intel", {"location": "Telos", "text": "a map of the cache", "item": "map"}, "director")
        self.assertIn("table", out)
        it = [e for e in SENT if "AIZ9_fnc_intel" in e][-1]
        self.assertIn('["table", "T88"]', it)

    def test_pose_and_play(self):
        self.assertIn("posed", self.t.run("pose", {"target": "P41", "styles": ["guard", "sit_chair"]}, "director"))
        self.assertTrue(self.t.run("pose", {"target": "P41", "style": "moonwalk"}, "director").startswith("INVALID"))
        self.assertIn("flank", self.t.run("group_play", {"group": "P41", "play": "flank", "reason": "x"}, "director"))

    def test_place_for_registers_a_site(self):
        out = self.t.run("place_for", {"kind": "aa", "near": "Telos"}, "director")
        self.assertRegex(out, r"^site:S\d+ \[17500, 15200\]")

    def test_lookup_misses_become_dropped_topics(self):
        for _ in range(2):
            self.t.run("lookup", {"text": "amir"}, "chat:zeus")
        self.assertIn("amir", self.h.ctx["topics"].dropped())


# ===================================================================== sets, commander, ops, twists, memory
class TestPlanning(unittest.TestCase):
    def test_sets_compose(self):
        items, notes = S.compose("checkpoint", remove=["parked vehicle", "bar gate"])
        labels = [i[4] for i in items]
        self.assertIn("bar gate", labels)                 # core stays
        self.assertNotIn("parked vehicle", labels)
        self.assertTrue(any("core" in n for n in notes))
        self.assertGreaterEqual(S.actors_of(items), 3)
        for k, s in S.sets().items():
            self.assertIn(s["anchor"], ("road", "open", "building", "any"), k)
            for it in s["items"]:
                self.assertEqual(len(it), 7, f"{k}: {it}")
                self.assertIn(it[3], ("static", "sim", "lit", "top", "actor", "manned"), k)
                if it[3] == "actor" and it[6]:
                    self.assertIn(it[6], S.POSES, k)

    def test_commander_rules(self):
        base = {"group": "P1", "alive": 6, "size0": 6, "dist": 300, "knows": True, "seenAgo": 5, "combat": True, "play": "", "hidden": False}
        self.assertIn(C.choose(base, {}, rnd=lambda: 0.1)[0], ("flank", "bound"))
        self.assertIsNone(C.choose(dict(base, inVehicle=True), {}, rnd=lambda: 0.1)[0])
        self.assertEqual(C.choose(dict(base, sniper=True), {}, rnd=lambda: 0.1)[0], "sniper_relocate")
        self.assertEqual(C.choose(dict(base, seenAgo=120), {}, rnd=lambda: 0.1)[0], "hunt")
        self.assertIsNone(C.choose(base, {}, rnd=lambda: 0.1, attacking=2, max_attacking=2)[0])
        self.assertIsNone(C.choose(dict(base, garrison=True), {}, rnd=lambda: 0.1)[0])
        amb = dict(base, knows=False, combat=False, hidden=True, dist=300)
        self.assertEqual(C.choose(amb, {}, rnd=lambda: 0.1)[0], "ambush")

    def test_plan12_keeps_sets_and_twists(self):
        resolve = lambda w, *a: [16200, 17300] if w else None  # noqa: E731
        plan = {"name": "Op", "type": "sabotage", "phases": [
            {"name": "Hit", "trigger": "start", "elements": [
                {"type": "objective", "id": "OBJ1", "name": "AA site", "location": "Telos", "kind": "clear"},
                {"type": "force", "side": "east", "composition": "sentries", "location": "Telos", "posture": "defend"},
                {"type": "set", "set": "aa_site", "location": "Telos"}]},
            {"name": "Alarm", "trigger": "after_objective:OBJ1", "elements": [{"type": "twist", "card": "qrf"}]}]}
        out, warns = O.validate_plan12(plan, resolve, 30)
        self.assertEqual(out["type"], "sabotage")
        self.assertTrue(any(e["type"] == "set" for e in out["phases"][0]["elements"]))
        self.assertTrue(any(e["type"] == "twist" for e in out["phases"][1]["elements"]))
        self.assertEqual(O.set_for("Destroy the AA site"), "aa_site")
        self.assertEqual(O.set_for("Hit the prisoner-transfer checkpoint"), "checkpoint")

    def test_content_check_fills_an_empty_objective(self):
        calls = []

        class T:
            def run(self, name, args, who=""):
                calls.append((name, args))
                return "ok"
        r = O.PhaseRunner12(T(), None, None, lambda *a: None)
        ph = {"name": "P1", "elements": [{"type": "objective", "id": "OBJ1", "name": "CSAT supply cache", "pos": [1000, 1000], "radius": 120}]}
        out = r.content_check(ph)
        self.assertTrue(out)
        self.assertEqual(calls[0][0], "build_set")
        self.assertEqual(calls[0][1]["set"], "supply_cache")
        self.assertEqual(calls[1][0], "place_units")

    def test_twist_deck_timing(self):
        ctx = {"memory": None, "state": None}
        d = TwistDeck(ctx, {"twists": {"level": "normal"}})
        v = {"sits": [SIT], "op": {"started": time.time() - 3600}, "far": [], "flying": [], "driving": [], "contact": [], "hurt": [],
             "air_transport": [], "op_age_min": 60}
        d.last_t = time.time() - 16 * 60
        self.assertTrue(d.due(v))
        d.last_t = time.time() - 5 * 60
        self.assertFalse(d.due(v))
        self.assertFalse(d.fits("aa_on_route", v))
        self.assertTrue(d.fits("aa_on_route", dict(v, flying=[SIT])))
        d.level = "off"
        self.assertFalse(d.due(dict(v, op_age_min=60)))

    def test_memory_starts_clean(self):
        import tempfile
        p = Path(tempfile.mkdtemp()) / "mem.json"
        p.write_text(json.dumps({"notes": [{"t": "22:00", "text": "AMIR crashed two Pawnees at the airfield"}]}))
        m = Memory12(p)
        self.assertEqual(m._data["notes"], [])
        self.assertIn("LAST SESSION", m.summary())
        self.assertIn("AMIR", m.summary())
        m2 = Memory12(p)                                   # the summary survives one more restart
        self.assertIn("AMIR", m2.last_session)

    def test_topic_guard(self):
        tg = TopicGuard()
        tg.miss("amir")
        self.assertEqual(tg.dropped(), [])
        tg.miss("Amir")
        self.assertEqual(tg.dropped(), ["amir"])
        self.assertIn("amir", tg.rule())
        tg.reopen("where is amir?")
        self.assertEqual(tg.dropped(), [])


class TestWiring(unittest.TestCase):
    def test_tools_and_roles(self):
        for n in ("sitrep", "journal", "survey", "place_for", "build_set", "pose", "puppet", "group_play"):
            self.assertIn(n, z.T)
            self.assertTrue(hasattr(z.Tools, "t_" + n), n)
        self.assertIn("puppet", z.ROLE_TOOLS["npc"])
        self.assertIn("names", z.T["place_units"]["input_schema"]["properties"])
        self.assertIn("V012", z.DIRECTOR_SYS)
        self.assertNotIn("Something moves in the", z.ROLE_SYS["ambient"])
        self.assertTrue(issubclass(z.Tools, z.ToolsBase))

    def test_config(self):
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertIn("AI_ZEUS_TEST_ALTIS_V021.Altis", cfg["mission_dir"])
        self.assertEqual(cfg["start_bat"], "no_legacy_start.bat")
        self.assertFalse(cfg["models"]["designer"]["thinking"])
        for f in ("eyes", "truth_gate", "puppet_gate", "commander"):
            self.assertTrue(cfg["features"][f], f)

    def test_mission_check_switches_folder(self):
        import tempfile
        root = Path(tempfile.mkdtemp())
        (root / "AI_ZEUS_TEST_ALTIS_V020.Altis").mkdir()
        (root / "AI_ZEUS_TEST_ALTIS_NORHS_V016.Altis").mkdir()

        class B:
            dir = root / "AI_ZEUS_TEST_ALTIS_NORHS_V016.Altis" / "aizeus5"

        class Ch:
            cfg = {"mission_dir": str(root / "AI_ZEUS_TEST_ALTIS_NORHS_V016.Altis")}
        b, ch = B(), Ch()
        self.assertEqual(z.mission_check("AI_ZEUS_TEST_ALTIS_V020 Altis", b, ch), "switched")
        self.assertEqual(b.dir, root / "AI_ZEUS_TEST_ALTIS_V020.Altis" / "aizeus5")
        self.assertEqual(z.mission_check("AI_ZEUS_TEST_ALTIS_V020 Altis", b, ch), "ok")


# ===================================================================== mission files
@unittest.skipIf(MISSION is None, "V012 mission folder not found")
class TestMission12(unittest.TestCase):
    def read(self, n):
        return (MISSION / n).read_text(encoding="utf-8")

    def test_v011_script_errors_fixed(self):
        s9 = self.read("aizeus9.sqf")
        self.assertIn("private _has = { (_this findIf", s9)
        self.assertNotIn('params ["_list"]; (_list findIf', s9)
        s12 = self.read("aizeus12.sqf")
        self.assertIn("AIZ5_fnc_npcResolve = {", s12)
        self.assertIn("AIZ12_fnc_unit", s12)
        self.assertIn("AIZ8_fnc_rename = {", s12)

    def test_empty_vehicles_are_not_enemies(self):
        s5 = rt.strip_sqf_comments(self.read("aizeus5_core.sqf"))
        self.assertIn("(crew _x) select { alive _x }", s5)
        self.assertIn('["empty",', s5)

    def test_legacy_importers_off(self):
        init = self.read("init.sqf")
        self.assertIn("AIZ12_legacyImport = false;", init)
        self.assertLess(init.index("AIZ12_legacyImport"), init.index('execVM "aizeus_init.sqf"'))
        self.assertIn('execVM "aizeus12_init.sqf"', init)
        self.assertIn('getVariable ["AIZ12_legacyImport", true]', self.read("aizeus_init.sqf"))
        self.assertIn('getVariable ["AIZ12_legacyImport", true]', self.read("aizeus3_core.sqf"))

    def test_v012_files(self):
        init = self.read("aizeus12_init.sqf")
        for f in ("aizeus12.sqf", "aizeus12_eyes.sqf", "aizeus12_cmd.sqf"):
            self.assertIn(f, init)
        s = self.read("aizeus12.sqf") + self.read("aizeus12_eyes.sqf") + self.read("aizeus12_cmd.sqf")
        for fn in ("AIZ12_fnc_puppet", "AIZ12_fnc_puppetStatus", "AIZ12_fnc_pose", "AIZ12_fnc_buildSet", "AIZ12_fnc_sitrep",
                   "AIZ12_fnc_sitreps", "AIZ12_fnc_journal", "AIZ12_fnc_scanArea", "AIZ12_fnc_placeFor", "AIZ12_fnc_play",
                   "AIZ12_fnc_groupsBrief", "AIZ12_fnc_besideBuilding", "AIZ10_fnc_escort", "AIZ9_fnc_civOrder", "AIZ10_fnc_surrender"):
            self.assertIn(fn + " = {", s, fn)
        self.assertIn('if (!isNil "AIZ12_journalOn") exitWith {};', self.read("aizeus8.sqf"))

    def test_names_and_landing(self):
        f5 = self.read("aizeus5_forces.sqf")
        self.assertIn('["_wantNames", []]', f5)
        self.assertIn("isTouchingGround _veh", f5)
        self.assertIn('disableAI "MOVE"', f5)
        self.assertIn('"touchdown"', f5)

    def test_balanced(self):
        for f in ("aizeus12.sqf", "aizeus12_eyes.sqf", "aizeus12_cmd.sqf", "aizeus12_init.sqf", "aizeus5_forces.sqf", "aizeus5_core.sqf",
                  "aizeus_init.sqf", "aizeus3_core.sqf", "init.sqf"):
            code = re.sub(r'"(?:[^"]|"")*"', '""', rt.strip_sqf_comments(self.read(f)))
            stack, pairs = [], {")": "(", "]": "[", "}": "{"}
            for i, ch in enumerate(code):
                if ch in "([{":
                    stack.append(ch)
                elif ch in ")]}":
                    self.assertTrue(stack and stack[-1] == pairs[ch], f"{f}: unbalanced {ch} near {code[max(0, i - 60):i + 10]!r}")
                    stack.pop()
            self.assertEqual(stack, [], f)

    def test_sets_use_existing_side_tokens(self):
        s = self.read("aizeus12.sqf")
        for k, st in S.sets().items():
            for it in st["items"]:
                if it[0].startswith("%"):
                    self.assertIn(f'case "{it[0]}"', s, f"{k}: {it[0]}")


class TestDispatch12(unittest.TestCase):
    def test_kill_line_reaches_the_journal_and_puppet_events(self):
        h = H12()
        try:
            class Chat:
                ctx = h.ctx
                cfg = h.cfg

                def push_voice(self, *a):
                    pass
            chat = Chat()
            asm = rt.Assembler()
            ev = {"seq": 1, "t": 10, "type": "killed", "data": {"key": "", "name": "Qasim Adel", "kind": "man", "by": "mahdi", "byPlayer": True,
                                                              "text": "mahdi killed Qasim Adel with MX 6.5 mm, 85 m, headshot", "pos": [1, 2]}}
            z.dispatch("AIZ5_EVT 1 0 1 " + json.dumps(ev), h.world, h.bridge, asm, None, chat, {})
            self.assertIn("headshot", h.ctx["journal"].render(60))
            self.assertTrue(any("headshot" in e.get("text", "") for e in h.world.events))
            h.ctx["puppets"]["N35"] = {"state": "lead", "t": time.time(), "moving": False}
            ev2 = {"seq": 2, "t": 11, "type": "puppet", "data": {"npc": "N35", "name": "Yannis", "state": "lead", "stage": "arrived"}}
            z.dispatch("AIZ5_EVT 2 0 1 " + json.dumps(ev2), h.world, h.bridge, asm, None, chat, {})
            self.assertTrue(h.ctx["puppets"]["N35"]["moving"])
            tr = {"seq": 3, "t": 12, "type": "transport", "data": {"task": "TR9", "stage": "touchdown", "note": "on the ground"}}
            with h.world._lock:
                h.world.transports["TR9"] = {"stage": "at_pickup", "note": "NOT on the ground yet", "reached": ["at_pickup"], "air": True}
            z.dispatch("AIZ5_EVT 3 0 1 " + json.dumps(tr), h.world, h.bridge, asm, None, chat, {})
            self.assertEqual(h.world.transports["TR9"]["stage"], "at_pickup")
            self.assertEqual(h.world.transports["TR9"]["note"], "on the ground")
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
