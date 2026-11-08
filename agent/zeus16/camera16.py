"""V016: the AI camera by CROPPING a small framed picture out of a screenshot, and when the agent is allowed to use it.

Why: the V015 R2T read-back through the extension never delivered a picture (RVExtensionGGetR2TTexture answered once per
session at best, and that texture was black). But the camera itself always rendered - the host saw HQ from above in the
corner thumbnail. So: the mission shows that picture for about a second in a small framed box in the bottom-right corner
(AIZ16_fnc_camShow), the agent screenshots the Arma window, finds the frame by its colour and cuts out the inside. The
frame colour alternates magenta / cyan per shot, so an old box is never taken for the new one. The host's view never moves.

When (CamPolicy) - the host is PLAYING on that screen, so the box must not become a distraction:
  * BUILD phase (the target is far from every player, or an operation is being set up and nobody is near it yet):
    new scenes and placements are checked freely (build_per_hour).
  * PLAY phase (a player is near): only when needed - after a placement the players asked for ("park the car next to the
    other one"), never in a fight, at most one automatic look every play_gap_s, play_per_hour in total.
  * A player ASKING to look ("can you see if...", "check the car", "does it look right") - asked_per_hour.
  * Console /cam - always.
"""
from __future__ import annotations

import math
import re
import sys
import threading
import time
from pathlib import Path

from zeus14.vision import _find_window, jpeg_b64
from zeus15.vision15 import Vision15

# Windows: real pixels, not scaled ones (the window rect and the screenshot must agree on 125-150 % display scaling)
if sys.platform == "win32":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass

COLOURS = [(255, 0, 255), (0, 255, 255)]          # must match AIZ16_camColors in aizeus16.sqf
LOOK_INTENT = re.compile(
    r"\b(look at|take a look|have a look|look again|can you see|do you see|you see (it|that|the)|check (if|whether|that|it|on|the|again)|"
    r"did it work|does (it|that|this) look|how does (it|that) look|is (it|that) (there|parked|next to|inside|under|on|right)|"
    r"where did (you|it) (put|park|go)|screenshot|camera|show me|verify|confirm (it|that)|eyes on|what (do|can) (you|u) see|"
    r"is there (a|an|any) \w+ (here|there|near|around|in front|behind)|u see (it|that|the))\b", re.I)
SYS_CAM = ("You check a picture from a game master's camera in Arma 3 (a military game). The thing being checked is in the "
           "CENTRE of the picture. Answer the question only from what you can SEE: placement, whether things stand on the ground "
           "and not inside walls, houses, rocks or each other, and whether it matches what was asked. Do not invent details. "
           'Reply JSON: {"verdict": "ok|issues|cannot_see", "summary": "one short line: what you see", '
           '"issues": [{"problem": "...", "fix": "short suggestion"}]}')


# ---------------------------------------------------------------------------------------------- picture handling
def capture_window():
    """-> (PIL image of the whole Arma client area at full resolution, None) or (None, why)."""
    w = _find_window()
    if w is None:
        return None, "Arma window not found (the camera works on the host's Windows PC only)"
    if not w["front"]:
        return None, "Arma is not the window in front (host is alt-tabbed)"
    try:
        from PIL import Image  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None, "Pillow is not installed (pip install pillow mss)"
    box = w["box"]
    try:
        import mss  # noqa: PLC0415
        with mss.mss() as s:
            g = s.grab({"left": box[0], "top": box[1], "width": box[2] - box[0], "height": box[3] - box[1]})
            return Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX"), None
    except Exception:  # noqa: BLE001
        try:
            from PIL import ImageGrab  # noqa: PLC0415
            return ImageGrab.grab(bbox=box), None
        except Exception as e:  # noqa: BLE001
            return None, f"capture failed ({e})"


def _mask(img, colour):
    from PIL import ImageChops  # noqa: PLC0415
    r, g, b = img.convert("RGB").split()
    hi = lambda v: 255 if v > 190 else 0       # noqa: E731
    lo = lambda v: 255 if v < 80 else 0        # noqa: E731
    parts = [(r, hi if colour[0] else lo), (g, hi if colour[1] else lo), (b, hi if colour[2] else lo)]
    m = None
    for ch, fn in parts:
        c = ch.point(fn)
        m = c if m is None else ImageChops.multiply(m, c)
    return m


def _filled(mask, box) -> float:
    reg = mask.crop(box)
    n = reg.width * reg.height
    return (reg.histogram()[255] / n) if n else 0.0


def find_panel(img, colour_idx=0, rect=None):
    """Find the framed camera picture in a screenshot. rect = [fx, fy, fw, fh] (fractions of the window, from the mission)
    -> (cropped PIL image, None) or (None, why). Checks: the frame has the colour of THIS shot, is closed on all 4 sides,
    is square-ish and about the expected size, and the inside is not blank."""
    W, H = img.size
    colour = COLOURS[colour_idx % 2]
    if rect and len(rect) == 4:
        fx, fy, fw, fh = (float(v) for v in rect)
        ex, ey = fw * W, fh * H                                         # expected picture size in pixels
        x0, y0 = max(0, int((fx - fw * 0.6) * W)), max(0, int((fy - fh * 0.6) * H))
        x1, y1 = min(W, int((fx + fw * 1.6) * W)), min(H, int((fy + fh * 1.6) * H))
    else:
        ex = ey = None
        x0, y0, x1, y1 = W // 2, H // 2, W, H
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None, "panel position outside the window"
    region = img.crop((x0, y0, x1, y1)).convert("RGB")
    mask = _mask(region, colour)
    bb = mask.getbbox()
    if not bb:
        return None, "camera frame not found on screen (covered, or the game did not draw it)"
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    if bw < 40 or bh < 40:
        return None, f"camera frame too small ({bw}x{bh} px)"
    if abs(bw - bh) > 0.2 * max(bw, bh):
        return None, f"camera frame is not square ({bw}x{bh} px) - something else has that colour"
    if ex and not (0.6 * ex <= bw <= 1.6 * ex + 20 and 0.6 * ey <= bh <= 1.6 * ey + 20):
        return None, f"camera frame has the wrong size ({bw}x{bh} px, expected about {int(ex)}x{int(ey)})"
    edge = 2
    sides = [(bb[0], bb[1], bb[2], bb[1] + edge), (bb[0], bb[3] - edge, bb[2], bb[3]),
             (bb[0], bb[1], bb[0] + edge, bb[3]), (bb[2] - edge, bb[1], bb[2], bb[3])]
    if min(_filled(mask, s) for s in sides) < 0.6:
        return None, "camera frame is not closed (partly covered?)"
    # border thickness: walk in from the left edge on the middle row
    mid = (bb[1] + bb[3]) // 2
    t = 0
    while t < bw // 4 and mask.getpixel((bb[0] + t, mid)) == 255:
        t += 1
    t = max(t, 1) + 1
    inner = (bb[0] + t, bb[1] + t, bb[2] - t, bb[3] - t)
    if inner[2] - inner[0] < 30 or inner[3] - inner[1] < 30:
        return None, "camera frame has no picture inside"
    pic = region.crop(inner)
    if _filled(mask, inner) > 0.5:
        return None, "the inside of the camera frame is empty (picture not drawn)"
    from PIL import ImageStat  # noqa: PLC0415
    st = ImageStat.Stat(pic)
    if max(st.stddev) < 4:
        return None, ("the camera picture is blank (black: picture-in-picture off or not rendered yet)" if max(st.mean) < 12
                      else "the camera picture is one flat colour (not rendered yet)")
    return pic, None


# ---------------------------------------------------------------------------------------------- when to use it
class CamPolicy:
    def __init__(self, ctx, cfg):
        self.ctx = ctx
        c = ((cfg.get("vision") or {}).get("cam") or {})
        self.build_per_hour = int(c.get("build_per_hour", 24))
        self.play_per_hour = int(c.get("play_per_hour", 8))
        self.asked_per_hour = int(c.get("asked_per_hour", 20))
        self.play_gap_s = float(c.get("play_gap_s", 90))
        self.far_m = float(c.get("far_m", 300))
        self.build_window_s = float(c.get("build_window_min", 6)) * 60
        self.ask_window_s = float(c.get("ask_window_s", 120))
        self.used: list = []                     # (t, purpose, phase)
        self.asked = None                        # (t, who, text): a player asked for a look
        self.building_t = 0.0                    # an operation / scene is being set up

    # -- inputs
    def player_asked(self, who, text):
        self.asked = (time.time(), who, str(text)[:160])
        self.used_on_ask = 0

    def recently_asked(self):
        return self.asked if self.asked and time.time() - self.asked[0] < self.ask_window_s else None

    def building(self):
        self.building_t = time.time()

    # -- state
    def _near(self, tgt):
        st = self.ctx.get("state")
        try:
            pls = [p for p in (st.players() if st is not None else []) if p.get("pos")]
        except Exception:  # noqa: BLE001
            pls = []
        if not pls or not tgt:
            return None
        return min(math.dist(p["pos"][:2], tgt[:2]) for p in pls)

    def phase(self, tgt):
        d = self._near(tgt)
        if d is None:
            return "build", "no players in the game"
        if d >= self.far_m:
            return "build", f"setting up: {int(d)} m from the nearest player"
        if time.time() - self.building_t < self.build_window_s and d >= 150:
            return "build", f"setting up the operation, players {int(d)} m away"
        return "play", f"a player is {int(d)} m from it"

    def combat(self):
        pc = self.ctx.get("pacing")
        if pc is None:
            return ""
        try:
            why = str(pc.state().get("why", ""))
        except Exception:  # noqa: BLE001
            return ""
        return why if ("in contact" in why or "fight ended" in why) else ""

    def _count(self, phase=None, purpose=None, within=3600):
        now = time.time()
        return sum(1 for t, pu, ph in self.used if now - t < within and (phase is None or ph == phase) and (purpose is None or pu == purpose))

    def allow(self, purpose, tgt):
        """purpose: operator | asked | verify | scene | director -> (ok, phase, why)"""
        ph, why = self.phase(tgt)
        if purpose == "operator":
            return True, ph, "console"
        if purpose == "asked":
            if self._count(purpose="asked") >= self.asked_per_hour:
                return False, ph, f"{self.asked_per_hour} asked looks this hour already"
            return True, ph, "a player asked"
        if ph == "build":
            if self._count(phase="build") >= self.build_per_hour:
                return False, ph, f"build budget used ({self.build_per_hour} per hour)"
            return True, ph, why
        # play phase: only when needed, never in a fight, spaced out
        if purpose == "scene":
            return False, ph, "players are there - not checking scenes with the camera while they play"
        fight = self.combat()
        if fight:
            return False, ph, f"not during a fight ({fight})"
        last = max((t for t, pu, p in self.used if p == "play" and pu != "asked"), default=0)
        if time.time() - last < self.play_gap_s:
            return False, ph, f"camera used {int(time.time() - last)} s ago - keeping it rare while players play"
        if self._count(phase="play") >= self.play_per_hour:
            return False, ph, f"play budget used ({self.play_per_hour} per hour)"
        return True, ph, why

    def record(self, purpose, phase):
        self.used.append((time.time(), purpose, phase))
        self.used = self.used[-200:]

    def line(self):
        a = self.recently_asked()
        return (f"camera: build {self._count(phase='build')}/{self.build_per_hour}, play {self._count(phase='play')}/{self.play_per_hour}, "
                f"asked {self._count(purpose='asked')}/{self.asked_per_hour} this hour; "
                f"{'player asked: ' + a[1] + ': ' + a[2][:60] if a else 'no open player request'}")


# ---------------------------------------------------------------------------------------------- vision
class Vision16(Vision15):
    def __init__(self, ctx, cfg, log=None, shots_dir=None):
        super().__init__(ctx, cfg, log, shots_dir)
        self.r2t_mode = "off"                              # V015 read-back is replaced by the crop
        c = ((cfg.get("vision") or {}).get("cam") or {})
        self.cam_mode = str(c.get("mode", "auto")).lower()   # auto | off
        self.size_px = int(c.get("size_px", 280))
        self.size_px_build = int(c.get("size_px_build", 360))   # V018: bigger while setting up (players are far away)
        self.hold_s = float(c.get("hold_s", 4))
        self.policy = CamPolicy(ctx, cfg)
        self._colour = 0
        self._lock = threading.Lock()
        self.last_cam = ""

    # -- triggers
    def player_report(self, who, text):
        if self.on and LOOK_INTENT.search(str(text)):
            self.policy.player_asked(who, text)
        super().player_report(who, text)

    # -- the camera
    def cam_shot(self, tgt, view="over", size=4.0, px=None):
        """-> (PIL image, None, meta) or (None, why, meta). Shows the framed picture ~1 s, screenshots, crops, hides."""
        from zeus5 import dsl  # noqa: PLC0415
        tools = self.ctx["tools"]
        with self._lock:
            self._colour = (self._colour + 1) % 2
            col = self._colour
            p = [round(float(tgt[0]), 1), round(float(tgt[1]), 1)] + ([round(float(tgt[2]), 1)] if len(tgt) > 2 else [])
            r = tools._q(f"[{dsl.sqf_value(p)}, {dsl.sqf_str(view)}, {float(size)}, [], {int(px or self.size_px)}, {self.hold_s}, {col}] call AIZ16_fnc_camShow",
                         spawn=True, timeout=12)
            if not (isinstance(r, dict) and r.get("ok")):
                why = (r or {}).get("code") if isinstance(r, dict) else f"no answer from the game ({str(r)[:60]})"
                return None, f"camera not shown: {why}", r if isinstance(r, dict) else {}
            time.sleep(0.12)
            shot, why = capture_window()
            try:
                tools._q("call AIZ16_fnc_camHide", timeout=4)
            except Exception:  # noqa: BLE001
                pass
            if shot is None:
                return None, why, r
            pic, why = find_panel(shot, int(r.get("colour", col)), r.get("rect"))
            if pic is None:
                self._save(shot, "cam_fail")
                return None, why, r
            self._save(pic, "cam")
            return pic, None, r

    def _save(self, img, stem):
        try:
            self.shots.mkdir(parents=True, exist_ok=True)
            self._n += 1
            img.save(self.shots / f"{stem}_{self._n % 10}.jpg", quality=85)
        except Exception:  # noqa: BLE001
            pass

    def cam_ready(self):
        return self.on and not self.disabled_why and self.cam_mode != "off" and bool(self._host())

    def look(self, question: str, key=None, pos=None, purpose="director", size=None, view=None, subject=""):
        if not self.on:
            return "vision is off (config vision.enabled)"
        if self.disabled_why:
            return f"vision unavailable: {self.disabled_why}"
        tgt = self._target_pos(key, pos)
        if tgt and self.cam_ready():
            ok, ph, why = self.policy.allow(purpose, tgt)
            if not ok:
                return f"camera not used: {why}. Use scene_detail / area_map / lookup for what is where."
            if size is None:
                g = self.ctx.get("ground")
                size = 14.0 if (key and str(key).upper().startswith("C")) else 4.0
                if key and g is not None and key in g.scenes:
                    size = float(g.scenes[key].get("radius") or g.scenes[key].get("r") or 14)   # V017: 25 was too far (67 m)
            try:
                img, why, meta = self.cam_shot(tgt, view or "over", size, px=self.size_px_build if ph == "build" else self.size_px)
            except TypeError:                                     # test doubles without px
                img, why, meta = self.cam_shot(tgt, view or "over", size)
            if img is not None:
                self.policy.record(purpose, ph)
                listing = ""
                g = self.ctx.get("ground")
                if key and g is not None and key in g.scenes:
                    listing = "; ".join(f"{r[1]} on the {r[3]} side" for r in (g.scenes[key].get("rows") or [])[:20])
                comp = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int(round(float(meta.get("bearing", 0)) / 45.0)) % 8]
                text = (f"Question: {question}\nCamera {meta.get('camZ', '?')} m up, {meta.get('dist', '?')} m to the {comp} of the target, "
                        f"looking at it." + (f"\nIn the centre: {subject}." if subject else "")
                        + (f"\nThe scene contains: {listing}" if listing else ""))
                return self._send_cam(question, key, img, text)
            self.last_cam = why
            self.log("warn", f"vision: AI camera: {why}")
            # honest fallback: the host's screen only if the target is really on it (V015), never his random view
            out = Vision15.look(self, question, key, pos)
            return f"camera failed ({why}); {out}"
        return Vision15.look(self, question, key, pos)

    def _send_cam(self, question, key, img, text):
        self.calls.append(time.time())
        try:
            res = self._ask_cam(text, jpeg_b64(img, q=85))
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "image" in msg.lower() or "400" in msg:
                self.disabled_why = f"the vision model does not take images ({msg[:120]}) - set models.vision in config.json"
            self.log("warn", f"vision: {msg[:160]}")
            return f"vision call failed: {msg[:120]}"
        issues = [i for i in (res.get("issues") or []) if isinstance(i, dict)]
        summary = f"[AI camera] {res.get('verdict', '?')}: {res.get('summary', '')}"[:240]
        self.findings.append(f"{time.strftime('%H:%M')} {key or 'camera'}: {summary}")
        self.log("game", f"vision look ({question[:60]}): {summary}")
        return summary + ("; issues: " + "; ".join(f"{str(i.get('problem') or '')[:70]}" + (f" (fix: {str(i.get('fix'))[:50]})" if i.get("fix") else "")
                                                   for i in issues[:4]) if issues else "")

    def _ask_cam(self, text, b64):
        router = self.ctx["client"]
        s, c = router._resolve("role:vision")
        body = {"model": s["model"], "max_tokens": 500,
                "messages": [{"role": "system", "content": SYS_CAM},
                             {"role": "user", "content": [{"type": "text", "text": text},
                                                          {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]}
        if s["provider"] == "deepseek":
            body["thinking"] = {"type": "disabled"}
        if not hasattr(c, "http") or s["provider"] in ("anthropic", "deepseek_anthropic"):
            raise RuntimeError("models.vision must use an OpenAI-format provider (deepseek / openrouter)")
        raw = c.http.post(body, timeout=90)
        msg = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        u = raw.get("usage") or {}
        tr = self.ctx.get("trace")
        if tr is not None:
            try:
                tr.record("vision", "camera", ["look"], 0, int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)), s["model"], {})
            except Exception:  # noqa: BLE001
                pass
        from zeus8.models import parse_json_text  # noqa: PLC0415
        v = parse_json_text(msg)
        return v if isinstance(v, dict) else {"verdict": "cannot_see", "summary": msg[:150]}

    # -- new scenes: checked with the camera while the op is being set up; otherwise the V014 wait-for-the-host path
    def run(self):
        while not self._stop.wait(5):
            if not self.queue or self.disabled_why:
                continue
            try:
                q = self.queue[0]
                if self.cam_ready() and time.time() - q["t"] > 3:
                    ok, _ph, _why = self.policy.allow("scene", q["pos"])
                    if ok:
                        self.queue.pop(0)
                        self.look(f"Check the new scene '{q['name']}' (built by the game master): anything floating, buried, or "
                                  f"clipping into houses, walls or each other?", q["key"], q["pos"], purpose="scene")
                        continue
                self._host_pass()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"vision: {e}")

    def _host_pass(self):
        now = time.time()
        self.queue = [q for q in self.queue if now - q["t"] < 900]
        st = self.ctx.get("state")
        host = self._host()
        if not host or st is None:
            return
        me = next((p for p in st.players() if p.get("name") == host and p.get("pos")), None)
        if not me:
            return
        for q in list(self.queue):
            if math.dist(me["pos"][:2], q["pos"][:2]) > self.near_m:
                continue
            r = self.ctx["tools"]._q(f'[[0, 0], 0, "{q["key"]}"] call AIZ14_fnc_screenObjs', timeout=5)
            if isinstance(r, dict) and r.get("ok") and len(r.get("objects") or []) >= 3 and not r.get("menu"):
                self.queue.remove(q)
                Vision15.look(self, f"Check the new scene '{q['name']}' (built by the game master) for placement problems.", q["key"], q["pos"])
                break


def shots_path(root) -> Path:
    return Path(root) / "shots"
