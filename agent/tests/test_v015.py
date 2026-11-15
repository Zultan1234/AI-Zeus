"""V015 tests (no Arma, no API): ground awareness - scene contents in build_scene answers and scene_detail, move_to_spot,
area map text, place / replace vehicle, the post-spawn clip check, lookup that searches the world before "doesn't exist",
the faction guard, gated vision (no budget spent when the target is off screen), the design_operation crash fix - and
static checks on the V015 mission files."""
import re
import subprocess
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus14.oprecord import OpRecord  # noqa: E402
from zeus14.creative import OpsHistory  # noqa: E402
from zeus15.ground import Ground, area_text, label_match, scene_text  # noqa: E402
from zeus15.vision15 import Vision15  # noqa: E402
import test_v012 as t12  # noqa: E402
import test_v014 as t14  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"

ROWS = [[0, "cargo watchtower", "tower", "north", 9, 2, 1], [3, "water tower", "tower", "west", 14, 0, 2],
        [5, "sandbag bunker tower (2 floors)", "bunker", "east", 7, 2, 0], [8, "barracks", "building", "south", 12, 1, 0],
        [11, "Mk30 HMG .50", "gun", "centre", 2, 0, 0]]
INFO = {"ok": True, "name": "Checkpoint Towers", "pos": [16031, 17391], "rows": ROWS, "props": [["crate", 4], ["barrel", 2]],
        "posted": [[0, "P113", "top", 3], [5, "P113", "floor", 0]], "count": 35}
AREA = {"ok": True, "compound": [42, 30, [15190, 17360], 900],
        "walls": [["A1", "sandbag wall", [15180, 17350], 90, 24, 12, 250]],
        "sheds": [["A4", "shed", [15200, 17372], 0, 14, 8, 4, 18, 30]], "gates": [["A6", "bar gate", [15190, 17330], 30, 180]],
        "helipads": [], "buildings": [["A8", "cargo HQ (2 floors)", [15185, 17365], 2, 20, 8, 340, 1]],
        "vehicles": [["A9", "M977A4", "V25", [15195, 17355], 90, 6, 120]], "objects": 9}


def handler_v15(expr):
    t12.SENT.append(expr)
    if "AIZ15_fnc_sceneInfo" in expr:
        return dict(INFO)
    if "AIZ15_fnc_toSpot" in expr:
        return {"ok": True, "moved": 2, "object": "water tower", "spots": 2}
    if "AIZ15_fnc_areaMap" in expr:
        return dict(AREA)
    if "AIZ15_fnc_placeVeh" in expr:
        if '"inside"' in expr and "V99" in expr:
            return {"ok": False, "code": "DOES_NOT_FIT: the UH-60M does not fit inside"}
        return {"ok": True, "pos": [15192, 17361], "dir": 90, "mode": "inside", "tried": 14, "moved": 40, "drift": 0, "target": "shed"}
    if "AIZ15_fnc_replaceVeh" in expr:
        return {"ok": True, "key": "V200", "old": "HEMTT", "cls": "rhsusf_M1078A1P2_D_fmtv_usarmy", "name": "M1078A1P2", "pos": [15195, 17355],
                "dir": 90, "fits": True, "crew": 0}
    if "AIZ15_fnc_vehClear" in expr:
        return {"ok": True, "blocked": 3 if "V77" in expr else 0, "pos": [15100, 17300]}
    if "AIZ15_fnc_findNear" in expr:
        return [["water tower", [16050, 17402], 230, "", 270]] if "water tower" in expr else []
    if "AIZ15_fnc_factionConvert" in expr:
        return {"ok": True, "swapped": 5}
    if "aizeus_r2t" in expr and "version" in expr:
        return ""
    if "AIZ14_fnc_screenObjs" in expr:
        return {"ok": True, "objects": [], "menu": False, "cam": [0, 0], "dir": 0}
    if "hasInterface" in expr:
        return "mahdi"
    return t14.handler_v14(expr)


class H15(t14.H14):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v15
        self.ctx["ground"] = Ground()


class TestGroundText(unittest.TestCase):
    def test_scene_text(self):
        t = scene_text("C112", INFO)
        self.assertIn("#3 water tower (west side)", t)
        self.assertIn("NOBODY UP THERE", t)              # the V014 water tower: a marksman opportunity
        self.assertIn("2 floors", t)
        self.assertIn("1 posted (top)", t)
        self.assertIn("4x crate", t)

    def test_label_match(self):
        self.assertEqual(label_match(ROWS, "water tower"), 3)
        self.assertEqual(label_match(ROWS, "#5"), 5)
        self.assertEqual(label_match(ROWS, "the bunker"), 5)
        self.assertIsNone(label_match(ROWS, "church"))

    def test_area_text(self):
        t = area_text(AREA, "HQ")
        self.assertIn("COMPOUND around HQ: about 42 x 30 m", t)
        self.assertIn("A4 shed 14 x 8 m, roof 4 m high", t)
        self.assertIn("A1 sandbag wall 24 m long", t)
        self.assertIn("A9 M977A4 [V25]", t)

    def test_ground_find_and_brief(self):
        g = Ground()
        g.scene("C112", INFO)
        self.assertEqual(g.find("water tower")[0][0], "C112")
        g.fixed("P55 O_Soldier_F: was under the floor of barracks - lifted onto it")
        b = g.brief()
        self.assertIn("SCENES", b)
        self.assertIn("UNITS FIXED BY CODE", b)


class TestTools15(unittest.TestCase):
    def setUp(self):
        self.h = H15()
        self.t = self.h.tools

    def tearDown(self):
        self.h.close()

    def test_build_scene_lists_inside_and_small_size(self):
        t12.SENT.clear()
        out = self.t.run("build_scene", {"want": "mg_nest", "at": "Telos", "side": "east"}, "director")
        self.assertIn("scene C140 built", out)
        self.assertIn("INSIDE: C140", out)
        self.assertIn("water tower", out)
        self.assertIn("C140", self.h.ctx["ground"].scenes)

    def test_scene_detail_and_move_to_spot(self):
        self.assertIn("water tower", self.t.run("scene_detail", {"scene": "C112"}, "director"))
        out = self.t.run("move_to_spot", {"who": "P113", "scene": "C112", "object": "water tower", "where": "top"}, "director")
        self.assertIn("2 men of P113 now on the top of the water tower (#3)", out)
        self.assertTrue(any("AIZ15_fnc_toSpot" in s and ", 3, " in s for s in t12.SENT))

    def test_area_map_and_place_vehicle(self):
        self.assertIn("COMPOUND", self.t.run("area_map", {"near": "HQ"}, "director"))
        out = self.t.run("place_vehicle", {"vehicle": "V11", "mode": "inside", "near": "HQ"}, "director")
        self.assertIn("parked inside the compound", out)
        bad = self.t.run("place_vehicle", {"vehicle": "V99", "mode": "inside", "near": "HQ"}, "director")
        self.assertTrue(bad.startswith("FAILED: DOES_NOT_FIT"), bad)
        self.assertIn("don't claim it is there", bad)

    def test_replace_vehicle(self):
        out = self.t.run("replace_vehicle", {"vehicle": "V25", "with": "rhsusf_M1078A1P2_D_fmtv_usarmy"}, "director")
        self.assertIn("replaced by M1078A1P2 (V200) in the same spot", out)
        self.assertIn("The old one is gone", out)

    def test_clip_check_after_move(self):
        out = self.t._clear_vehicle("MOVED Hunter (V77) to [15100, 17300]")
        self.assertIn("code moved it", out)
        self.assertEqual(self.t._clear_vehicle("MOVED Hunter (V78) to x"), "MOVED Hunter (V78) to x")

    def test_lookup_finds_world_objects(self):
        out = self.t.run("lookup", {"text": "water tower"}, "director")
        self.assertTrue(out.startswith("NOT A REGISTERED ENTITY, BUT IT EXISTS"), out)
        none = self.t.run("lookup", {"text": "unicorn stable"}, "director")
        self.assertIn("don't argue it away", none)

    def test_faction_guard(self):
        self.h.ctx["faction_set"] = {"east": "rhs russian"}
        from collections import deque
        self.h.ctx["recent_chat"] = deque(["amsid: the snipers are vanilla brooo"])
        out = self.t.t_set_faction({"side": "east", "faction": "vanilla"}, "director")
        self.assertTrue(out.startswith("REFUSED"), out)
        self.h.ctx["recent_chat"].append("amsid: switch them back to vanilla please")
        self.assertFalse(self.t.t_set_faction({"side": "east", "faction": "vanilla"}, "director").startswith("REFUSED"))


class TestVision15(unittest.TestCase):
    def test_no_budget_when_off_screen(self):
        h = H15()
        try:
            v = Vision15(h.ctx, {"vision": {"enabled": True, "max_per_hour": 10}})
            h.ctx["vision"] = v
            out = v.look("is the truck clipping?", None, [15190, 17360])
            self.assertIn("not on the host's screen", out)
            self.assertEqual(len(v.calls), 0)
            self.assertFalse(v.r2t_available())
        finally:
            h.close()


class TestR2T(unittest.TestCase):
    def test_dll_and_source_ship(self):
        dll = ROOT / "extension" / "aizeus_r2t_x64.dll"
        self.assertTrue(dll.exists())
        b = dll.read_bytes()
        for sym in (b"RVExtensionVersion", b"RVExtensionArgs", b"RVExtensionGLock", b"RVExtensionGGetR2TTexture"):
            self.assertIn(sym, b)
        self.assertNotIn(b"d3d11.dll", b)            # no D3D import: device comes from the texture
        src = (ROOT / "mod_src" / "aizeus_r2t.c").read_text()
        self.assertIn("lk->vtbl[0](lk)", src)          # the lock is always released
        self.assertIn("g_async", src)                   # 1.1: callbacks may arrive later

    def test_api_flags_required(self):
        h = H15()
        try:
            v = Vision15(h.ctx, {"vision": {"enabled": True}})
            h.mission.handler = lambda e: "AIZeusR2T 1.0 lock:0 r2t:0" if "aizeus_r2t" in e else handler_v15(e)
            self.assertFalse(v.r2t_available())
            v.r2t_ok = None
            h.mission.handler = lambda e: "AIZeusR2T 1.0 lock:1 r2t:1" if "aizeus_r2t" in e else handler_v15(e)
            self.assertTrue(v.r2t_available())
        finally:
            h.close()

    def test_delivery_installs_r2t(self):
        import tempfile
        from zeus10 import delivery
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "arma3_x64.exe").write_bytes(b"x")
            ok, msg = delivery.install_extension(root, ROOT / "extension" / "aizeus_r2t_x64.dll")
            self.assertTrue(ok, msg)
            self.assertTrue((root / "aizeus_r2t_x64.dll").exists())


class TestCrashFix(unittest.TestCase):
    def test_none_story_and_briefing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            rec = OpRecord(Path(d) / "r.json")
            rec.start({"name": "Op", "story": None, "briefing": None, "concept": None, "phases": [{"name": "P1", "elements": []}]})
            self.assertIn("Op", rec.view("director"))
            OpsHistory(Path(d) / "h.json").add({"name": "Op", "concept": None}, "Telos")


class TestMission15(unittest.TestCase):
    def read(self, f):
        return (MISSION / f).read_text(encoding="utf-8")

    def test_loaded(self):
        self.assertIn('[] execVM "aizeus15_init.sqf";', self.read("init.sqf"))
        self.assertIn("aizeus15.sqf", self.read("aizeus15_init.sqf"))

    def test_functions_and_wiring(self):
        a = self.read("aizeus15.sqf")
        for fn in ("AIZ15_fnc_spots", "AIZ15_fnc_manifest", "AIZ15_fnc_sceneInfo", "AIZ15_fnc_footBlocked", "AIZ15_fnc_compPlace",
                   "AIZ15_fnc_postPeople", "AIZ15_fnc_toSpot", "AIZ15_fnc_checkUnit", "AIZ15_fnc_swapFaction", "AIZ15_fnc_areaMap",
                   "AIZ15_fnc_placeVeh", "AIZ15_fnc_replaceVeh", "AIZ15_fnc_vehClear", "AIZ15_fnc_findNear", "AIZ15_fnc_r2tShot",
                   "AIZ15_fnc_factionConvert"):
            self.assertIn(fn + " = {", a)
        self.assertIn("AIZ14_fnc_compPlace = AIZ15_fnc_compPlace;", a)
        self.assertIn("sleep 1.5;", a)                 # people after the scene settled
        self.assertNotRegex(a, r"forEach \[[^\]]*\] select")

    def test_balanced(self):
        for f in ("aizeus15.sqf", "aizeus15_init.sqf"):
            code = re.sub(r'"(?:[^"]|"")*"', '""', rt.strip_sqf_comments(self.read(f)))
            stack, pairs = [], {")": "(", "]": "[", "}": "{"}
            for ch in code:
                if ch in "([{":
                    stack.append(ch)
                elif ch in pairs:
                    self.assertTrue(stack and stack.pop() == pairs[ch], f)
            self.assertFalse(stack, f)

    @unittest.skipUnless(shutil.which("sqflint"), "sqflint not installed")
    def test_lint(self):
        r = subprocess.run(["sqflint", str(MISSION / "aizeus15.sqf")], capture_output=True, text=True, timeout=120)
        self.assertNotIn("Traceback", r.stderr)
        errs = [l for l in r.stdout.splitlines() if ":error:" in l and "isnotequalto" not in l]
        self.assertEqual(errs, [])


class TestWiring15(unittest.TestCase):
    def test_tools_and_prompt(self):
        for k in ("scene_detail", "move_to_spot", "area_map", "place_vehicle", "replace_vehicle"):
            self.assertIn(k, z.T)
        self.assertIn("Tools15", [c.__name__ for c in z.Tools.__mro__])
        self.assertIn("KNOW THE GROUND LIKE A HUMAN ZEUS", z.DIRECTOR_SYS)
        z.DIRECTOR_SYS.format(**{k: "" for k in re.findall(r"(?<!\{)\{([a-z_]+)\}(?!\})", z.DIRECTOR_SYS)})
        self.assertEqual(z.VERSION, "V020")


if __name__ == "__main__":
    unittest.main()
