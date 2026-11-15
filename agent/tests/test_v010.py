"""V010 tests: delivery (all channels, stateless DLL, gap resend), chat from anywhere, rescue flow, action rulebook,
checked shortcut, tactics officer, decoration v2 and the new skills."""
import ctypes
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
def _find_mission():
    try:
        p = Path(json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("mission_dir", ""))
        if p.is_dir():
            return p
    except (OSError, ValueError):
        pass
    for p in (ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis", ROOT.parent / "mission"):
        if p.exists():
            return p
    return ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"


MISSION = _find_mission()


def mission_file(name):
    p = MISSION / name
    return p.read_text(encoding="utf-8") if p.exists() else None


def bridge():
    m, d = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    return rt.Bridge(m, 2, dll_dir=d), m / "aizeus5", d


def parse_inbox(text):
    """A tiny reader for the inbox format [[n,"code"],...] (SQF strings: "" is an escaped quote)."""
    out, i = [], 0
    for m in re.finditer(r'\[(\d+),"((?:[^"]|"")*)"\]', text):
        out.append((int(m.group(1)), m.group(2).replace('""', '"')))
    return out


# ===================================================================== 1. delivery
class TestBridgeChannels(unittest.TestCase):
    def test_every_command_goes_to_all_channels(self):
        b, mdir, ddir = bridge()
        n = b.send('hint "a"; // a comment', "x")
        for d in (mdir, ddir):
            body = (d / f"c_{n}.sqf").read_text()
            self.assertIn('hint "a";', body)
            self.assertNotIn("//", body)                    # DLL / inbox run compile without the preprocessor
            self.assertEqual(parse_inbox((d / "inbox.sqf").read_text())[-1], (n, body))
        self.assertTrue((ddir / "probe.sqf").exists())       # the mission detects the game-folder link with it

    def test_inbox_keeps_the_last_24(self):
        b, mdir, _ = bridge()
        ns = [b.send(f"x = {i};", "x") for i in range(30)]
        got = [n for n, _ in parse_inbox((mdir / "inbox.sqf").read_text())]
        self.assertEqual(got, ns[-24:])

    def test_quotes_survive_the_inbox(self):
        b, mdir, _ = bridge()
        n = b.send('hint "say ""hi""";', "x")
        self.assertIn('hint "say ""hi""";', dict(parse_inbox((mdir / "inbox.sqf").read_text()))[n])

    def test_run_command_is_deleted_from_the_extension_folder_only(self):
        b, mdir, ddir = bridge()
        n = b.send("x = 1;", "x")
        z.dispatch(f"AIZ5_BEGIN {n}", rt.WorldState(), b, rt.Assembler(), None, None, {})
        z.dispatch(f"AIZ5_END {n}", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertFalse((ddir / f"c_{n}.sqf").exists())
        self.assertTrue((mdir / f"c_{n}.sqf").exists())     # a restarted mission finds its place with these

    def test_start_cleans_the_extension_folder_but_numbering_continues(self):
        m, d = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (d / "c_77.sqf").write_text("stale")
        b = rt.Bridge(m, 2, dll_dir=d)
        self.assertEqual(b._n, 78)
        self.assertFalse((d / "c_77.sqf").exists())          # never run commands from an earlier session

    def test_gap_resends_once_under_a_new_number(self):
        b, mdir, ddir = bridge()
        n = b.send("hint 'lost';", "x")
        z.dispatch(f"AIZ5_GAP {n}", rt.WorldState(), b, rt.Assembler(), None, None, {})
        m = b.resent.get(n)
        self.assertIsNotNone(m)
        self.assertGreater(m, n)
        self.assertIn("hint 'lost';", (ddir / f"c_{m}.sqf").read_text())
        z.dispatch(f"AIZ5_GAP {n}", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b._n, m + 1)                        # not twice

    def test_query_follows_its_resend(self):
        b, _, ddir = bridge()
        import threading
        res = {}

        def ask():
            res["r"] = b.query("1+1", timeout=3)
        t = threading.Thread(target=ask)
        t.start()
        time.sleep(0.2)
        n = b._n - 1
        qid = re.search(r'"(Q\d+_\d+)"', (ddir / f"c_{n}.sqf").read_text()).group(1)
        b.resend(n)
        m = b.resent[n]
        b.on_marker("BEGIN", m)
        b.on_reply(qid, {"ok": True, "v": 2})
        b.on_marker("END", m)
        t.join(3)
        self.assertEqual(res["r"], {"ok": True, "v": 2})

    def test_heartbeat_reports_the_channel(self):
        b, _, _ = bridge()
        z.dispatch("AIZ5_HB 12 dll", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b.mode, "dll")
        self.assertGreaterEqual(b._n, 12)
        z.dispatch("AIZ5_BRIDGE root \\aizeus_cmd\\", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b.mode, "root")
        z.dispatch("AIZ5_HB 13 none", rt.WorldState(), b, rt.Assembler(), None, None, {})
        self.assertEqual(b.mode, "root")

    def test_heartbeat_prunes_unreadable_commands(self):
        b, mdir, ddir = bridge()
        n1, n2 = b.send("a=1;", "x"), b.send("b=2;", "x")
        old = time.time() - 120
        os.utime(ddir / f"c_{n1}.sqf", (old, old))
        b.resync(n2)                                          # the mission waits for n2: n1 will never be read
        self.assertFalse((ddir / f"c_{n1}.sqf").exists())
        self.assertTrue((ddir / f"c_{n2}.sqf").exists())

    def test_comment_stripper_keeps_strings(self):
        s = rt.strip_sqf_comments('a = "//keep"; // drop\n/* drop */ b = \'/*keep*/\';')
        self.assertIn('"//keep"', s)
        self.assertIn("'/*keep*/'", s)
        self.assertNotIn("drop", s)


def build_extension():
    so = Path(tempfile.gettempdir()) / "aizeus_v011_test.so"
    src = ROOT / "mod_src" / "aizeus_ext.c"
    if os.name == "nt" or os.system(f"gcc -O2 -shared -fPIC -o '{so}' '{src}' 2>/dev/null") != 0:
        return None
    return ctypes.CDLL(str(so))


class TestStatelessExtension(unittest.TestCase):
    """The agent writes commands, the extension reads them the way the mission's EachFrame loop does."""

    def setUp(self):
        self.lib = build_extension()
        if self.lib is None:
            self.skipTest("no C compiler here")
        self.d = tempfile.mkdtemp()
        os.environ["AIZEUS_BRIDGE_DIR"] = self.d

    def tearDown(self):
        os.environ.pop("AIZEUS_BRIDGE_DIR", None)

    def call(self, s, size=10240):
        buf = ctypes.create_string_buffer(size)
        self.lib.RVExtension(buf, size, s.encode())
        return buf.value.decode("utf-8")

    def read_all(self, n, size=10240):
        out, off = "", 0
        for _ in range(500):
            r = self.call(f"read|{n}|{off}", size)
            if r == "-1":
                return None
            total, nxt, chunk = r.split("|", 2)
            out += chunk
            if int(nxt) <= off or int(nxt) >= int(total):
                return out
            off = int(nxt)
        return out

    def test_version_dir_and_missing(self):
        self.assertEqual(self.call("version"), "AIZeusBridge 2.0")
        self.assertEqual(self.call("dir").rstrip("/\\"), self.d.rstrip("/\\"))
        self.assertEqual(self.call("read|5|0"), "-1")
        self.assertEqual(self.call("next|1"), "-1")
        self.assertEqual(self.call("last"), "-1")

    def test_big_utf8_command_in_chunks_and_read_only(self):
        b = rt.Bridge(Path(tempfile.mkdtemp()), 2, dll_dir=self.d)
        big = 'y = "äöü";' * 3000
        n1, n2 = b.send(big, "big"), b.send("hint 'two';", "small")
        self.assertEqual(self.call(f"next|{n1}"), str(n1))
        self.assertEqual(self.call(f"next|{n1 + 1}"), str(n2))
        self.assertEqual(self.call("last"), str(n2))
        got = self.read_all(n1, size=4096)
        self.assertIn('y = "äöü";' * 10, got)
        self.assertEqual(got.count('y = "äöü";'), 3000)       # nothing lost or split at the chunk edges
        self.assertEqual(self.read_all(n1), got)             # stateless: the same read twice gives the same text
        self.assertTrue((Path(self.d) / f"c_{n1}.sqf").exists())   # read-only: the agent deletes, not the DLL


class TestMissionImporter(unittest.TestCase):
    def setUp(self):
        self.core = mission_file("aizeus5_core.sqf")
        self.init = mission_file("aizeus5_init.sqf")
        if self.core is None:
            self.skipTest("mission folder not next to the agent")

    def test_importer_starts_before_waiting_for_other_modules(self):
        self.assertLess(self.init.index("call AIZ5_fnc_startImporter"), self.init.index("waitUntil"))

    def test_all_channels_and_gap_skip(self):
        for s in ('"aizeus" callExtension format ["read|%1|%2"', '"\\aizeus_cmd\\"', "inbox.sqf", 'AIZ5_dir + "c_"',
                  "AIZ5_GAP", '"next|%1"', '"last"', "AIZeusBridge 2"):
            self.assertIn(s, self.core, s)

    def test_counter_advances_before_running(self):
        body = self.core[self.core.index('if (_code isEqualTo "") exitWith { [_n] call AIZ5_fnc_gapCheck };'):]
        self.assertLess(body.index("AIZ5_seq = _n + 1;"), body.index("call compile _code;"))

    def test_old_stateful_calls_are_gone(self):
        for s in ('callExtension "init"', '"chunks|', '"done|'):
            self.assertNotIn(s, self.core)


class TestDelivery(unittest.TestCase):
    def test_install_copies_and_detects_up_to_date(self):
        from zeus10 import delivery
        root = Path(tempfile.mkdtemp())
        src = Path(tempfile.mkdtemp()) / "aizeus_x64.dll"
        src.write_bytes(b"MZ-test")
        ok, msg = delivery.install_extension(root, src)
        self.assertTrue(ok)
        self.assertEqual((root / "aizeus_x64.dll").read_bytes(), b"MZ-test")
        ok, msg = delivery.install_extension(root, src)
        self.assertIn("up to date", msg)
        ok, msg = delivery.install_extension(None, src)
        self.assertFalse(ok)
        self.assertIn("arma_dir", msg)

    def test_arma_root_from_rpt_header(self):
        from zeus10 import delivery
        d = Path(tempfile.mkdtemp())
        game = Path(tempfile.mkdtemp())
        (d / "Arma3_x64_2026.rpt").write_text(f'== {game}\\arma3_x64.exe\n')
        self.assertEqual(delivery.find_arma_root(str(d), str(game)), game)      # configured wins

    def test_built_dll_is_shipped(self):
        dll = ROOT / "extension" / "aizeus_x64.dll"
        self.assertTrue(dll.exists())
        self.assertEqual(dll.read_bytes()[:2], b"MZ")
        self.assertIn(b"AIZeusBridge 2.0", dll.read_bytes())


# ===================================================================== 2. chat from anywhere
class FakeChat:
    def __init__(self):
        self.got = []

    def push(self, who, what, ch):
        self.got.append((who, what, ch))


class TestChatFromAnywhere(unittest.TestCase):
    def world(self, names=("Sami",)):
        w = rt.WorldState()
        w.players = lambda: [{"name": n} for n in names]
        return w

    def test_relayed_vehicle_chat_reaches_the_chat_agent(self):
        c, w = FakeChat(), self.world()
        z.dispatch("AIZEUS_CHAT Sami|anyone hear me?|4|0|1|1", w, bridge()[0], rt.Assembler(), None, c, {})
        self.assertEqual(c.got, [("Sami", "anyone hear me?", "vehicle")])
        self.assertIn("Sami", w.in_vehicle)

    def test_player_flag_lets_a_new_player_through(self):
        c = FakeChat()
        z.dispatch("AIZEUS_CHAT Amir|hello|5|0|1|0", self.world(), bridge()[0], rt.Assembler(), None, c, {})
        self.assertEqual(c.got[0][2], "direct")
        z.dispatch("AIZEUS_CHAT Rifleman|hello|5|0|0|0", self.world(), bridge()[0], rt.Assembler(), None, c, {})
        self.assertEqual(len(c.got), 1)                   # AI talking, not a player

    def test_duplicate_from_host_and_relay_counts_once(self):
        c, w, seen = FakeChat(), self.world(), {}
        for ln in ("AIZEUS_CHAT Sami|hi hq|1|0|1|0", "AIZEUS_CHAT Sami|hi hq|1|0|1|1"):
            z.dispatch(ln, w, bridge()[0], rt.Assembler(), None, c, seen)
        self.assertEqual(len(c.got), 1)

    def test_passenger_answers_direct_chat_in_a_car(self):
        w = {"inVehicle": "Hunter", "civilians": [{"npc": "N1", "name": "Maria", "dist": 2, "inMyVehicle": True},
                                                 {"npc": "N2", "name": "Bob", "dist": 9}]}
        role, npc = z.route("direct", "are you ok?", w, 15)
        self.assertEqual((role, npc["npc"]), ("npc", "N1"))

    def test_outside_the_car_only_5m_hear_you(self):
        w = {"inVehicle": "Hunter", "civilians": [{"npc": "N2", "name": "Bob", "dist": 9}]}
        self.assertEqual(z.route("direct", "hey", w, 15)[0], "nobody")
        w["inVehicle"] = ""
        self.assertEqual(z.route("direct", "hey", w, 15)[0], "npc")

    def test_vehicle_channel_goes_to_ai_crew_else_hq(self):
        w = {"inVehicle": "Hunter", "soldiers": [{"npc": "S1", "side": "WEST", "friendly": True, "dist": 1, "inMyVehicle": True}]}
        self.assertEqual(z.route("vehicle", "driver, go left", w, 15), ("soldier", w["soldiers"][0]))
        self.assertEqual(z.route("vehicle", "hq, sitrep", {"inVehicle": "Hunter"}, 15)[0], "hq")

    def test_mission_relays_chat_to_the_server(self):
        ipl, ctx = mission_file("initPlayerLocal.sqf"), mission_file("aizeus5_core.sqf")
        if ipl is None:
            self.skipTest("mission folder not next to the agent")
        self.assertIn('remoteExec ["AIZ10_fnc_chatIn", 2]', ipl)
        self.assertIn("AIZ10_fnc_chatIn", mission_file("aizeus10.sqf"))
        self.assertIn("allUnits select", ctx)              # passengers are found
        self.assertIn('"inMyVehicle"', ctx)
        self.assertIn('"inMyVehicle"', mission_file("aizeus7.sqf"))


# ===================================================================== 3. rescue flow
class TestRescueFlow(unittest.TestCase):
    def setUp(self):
        self.s10, self.s9 = mission_file("aizeus10.sqf"), mission_file("aizeus9.sqf")
        if self.s10 is None:
            self.skipTest("mission folder not next to the agent")

    def test_freed_hostage_escorts_and_boards(self):
        self.assertIn("AIZ10_fnc_onFreed", self.s9)
        for s in ("assignAsCargo", "orderGetIn", "time - _waitT > 15", "AIZ10_fnc_seatNow", "moveOut", "fullCrew [_v, \"\", true]"):
            self.assertIn(s, self.s10, s)

    def test_turret_seats_count_and_driver_never(self):
        seats = self.s10[self.s10.index("AIZ10_fnc_freeSeats = {"):self.s10.index("AIZ10_fnc_seatNow = {")]
        self.assertNotIn('"driver"', seats)
        self.assertIn('"turret"', seats)
        self.assertNotIn('emptyPositions "cargo"', self.s9)

    def test_hostage_is_obvious(self):
        for s in ("G_Blindfold_01_black_F", "BIS_fnc_taskCreate", "(hostage):", "the hostage. Hold SPACE", "hostage_rescued", "hostage_died"):
            self.assertIn(s, self.s10, s)
        self.assertIn("Free %1 (hostage)", self.s9)
        self.assertIn("AIZ10_fnc_hostageMark", self.s9)

    def test_rescue_events_reach_the_director(self):
        pushed = []

        class D:
            memory = type("M", (), {"operation": None, "open_orders": lambda self: []})()

            def push_internal(self, t):
                pushed.append(t)
        payload = json.dumps({"seq": 1, "type": "hostage_rescued", "data": {"name": "Maria", "key": "N4"}})
        z.dispatch(f"AIZ5_EVT 1 0 1 {payload}", rt.WorldState(), bridge()[0], rt.Assembler(), D(), None, {})
        self.assertTrue(any("RESCUED" in p for p in pushed))


# ===================================================================== 4. action rulebook + checked shortcut
from zeus10.rules import Rulebook  # noqa: E402
from zeus10 import shortcut as zs  # noqa: E402


def facts(players=1, roles=(), items=(), vehicles=(), objects=(), wounded=(), under_fire=False, in_vehicle=False, side="WEST"):
    ps = [{"name": "Sami", "dist": 0, "self": True}]
    for i in range(players - 1):
        ps.append({"name": f"P{i}", "dist": 4})
    for r in roles:
        ps[0][r] = True
    for it in items:
        ps[0][it] = True
    return {"ok": True, "player": "Sami", "side": side, "inVehicle": in_vehicle, "underFire": under_fire, "players": ps,
            "vehicles": list(vehicles), "objects": list(objects), "wounded": list(wounded)}


def book():
    d = Path(tempfile.mkdtemp())
    return Rulebook(ROOT / "actions.json", d / "learned.json")


class TestActionRules(unittest.TestCase):
    def test_classify_by_words(self):
        b = book()
        self.assertEqual(b.classify("sets up the mortar here")[:2], ("place_object", "mortar"))
        self.assertEqual(b.classify("repair the hunter")[0], "repair_vehicle")
        self.assertEqual(b.classify("put the mortar on the truck")[0], "attach_load")      # attach, not place
        self.assertEqual(b.classify("lift the tank with my hands")[0], "impossible")
        self.assertEqual(b.classify("defuse the IED carefully")[0], "defuse_explosive")
        self.assertIsNone(b.classify("dance with the old man")[0])

    def test_small_item_alone_is_fine(self):
        b = book()
        ru = b.decide("place_object", "mortar", facts())
        self.assertEqual((ru.verdict, ru.cls), ("done", "B_Mortar_01_F"))
        self.assertEqual(b.decide("place_object", "mortar", facts(side="EAST")).cls, "O_Mortar_01_F")

    def test_medium_item_needs_two_or_a_vehicle(self):
        b = book()
        ru = b.decide("place_object", "hmg", facts())
        self.assertEqual((ru.verdict, ru.code), ("refused", "need_people"))
        self.assertIn("1 more player", b.reply(ru, "Sami"))
        self.assertEqual(b.decide("place_object", "hmg", facts(players=2)).verdict, "timed")
        self.assertEqual(b.decide("place_object", "hmg", facts(vehicles=[{"key": "V1", "kind": "car", "dist": 8}])).verdict, "timed")

    def test_heavy_needs_engineer_too(self):
        b = book()
        ru = b.decide("place_object", "hesco", facts(players=4))
        self.assertEqual(ru.code, "need_role")
        self.assertEqual(b.decide("place_object", "hesco", facts(players=4, roles=["Engineer"])).verdict, "timed")

    def test_repair_needs_engineer_and_toolkit_and_says_who_has_it(self):
        b = book()
        car = {"key": "V3", "name": "Hunter", "kind": "car", "dist": 3, "damage": 0.6, "canMove": False}
        f = facts(players=2, vehicles=[car])
        f["players"][1].update(Engineer=True, name="Ahmad", dist=6)
        f["players"][1]["ToolKit"] = False
        ru = b.decide("repair_vehicle", None, facts(vehicles=[car]))
        self.assertEqual(ru.code, "need_role")
        f2 = facts(vehicles=[car])
        f2["players"].append({"name": "Ahmad", "dist": 40, "Engineer": True})
        self.assertIn("Ahmad is an engineer, 40 m away", b.reply(b.decide("repair_vehicle", None, f2), "Sami"))
        ok = b.decide("repair_vehicle", None, facts(roles=["Engineer"], items=["ToolKit"], vehicles=[car]))
        self.assertEqual((ok.verdict, ok.seconds), ("timed", 20))
        fast = b.decide("repair_vehicle", None, facts(roles=["Engineer"], items=["ToolKit"],
                                                      vehicles=[car, {"key": "V9", "kind": "truck", "dist": 20, "repair": True}]))
        self.assertEqual(fast.seconds, 10)

    def test_flip_depends_on_mass(self):
        b = book()
        quad = {"key": "V1", "name": "Quad", "kind": "car", "dist": 2, "mass": 300, "upright": -0.9}
        truck = {"key": "V2", "name": "HEMTT", "kind": "truck", "dist": 2, "mass": 10000, "upright": 0.1}
        self.assertEqual(b.decide("flip_vehicle", None, facts(vehicles=[quad])).code, "need_people")
        self.assertEqual(b.decide("flip_vehicle", None, facts(players=2, vehicles=[quad])).verdict, "timed")
        self.assertEqual(b.decide("flip_vehicle", None, facts(players=2, vehicles=[truck])).code, "need_people")
        self.assertEqual(b.decide("flip_vehicle", None, facts(players=4, vehicles=[truck])).verdict, "timed")
        upright = dict(quad, upright=1)
        self.assertEqual(b.decide("flip_vehicle", None, facts(players=2, vehicles=[upright])).code, "not_needed")

    def test_risky_defuse_shows_the_same_odds(self):
        b = book()
        mine = {"key": "T1", "name": "IED", "kind": "mine", "dist": 2}
        self.assertEqual(b.decide("defuse_explosive", None, facts(objects=[mine])).code, "need_role")
        eng = b.decide("defuse_explosive", None, facts(roles=["Engineer"], items=["ToolKit"], objects=[mine]))
        spec = b.decide("defuse_explosive", None, facts(roles=["ExplosiveSpecialist"], items=["ToolKit"], objects=[mine]))
        fire = b.decide("defuse_explosive", None, facts(roles=["ExplosiveSpecialist"], items=["ToolKit"], objects=[mine], under_fire=True))
        self.assertEqual((eng.chance, spec.chance, round(fire.chance, 2)), (0.75, 0.95, 0.75))
        self.assertIn("75% chance", b.reply(eng, "Sami"))

    def test_same_situation_same_answer_five_times(self):
        b = book()
        for f, ty, obj in [(facts(), "place_object", "mortar"), (facts(), "place_object", "hmg"),
                           (facts(players=3), "flip_vehicle", None), (facts(), "impossible", None)]:
            answers = {(b.decide(ty, obj, f).key(), b.reply(b.decide(ty, obj, f), "Sami")) for _ in range(5)}
            self.assertEqual(len(answers), 1)

    def test_learned_ruling_is_reused(self):
        b = book()
        b.learn("Sweep the floor with a broom", "other")
        self.assertEqual(b.classify("sweep the floor with a broom")[::2], ("other", "learned"))
        b2 = Rulebook(ROOT / "actions.json", b.learned_path)
        self.assertEqual(b2.classify("SWEEP the floor with a broom!")[0], "other")

    def test_in_vehicle_and_impossible(self):
        b = book()
        self.assertEqual(b.decide("place_object", "mortar", facts(in_vehicle=True)).code, "in_vehicle")
        self.assertEqual(b.decide("place_object", "container", facts(players=4)).code, "impossible")


class FakeTools:
    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}
        self.reg = None
        self.bridge = self

    def run(self, name, args, who="x"):
        self.calls.append((name, args))
        a = self.answers.get(name, "ok")
        return a.pop(0) if isinstance(a, list) else a

    def query(self, expr, timeout=None, spawn=False):
        self.calls.append(("query", expr))
        if "AIZ10_fnc_vehStatus" in expr:
            return self.answers.get("vehStatus", [])
        if "AIZ10_fnc_actionCheck" in expr:
            return self.answers.get("facts", facts())
        return {"ok": True, "units": ["N1"]}

    def _register(self, *a, **k):
        pass


class FakeState:
    def __init__(self, players=None, units=10):
        self._p = players or [{"name": "Sami", "alive": True, "side": "WEST", "vehicle": ""}]
        self.state = {"aiUnitsAlive": units}

    def players(self):
        return self._p


def shortcut(tools=None, cfg=None, state=None):
    ctx = {"tools": tools or FakeTools(), "state": state or FakeState(), "permissions": {}}
    c = {"hq_persona": {"callsign": "Overlord"}, "admins": [], "governor": {"max_ai_units": 70}}
    c.update(cfg or {})
    return zs.Shortcut(ctx, c, log=lambda *a: None), ctx


class TestShortcutParse(unittest.TestCase):
    def test_requests(self):
        p = zs.parse
        self.assertEqual(p("give me a car").kind, "vehicle")
        self.assertEqual(p("can I get a little bird please").args["model"], "MH-9 Hummingbird")
        self.assertEqual(p("send a medic").kind, "medic")
        self.assertEqual(p("we need ammo").kind, "resupply")
        self.assertEqual(p("drop us a launcher crate").args["kind"], "launchers")
        self.assertEqual(p("extract me to Kavala by helicopter").args, {"dest": "Kavala", "vehicle": "spawn_helicopter"})
        self.assertEqual(p("send two soldiers to join me").args, {"role": "rifleman", "count": 2})
        self.assertEqual(p("I need a sniper to join me").args["role"], "sniper")
        self.assertEqual(p("send engineers to fix the hunter").kind, "engineers")

    def test_not_requests(self):
        for t in ("hello guys", "where are the enemies?", "don't send a car", "send a car and then attack the town",
                  "send enemies at me", "give me a tank", "start an operation", "hello medic", "nice job hq"):
            self.assertIsNone(zs.parse(t), t)


class TestShortcutChecks(unittest.TestCase):
    def test_vehicle_then_limit_with_wait_time(self):
        t = FakeTools({"spawn_vehicle": "Hunter (B_MRAP_01_F, key V12) spawned EMPTY at [1,2]"})
        sc, _ = shortcut(t)
        self.assertTrue(sc.handle("Sami", "give me a car"))
        self.assertEqual(t.calls[0][0], "spawn_vehicle")
        self.assertIn("Copy, Hunter dropped off", t.calls[-1][1]["message"])
        t.calls.clear()
        self.assertTrue(sc.handle("Sami", "give me a car"))
        self.assertNotIn("spawn_vehicle", [c[0] for c in t.calls])
        self.assertIn("next one in", t.calls[-1][1]["message"])

    def test_one_alive_vehicle(self):
        t = FakeTools({"spawn_vehicle": "Hunter (B_MRAP_01_F, key V12) spawned", "vehStatus": [["V12", True, 40]]})
        sc, _ = shortcut(t, {"limits": {"vehicle": {"every_s": 0}}})
        sc.handle("Sami", "give me a car")
        t.calls.clear()
        sc.handle("Sami", "give me a car")
        self.assertIn("still have a vehicle", t.calls[-1][1]["message"])
        t.answers["vehStatus"] = [["V12", False, -1]]
        t.calls.clear()
        sc.handle("Sami", "give me a car")
        self.assertEqual(t.calls[1][0], "spawn_vehicle")

    def test_admin_skips_limits(self):
        t = FakeTools({"spawn_vehicle": "x key V1 spawned"})
        sc, _ = shortcut(t, {"admins": ["Sami"]})
        sc.handle("Sami", "give me a car")
        sc.handle("Sami", "give me a car")
        self.assertEqual([c[0] for c in t.calls].count("spawn_vehicle"), 2)

    def test_director_permissions(self):
        t = FakeTools()
        sc, ctx = shortcut(t)
        ctx["permissions"] = {"helicopters": False}
        sc.handle("Sami", "give me a helicopter")
        self.assertIn("no helicopters", t.calls[-1][1]["message"])
        ctx["permissions"] = {"vehicles": "none"}
        sc.handle("Sami", "give me a car")
        self.assertIn("no vehicles", t.calls[-1][1]["message"])

    def test_retry_once_then_honest_and_director(self):
        t = FakeTools({"arsenal_box": ["FAILED: x", "FAILED: y"]})
        pushed = []
        sc, ctx = shortcut(t)
        ctx["director"] = type("D", (), {"push_internal": lambda self, m: pushed.append(m)})()
        self.assertTrue(sc.handle("Sami", "we need ammo"))
        self.assertEqual([c[0] for c in t.calls].count("arsenal_box"), 2)
        self.assertIn("couldn't get that to you", t.calls[-1][1]["message"])
        self.assertTrue(pushed)

    def test_medic_tries_nearby_help_first(self):
        t = FakeTools({"nearby_help": "NO_FRIENDLY_NEAR: nobody", "send_support": "support S1 tasked"})
        sc, _ = shortcut(t)
        sc.handle("Sami", "send a medic")
        names = [c[0] for c in t.calls]
        self.assertLess(names.index("nearby_help"), names.index("send_support"))
        sc.handle("Sami", "send a medic")
        self.assertIn("one at a time", t.calls[-1][1]["message"])

    def test_already_in_vehicle_and_down(self):
        sc, _ = shortcut(FakeTools(), state=FakeState([{"name": "Sami", "alive": True, "side": "WEST", "vehicle": "B_MRAP_01_F"}]))
        self.assertIn("already in a vehicle", sc.blocked("Sami", zs.Request("vehicle", {"kind": "car"})))
        sc, _ = shortcut(FakeTools(), state=FakeState([{"name": "Sami", "alive": False, "side": "WEST", "vehicle": ""}]))
        self.assertIn("down", sc.blocked("Sami", zs.Request("crate", {"kind": "ammo"})))

    def test_soldiers_cap_per_player(self):
        sc, _ = shortcut(FakeTools(), {"limits": {"soldiers": {"every_s": 0}}})
        sc.handle("Sami", "send four soldiers to join me")
        self.assertIn("4 is the most", sc.blocked("Sami", zs.Request("soldiers", {"role": "rifleman", "count": 1})))

    def test_not_a_request_is_left_to_hq(self):
        t = FakeTools()
        sc, _ = shortcut(t)
        self.assertFalse(sc.handle("Sami", "how are you doing overlord"))
        self.assertEqual(t.calls, [])


class TestActionDesk(unittest.TestCase):
    def desk(self, f):
        from zeus10.desk import ActionDesk
        t = FakeTools({"facts": f})
        ctx = {"tools": t, "client": None}
        return ActionDesk(ctx, {}, book(), log=lambda *a: None), t

    def said(self, t):
        return [c[1] for c in t.calls if c[0] == "query" and "AIZ5_fnc_gm" in c[1]]

    def test_small_place_runs_now(self):
        d, t = self.desk(facts())
        self.assertTrue(d.handle("Sami", "sets up the mortar"))
        self.assertTrue(any("AIZ10_fnc_actionDo" in c[1] and "B_Mortar_01_F" in c[1] for c in t.calls if c[0] == "query"))

    def test_refusal_is_repeated_word_for_word(self):
        d, t = self.desk(facts())
        d.handle("Sami", "set up the hmg")
        d.handle("Sami", "set up the hmg")
        s = self.said(t)
        self.assertEqual(len(s), 2)
        self.assertEqual(s[0], s[1])

    def test_timed_action_and_result(self):
        car = {"key": "V3", "name": "Hunter", "kind": "car", "dist": 3, "damage": 0.6, "canMove": False}
        d, t = self.desk(facts(roles=["Engineer"], items=["ToolKit"], vehicles=[car]))
        self.assertTrue(d.handle("Sami", "repair the hunter"))
        q_ = [c[1] for c in t.calls if c[0] == "query" and "AIZ10_fnc_timedAction" in c[1]][0]
        self.assertIn('"repair"', q_)
        self.assertIn('"V3"', q_)
        aid = re.search(r'\["(A\d+)"', q_).group(1)
        self.assertEqual(d.on_result({"id": aid, "ok": True}), "Done - she runs again.")
        self.assertIsNone(d.on_result({"id": aid, "ok": True}))      # only once

    def test_unknown_action_without_model_goes_to_the_game_master(self):
        d, t = self.desk(facts())
        self.assertFalse(d.handle("Sami", "tells a joke to the farmer"))


# ===================================================================== 5. tactics officer
from zeus10 import tactics as zt  # noqa: E402


def officer(diff=1.0, **kw):
    return zt.TacticsOfficer({"bridge": None, "state": None}, {"tactics": dict({"difficulty": diff}, **kw), "hq_persona": {}},
                             log=lambda *a: None)


def grp(key, pos, alive=6, size=6, contact=False, task="", age=9999, vehicle="", static=False, hold=False, dist=None):
    d = dist if dist is not None else round(((pos[0]) ** 2 + (pos[1]) ** 2) ** 0.5)
    return {"key": key, "pos": pos, "alive": alive, "size": size, "contact": contact, "task": task, "taskAge": age,
            "vehicle": vehicle, "static": static, "hold": hold, "dist": d}


PLAYERS = [{"name": "Sami", "pos": [0, 0], "speed": 0, "damage": 0}]


class TestTactics(unittest.TestCase):
    def test_geometry(self):
        self.assertEqual(zt.compass(zt.bearing([0, 0], [0, 100])), "north")
        self.assertEqual(zt.largest_gap([]), 360)
        self.assertEqual(round(zt.largest_gap([0, 90, 180, 270])), 90)
        self.assertEqual(zt.axes([10, 20, 200]), 2)

    def test_broken_group_retreats_away(self):
        o = officer()
        ds = o.decide({"players": PLAYERS, "groups": [grp("P1", [0, 300], alive=1, size=6, contact=True)]}, now=1000)
        self.assertEqual(ds[0]["task"], "retreat")
        self.assertGreater(ds[0]["pos"][1], 300)                 # further away, same side

    def test_players_in_building_get_cleared(self):
        o = officer()
        pl = [dict(PLAYERS[0], indoors=True, building=[5, 5])]
        ds = o.decide({"players": pl, "groups": [grp("P1", [0, 200], contact=True)]}, now=1000)
        self.assertEqual((ds[0]["task"], ds[0]["pos"]), ("cqb", [5, 5]))

    def test_strong_group_in_contact_flanks(self):
        o = officer()
        ds = o.decide({"players": PLAYERS, "groups": [grp("P1", [0, 400], contact=True)]}, now=1000)
        self.assertEqual(ds[0]["task"], "assault")
        self.assertIn("flank", ds[0]["why"])

    def test_max_two_attack_directions(self):
        o = officer(max_axes=2)
        gs = [grp("P1", [0, 500], task="hunt"), grp("P2", [500, -100], task="hunt"), grp("P3", [-500, -100], contact=True)]
        ds = o.decide({"players": PLAYERS, "groups": gs}, now=1000)
        self.assertNotIn("P3", [d["key"] for d in ds if d["task"] in zt.OFFENSIVE])

    def test_never_close_the_last_escape_gap(self):
        o = officer()
        ring = [grp(f"R{i}", [round(400 * __import__("math").sin(__import__("math").radians(a))),
                              round(400 * __import__("math").cos(__import__("math").radians(a)))], task="camp", hold=True)
                for i, a in enumerate([0, 70, 140, 210])]
        new = grp("P9", [-386, 103], contact=True)          # would sit in the last gap (around 285 deg)
        ds = o.decide({"players": PLAYERS, "groups": ring + [new]}, now=1000)
        self.assertNotIn("P9", [d["key"] for d in ds if d["task"] in zt.OFFENSIVE])

    def test_recovery_window_after_a_player_goes_down(self):
        o = officer()
        pl = [dict(PLAYERS[0], down=True)]
        ds = o.decide({"players": pl, "groups": [grp("P1", [0, 400], contact=True, task="hunt")]}, now=1000)
        self.assertEqual(ds[0]["task"], "camp")
        ds = o.decide({"players": PLAYERS, "groups": [grp("P2", [0, 400], contact=True)]}, now=1030)
        self.assertEqual(ds, [])                              # still inside the 60 s window

    def test_leaves_held_static_and_fresh_groups_alone(self):
        o = officer()
        gs = [grp("P1", [0, 300], contact=True, hold=True), grp("P2", [0, 300], contact=True, static=True),
              grp("P3", [0, 300], contact=True, task="creep", age=30)]
        self.assertEqual(o.decide({"players": PLAYERS, "groups": gs}, now=1000), [])

    def test_difficulty_zero_means_plain_behaviour_and_choice_is_stable(self):
        self.assertEqual(officer(0.0).decide({"players": PLAYERS, "groups": [grp("P1", [0, 400], contact=True)]}, now=1000), [])
        o = officer(0.5)
        a = [o.clever("P7", 1000 + i) for i in range(10)]
        self.assertEqual(len(set(a)), 1)                      # same 2-minute window -> same choice

    def test_big_moves_are_announced_once(self):
        o = officer()
        ds = [{"task": "assault", "bearing": 45, "vehicle": ""}, {"task": "hunt", "bearing": 50, "vehicle": ""}]
        self.assertIn("north-east", o.warning(ds, 1000))
        self.assertIsNone(o.warning(ds, 1010))

    def test_mission_side_lambs_with_fallback(self):
        s10 = mission_file("aizeus10.sqf")
        if s10 is None:
            self.skipTest("mission folder not next to the agent")
        for f in ("taskRush", "taskHunt", "taskCreep", "taskGarrison", "taskCQB", "taskCamp", "taskPatrol", "taskAssault", "taskArtillery", "taskReset"):
            self.assertIn(f"lambs_wp_fnc_{f}", s10, f)
        self.assertIn('isClass (configFile >> "CfgPatches" >> "lambs_wp")', s10)
        self.assertIn("AIZ10_fnc_vanillaWp", s10)


# ===================================================================== 6/7. decoration v2 + skills
class FakeBridgeTools:
    """Runs the real Tools class against a recording bridge."""

    def __init__(self, reply=None):
        self.sent, self.reply = [], reply or {"ok": True}

    def query(self, expr, timeout=None, spawn=False):
        self.sent.append(expr)
        return self.reply(expr) if callable(self.reply) else self.reply


def real_tools(reply=None):
    b = FakeBridgeTools(reply)
    w = rt.WorldState()
    w.resolve = lambda v, *a: [1000.0, 2000.0, 0.0]
    ctx = {"state": w, "bridge": b, "memory": rt.Memory(Path(tempfile.mkdtemp()) / "m.json", 45), "permissions": {}}
    t = z.Tools(ctx, dict(rt.DEFAULT_CONFIG))
    return t, b, ctx


class TestSkills(unittest.TestCase):
    def test_every_skill_has_a_tool_and_an_sqf_function(self):
        from zeus10.tools10 import SKILLS10
        s10 = mission_file("aizeus10.sqf") or ""
        fn = {"convoy": "convoy", "road_ambush": "roadAmbush", "ied": "ied", "minefield": "minefield", "mortar_team": "mortarTeam",
              "sniper_team": "sniperTeam", "qrf": "qrf", "vehicle_patrol": "vehiclePatrol", "hvt": "hvt", "downed_aircraft": "downedAircraft",
              "defend_position": "defendPosition", "surrender": "surrender", "interrogate": "interrogate", "civilian_life": "civilianLife"}
        self.assertEqual(len(SKILLS10), 14)
        for k in SKILLS10:
            self.assertIn(k, z.T)
            self.assertIn(k, z.director_tools(rt.DEFAULT_CONFIG))
            if s10:
                self.assertIn(f"AIZ10_fnc_{fn[k]} = {{", s10, k)

    def test_skill_calls_its_function_with_resolved_positions(self):
        t, b, _ = real_tools(lambda e: {"ok": True, "group": "P4", "vehicles": ["V1", "V2"], "start": [1, 2], "eta_s": 300})
        out = t.run("convoy", {"from": "Kavala", "to": "Pyrgos", "side": "east", "vehicles": 2, "reason": "test"}, "director")
        self.assertIn("convoy P4", out)
        self.assertIn("[1000,2000]", b.sent[-1].replace(" ", ""))
        self.assertIn("AIZ10_fnc_convoy", b.sent[-1])

    def test_skill_failure_is_reported(self):
        t, b, _ = real_tools({"ok": False, "code": "NO_TALL_BUILDING"})
        self.assertTrue(t.run("sniper_team", {"location": "Kavala", "reason": "t"}, "director").startswith("FAILED"))

    def test_permissions_and_group_behaviour(self):
        t, b, ctx = real_tools(lambda e: {"ok": True, "group": "P3", "task": "cqb", "via": "lambs"})
        t.run("set_permissions", {"helicopters": False, "reason": "no air yet"}, "director")
        self.assertEqual(ctx["permissions"], {"helicopters": False})
        out = t.run("group_behaviour", {"group": "P3", "behaviour": "cqb", "location": "Kavala", "reason": "t"}, "director")
        self.assertIn("cqb", out)
        self.assertTrue(any("AIZ10_fnc_holdGroup" in e for e in b.sent))

    def test_new_decoration_templates_exist_on_both_sides(self):
        from zeus9.ambience import TEMPLATES
        s10 = mission_file("aizeus10.sqf") or ""
        new = ["mortar_pit", "aa_site", "field_hospital", "refugee_camp", "wreck_site", "comms_tower", "fuel_depot", "vehicle_park",
               "roadblock_burning", "sniper_nest", "ied_lane", "observation_post"]
        for k in new:
            self.assertIn(k, TEMPLATES)
            if s10:
                self.assertIn(f'["{k}", [', s10)

    def test_designer_decorates_objectives(self):
        from zeus6.designer import PhaseRunner
        calls = []

        class T:
            def run(self, name, args, who):
                calls.append((name, args))
                return "ok"
        pr = PhaseRunner(T(), rt.WorldState(), None, lambda *a: None)
        ph = {"name": "p1", "trigger": "start", "deployed": False,
              "elements": [{"type": "objective", "id": "O1", "name": "Telos", "pos": "Telos", "kind": "clear"}]}
        pr.deploy(ph)
        time.sleep(0.3)
        self.assertIn(("ambience", {"area": "Telos", "intent": calls[-1][1]["intent"], "level": 2}), calls)

    def test_cleanup_removes_far_old_dressing(self):
        from zeus9.ambience import AmbienceOfficer
        b = FakeBridgeTools({"ok": True, "removed": 5})
        w = rt.WorldState()
        w.players = lambda: [{"name": "Sami", "pos": [0, 0]}]
        amb = AmbienceOfficer({"state": w, "tools": type("T", (), {"bridge": b})()}, {"ambience": {}})
        amb.placed = [{"template": "camp", "pos": [5000, 0], "key": "A1", "t": 0}, {"template": "camp", "pos": [100, 0], "key": "A2", "t": 0},
                      {"template": "camp", "pos": [6000, 0], "key": "A3", "t": time.time()}]
        self.assertEqual(amb.cleanup(), ["A1"])
        self.assertEqual([p["key"] for p in amb.placed], ["A2", "A3"])


# ===================================================================== SQF static checks on every mission file
class TestMissionSqf(unittest.TestCase):
    """Bug shapes that broke earlier live sessions, checked on every .sqf file (only Arma can prove the rest)."""

    @staticmethod
    def strip(code):
        return rt.strip_sqf_comments(code)

    def files(self):
        if not MISSION.exists():
            self.skipTest("mission folder not next to the agent")
        return sorted(MISSION.glob("*.sqf"))

    def test_balanced_brackets_and_strings(self):
        for f in self.files():
            code = self.strip(f.read_text(encoding="utf-8"))
            code = re.sub(r'"(?:[^"]|"")*"', '""', code)
            code = re.sub(r"'(?:[^']|'')*'", "''", code)
            stack = []
            pairs = {")": "(", "]": "[", "}": "{"}
            for i, ch in enumerate(code):
                if ch in "([{":
                    stack.append((ch, i))
                elif ch in ")]}":
                    self.assertTrue(stack and stack[-1][0] == pairs[ch], f"{f.name}: unbalanced '{ch}' near: {code[max(0, i - 80):i + 20]!r}")
                    stack.pop()
            self.assertEqual(stack, [], f"{f.name}: unclosed {stack[-1:]} near {code[stack[-1][1]:stack[-1][1] + 80]!r}" if stack else "")

    def test_no_unary_precedence_traps(self):
        bad = re.compile(r"\bsleep\s+\([^()]*\)\s*(max|min|[*/+-])\s")
        for f in self.files():
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(bad.search(line), f"{f.name}:{n} 'sleep (a) max b' sleeps a: {line.strip()}")

    def test_v010_functions_are_defined_once(self):
        s10 = mission_file("aizeus10.sqf")
        if s10 is None:
            self.skipTest("mission folder not next to the agent")
        names = re.findall(r"^(AIZ10_fnc_\w+) = \{", s10, re.M)
        self.assertEqual(len(names), len(set(names)), [n for n in names if names.count(n) > 1])
        used = set(re.findall(r"AIZ10_fnc_\w+", s10 + mission_file("aizeus9.sqf") + mission_file("initPlayerLocal.sqf")))
        for u in used:
            self.assertIn(u, names, f"{u} is called but never defined")
        agent_code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "zeus10").glob("*.py")) + (ROOT / "zeus_v020.py").read_text(encoding="utf-8")
        for u in set(re.findall(r"AIZ10_fnc_\w+", agent_code)):
            self.assertIn(u, names, f"the agent calls {u} but the mission never defines it")

    def test_init_loads_v10(self):
        self.assertIn('execVM "aizeus10_init.sqf"', mission_file("init.sqf") or 'execVM "aizeus10_init.sqf"')


class TestFastPathBeforeBatching(unittest.TestCase):
    def test_request_inside_a_batch_window_skips_the_batch(self):
        got = []

        class SC:
            def handle(self, who, text, channel="side"):
                got.append(text)
                return text.startswith("give")
        ctx = {"state": rt.WorldState(), "memory": rt.Memory(Path(tempfile.mkdtemp()) / "m.json", 45), "shortcut": SC(), "desk": None}
        cfg = dict(rt.DEFAULT_CONFIG)
        chat = z.ChatAgent(ctx, cfg)
        chat._q.put(("Amir", "give me a car", "side"))
        batch, voices = chat.collect(("Sami", "hq, what's the plan?", "side"), window=0.3)
        self.assertEqual([b[1] for b in batch], ["hq, what's the plan?"])   # the request was answered, not batched
        self.assertEqual(got, ["give me a car"])
        self.assertTrue(chat.fast_path("Sami", "give me a car", "global"))   # V011: global chat requests use the quick path too


if __name__ == "__main__":
    unittest.main()
