"""Offline tests for V009 (no Arma, no API): buildings, hostages, intel, ambience officer, default skill library,
skill-name matcher, order cost rules, thinking on demand, idle follow-up skipping, events."""
import json
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v014 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus5.skillsmith import check_request  # noqa: E402
from zeus6.designer import validate_plan  # noqa: E402
from zeus9 import ambience as zamb  # noqa: E402
from zeus9.budget import OrderCost, Wishlist  # noqa: E402
import test_v006 as t6  # noqa: E402
import test_v008 as t8  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
SENT = []


def handler_v9(expr):
    SENT.append(expr)
    if "AIZ9_fnc_findBuilding" in expr:
        if '"church"' in expr:
            return {"ok": False, "code": "NO_BUILDING_OF_THAT_TYPE", "buildings": []}
        return {"ok": True, "buildings": [["B70", "barracks", "Barracks", 12, 140, 45, [16300, 17400]],
                                          ["B71", "house", "House", 4, 60, 200, [16250, 17250]]]}
    if "AIZ9_fnc_survey" in expr:
        return {"ok": True, "world": "Altis", "daytime": 12.4, "houses": 9,
                "buildings": [["B80", "house", "House", 4, 50, 10, [16220, 17320]], ["B81", "barracks", "Cargo HQ", 9, 120, 90, [16320, 17300]]],
                "roads": [[[16210, 17290], 90, True, 20], [[16400, 17300], 0, False, 190]], "open": [[16100, 17100]]}
    if "AIZ9_fnc_garrisonBuilding" in expr:
        return {"ok": True, "group": "P70", "units": 4, "skippedVisible": 0, "building": "B70", "pos": [16300, 17400]}
    if "AIZ9_fnc_hostage" in expr:
        return {"ok": True, "hostage": "N70", "name": "Maria Kostas", "building": "B71", "guards": "P71", "guardUnits": 2, "pos": [16250, 17250]}
    if "AIZ9_fnc_intel" in expr:
        return {"ok": True, "key": "K70", "pos": [16300, 17400], "floor": 3.2}
    if "AIZ9_fnc_composition" in expr or "AIZ11_fnc_buildComposition" in expr:
        return {"ok": True, "key": "A70", "objects": 6, "pos": [16210, 17290], "dir": 90, "inside": '"inside"' in expr}
    if "AIZ9_fnc_ambientAnim" in expr:
        return {"ok": True, "units": 3, "style": "guard"}
    if "AIZ9_fnc_sound" in expr:
        return {"ok": True, "id": "S1", "files": 1}
    if "AIZ9_fnc_music" in expr:
        return {"ok": True, "track": "LeadTrack01_F"}
    if "AIZ9_fnc_pylons" in expr:
        return {"ok": True, "vehicle": "AH-6M Pawnee", "pylons": ["pylon1=PylonRack_12Rnd_missiles"]}
    if "AIZ9_fnc_environment" in expr:
        return {"ok": True, "daytime": 23.0}
    if "AIZ9_fnc_playerState" in expr:
        return {"ok": True, "players": ["mahdi"], "action": re.findall(r'"(\w+)"\] call', expr)[0]}
    if "AIZ9_fnc_arsenalBox" in expr:
        return {"ok": True, "vehicle": "V75", "kind": "full", "pos": [16210, 17300]}
    if "AIZ9_fnc_civOrder" in expr:
        return {"ok": True, "npc": "N70", "order": "get_in", "name": "Maria Kostas"}
    if "AIZ9_fnc_holdAction" in expr:
        return {"ok": True, "key": "K71", "name": "dead officer"}
    return t8.handler_v8(expr)


class H9(t8.H):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v9
        self.ctx["anchors"] = {}
        self.world.anchors = self.ctx["anchors"]
        self.cfg["wishlist_path"] = str(Path(self.tmp) / "wish.json")
        z.wire_v009(self.ctx, self.cfg)
        self.ctx["ambience"] = zamb.AmbienceOfficer(self.ctx, self.cfg)


def ok(out):
    return not str(out).startswith(("REFUSED", "INVALID", "FAILED", "NOT", "UNKNOWN", "NO_", "tool error"))


# ===================================================================== tools are well-formed
class TestSchemas(unittest.TestCase):
    def test_new_tools_registered_for_the_director(self):
        cfg = rt.load_config(Path("/nonexistent/x.json"))
        names = z.director_tools(cfg)
        for n in ("find_building", "garrison_building", "hostage_situation", "place_intel", "hold_action", "ambience",
                  "place_composition", "sound", "ambient_anim", "set_pylons", "set_environment", "player_state",
                  "arsenal_box", "civilian_order"):
            self.assertIn(n, names)
            self.assertTrue(hasattr(z.Tools, "t_" + n), n)
        self.assertIn("civilian_order", z.ROLE_TOOLS["npc"])          # Maria can agree to come along herself
        cfg["features"]["ambience"] = False
        self.assertNotIn("ambience", z.director_tools(cfg))

    def test_v009_prompt_is_in_the_director_system(self):
        h = H9()
        try:
            s = h.director.system()
            self.assertIn("USE BUILDINGS", s)
            self.assertIn("OVER BUDGET", s)
        finally:
            h.close()


# ===================================================================== buildings, hostages, intel
class TestBuildings(unittest.TestCase):
    def test_find_building_keys_become_locations(self):
        h = H9()
        try:
            out = h.tools.run("find_building", {"type": "barracks", "near": "Telos"})
            self.assertIn("B70 Barracks (barracks, 12 rooms)", out)
            self.assertEqual(h.world.resolve("B70"), [16300, 17400])
            self.assertEqual(h.world.resolve("building:B71"), [16250, 17250])
        finally:
            h.close()

    def test_garrison_inside_a_building_registers_squad(self):
        h = H9()
        try:
            out = h.tools.run("garrison_building", {"building": "Telos", "building_type": "barracks", "side": "east", "what": "officer",
                                                   "count": 4, "description": "CSAT commander and staff", "reason": "op"})
            self.assertTrue(ok(out), out)
            self.assertIn("inside B70", out)
            self.assertIn("O_officer_F", [e for e in SENT if "AIZ9_fnc_garrisonBuilding" in e][-1])
            self.assertEqual(h.reg.entity("P70")["description"], "CSAT commander and staff")
        finally:
            h.close()

    def test_hostage_is_a_registered_captive_character(self):
        h = H9()
        try:
            out = h.tools.run("hostage_situation", {"building": "B71", "hostage": "woman", "name": "Maria Kostas",
                                                   "knowledge": "three guards, the leader is called Dimitri", "guards": 2})
            self.assertTrue(ok(out), out)
            self.assertEqual(h.reg.entity("N70")["state"], "captive")
            self.assertIn("Dimitri", h.reg.lookup("Maria")[0]["knowledge"])
            self.assertIn("N70", h.world.npcs)
        finally:
            h.close()

    def test_intel_reveals_a_place(self):
        h = H9()
        try:
            out = h.tools.run("place_intel", {"location": "B70", "item": "laptop", "text": "mortar team at Kalithea", "reveals": "Telos"})
            self.assertTrue(ok(out), out)
            call = [e for e in SENT if "AIZ9_fnc_intel" in e][-1]
            self.assertIn('["building", "B70"]', call)
            self.assertIn("16207", call)                      # reveal position resolved by code, not the model
        finally:
            h.close()

    def test_freed_hostage_event_updates_registry_and_director(self):
        h = H9()
        try:
            h.tools.run("hostage_situation", {"building": "B71", "name": "Maria Kostas"})
            internals = []
            h.director.push_internal = internals.append
            ev = json.dumps({"seq": 3, "type": "hostage_freed", "data": {"key": "N70", "name": "Maria Kostas", "by": "mahdi", "pos": [1, 2]}})
            z.dispatch(f"AIZ5_EVT 3 0 1 {ev}", h.world, h.bridge, rt.Assembler(), h.director, h.chat, {})
            self.assertEqual(h.reg.entity("N70")["state"], "freed")
            self.assertTrue(internals and "freed by mahdi" in internals[0])
        finally:
            h.close()


# ===================================================================== default skill library
class TestDefaultLibrary(unittest.TestCase):
    def test_pylons_time_box_civilians(self):
        h = H9()
        try:
            self.assertIn("pylons", h.tools.run("set_pylons", {"vehicle": "V90", "loadout": "at"}))
            self.assertIn("23.0", h.tools.run("set_environment", {"hour": 23}))
            self.assertTrue(ok(h.tools.run("arsenal_box", {"location": "player:mahdi", "kind": "full"})))
            self.assertIn("get_in", h.tools.run("civilian_order", {"npc": "N70", "order": "get_in", "player": "mahdi"}))
            self.assertIn("stamina_off", h.tools.run("player_state", {"player": "mahdi", "action": "stamina_off"}))
        finally:
            h.close()

    def test_zeus_and_respawn_need_god_mode(self):
        h = H9()
        try:
            self.assertTrue(h.tools.run("player_state", {"player": "mahdi", "action": "zeus"}).startswith("REFUSED"))
            h.ctx["god_mode"] = True
            self.assertTrue(ok(h.tools.run("player_state", {"player": "mahdi", "action": "zeus"})))
        finally:
            h.close()

    def test_skill_names_point_to_the_right_builtin(self):
        from zeus5.library import SkillLibrary
        import tempfile
        d = Path(tempfile.mkdtemp())
        L = SkillLibrary(d / "l.db", d / "s")
        p = [{"name": "target", "type": "string"}]
        cases = {"set_vehicle_pylons": "set_pylons", "set_clock": "set_environment", "assign_curator": "player_state",
                 "set_time_of_day": "set_environment", "disable_stamina": "player_state"}
        for name, tool in cases.items():
            r = check_request({"name": name, "purpose": "attach weapons, announce on radio, change loadout", "parameters": p}, L)
            self.assertEqual((r or {}).get("use"), tool, name)
        # V008 false positive: the PURPOSE mentioned 'radio' -> refused; now only the name counts
        self.assertIsNone(check_request({"name": "spawn_minefield", "purpose": "mines; tell players by radio", "parameters": p}, L))


# ===================================================================== ambience officer
class TestAmbience(unittest.TestCase):
    def test_officer_places_within_limits_and_rules(self):
        h = H9()
        try:
            h.client.plan = {"items": [{"template": "burning_tyres", "at": "R1", "why": "unrest"},
                                       {"template": "fob", "at": "O3"},                       # base on open ground -> refused
                                       {"template": "command_post", "at": "B81", "inside": True},
                                       {"template": "market", "at": "R2"},                     # R2 not in town
                                       {"template": "trash", "at": "R1"}],
                             "anims": [{"target": "P70", "style": "guard"}],
                             "sounds": [{"kind": "prayer_call", "at": "B80"}, {"kind": "radio_chatter", "at": "B81"}],
                             "summary": "tyres burn on the main street; a CSAT command post in the Cargo HQ"}
            out = h.tools.run("ambience", {"area": "Telos", "intent": "occupied town, unrest", "level": 2})
            self.assertIn("burning_tyres A70@R1", out)
            self.assertIn("command_post A70@B81", out)
            self.assertIn("needs building", out)                # fob on open ground refused
            self.assertIn("not this map's culture", out)        # Altis: no call to prayer
            self.assertIn('["inside", "B81"]', [e for e in SENT if "AIZ9_fnc_composition" in e][-1])
            self.assertIn("tyres burn", h.ctx["comms_memory"].notes())
            again = h.tools.run("ambience", {"area": "Telos", "intent": "more", "level": 3})
            self.assertTrue(again.startswith("REFUSED"))         # same area, cooldown
        finally:
            h.close()

    def test_no_model_answer_uses_a_small_default(self):
        h = H9()
        try:
            h.client.plan = None
            out = h.tools.run("ambience", {"area": "Telos", "intent": "occupied", "level": 1})
            self.assertIn("trash", out)
            self.assertLessEqual(out.count("@"), 2)
        finally:
            h.close()

    def test_prayer_call_only_at_prayer_times(self):
        h = H9()
        try:
            amb = h.ctx["ambience"]
            amb.scheduled.append({"kind": "prayer_call", "pos": [16207, 17297], "last_hour": None, "last_t": 0})
            h.world.state["daytime"] = 14.0
            amb.tick()
            self.assertFalse([e for e in SENT if '"prayer_call"' in e])
            h.world.state["daytime"] = 12.55
            amb.tick()
            amb.tick()
            self.assertEqual(len([e for e in SENT if '"prayer_call"' in e]), 1)    # once, not every tick
        finally:
            h.close()

    def test_bases_never_in_the_field(self):
        h = H9()
        try:
            out = h.tools.run("place_composition", {"template": "fob", "at": "Telos"})
            self.assertTrue(ok(out), out)
            call = [e for e in SENT if "AIZ9_fnc_composition" in e or "AIZ11_fnc_buildComposition" in e][-1]
            self.assertRegex(call, r'\["building", "B8[01]"\]')     # code picked a building, not open ground
        finally:
            h.close()


# ===================================================================== cost rules + signal-to-token
class TestCostRules(unittest.TestCase):
    def test_order_cost_levels_and_wishlist(self):
        oc = OrderCost(0.01, 0.02)
        oc.add("O1", 0.012)
        self.assertEqual(oc.level("O1"), "soft")
        oc.add("O1", 0.01)
        self.assertEqual(oc.level("O1"), "hard")
        import tempfile
        w = Wishlist(Path(tempfile.mkdtemp()) / "w.json")
        w.add("set pylons", "no primitive")
        w.add("Set  pylons", "again")
        self.assertEqual(len(w.items), 1)
        self.assertEqual(w.items[0]["count"], 2)

    def test_second_skill_attempt_for_an_order_is_refused(self):
        h = H9()
        try:
            h.ctx["smith"].create = lambda *a, **k: {"ok": False, "reason": "GENERATION_FAILED", "message": "no primitive"}
            h.ctx["current_order"] = "O1"
            a = {"name": "make_it_rain_frogs", "purpose": "x", "parameters": [{"name": "n", "type": "number"}], "example_args": {"n": 1}}
            self.assertIn("GENERATION_FAILED", h.tools.run("create_skill", a))
            self.assertIn("REFUSED (resources)", h.tools.run("create_skill", dict(a, name="frog_rain")))
            self.assertIn("make_it_rain_frogs", h.ctx["wishlist"].text())
        finally:
            h.close()

    def test_expensive_order_is_dropped_honestly(self):
        h = H9()
        try:
            oid = h.director.push_directive("give the little bird 12 hellfires and a laser")
            h.ctx["order_cost"].add(oid, 0.05)
            self.assertTrue(h.director._drop_expensive())
            self.assertFalse(h.memory.open_orders())
            self.assertIn("hellfires", h.ctx["wishlist"].text())
            self.assertIn("could not be done", h.ctx["comms_memory"].notes())
        finally:
            h.close()

    def test_obs_marks_over_budget(self):
        h = H9()
        try:
            oid = h.director.push_directive("swap pylons")
            h.ctx["order_cost"].add(oid, 0.03)
            self.assertIn("OVER BUDGET", h.director.obs())
        finally:
            h.close()

    def test_only_director_and_skillsmith_are_charged(self):
        h = H9()
        try:
            h.ctx["cost_order"] = "O9"
            h.ctx["trace"].record("chat:hq", "x", [], 1, 100000, 1000, "deepseek-flash")
            self.assertEqual(h.ctx["order_cost"].cost("O9"), 0)
            h.ctx["trace"].record("director", "x", [], 1, 100000, 1000, "deepseek-flash", cached=50000)
            self.assertGreater(h.ctx["order_cost"].cost("O9"), 0.01)
        finally:
            h.close()

    def test_idle_followups_are_skipped(self):
        h = H9()
        try:
            h.director.push_directive("watch the town")
            h.director._last_fp = h.director._fingerprint()
            h.director._last_real = time.time()
            self.assertTrue(h.director._idle(time.time()))
            h.director.memory.order_progress(h.memory.open_orders()[0]["id"], "something happened")
            self.assertFalse(h.director._idle(time.time()))
        finally:
            h.close()

    def test_followups_run_without_thinking(self):
        class Rec(t6.FakeClient):
            def create(self, model, max_tokens, system, msgs, tools, temperature=None):
                r = super().create(model, max_tokens, system, msgs, tools, temperature)
                self.calls[-1]["model"] = model
                return r
        c = Rec([t6.reply(t6.tu("hold", {"reason": "x"})), t6.reply(t6.tu("hold", {"reason": "y"}))])
        h = H9(client=c)
        try:
            h.cfg["order_followup_s"] = 0.5
            h.cfg["features"]["skip_idle"] = False
            h.director.start()
            h.director.push_directive("hold the bridge")
            end = time.time() + 6
            while time.time() < end and len([x for x in c.calls if "model" in x]) < 2:
                time.sleep(0.05)
            models = [x["model"] for x in c.calls if "model" in x]
            self.assertEqual(models[0], "role:director")          # the new order: thinking
            self.assertEqual(models[1], "role:director_fast")     # the follow-up: no thinking
        finally:
            h.director.stop()
            h.close()


# ===================================================================== designer
class TestDesigner(unittest.TestCase):
    def test_new_elements_validate(self):
        res = lambda v, *a: [16000.0, 17000.0] if v else None                 # noqa: E731
        plan = {"phases": [{"elements": [
            {"type": "objective", "id": "OBJ1", "name": "HQ", "location": "Telos", "kind": "clear"},
            {"type": "stronghold", "side": "east", "building": "barracks", "location": "Telos", "what": "officer", "count": 5},
            {"type": "hostage", "location": "Telos", "name": "Maria", "guards": 2},
            {"type": "hostage", "location": "Telos", "name": "Second"},
            {"type": "intel", "location": "Telos", "text": "the mortar is at Kalithea", "reveals": "Kalithea"},
            {"type": "ambience", "location": "Telos", "intent": "occupied", "level": 3}]}]}
        out, warns = validate_plan(plan, res, 30)
        types = [e["type"] for e in out["phases"][0]["elements"]]
        self.assertEqual(types.count("hostage"), 1)
        self.assertIn("stronghold", types)
        self.assertEqual(out["phases"][0]["elements"][-1]["level"], 2)     # ambience capped
        self.assertEqual(out["phases"][0]["elements"][0]["kind"], "clear")              # the stronghold counts as defenders


# ===================================================================== background mode
class TestBackground(unittest.TestCase):
    def test_inbox_lines_become_console_orders(self):
        import queue
        import tempfile
        import threading
        d = Path(tempfile.mkdtemp())
        old = z.INBOX_PATH
        z.INBOX_PATH = d / "orders_inbox.txt"
        try:
            q = queue.Queue()
            threading.Thread(target=z.inbox_reader, args=(q, 0.05), daemon=True).start()
            time.sleep(0.15)
            with open(z.INBOX_PATH, "a") as fh:
                fh.write("set up an op in Kavala\r\n/status\r\n")
            got = [q.get(timeout=2), q.get(timeout=2)]
            self.assertEqual(got, ["set up an op in Kavala", "/status"])
        finally:
            z.INBOX_PATH = old

    def test_empty_sender_chat_is_ignored(self):
        h = H9()
        try:
            pushed = []
            h.chat.push = lambda *a: pushed.append(a)
            z.dispatch("AIZEUS_CHAT |CH View Distance: CBA Keybindings activated.|3|0|0", h.world, h.bridge, rt.Assembler(), h.director, h.chat, {})
            self.assertEqual(pushed, [])
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
