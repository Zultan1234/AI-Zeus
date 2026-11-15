"""V016 tests (no Arma, no API): the AI camera by cropping a framed picture out of a screenshot - finding the frame,
rejecting wrong / covered / blank frames, the build vs play rules, placements checked by the camera, look for chat roles
only after a player asked - and static checks on the V016 mission files."""
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw  # noqa: E402

import zeus_v020 as z  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus16.camera16 import COLOURS, LOOK_INTENT, CamPolicy, Vision16, find_panel  # noqa: E402
import test_v012 as t12  # noqa: E402
import test_v015 as t15  # noqa: E402

rt.QUIET = True
z.cprint = lambda *a, **k: None
MISSION = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V020P.Altis"
W, H, PX, B = 2560, 1440, 280, 4


def screen(colour=(255, 0, 255), cover=False, blank=False, px=PX):
    """A fake 1440p screenshot with the framed picture bottom-right (like AIZ16_fnc_camShow draws it)."""
    img = Image.new("RGB", (W, H), (90, 110, 80))
    d = ImageDraw.Draw(img)
    for i in range(0, W, 40):                       # some scenery
        d.line([(i, 0), (i + 300, H)], fill=(120, 140, 160), width=3)
    x0, y0 = W - px - B - 24, H - px - B - 24
    d.rectangle([x0 - B, y0 - B, x0 + px + B - 1, y0 + px + B - 1], fill=colour)
    inner = Image.new("RGB", (px, px), (0, 0, 0) if blank else (60, 90, 50))
    if not blank:
        di = ImageDraw.Draw(inner)
        di.rectangle([100, 120, 180, 160], fill=(200, 200, 190))      # "a car"
        di.rectangle([20, 20, 60, 260], fill=(140, 120, 100))         # "a wall"
    img.paste(inner, (x0, y0))
    if cover:
        d.rectangle([x0 - 40, y0 + 50, x0 + 120, y0 + 200], fill=(30, 30, 30))   # a window over the left edge
    rect = [x0 / W, y0 / H, px / W, px / H]
    return img, rect


class TestFindPanel(unittest.TestCase):
    def test_crops_the_inside(self):
        img, rect = screen()
        pic, why = find_panel(img, 0, rect)
        self.assertIsNone(why)
        self.assertTrue(PX - 6 <= pic.width <= PX and PX - 6 <= pic.height <= PX, pic.size)
        self.assertNotIn(COLOURS[0], [pic.getpixel((0, 0)), pic.getpixel((pic.width - 1, pic.height - 1))])

    def test_cyan_frame_and_no_hint(self):
        img, _rect = screen(colour=(0, 255, 255))
        pic, why = find_panel(img, 1, None)
        self.assertIsNone(why)
        self.assertGreater(pic.width, 250)

    def test_wrong_colour_is_a_stale_box(self):
        img, rect = screen(colour=(255, 0, 255))
        pic, why = find_panel(img, 1, rect)
        self.assertIsNone(pic)
        self.assertIn("not found", why)

    def test_covered_frame(self):
        img, rect = screen(cover=True)
        pic, why = find_panel(img, 0, rect)
        self.assertIsNone(pic)
        self.assertIn("not closed", why)

    def test_blank_picture(self):
        img, rect = screen(blank=True)
        pic, why = find_panel(img, 0, rect)
        self.assertIsNone(pic)
        self.assertIn("blank", why)

    def test_wrong_size(self):
        img, rect = screen(px=120)
        pic, why = find_panel(img, 0, [rect[0], rect[1], PX / W, PX / H])
        self.assertIsNone(pic)
        self.assertIn("wrong size", why)

    def test_scaled_screenshot_still_found(self):
        # the rect is in fractions, so a screenshot taken at another scale still matches
        img, rect = screen()
        small = img.resize((W * 2 // 3, H * 2 // 3), Image.NEAREST)
        pic, why = find_panel(small, 0, rect)
        self.assertIsNone(why)
        self.assertGreater(pic.width, 150)


class FakePacing:
    def __init__(self, why="normal"):
        self.why = why

    def state(self):
        return {"why": self.why}


class FakeState:
    def __init__(self, pos):
        self.pos = pos

    def players(self):
        return [{"name": "mahdi", "pos": p} for p in self.pos]


class TestPolicy(unittest.TestCase):
    def mk(self, players, why="normal"):
        ctx = {"state": FakeState(players), "pacing": FakePacing(why)}
        return CamPolicy(ctx, {"vision": {"cam": {"play_gap_s": 90, "play_per_hour": 3, "build_per_hour": 2}}})

    def test_build_phase_when_players_far(self):
        p = self.mk([[0, 0]])
        ok, ph, _ = p.allow("scene", [1000, 0])
        self.assertTrue(ok)
        self.assertEqual(ph, "build")
        p.record("scene", ph)
        p.record("scene", ph)
        self.assertFalse(p.allow("scene", [1000, 0])[0])            # build budget

    def test_setting_up_an_operation(self):
        p = self.mk([[0, 0]])
        self.assertEqual(p.phase([200, 0])[0], "play")
        p.building()
        self.assertEqual(p.phase([200, 0])[0], "build")
        self.assertEqual(p.phase([50, 0])[0], "play")              # players are right there

    def test_play_phase_is_rare(self):
        p = self.mk([[0, 0]])
        ok, ph, why = p.allow("scene", [40, 0])
        self.assertFalse(ok)                                       # no scene checks while players play
        ok, ph, _ = p.allow("verify", [40, 0])
        self.assertTrue(ok)
        p.record("verify", ph)
        ok, _ph, why = p.allow("verify", [40, 0])
        self.assertFalse(ok)
        self.assertIn("s ago", why)

    def test_never_in_a_fight(self):
        p = self.mk([[0, 0]], why="players in contact - let the fight play out")
        ok, _ph, why = p.allow("verify", [40, 0])
        self.assertFalse(ok)
        self.assertIn("fight", why)
        self.assertTrue(p.allow("asked", [40, 0])[0])              # a player asking still gets it
        self.assertTrue(p.allow("operator", [40, 0])[0])

    def test_intent_words(self):
        for s in ("can you see if the car is next to the truck", "check if the heli is inside", "did it work?",
                  "take a look at the checkpoint", "does it look right"):
            self.assertTrue(LOOK_INTENT.search(s), s)
        for s in ("give us a car", "lol", "where are the enemies"):
            self.assertFalse(LOOK_INTENT.search(s), s)


def handler_v16(expr):
    t12.SENT.append(expr)
    if "AIZ16_fnc_keyInfo" in expr:
        return {"ok": True, "pos": [15192, 17361, 21], "r": 3.1, "name": "Offroad", "cls": "C_Offroad_01_F", "veh": True, "dir": 90}
    if "AIZ16_fnc_camShow" in expr:
        col = int(re.search(r",\s*(\d)\] call AIZ16_fnc_camShow", expr).group(1))
        return {"ok": True, "token": 1, "colour": col, "rect": [0.9, 0.78, 0.1, 0.19], "camZ": 15, "dist": 13, "bearing": 180, "view": "over"}
    if "AIZ16_fnc_camHide" in expr:
        return True
    return t15.handler_v15(expr)


class H16(t15.H15):
    def __init__(self, players=((15000, 17000),), verdict=None, **kw):
        super().__init__(**kw)
        self.mission.handler = handler_v16
        cfg = {"vision": {"enabled": True, "cam": {"mode": "auto", "play_gap_s": 90}}}
        v = Vision16(self.ctx, cfg)
        v._host = lambda: "mahdi"
        v.cam_shot = lambda tgt, view="over", size=4.0: (Image.new("RGB", (280, 280), (60, 90, 50)), None,
                                                         {"camZ": 15, "dist": 13, "bearing": 180})
        self.asked_text = []

        def ask(text, b64):
            self.asked_text.append(text)
            return verdict or {"verdict": "ok", "summary": "the offroad stands beside the other offroad, on its wheels"}
        v._ask_cam = ask
        v.policy.ctx = {"state": FakeState([list(p) for p in players]), "pacing": FakePacing()}
        self.ctx["vision"] = v
        self.v = v


class TestToolsCamera(unittest.TestCase):
    def test_place_vehicle_is_checked(self):
        h = H16()
        try:
            out = h.tools.run("place_vehicle", {"vehicle": "V25", "mode": "near", "near": "Telos", "expect": "next to the other offroad"},
                              "director")
            self.assertIn("CAMERA CHECK: [AI camera] ok", out)
            self.assertIn("next to the other offroad", h.asked_text[-1])
            self.assertIn("Offroad", h.asked_text[-1])
        finally:
            h.close()

    def test_problem_must_be_fixed(self):
        h = H16(verdict={"verdict": "issues", "summary": "the offroad is inside the wall", "issues": [{"problem": "clipping into the wall"}]})
        try:
            out = h.tools.run("place_vehicle", {"vehicle": "V25", "mode": "along", "target": "A1"}, "director")
            self.assertIn("FIX IT", out)
        finally:
            h.close()

    def test_second_check_while_playing_is_skipped(self):
        h = H16(players=((15190, 17350),))                         # a player right there = play phase
        try:
            first = h.tools.run("place_vehicle", {"vehicle": "V25", "mode": "near"}, "director")
            self.assertIn("CAMERA CHECK", first)
            second = h.tools.run("place_vehicle", {"vehicle": "V25", "mode": "under", "target": "A4"}, "director")
            self.assertIn("camera check skipped", second)
        finally:
            h.close()

    def test_verify_no(self):
        h = H16()
        try:
            out = h.tools.run("place_vehicle", {"vehicle": "V25", "mode": "near", "verify": "no"}, "director")
            self.assertNotIn("CAMERA", out)
        finally:
            h.close()

    def test_failed_placement_is_not_looked_at(self):
        h = H16()
        try:
            out = h.tools.run("place_vehicle", {"vehicle": "V99", "mode": "inside", "near": "HQ"}, "director")
            self.assertTrue(out.startswith("FAILED"), out)
            self.assertEqual(h.asked_text, [])
        finally:
            h.close()

    def test_chat_role_looks_only_when_asked(self):
        h = H16()
        try:
            out = h.tools.run("look", {"question": "is the car next to the truck?", "at": "V25"}, "chat:zeus")
            self.assertTrue(out.startswith("REFUSED"), out)
            h.v.player_report("amsid", "can you see if the car is next to the truck")
            out = h.tools.run("look", {"question": "is the car next to the truck?", "at": "V25"}, "chat:zeus")
            self.assertTrue(out.startswith("[AI camera]"), out)
            self.assertIsNotNone(h.v.policy.recently_asked())       # V017: one request = up to two looks
            h.tools.run("look", {"question": "and now?", "at": "V25"}, "chat:zeus")
            self.assertIsNone(h.v.policy.recently_asked())
        finally:
            h.close()

    def test_scene_queue_uses_camera_while_setting_up(self):
        h = H16(players=((0, 0),))
        try:
            h.v.queue.append({"key": "C112", "name": "Checkpoint", "pos": [16031, 17391], "t": time.time() - 10})
            q = h.v.queue[0]
            ok, ph, _ = h.v.policy.allow("scene", q["pos"])
            self.assertTrue(ok)
            self.assertEqual(ph, "build")
        finally:
            h.close()


class TestMission16(unittest.TestCase):
    def read(self, f):
        return (MISSION / f).read_text(encoding="utf-8")

    def test_loaded_last(self):
        init = self.read("init.sqf")
        self.assertIn('execVM "aizeus16_init.sqf"', init)
        self.assertGreater(init.index("aizeus16_init"), init.index("aizeus15_init"))
        self.assertIn("aizeus16.sqf", self.read("aizeus16_init.sqf"))

    def test_colours_match(self):
        s = self.read("aizeus16.sqf")
        self.assertIn("AIZ16_camColors = [[1, 0, 1, 1], [0, 1, 1, 1]]", s)
        self.assertEqual(COLOURS, [(255, 0, 255), (0, 255, 255)])
        for k in ("AIZ16_fnc_camShow", "AIZ16_fnc_camHide", "AIZ16_fnc_keyInfo", "isPipEnabled", "isGameFocused", "findDisplay 312"):
            self.assertIn(k, s)

    def test_balanced(self):
        for f in ("aizeus16.sqf", "aizeus16_init.sqf"):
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
        for f in ("aizeus16.sqf", "aizeus16_init.sqf"):
            r = subprocess.run(["sqflint", str(MISSION / f)], capture_output=True, text=True, timeout=120)
            self.assertNotIn("Traceback", r.stderr)
            errs = [ln for ln in r.stdout.splitlines() if ":error:" in ln and "isnotequalto" not in ln]
            self.assertEqual(errs, [], f)


class TestWiring16(unittest.TestCase):
    def test_wiring(self):
        self.assertIn("Tools16", [c.__name__ for c in z.Tools.__mro__])
        self.assertEqual(z.VERSION, "V020")
        for role in ("zeus", "hq", "gm"):
            self.assertIn("look", z.ROLE_TOOLS[role])
        self.assertIn("expect", z.T["place_vehicle"]["input_schema"]["properties"])
        self.assertIn("THE AI CAMERA", z.DIRECTOR_SYS)
        z.DIRECTOR_SYS.format(**{k: "" for k in re.findall(r"(?<!\{)\{([a-z_]+)\}(?!\})", z.DIRECTOR_SYS)})
        import json
        cfg = json.loads((ROOT / "config.json").read_text())
        self.assertEqual(cfg["vision"]["cam"]["mode"], "auto")
        self.assertIn("ALTIS_V020", cfg["mission_dir"])


if __name__ == "__main__":
    unittest.main()
