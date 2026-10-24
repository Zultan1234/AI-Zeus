"""Offline tests for V008 (no Arma, no API): model router, callout filter, world registry + live sync,
general tools, god mode / punishments, comms batching + compression, kill events, context cap."""
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v009b as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus8 import models as zm  # noqa: E402
from zeus8.comms import CommsContext  # noqa: E402
from zeus8.livesync import apply_status  # noqa: E402
from zeus8.registry import Registry  # noqa: E402
import test_v006 as t6  # noqa: E402
import test_v007 as t7  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None


def handler_v8(expr):
    if "AIZ8_fnc_findClass" in expr:
        if "nothing" in expr:
            return []
        if '"man"' in expr:
            return [["O_sniper_F", "Sniper", "man"]]
        return [["RHS_MELB_AH6M", "AH-6M Little Bird", "air"], ["B_Heli_Light_01_F", "MH-9 Hummingbird", "air"]]
    if "AIZ8_fnc_spawnVehicle" in expr:
        cls = re.findall(r'\["(\w+)"', expr)[0]
        return {"ok": True, "vehicle": "V90", "name": "AH-6M Little Bird", "class": cls, "pos": [15200, 17300], "crew": 0, "group": ""}
    if "AIZ8_fnc_spawnUnits" in expr:
        return {"ok": True, "group": "P91", "units": 2, "skippedVisible": 0, "pos": [16207, 17297]}
    if "AIZ8_fnc_setProps" in expr:
        return {"ok": True, "applied": ["refuel", "rearm"], "target": "AH-6M Little Bird"}
    if "AIZ8_fnc_smite" in expr:
        return {"ok": True, "mode": re.findall(r'"(warning|wound|lightning|kill)"', expr)[0], "target": "PLAYER 1"}
    if "AIZ8_fnc_teleport" in expr:
        return {"ok": True, "moved": "mahdi", "pos": [16207, 17297]}
    if "AIZ8_fnc_rename" in expr:
        return {"ok": True, "npc": "N2", "name": "Marek"}
    if "AIZ8_fnc_delete" in expr:
        return {"ok": True, "removed": 1}
    return t7.handler_v7(expr)


class H(t6.Harness):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v8
        self.reg = self.ctx["registry"]


# ===================================================================== model router
class TestModels(unittest.TestCase):
    def test_openai_conversion_roundtrip(self):
        msgs = [{"role": "user", "content": "go"},
                {"role": "assistant", "content": [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "ok"},
                                                  {"type": "tool_use", "id": "c1", "name": "radio", "input": {"message": "hi"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "radio sent"}]}]
        out, tools = zm.to_openai("sys", msgs, [{"name": "radio", "description": "d", "input_schema": {"type": "object"}}], True)
        self.assertEqual(out[0], {"role": "system", "content": "sys"})
        self.assertEqual(out[2]["tool_calls"][0]["function"]["name"], "radio")
        self.assertEqual(out[2]["reasoning_content"], "hmm")             # thinking + tools: must be sent back
        self.assertEqual(out[3], {"role": "tool", "tool_call_id": "c1", "content": "radio sent"})
        self.assertEqual(tools[0]["function"]["parameters"], {"type": "object"})
        r = zm.from_openai({"choices": [{"finish_reason": "tool_calls", "message": {
            "content": "", "reasoning_content": "r", "tool_calls": [{"id": "x", "function": {"name": "hold", "arguments": '{"reason": "q"}'}}]}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "prompt_cache_hit_tokens": 80}})
        self.assertEqual(r["stop_reason"], "tool_use")
        self.assertEqual(r["content"][-1]["input"], {"reason": "q"})
        self.assertEqual(r["usage"]["cache_read_input_tokens"], 80)

    def test_roles_thinking_and_fallbacks(self):
        cfg = rt.load_config(Path(tempfile.mkdtemp()) / "x.json")
        r = zm.Router(cfg, {"DEEPSEEK_API_KEY": "k1"})
        self.assertTrue(r.spec("director")["thinking"])
        self.assertFalse(r.spec("hq")["thinking"])
        self.assertEqual(r.spec("hq")["model"], "deepseek-flash")
        self.assertEqual(r.spec("coder")["provider"], "deepseek")             # no coder key -> main key
        r2 = zm.Router(cfg, {"DEEPSEEK_API_KEY": "k1", "CODER_API_KEY": "k2", "CODER_PROVIDER": "anthropic", "CODER_MODEL": "claude-x"})
        self.assertEqual((r2.spec("coder")["provider"], r2.spec("coder")["model"]), ("anthropic", "claude-x"))
        cfg["models"]["hq"] = {"provider": "openrouter", "model": "some/model"}
        r3 = zm.Router(cfg, {"DEEPSEEK_API_KEY": "k1"})
        self.assertEqual(r3.spec("hq")["provider"], "deepseek")              # no OpenRouter key -> falls back
        r4 = zm.Router(cfg, {"DEEPSEEK_API_KEY": "k1", "OPENROUTER_API_KEY": "k3"})
        self.assertEqual(r4.spec("hq")["provider"], "openrouter")

    def test_thinking_switch_in_request_body(self):
        sent = []
        c = zm.OpenAIChatClient("deepseek", "k")
        c.http.post = lambda body, timeout=None: sent.append(body) or {"choices": [{"finish_reason": "stop", "message": {"content": "hi"}}]}
        c.create("deepseek-flash", 500, "s", [{"role": "user", "content": "x"}], [], temperature=0.9, thinking=False)
        self.assertEqual(sent[0]["thinking"], {"type": "disabled"})
        self.assertEqual(sent[0]["temperature"], 0.9)
        c.create("deepseek-flash", 500, "s", [{"role": "user", "content": "x"}], [], temperature=0.9, thinking=True)
        self.assertEqual(sent[1]["thinking"], {"type": "enabled"})
        self.assertNotIn("temperature", sent[1])

    def test_keys_from_start_bat(self):
        d = Path(tempfile.mkdtemp())
        (d / "start_v009b.bat").write_text('set "DEEPSEEK_API_KEY=sk-a"\r\nset "OPENROUTER_API_KEY=PASTE-YOUR-KEY-HERE"\r\n'
                                          'set "CODER_API_KEY=sk-c"\r\nset "CODER_MODEL=claude-x"\r\n')
        import os
        for n in zm.KEY_NAMES:
            os.environ.pop(n, None)
        k = zm.load_keys(d, "start_v009b.bat")
        self.assertEqual(k, {"DEEPSEEK_API_KEY": "sk-a", "CODER_API_KEY": "sk-c", "CODER_MODEL": "claude-x"})


# ===================================================================== callouts
class TestCallouts(unittest.TestCase):
    def test_arma_protocol_is_dropped(self):
        for t in ["Injured", "Contact - infantry - 100m - Left", "2 - Regroup", "1 - Cease fire", "Contact - fast movers - 1.5km - Bearing 315.",
                  "Contact - AT soldier - 100m - Back", "Ready", "Reloading", "Roger"]:
            self.assertTrue(z.is_callout(t), t)
        for t in ["HQ we need a medic", "copy that, moving to the church", "where is marek?", "OVERLORD SMITE MAHDI", "hello"]:
            self.assertFalse(z.is_callout(t), t)

    def test_dispatch_filters(self):
        got = []

        class C:
            ctx = {}
            cfg = {"features": {}}

            def push(self, *a):
                got.append(a)
        w = t7.make_world()
        z.dispatch("AIZEUS_CHAT mahdi|Injured|3|0|1", w, None, rt.Assembler(), None, C(), {})          # callout
        z.dispatch("AIZEUS_CHAT Sean Warren|2 - Cease fire|1|1|0", w, None, rt.Assembler(), None, C(), {})
        z.dispatch("AIZEUS_CHAT Jack Evans|we hold here|1|0|0", w, None, rt.Assembler(), None, C(), {})  # AI unit, not a player
        z.dispatch("AIZEUS_CHAT mahdi|HQ need a lift", w, None, rt.Assembler(), None, C(), {})          # V2 duplicate line
        z.dispatch("AIZEUS_CHAT mahdi|HQ need a lift|1|1|1", w, None, rt.Assembler(), None, C(), {})     # typed, whatever sentenceType says
        z.dispatch("AIZEUS_CHAT mahdi|hello there|5|0|1", w, None, rt.Assembler(), None, C(), {})
        self.assertEqual(got, [("mahdi", "HQ need a lift", "side"), ("mahdi", "hello there", "direct")])


# ===================================================================== registry + live sync
class TestRegistry(unittest.TestCase):
    def test_entities_characters_states_events(self):
        r = Registry(None)
        r.add_entity("squad", "P1", "CSAT squad", "8 CSAT holding the chapel", "objective defenders", "east", [16200, 17300], "Telos", alive=8)
        r.add_character("N2", "Marek", "informant", "nervous baker", "officer sleeps in the church", relations="sister Anna", pos=[16210, 17310])
        r.add_character("N3", "Anna", "civilian", "calm", "her brother Marek is the baker", relations="brother Marek", pos=[16212, 17312])
        v = r.view([16000, 17300])
        self.assertIn("Marek [N2] informant | alive", v)
        self.assertIn("8 CSAT holding the chapel", v)
        self.assertEqual(r.lookup("marek")[0]["knowledge"], "officer sleeps in the church")
        self.assertEqual(r.lookup("Atlantis"), [])
        changes = apply_status(r, {"items": {"P1": {"exists": True, "kind": "group", "alive": 0},
                                             "N2": {"exists": True, "kind": "man", "alive": False, "pos": [1, 2]},
                                             "N3": {"exists": False}}})
        self.assertEqual(dict(changes), {"P1": "dead", "N2": "dead", "N3": "dead"})
        self.assertIn("is now dead", r.recent_events(3))
        self.assertIn("dead", r.view([16000, 17300]))                      # just died: still shown (5 min)
        self.assertEqual(r.live_keys(), [])

    def test_sqlite_file_and_fresh_start(self):
        d = Path(tempfile.mkdtemp())
        r = Registry(d / "w.db")
        r.add_entity("vehicle", "V1", "offroad", "players' car")
        self.assertTrue((d / "w.db").exists())
        r2 = Registry(d / "w.db", fresh=True)
        self.assertEqual(r2.counts()["entities"], 0)


# ===================================================================== general tools
class TestGeneralTools(unittest.TestCase):
    def setUp(self):
        self.h = H()

    def tearDown(self):
        self.h.close()

    def test_spawn_empty_little_bird_in_one_call(self):
        out = self.h.tools.run("spawn_vehicle", {"what": "AH-6M", "location": "player:mahdi", "crew": "none",
                                                 "description": "PLAYER 1's little bird"}, "director")
        self.assertIn("RHS_MELB_AH6M", out)
        self.assertIn("EMPTY", out)
        cmd = [c for c in self.h.mission.seen if "AIZ8_fnc_spawnVehicle" in c][-1]
        self.assertIn('"none"', cmd)
        self.assertEqual(self.h.reg.entity("V90")["description"], "PLAYER 1's little bird")

    def test_units_props_delete_teleport(self):
        self.assertIn("group P91", self.h.tools.run("spawn_units", {"what": "CSAT sniper", "count": 2, "location": "Telos"}, "director"))
        out = self.h.tools.run("set_properties", {"target": "V90", "refuel": True, "rearm": True}, "director")
        self.assertIn("refuel", out)
        self.assertIn('createHashMapFromArray [["refuel", true], ["rearm", true]]', self.h.mission.seen[-1])
        self.assertIn("removed 1", self.h.tools.run("delete_object", {"target": "V90", "reason": "x"}, "director"))
        self.assertIn("moved to", self.h.tools.run("teleport", {"target": "mahdi", "to": "Telos", "reason": "operator"}, "director"))
        self.assertIn('"player:mahdi"', self.h.mission.seen[-1])

    def test_no_match_says_so(self):
        self.assertTrue(self.h.tools.run("spawn_vehicle", {"what": "nothing like this", "location": "Telos"}, "director").startswith("NO_MATCH"))

    def test_punishment_authority(self):
        out = self.h.tools.run("smite", {"target": "mahdi", "mode": "kill", "reason": "PLAYER 1 asked"}, "director")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.assertIn("warning on", self.h.tools.run("smite", {"target": "mahdi", "mode": "warning", "reason": "trolling"}, "director"))
        self.h.ctx["god_mode"] = True
        self.assertIn("kill on", self.h.tools.run("smite", {"target": "mahdi", "mode": "kill", "reason": "operator order"}, "director"))
        self.assertIn("Zeus kill: PLAYER 1", self.h.reg.recent_events(2))

    def test_brief_npc_renames_and_registers(self):
        out = self.h.tools.run("brief_npc", {"npc": "N2", "name": "Marek", "role": "informant", "persona": "baker",
                                             "knowledge": "8 soldiers in the chapel", "relations": "sister Anna"}, "director")
        self.assertIn("in-game name is now Marek", out)
        self.assertIn("8 soldiers in the chapel", self.h.tools.run("lookup", {"text": "marek"}, "chat:hq"))
        self.assertTrue(self.h.tools.run("lookup", {"text": "Kostas"}, "chat:hq").startswith("NOT IN REGISTRY"))

    def test_god_mode_skips_governor(self):
        self.h.cfg["governor"]["force_actions_per_window"] = 0
        self.assertIn("REFUSED by governor", self.h.tools.run("spawn_units", {"what": "CSAT sniper", "location": "Telos"}, "director"))
        self.h.ctx["god_mode"] = True
        self.assertIn("group P91", self.h.tools.run("spawn_units", {"what": "CSAT sniper", "location": "Athira"}, "director"))

    def test_place_units_registers_squad_and_people(self):
        self.h.tools.run("place_units", {"composition": "civilians", "location": "Telos", "count": 2, "reason": "town life",
                                         "description": "goat farmers at the market"}, "director")
        v = self.h.reg.view([16207, 17297])
        self.assertIn("goat farmers at the market", v)
        self.assertIn("civilian", v)


# ===================================================================== god mode from orders
class TestGodMode(unittest.TestCase):
    def test_operator_order_sets_god_mode_for_that_cycle(self):
        seen = []
        c = t6.FakeClient([])
        h = H(client=c)
        try:
            h.cfg["admins"] = ["mahdi"]
            orig = z.run_llm

            def fake(ctx, *a, **k):
                seen.append((ctx.get("god_mode"), a[4][-300:]))
            z.run_llm = fake
            h.director.push_directive("spawn an AH-6M next to me")
            h.director.push_directive("(in-game from PLAYER 1) smite mahdi", "PLAYER 1")
            h.director.start()
            end = time.time() + 6
            while len(seen) < 2 and time.time() < end:
                time.sleep(0.05)
            h.director.stop()
            z.run_llm = orig
            self.assertEqual(seen[0][0], True)
            self.assertIn("GOD MODE ORDER", seen[0][1])
            self.assertEqual(seen[1][0], False)                       # a non-admin player's @zeus order is not god mode
            self.assertFalse(h.ctx["god_mode"])
        finally:
            h.close()


# ===================================================================== comms v2
class TestComms(unittest.TestCase):
    def test_batch_two_players_one_hq_call(self):
        c = t6.FakeClient([t6.reply(t6.tu("radio", {"message": "Copy both. Medic first, then the bird."})), t6.END])
        h = H(client=c)
        try:
            h.chat.push("mahdi", "HQ need a medic", "side")
            h.chat.push("PLAYER 1", "and a little bird pls", "side")
            first = h.chat._q.get()
            batch, voices = h.chat.collect(first, 0.3)
            self.assertEqual(len(batch), 2)
            h.chat.process_batch(batch)
            hq_calls = [x for x in c.calls if "radio" in x.get("tools", []) and len(x["msgs"]) == 1]
            self.assertEqual(len(hq_calls), 1)
            body = json.dumps(hq_calls[0]["msgs"])
            self.assertIn("mahdi [side]", body)
            self.assertIn("PLAYER 1 [side]", body)
        finally:
            h.close()

    def test_global_is_zeus_texting(self):
        c = t6.FakeClient([t6.reply(t6.tu("gm_say", {"message": "nah u dont get a jet lol"})), t6.END])
        h = H(client=c)
        try:
            h.chat.handle_group("zeus", [("PLAYER 1", "zeus give me a jet", "global")])
            self.assertIn("ZEUS", c.calls[0]["system"])
            self.assertIn("ask_director", c.calls[0]["tools"])
            self.assertNotIn("spawn_vehicle", c.calls[0]["tools"])                # comms only talks
            self.assertIn('"global"', [s for s in h.mission.seen if "AIZ5_fnc_gm" in s][-1])
        finally:
            h.close()

    def test_context_compresses_only_when_full(self):
        calls = []
        cc = CommsContext(None, max_tokens=200, keep_after=3, compress=lambda sysm, p: calls.append(p) or {"summary": "mahdi wants a medic; P1 trolls"})
        for i in range(5):
            cc.add("mahdi", f"short {i}")
        self.assertFalse(cc.maybe_compress())
        for i in range(40):
            cc.add("PLAYER 1", f"a much longer line number {i} about the little bird and marek")
        self.assertTrue(cc.maybe_compress())
        self.assertEqual(len(calls), 1)
        self.assertIn("mahdi wants a medic", cc.render())
        self.assertEqual(len(cc.lines), 3)
        self.assertFalse(cc.maybe_compress())                                     # refills before the next compression

    def test_npc_answers_from_registry(self):
        class Full(t6.FakeClient):
            def create(self, model, max_tokens, system, msgs, tools, temperature=None):
                r = super().create(model, max_tokens, system, msgs, tools, temperature)
                self.calls[-1]["system"] = system
                return r
        c = Full([t6.reply(t6.tu("npc_say", {"npc": "N40", "message": "Marek? He's at the chapel."})), t6.END])
        h = H(client=c)
        try:
            h.reg.add_character("N40", "Cpl. Hansen", "medic", "tired medic", "saw Marek go into the chapel")
            h.chat.handle("mahdi", "seen marek?", "direct")
            self.assertIn("saw Marek go into the chapel", c.calls[0]["system"] + json.dumps(c.calls[0]["msgs"]))
        finally:
            h.close()


# ===================================================================== events + budget + cost
class TestEventsBudget(unittest.TestCase):
    def test_killed_event_updates_registry_and_director(self):
        h = H()
        try:
            h.reg.add_entity("vehicle", "V7", "Ghost Hawk", "players' ride")
            internals = []
            h.director.push_internal = internals.append
            ev = json.dumps({"seq": 9, "type": "killed", "data": {"key": "V7", "name": "Ghost Hawk", "kind": "vehicle"}})
            z.dispatch(f"AIZ5_EVT 9 0 1 {ev}", h.world, h.bridge, rt.Assembler(), h.director, h.chat, {})
            self.assertEqual(h.reg.entity("V7")["state"], "destroyed")
            self.assertEqual(internals, [])
            ev = json.dumps({"seq": 10, "type": "killed", "data": {"name": "mahdi", "kind": "man", "player": True, "by": "PLAYER 1"}})
            z.dispatch(f"AIZ5_EVT 10 0 1 {ev}", h.world, h.bridge, rt.Assembler(), h.director, h.chat, {})
            self.assertTrue(internals and "player died" in internals[0])
        finally:
            h.close()

    def test_observation_is_capped(self):
        parts = ["=== DIRECTOR ===", "MEMORY:\n" + "x" * 20000, "OTHER"]
        out = z.cap_text(parts, "=== NEW ORDER ===", 3000)
        self.assertLessEqual(len(out), 3000 * 1.3 + 50)
        self.assertTrue(out.endswith("=== NEW ORDER ==="))

    def test_cached_tokens_are_cheap(self):
        tr = rt.ZeusTrace(Path(tempfile.mkdtemp()) / "t.jsonl")
        tr.record("hq", "x", [], 1, 1_000_000, 0, "deepseek-flash", cached=1_000_000)
        self.assertAlmostEqual(tr.summary()["total_cost_usd"], 0.006, places=3)


# ===================================================================== mission files
class TestMissionV008(unittest.TestCase):
    def test_v008_sqf(self):
        mdir = next((c for c in (ROOT.parent / "mission8",) if (c / "aizeus8.sqf").exists()), None)
        if mdir is None:
            self.skipTest("mission folder not next to the agent")
        for f in ("aizeus8.sqf", "aizeus8_init.sqf", "initPlayerLocal.sqf"):
            s = re.sub(r'"(?:[^"]|"")*"', '""', re.sub(r"//[^\n]*|/\*.*?\*/", "", (mdir / f).read_text(), flags=re.S))
            for a, b in ("()", "[]", "{}"):
                self.assertEqual(s.count(a), s.count(b), f"{f} {a}{b}")
        s8 = (mdir / "aizeus8.sqf").read_text()
        for fn in ("findClass", "spawnVehicle", "spawnUnits", "setProps", "delete", "teleport", "smite", "rename"):
            self.assertIn(f"AIZ8_fnc_{fn} = {{", s8)
        self.assertIn("EntityKilled", s8)
        ipl = (mdir / "initPlayerLocal.sqf").read_text()
        self.assertIn("AIZEUS_CHAT %1|%2|%3|%4|%5", ipl)
        self.assertNotIn("_sentenceType != 1", ipl)
        self.assertIn("aizeus8_init.sqf", (mdir / "init.sqf").read_text())


if __name__ == "__main__":
    unittest.main()
