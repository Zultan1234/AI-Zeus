"""V011 tests (no Arma, no API): location knowledge (find_spot / move_vehicle / bring my heli), decoration v3 presets,
auto-dressing of created sites, map drawing rules, no exact enemy numbers, Greek civilians on Altis, attach anything,
surrender by talking, V010 playtest fixes, and static checks on the mission files."""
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
from zeus10.shortcut import parse  # noqa: E402
from zeus11 import attach as A  # noqa: E402
from zeus11 import culture, fuzzy, mapdraw  # noqa: E402
from zeus11 import presets as P  # noqa: E402
from zeus11.decor import DecorationOfficer  # noqa: E402
import test_v009 as t9  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
SENT11 = []
MISSION = ROOT.parent / "mission"
if not MISSION.exists():
    MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"

FACTS = {"ok": True, "player": "mahdi", "players": [{"name": "mahdi", "dist": 0}, {"name": "Sami", "dist": 3}],
         "vehicles": [{"key": "V20", "name": "HEMTT Transport", "kind": "truck", "dist": 6, "mass": 9000, "repair": False, "mine": False},
                      {"key": "V21", "name": "Quad Bike", "kind": "car", "dist": 4, "mass": 300, "repair": False, "mine": False}],
         "objects": [{"key": "T5", "name": "Ammo Box", "dist": 3, "mass": 120, "kind": "crate"}]}


def handler_v11(expr):
    SENT11.append(expr)
    if "AIZ11_fnc_spot" in expr:
        kind = re.search(r'\["(\w+)"', expr).group(1)
        if kind == "airstrip":
            return {"ok": False, "code": "NO_SPOT"}
        return {"ok": True, "pos": [15180, 17390], "dir": 90, "kind": kind, "what": f"{kind} spot", "dist": 25, "bearing": 45}
    if "AIZ11_fnc_bringVehicle" in expr:
        return {"ok": True, "key": "V30", "name": "MH-9 Hummingbird", "class": "B_Heli_Light_01_F", "dist": 2400, "mine": True}
    if "AIZ11_fnc_moveTo" in expr:
        return {"ok": True, "moved": "MH-9 Hummingbird", "key": "V30", "pos": [15180, 17390], "from": [12000, 12000]}
    if "AIZ10_fnc_actionCheck" in expr:
        return FACTS
    if "AIZ11_fnc_attachAny" in expr:
        orient = re.findall(r'"(\w+)"', expr)[2]
        return {"ok": True, "object": "Quad Bike", "vehicle": "HEMTT Transport", "mass": 300, "orient": orient, "where": "top"}
    if "AIZ11_fnc_detach" in expr:
        return {"ok": True, "object": "Quad Bike", "vehicle": "HEMTT Transport"}
    if "AIZ11_fnc_mapDraw" in expr:
        return {"ok": True, "drawn": expr.count('"aiz11_')}
    if "AIZ11_fnc_mapClear" in expr or "AIZ11_fnc_mapDelete" in expr:
        return {"ok": True, "removed": 2}
    if "AIZ11_fnc_slotAnims" in expr:
        return {"ok": True, "units": 2}
    if "AIZ11_fnc_surrenderCheck" in expr:
        return {"ok": True, "group": "P9", "alive": 2, "size": 6, "players": 2, "contact": True, "closest": 15}
    return t9.handler_v9(expr)


class H11(t9.H9):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v11
        self.ctx["ambience"] = DecorationOfficer(self.ctx, self.cfg)
        self.ctx["mapdraw"] = mapdraw.MapDrawer(self.ctx, self.cfg)


def mission_file(name):
    p = MISSION / name
    return p.read_text(encoding="utf-8") if p.exists() else None


# ===================================================================== location knowledge
class TestLocation(unittest.TestCase):
    def setUp(self):
        SENT11.clear()
        self.h = H11()

    def tearDown(self):
        self.h.close()

    def test_find_spot_registers_a_site(self):
        out = self.h.tools.run("find_spot", {"kind": "helipad", "player": "mahdi"})
        self.assertRegex(out, r"^site:S\d+ \[15180, 17390\]")
        sid = re.match(r"site:(S\d+)", out).group(1)
        self.assertEqual(self.h.world.resolve(f"site:{sid}"), [15180, 17390])

    def test_move_vehicle_by_kind_word_finds_his_heli_and_puts_it_near_him(self):
        out = self.h.tools.run("move_vehicle", {"vehicle": "my heli", "to": "open", "player": "mahdi", "reason": "player asked"})
        self.assertTrue(out.startswith("MOVED"), out)
        self.assertTrue(any("AIZ11_fnc_bringVehicle" in e and '"heli"' in e for e in SENT11))
        mv = [e for e in SENT11 if "AIZ11_fnc_moveTo" in e][-1]
        self.assertIn('"V30"', mv)
        self.assertIn("[15180, 17390]", mv)

    def test_move_vehicle_needs_a_reference(self):
        h = self.h
        h.world.players = lambda: []
        out = h.tools.run("move_vehicle", {"vehicle": "V30", "to": "road", "reason": "x"})
        self.assertTrue(out.startswith("INVALID"), out)

    def test_far_spot_refused(self):
        old = self.h.mission.handler

        def far(expr):
            if "AIZ11_fnc_spot" in expr:
                return {"ok": True, "pos": [5000, 5000], "dir": 0, "kind": "helipad", "what": "helipad", "dist": 9000, "bearing": 200}
            return old(expr)
        self.h.mission.handler = far
        out = self.h.tools.run("move_vehicle", {"vehicle": "V30", "to": "helipad", "player": "mahdi", "reason": "x"})
        self.assertTrue(out.startswith("REFUSED"), out)        # the V010 helicopter-moved-far-away bug

    def test_shortcut_parses_bring_and_clear(self):
        self.assertEqual(parse("bring my heli here please").kind, "bring_vehicle")
        self.assertEqual(parse("bring my heli here please").args["to"], "open")
        self.assertEqual(parse("hq move my heli to the helipad").args["to"], "helipad")
        self.assertEqual(parse("put the truck back where it was").args["to"], "previous")
        self.assertEqual(parse("clear the map").kind, "clear_map")
        self.assertIsNone(parse("don't clear the map"))
        self.assertIsNone(parse("move the enemy truck"))
        self.assertEqual(parse("give me a car").kind, "vehicle")

    def test_consult_and_officer_tools_exist(self):
        from zeus6.officer import OFFICER_TOOLS
        for n in OFFICER_TOOLS + z.CONSULT_TOOLS:
            self.assertIn(n, z.T, n)
        for n in ("move_vehicle", "find_spot", "draw_map", "clear_map"):
            self.assertIn(n, z.director_tools(rt.DEFAULT_CONFIG))


# ===================================================================== decoration v3
class TestPresets(unittest.TestCase):
    def test_presets_json_is_complete(self):
        ps = P.presets()
        self.assertGreaterEqual(len(ps), 25)
        for k, p in ps.items():
            self.assertTrue(p["items"], k)
            self.assertTrue(any(it[4] for it in p["items"]), f"{k} has no core item")
            self.assertTrue(set(p["anchors"]) <= {"building", "road", "open", "inside"}, k)
            for it in p["items"]:
                self.assertEqual(len(it), 6, k)
                self.assertIn(it[3], ("static", "sim", "top", "lit", "fire"), k)
        for lab, cls in P.props().items():
            self.assertTrue(cls and not cls.startswith("test_"), lab)

    def test_keep_as_is(self):
        items, notes = P.compose("fob")
        self.assertEqual(len(items), len(P.presets()["fob"]["items"]))
        self.assertEqual(notes, [])

    def test_remove_optional_keeps_core_and_drops_what_stood_on_the_table(self):
        items, notes = P.compose("fob", remove=["camping table", "flag", "camo net"])
        classes = [i[0] for i in items]
        self.assertIn("%NET", classes)                             # core (first item) stays
        self.assertNotIn("Land_CampingTable_F", classes)
        self.assertNotIn("Land_Laptop_unfolded_F", classes)        # stood on the table
        self.assertNotIn("%FLAG", classes)
        self.assertTrue(any("kept camo net" in n for n in notes))

    def test_add_at_most_three_known_props(self):
        items, notes = P.compose("campfire", add=["tent", "water barrel", "generator", "tyre pile", "unicorn"])
        base = len(P.presets()["campfire"]["items"])
        self.assertEqual(len(items), base + 3)
        self.assertTrue(any("unicorn" in n for n in notes))
        self.assertTrue(any("max 3" in n for n in notes))

    def test_site_presets(self):
        self.assertEqual(P.site_preset("hostage_situation"), "hostage_guard")
        self.assertEqual(P.site_preset("place_units", "defend"), "sandbag_nest")
        self.assertIsNone(P.site_preset("place_units", "patrol"))
        self.assertEqual(P.site_preset("set_objective", "destroy cache"), "supply_dump")

    def test_new_presets_known_to_the_validator(self):
        from zeus9.ambience import TEMPLATES
        self.assertIn("guard_post", TEMPLATES)
        self.assertIn("hostage_guard", TEMPLATES)
        self.assertIn("hostage_guard", z.T["place_composition"]["input_schema"]["properties"]["template"]["enum"])


class TestDecoration(unittest.TestCase):
    def setUp(self):
        SENT11.clear()
        t9.SENT.clear()
        self.h = H11()

    def tearDown(self):
        self.h.close()

    def wait(self, pred, timeout=4):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return True
            time.sleep(0.05)
        return False

    def test_hostage_site_is_dressed_by_code_with_animated_guards(self):
        out = self.h.tools.run("hostage_situation", {"building": "Telos", "hostage": "civilian", "guards": 2})
        self.assertIn("held in", out)
        self.assertTrue(self.wait(lambda: any("AIZ11_fnc_slotAnims" in e for e in SENT11)), "no slot animations")
        build = [e for e in t9.SENT + SENT11 if "AIZ11_fnc_buildComposition" in e]
        self.assertTrue(build and '"hostage_guard"' in build[-1])
        self.assertIn('"P71"', [e for e in SENT11 if "AIZ11_fnc_slotAnims" in e][-1])

    def test_patrols_and_civilians_are_not_dressed(self):
        dec = self.h.ctx["ambience"]
        self.assertFalse(dec.on_site("place_units", {"composition": "civilians", "location": "Telos"}, "placed P1 at [1, 2]"))
        self.assertFalse(dec.on_site("place_units", {"composition": "squad", "posture": "patrol", "location": "Telos"}, "P1 at [1, 2]"))

    def test_rate_limit_and_spacing(self):
        dec = self.h.ctx["ambience"]
        dec.placed.append({"template": "camp", "pos": [16250, 17250], "key": "A1", "objects": 4})
        self.assertFalse(dec.on_site("garrison_building", {"building": "B71"}, "group P5: 4 east inside B71 at [16250, 17250]"))

    def test_place_composition_with_remove_and_add(self):
        out = self.h.tools.run("place_composition", {"template": "checkpoint", "at": "Telos", "remove": ["road cone"], "add": ["tyre pile"]})
        self.assertIn("placed", out)
        call = [e for e in t9.SENT + SENT11 if "AIZ11_fnc_buildComposition" in e][-1]
        self.assertNotIn("RoadCone_F", call)
        self.assertIn("Land_Tyres_F", call)


# ===================================================================== map drawing
class TestMapDraw(unittest.TestCase):
    def test_layout_rules(self):
        items = [{"kind": "objective", "pos": [1000, 1000], "text": "Objective"},
                 {"kind": "lz", "pos": [1030, 1000], "text": "LZ"},               # V013: objectives / LZ are always drawn
                 {"kind": "friendly", "pos": [1040, 1010], "text": "Friendly"},   # too close
                 {"kind": "suspected_enemy", "pos": [1500, 1500], "text": "6 enemies"},
                 {"kind": "rally", "pos": [2000, 1000], "text": "Rally point alpha bravo"},
                 {"kind": "bogus", "pos": [3000, 3000]}]
        specs, notes = mapdraw.layout(items, intel_known=False, owner="op")
        kinds = [s["kind"] for s in specs]
        self.assertEqual(kinds, ["objective", "lz", "rally"])
        self.assertTrue(any("no intel" in n for n in notes))
        self.assertTrue(any("too close" in n for n in notes))
        self.assertEqual(specs[2]["spec"][6], "Rally point alpha")         # max 3 words
        self.assertEqual(specs[0]["spec"][3], "ColorYellow")
        self.assertTrue(all(s["name"].startswith("aiz11_op_") for s in specs))

    def test_enemy_area_after_intel_is_broad_offset_and_numberless(self):
        specs, _ = mapdraw.layout([{"kind": "suspected_enemy", "pos": [5000, 5000], "text": "6 enemies"}], True, "t3")
        s = specs[0]
        self.assertEqual(s["spec"][1], "ELLIPSE")
        self.assertGreaterEqual(s["spec"][5][0], 200)
        self.assertGreaterEqual(((s["pos"][0] - 5000) ** 2 + (s["pos"][1] - 5000) ** 2) ** 0.5, 150)
        self.assertNotRegex(s["spec"][6], r"\d")
        again, _ = mapdraw.layout([{"kind": "suspected_enemy", "pos": [5000, 5000], "text": "x"}], True, "t3")
        self.assertEqual(again[0]["pos"], s["pos"])                       # same area -> same drawing

    def test_max_markers(self):
        items = [{"kind": "route", "pos": [i * 500, 0]} for i in range(10)]
        specs, notes = mapdraw.layout(items, False, "op", max_markers=6)
        self.assertEqual(len(specs), 6)

    def test_draw_and_clear_through_the_tool(self):
        h = H11()
        try:
            md = h.ctx["mapdraw"]
            out = md.draw("", "officer:T4", items=[{"kind": "objective", "at": "Telos", "text": "Objective"},
                                                   {"kind": "lz", "at": "HQ", "text": "LZ"}])
            self.assertIn("drew 2", out)
            self.assertTrue(all(m["owner"] == "t4" for m in md.markers.values()))
            out = h.tools.run("clear_map", {"scope": "mine", "reason": "plan changed"}, "officer:T4")
            self.assertIn("cleared", out)
            self.assertEqual(md.markers, {})
            self.assertTrue(any('"aiz11_t4_"' in e for e in SENT11))
        finally:
            h.close()


# ===================================================================== no exact enemy numbers / culture
class TestFuzzyAndCulture(unittest.TestCase):
    def test_vague(self):
        self.assertEqual(fuzzy.vague("6 enemies in the house"), "a group of enemies in the house")
        self.assertEqual(fuzzy.vague("two guards at the door"), "a few guards at the door")
        self.assertEqual(fuzzy.vague("1 hostile to the north"), "a hostile to the north")
        self.assertEqual(fuzzy.vague("20 insurgents"), "a lot of insurgents")
        self.assertEqual(fuzzy.vague("We count 4x enemy soldiers"), "We count a group of enemy soldiers")
        self.assertEqual(fuzzy.vague("ETA 5 minutes, 2 players"), "ETA 5 minutes, 2 players")

    def test_enemies_seen_hides_unknown(self):
        self.assertEqual(fuzzy.enemies_seen([[50, "north", False, "Rifleman"]]), "none known")
        out = fuzzy.enemies_seen([[50, "north", True, "Rifleman"], [60, "north", True, "AT"], [200, 90, True, "MG"]])
        self.assertIn("a few enemies close, north", out)
        self.assertNotRegex(out, r"\d")

    def test_radio_lines_are_blurred_by_code(self):
        h = H11()
        try:
            h.tools.run("radio", {"message": "Overlord. Be advised, 7 hostiles in the village."}, "director")
            sent = [e for e in h.mission.seen if "AIZ5_fnc_radio" in e]
            self.assertTrue(sent)
            self.assertIn("a group of hostiles", sent[-1])
            self.assertNotIn("7 hostiles", sent[-1])
        finally:
            h.close()

    def test_greek_on_altis(self):
        cfg = rt.DEFAULT_CONFIG
        self.assertEqual(culture.culture_of(cfg, "Altis"), "christian")
        self.assertIn("GREEK", culture.note(cfg, "Altis"))
        self.assertEqual(culture.fix_line("Ya Allah! They took my son, inshallah he lives", "christian"),
                         "Panagia mou! They took my son, if God wills he lives")
        self.assertEqual(culture.fix_line("Ya Allah!", "muslim"), "Ya Allah!")

    def test_chat_prompts_carry_the_rules(self):
        h = H11()
        try:
            h.world.world = {"worldName": "Altis"}
            r = h.chat.extra_rules("npc")
            self.assertIn("GREEK", r)
            self.assertIn("NO EXACT ENEMY NUMBERS", r)
            self.assertNotIn("GREEK", h.chat.extra_rules("hq"))
        finally:
            h.close()


# ===================================================================== attach anything
class TestAttach(unittest.TestCase):
    def test_mass_bands(self):
        self.assertEqual(A.decide(100, 1, "car", set(), False), (True, "OK"))
        self.assertEqual(A.decide(300, 1, "car", set(), False), (False, "NEED_PEOPLE:2"))
        self.assertEqual(A.decide(300, 2, "car", set(), False), (True, "OK"))
        self.assertEqual(A.decide(1200, 2, "car", set(), False), (False, "NEED_PEOPLE:4"))
        self.assertEqual(A.decide(1200, 1, "truck", set(), False), (True, "OK"))
        self.assertEqual(A.decide(5000, 6, "truck", set(), False), (False, "NEED_CRANE"))
        self.assertEqual(A.decide(5000, 1, "truck", {"truck"}, True), (True, "OK"))
        self.assertEqual(A.decide(5000, 1, "helicopter", set(), False), (True, "OK"))
        self.assertEqual(A.decide(30000, 9, "truck", set(), True), (False, "IMPOSSIBLE"))

    def test_resolve_object_carrier_orientation(self):
        text = "put the quad upside down on the truck"
        obj, car, note = A.resolve(text, FACTS)
        self.assertEqual((obj["key"], car["key"], note), ("V21", "V20", ""))
        self.assertEqual(A.orient_of(text), "upside_down")
        obj, car, note = A.resolve("strap the ammo box on the quad", FACTS)
        self.assertEqual((obj["key"], car["key"]), ("T5", "V21"))

    def test_desk_attach_uses_the_rules(self):
        h = H11()
        try:
            from zeus10.desk import ActionDesk
            desk = ActionDesk(h.ctx, h.cfg, log=lambda *a: None)
            self.assertTrue(desk.handle("mahdi", "puts the quad upside down on the truck"))
            call = [e for e in SENT11 if "AIZ11_fnc_attachAny" in e][-1]
            self.assertIn('"V21", "V20", "upside_down"', call)
            # the same words again: same answer (no model involved)
            self.assertTrue(desk.handle("mahdi", "puts the quad upside down on the truck"))
            self.assertTrue(desk.handle("mahdi", "unstraps the quad"))
            self.assertTrue(any("AIZ11_fnc_detach" in e for e in SENT11))
        finally:
            h.close()

    def test_too_heavy_for_one(self):
        h = H11()
        try:
            code, line = h.tools.attach_any("mahdi", "put the truck on the quad")
            self.assertEqual(code, "NEED_CRANE")
            self.assertIn("crane", line)
        finally:
            h.close()


# ===================================================================== V010 playtest fixes
class TestPlaytestFixes(unittest.TestCase):
    def test_surrender_rule(self):
        self.assertTrue(z.surrender_decision({"alive": 2, "size": 6, "players": 1, "contact": True}))
        self.assertTrue(z.surrender_decision({"alive": 3, "size": 4, "players": 3, "contact": False, "closest": 10}))
        self.assertFalse(z.surrender_decision({"alive": 5, "size": 6, "players": 2, "contact": True}))
        self.assertFalse(z.surrender_decision({"alive": 2, "size": 6, "players": 1, "contact": False, "closest": 200}))
        self.assertTrue(z.SURRENDER_WORDS.search("drop your weapons and surrender!"))
        self.assertFalse(z.SURRENDER_WORDS.search("where is the checkpoint?"))

    def test_npc_say_defaults_to_the_person_being_talked_to(self):
        h = H11()
        try:
            h.ctx["current_npc"] = {"mahdi": "N77"}
            h.tools.run("npc_say", {"message": "Who are you?", "player": "mahdi"}, "chat:npc")
            self.assertTrue(any("AIZ5_fnc_npcSay" in e and '"N77"' in e for e in h.mission.seen))
        finally:
            h.close()

    def test_npc_lines_are_greek_on_altis(self):
        h = H11()
        try:
            h.world.world = {"worldName": "Altis"}
            h.tools.run("npc_say", {"npc": "N1", "message": "Ya Allah, soldiers!", "player": "mahdi"}, "chat:npc")
            line = [e for e in h.mission.seen if "AIZ5_fnc_npcSay" in e][-1]
            self.assertIn("Panagia mou", line)
            self.assertNotIn("Allah", line)
        finally:
            h.close()

    def test_gap_burst_is_one_line(self):
        lines = []
        old = z.cprint
        z.cprint = lambda kind, text, *a, **k: lines.append(text)
        try:
            z._GAPS["t"] = 0
            for n in range(5):
                z.gap_note(str(n), None, window=0.2)
            time.sleep(0.4)
        finally:
            z.cprint = old
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("4 more", lines[1])

    def test_global_chat_goes_through_the_shortcut(self):
        got = []

        class SC:
            def handle(self, who, text, channel="side"):
                got.append(channel)
                return True
        ctx = {"state": rt.WorldState(), "memory": None, "shortcut": SC(), "desk": None}
        chat = z.ChatAgent(ctx, dict(rt.DEFAULT_CONFIG))
        self.assertTrue(chat.fast_path("Sami", "bring my heli here", "global"))
        self.assertEqual(got, ["global"])


# ===================================================================== mission files
class TestMission11(unittest.TestCase):
    def setUp(self):
        if mission_file("aizeus11.sqf") is None:
            self.skipTest("mission folder not next to the agent")

    def test_every_aiz11_function_the_agent_calls_is_defined(self):
        s11 = mission_file("aizeus11.sqf")
        names = re.findall(r"^(AIZ11_fnc_\w+) = \{", s11, re.M)
        self.assertEqual(len(names), len(set(names)))
        code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "zeus11").glob("*.py"))
        code += (ROOT / "zeus_v020.py").read_text(encoding="utf-8") + (ROOT / "zeus9" / "tools9.py").read_text(encoding="utf-8")
        for u in set(re.findall(r"AIZ11_fnc_\w+", code + s11)):
            self.assertIn(u, names, f"{u} is used but never defined")

    def test_init_loads_v11_after_v10(self):
        self.assertIn('execVM "aizeus11_init.sqf"', mission_file("init.sqf"))
        self.assertIn("AIZ10_fnc_civilianLife", mission_file("aizeus11_init.sqf"))

    def test_allowGetIn_always_gets_an_array(self):
        for f in sorted(MISSION.glob("*.sqf")):
            code = rt.strip_sqf_comments(f.read_text(encoding="utf-8"))
            for m in re.finditer(r"([^\s\[\(]\S*)\s+allowGetIn\b", code):
                left = m.group(1)
                self.assertTrue(left.endswith("]"), f"{f.name}: '{left} allowGetIn' - allowGetIn needs an ARRAY of units")

    def test_npc_resolve_falls_back_to_soldiers(self):
        s5 = mission_file("aizeus5_effects.sqf")
        body = s5[s5.index("AIZ5_fnc_npcResolve = {"):s5.index("AIZ5_fnc_npcSay = {")]
        self.assertIn("soldiers (enemy or friendly) can talk too", body)

    def test_no_unary_not_before_a_binary_command(self):
        s11 = rt.strip_sqf_comments(mission_file("aizeus11.sqf"))
        self.assertIsNone(re.search(r"!\s*(locked|alive|isNull)\s+_\w+\s+(in|==|!=)\s", s11))


if __name__ == "__main__":
    unittest.main()
