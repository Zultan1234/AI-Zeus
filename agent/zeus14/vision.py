"""V014 SCREENSHOT INSPECTION: Zeus looks at a scene the way a player sees it - without touching the host's camera.

How: the host plays on the same PC as the agent. A capture library (mss, or Pillow's ImageGrab) grabs the Arma window
from outside the game - no in-game camera, no view hijack. The mission projects the scene's objects onto the host's
screen (AIZ14_fnc_screenObjs: worldToScreen), so every object gets a small number drawn on the picture. The vision
model (DeepSeek flash takes images; config models.vision) answers ONE narrow question with object numbers:
  "Floating or sunken props, things inside walls or houses, blocked doors / gates, arrangements that make no sense?"
and code applies the bounded repairs (delete / ground / raise / rotate / move - at most 6) through AIZ14_fnc_compRepair.

When:
  * a scene was built and the host is within ~250 m looking at it (checked every 5 s, for up to 15 min)
  * a player reports something looks wrong ("floating", "inside the wall", "clipping", "for the log"...)
  * the Director asks (tool look)
Budget: `max_per_hour` calls; pictures are never kept in later prompts - only the findings (text).
Needs Windows, Arma in windowed or borderless mode (exclusive fullscreen can capture black), and `pip install mss pillow`.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
import threading
import time
from collections import deque

REPORT_WORDS = re.compile(r"\b(floating|float|clipping|clips|inside (the|a) (wall|house|building|rock)|in the wall|under (the )?ground|sunk|"
                          r"looks (wrong|weird|off|bad)|bugged|glitch|stuck in|for the log|note for)\b", re.I)
SYS = ("You check a screenshot from Arma 3 for a game master. Objects of ONE scene are marked with small yellow numbers. "
       "Answer ONLY about visible problems: props floating in the air or sunk into the ground, objects inside walls / houses / rocks, "
       "blocked gates / doors / paths, arrangements that make no sense (a tent on a road, a table upside down). "
       "Do not invent problems you cannot see; if it looks fine say so. "
       'Reply JSON: {"verdict": "ok|issues|cannot_see", "issues": [{"n": <number>, "problem": "...", "fix": "delete|ground|raise|rotate|move", '
       '"arg": <metres up for raise, degrees for rotate, [dx,dy] metres for move>}], "summary": "one short line"}')


def _find_window():
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:  # noqa: BLE001
        return None
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.strip().lower().startswith("arma 3"):
                found.append(hwnd)
        return True
    user32.EnumWindows(cb, 0)
    if not found:
        return None
    hwnd = found[0]
    if user32.IsIconic(hwnd) or user32.GetForegroundWindow() != hwnd:
        return {"hwnd": hwnd, "front": False}
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return {"hwnd": hwnd, "front": True, "box": (pt.x, pt.y, pt.x + r.right, pt.y + r.bottom)}


def capture(max_w=1280):
    """-> (PIL image, None) or (None, why). Only when Arma is the window in front (the host is playing)."""
    w = _find_window()
    if w is None:
        return None, "Arma window not found (capture works on the host's Windows PC only)"
    if not w["front"]:
        return None, "Arma is not the window in front (host is alt-tabbed) - not capturing"
    try:
        from PIL import Image  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None, "Pillow is not installed (pip install pillow mss)"
    box = w["box"]
    img = None
    try:
        import mss  # noqa: PLC0415
        with mss.mss() as s:
            g = s.grab({"left": box[0], "top": box[1], "width": box[2] - box[0], "height": box[3] - box[1]})
            img = Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX")
    except Exception:  # noqa: BLE001
        try:
            from PIL import ImageGrab  # noqa: PLC0415
            img = ImageGrab.grab(bbox=box)
        except Exception as e:  # noqa: BLE001
            return None, f"capture failed ({e})"
    if img.getextrema() in (((0, 0), (0, 0), (0, 0)),):
        return None, "the capture is black (exclusive fullscreen?) - use windowed or borderless"
    if img.width > max_w:
        img = img.resize((max_w, int(img.height * max_w / img.width)))
    return img, None


def annotate(img, objs):
    from PIL import ImageDraw  # noqa: PLC0415
    d = ImageDraw.Draw(img)
    for o in objs:
        idx, sx, sy = o[0], o[3], o[4]
        x, y = int(sx * img.width), int(sy * img.height)
        d.rectangle([x - 9, y - 8, x + 9 + 6 * (len(str(idx)) - 1), y + 8], fill=(0, 0, 0))
        d.text((x - 6, y - 7), str(idx), fill=(255, 230, 0))
    return img


def jpeg_b64(img, q=70) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=q)
    return base64.b64encode(buf.getvalue()).decode()


class Vision(threading.Thread):
    def __init__(self, ctx, cfg, log=None):
        super().__init__(daemon=True, name="vision")
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        c = cfg.get("vision") or {}
        self.on = bool(c.get("enabled", True))
        self.max_per_hour = int(c.get("max_per_hour", 10))
        self.near_m = float(c.get("near_m", 250))
        self.calls: deque = deque(maxlen=50)
        self.queue: list = []           # scenes waiting for a look: {key, name, pos, t}
        self.findings: deque = deque(maxlen=20)
        self.host = None
        self.disabled_why = ""
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------------ triggers
    def scene_built(self, key, name, pos):
        if self.on and key:
            self.queue.append({"key": key, "name": name, "pos": pos, "t": time.time()})
            self.queue = self.queue[-6:]

    def player_report(self, who, text):
        if self.on and REPORT_WORDS.search(str(text)):
            threading.Thread(target=self.look, args=(f"{who} says: {text[:160]}", None, None), daemon=True).start()

    # ------------------------------------------------------------------ the look
    def _budget_ok(self):
        now = time.time()
        return sum(1 for t in self.calls if now - t < 3600) < self.max_per_hour

    def _host(self):
        if self.host is None:
            r = self.ctx["tools"]._q('if (hasInterface) then { name player } else { "" }', timeout=5)
            self.host = r if isinstance(r, str) else ""
        return self.host

    def look(self, question: str, key=None, pos=None) -> str:
        if not self.on:
            return "vision is off (config vision.enabled)"
        if self.disabled_why:
            return f"vision unavailable: {self.disabled_why}"
        if not self._budget_ok():
            return f"vision budget used ({self.max_per_hour} looks per hour)"
        tools = self.ctx["tools"]
        host = self._host()
        if not host:
            return "no screen to look at (dedicated server)"
        objs = []
        if key:
            r = tools._q(f'[[0, 0], 0, "{key}"] call AIZ14_fnc_screenObjs', timeout=6)
        else:
            r = tools._q('[getPosATL player, 70, ""] call AIZ14_fnc_screenObjs', timeout=6)
        if isinstance(r, dict) and r.get("ok"):
            if r.get("menu"):
                return "the host is in the pause menu - not capturing"
            objs = r.get("objects") or []
        img, why = capture()
        if img is None:
            return f"no screenshot: {why}"
        if objs:
            img = annotate(img, objs)
        self.calls.append(time.time())
        listing = "; ".join(f"{o[0]}={o[2]} ({o[5]} m)" for o in objs[:60])
        text = f"Question: {question}\nNumbered objects (number = object): {listing or 'none marked - judge the whole picture'}"
        try:
            res = self._ask(text, jpeg_b64(img))
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "image" in msg.lower() or "400" in msg:
                self.disabled_why = f"the vision model does not take images ({msg[:120]}) - set models.vision in config.json"
            self.log("warn", f"vision: {msg[:160]}")
            return f"vision call failed: {msg[:120]}"
        issues = [i for i in (res.get("issues") or []) if isinstance(i, dict)]
        fixed = ""
        if key and issues:
            ops = []
            for i in issues[:6]:
                fix = str(i.get("fix", "")).lower()
                if fix in ("delete", "ground", "raise", "rotate", "move") and isinstance(i.get("n"), int):
                    arg = i.get("arg", 0)
                    if fix == "move" and not (isinstance(arg, list) and len(arg) == 2):
                        continue
                    if fix in ("raise", "rotate") and not isinstance(arg, (int, float)):
                        arg = 0.5 if fix == "raise" else 90
                    ops.append([int(i["n"]), fix, arg])
            if ops:
                rr = tools._q(f'["{key}", {json.dumps(ops)}] call AIZ14_fnc_compRepair', timeout=8)
                fixed = f" - repaired {rr.get('done')} objects" if isinstance(rr, dict) and rr.get("ok") else ""
        summary = f"{res.get('verdict', '?')}: {res.get('summary', '')}"[:200] + fixed
        self.findings.append(f"{time.strftime('%H:%M')} {key or 'view'}: {summary}")
        self.log("game", f"vision look ({question[:50]}): {summary}")
        return summary + ("; issues: " + "; ".join(f"#{i.get('n')} {str(i.get('problem') or '')[:50]}" for i in issues[:5]) if issues else "")

    def _ask(self, text: str, b64: str) -> dict:
        router = self.ctx["client"]
        s, c = router._resolve("role:vision")
        body = {"model": s["model"], "max_tokens": 600,
                "messages": [{"role": "system", "content": SYS},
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
                tr.record("vision", "look", ["look"], 0, int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)), s["model"], {})
            except Exception:  # noqa: BLE001
                pass
        from zeus8.models import parse_json_text  # noqa: PLC0415
        v = parse_json_text(msg)
        return v if isinstance(v, dict) else {"verdict": "cannot_see", "summary": msg[:150]}

    # ------------------------------------------------------------------ waiting for the host to look at a new scene
    def run(self):
        while not self._stop.wait(5):
            if not self.queue or self.disabled_why:
                continue
            try:
                now = time.time()
                self.queue = [q for q in self.queue if now - q["t"] < 900]
                st = self.ctx.get("state")
                host = self._host()
                if not host or st is None:
                    continue
                me = next((p for p in st.players() if p.get("name") == host and p.get("pos")), None)
                if not me:
                    continue
                for q in list(self.queue):
                    if math.dist(me["pos"][:2], q["pos"][:2]) > self.near_m:
                        continue
                    r = self.ctx["tools"]._q(f'[[0, 0], 0, "{q["key"]}"] call AIZ14_fnc_screenObjs', timeout=5)
                    if isinstance(r, dict) and r.get("ok") and len(r.get("objects") or []) >= 3 and not r.get("menu"):
                        self.queue.remove(q)
                        self.look(f"Check the new scene '{q['name']}' (built by the game master) for placement problems.", q["key"], q["pos"])
                        break
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"vision: {e}")
