"""V015 vision: the AI's own camera (R2T) when the extension is installed, else the host's screen only when the target is on it.

V014 playtest: 10 looks in 16 minutes, mostly "cannot see" - the capture was the host's view while the question was about a
place he wasn't looking at. Now:
  1. a look has a TARGET (a scene key or a place). With the aizeus_r2t extension the mission points a separate camera at it
     (overhead / approach / close) and the extension copies that picture to a file - the host's view never moves.
  2. without the extension: the host's screen, but only if the target is actually on it; otherwise nothing is captured
     and no budget is spent ("not on the host's screen - use scene_detail / area_map for what is where").
"""
from __future__ import annotations

import time
from pathlib import Path

from zeus14.vision import Vision, annotate, capture, jpeg_b64


class Vision15(Vision):
    def __init__(self, ctx, cfg, log=None, shots_dir=None):
        super().__init__(ctx, cfg, log)
        c = cfg.get("vision") or {}
        self.r2t_mode = str(c.get("r2t", "auto")).lower()           # auto | off
        self.r2t_ok = None                                           # None = not checked yet
        self.shots = Path(shots_dir or "shots")
        self._n = 0
        self.last_r2t = ""

    # ------------------------------------------------------------------ R2T available?
    def r2t_available(self) -> bool:
        if self.r2t_mode == "off":
            return False
        if self.r2t_ok is None:
            r = self.ctx["tools"]._q('"aizeus_r2t" callExtension "version"', timeout=12)
            if not isinstance(r, str):
                # no answer in time (Arma in the background / busy) says nothing about the extension - ask again next time
                self.log("warn", f"vision: R2T check got no answer ({str(r)[:80]}) - is Arma in front? trying the host screen this time")
                return False
            self.r2t_ok = "r2t:1" in r and "lock:1" in r
            self.log("system", f"vision: {'AI camera (' + r + ')' if self.r2t_ok else ('R2T extension without the game API: ' + str(r) if r else 'no R2T extension') + ' - host screen only when the target is on it'}")
        return bool(self.r2t_ok)

    def _target_pos(self, key, pos):
        if pos:
            return list(pos[:2])
        g = self.ctx.get("ground")
        if key and g is not None and key in g.scenes:
            return list(g.scenes[key]["pos"][:2])
        reg = self.ctx.get("registry")
        if key and reg is not None:
            e = reg.entity(key) or {}
            if e.get("x") is not None:
                return [e["x"], e["y"]]
        return None

    def _r2t_image(self, tgt, view="over"):
        from PIL import Image  # noqa: PLC0415
        self.shots.mkdir(parents=True, exist_ok=True)
        self._n += 1
        f = (self.shots / f"r2t_{self._n % 5}.bmp").resolve()
        try:
            f.unlink()
        except OSError:
            pass
        tools = self.ctx["tools"]
        from zeus5 import dsl  # noqa: PLC0415
        r = tools._q(f"[{dsl.sqf_value([round(tgt[0]), round(tgt[1])])}, {dsl.sqf_str(view)}, [], {dsl.sqf_str(str(f))}] call AIZ15_fnc_r2tShot",
                     spawn=True, timeout=30)
        try:
            tools._q("call AIZ15_fnc_r2tStop", timeout=5)
        except Exception:  # noqa: BLE001
            pass
        if not (isinstance(r, dict) and r.get("ok")):
            if isinstance(r, dict):
                why = (f"AI camera failed: {r.get('res') or r.get('code') or r.get('error')} | PiP enabled: {r.get('pip')} | "
                       f"Arma in front: {r.get('focus')} | keep-alive control: {r.get('ctrl')} (thumbnail enlarged: {r.get('bigThumb')}) | engine: "
                       f"{r.get('targets') or 'none'} | frames {r.get('frame0')} -> {r.get('frame1')}")
            else:
                why = f"AI camera failed ({r})"
            self.last_r2t = why
            return None, why, r
        if r.get("bigThumb"):
            self.log("system", "vision: the AI camera needed the small corner thumbnail to render (3 px was not enough)")
        for _ in range(10):
            if f.exists() and f.stat().st_size > 1000:
                break
            time.sleep(0.2)
        try:
            img = Image.open(f).convert("RGB")
        except Exception as e:  # noqa: BLE001
            return None, f"AI camera picture unreadable ({e})", r
        if img.getextrema() in (((0, 0), (0, 0), (0, 0)),):
            return None, "AI camera picture is black (the texture is not rendered - picture-in-picture off in the video options?)", r
        if img.width > 1280:
            img = img.resize((1280, int(img.height * 1280 / img.width)))
        return img, None, r

    # ------------------------------------------------------------------ the look
    def look(self, question: str, key=None, pos=None) -> str:
        if not self.on:
            return "vision is off (config vision.enabled)"
        if self.disabled_why:
            return f"vision unavailable: {self.disabled_why}"
        if not self._budget_ok():
            return f"vision budget used ({self.max_per_hour} looks per hour) - use scene_detail / area_map for what is where"
        tgt = self._target_pos(key, pos)
        if tgt and self.r2t_available():
            img, why, meta = self._r2t_image(tgt, "over" if key else "approach")
            if img is not None:
                listing = ""
                g = self.ctx.get("ground")
                if key and g is not None and key in g.scenes:
                    listing = "; ".join(f"{r[1]} on the {r[3]} side" for r in (g.scenes[key].get("rows") or [])[:20])
                text = (f"Question: {question}\nThis is a camera {meta.get('camZ', '?')} m above ground looking at the place from the "
                        f"{['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'][int(round(float(meta.get('bearing', 0)) / 45.0)) % 8]}."
                        + (f"\nThe scene contains: {listing}" if listing else "") + "\nNo numbers are drawn on this picture - describe problems by object and side.")
                return self._send(question, key, img, text, source="AI camera")
            # one failure is enough: Arma 2.22's R2T hand-over answers once per session at best (V015 probe, 8 Nov) -
            # don't make every later look wait ~10 s and flash the corner thumbnail
            self.r2t_ok = False
            self.r2t_mode = "off"
            self.log("warn", f"vision: {why} - AI camera off for this session, using the host screen")
        host = self._host()
        if not host:
            return "no screen to look at (dedicated server) and no AI camera"
        tools = self.ctx["tools"]
        if key:
            r = tools._q(f'[[0, 0], 0, "{key}"] call AIZ14_fnc_screenObjs', timeout=6)
        elif tgt:
            r = tools._q(f"[{[round(tgt[0]), round(tgt[1])]}, 25, \"\"] call AIZ14_fnc_screenObjs", timeout=6)
        else:
            r = tools._q('[getPosATL player, 70, ""] call AIZ14_fnc_screenObjs', timeout=6)
        objs = []
        if isinstance(r, dict) and r.get("ok"):
            if r.get("menu"):
                return "the host is in the pause menu - not capturing"
            objs = r.get("objects") or []
        if (key or tgt) and len(objs) < 3:
            return ("not on the host's screen (he is looking elsewhere) - no look spent. Use scene_detail / area_map for what is where, "
                    "or ask the player.")
        img, why = capture()
        if img is None:
            return f"no screenshot: {why}"
        if objs:
            img = annotate(img, objs)
        listing = "; ".join(f"{o[0]}={o[2]} ({o[5]} m)" for o in objs[:60])
        text = f"Question: {question}\nNumbered objects (number = object): {listing or 'none marked - judge the whole picture'}"
        return self._send(question, key, img, text, source="host screen")

    def _send(self, question, key, img, text, source):
        self.calls.append(time.time())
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
        if key and issues and source == "host screen":
            import json  # noqa: PLC0415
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
                rr = self.ctx["tools"]._q(f'["{key}", {json.dumps(ops)}] call AIZ14_fnc_compRepair', timeout=8)
                fixed = f" - repaired {rr.get('done')} objects" if isinstance(rr, dict) and rr.get("ok") else ""
        summary = f"[{source}] {res.get('verdict', '?')}: {res.get('summary', '')}"[:220] + fixed
        self.findings.append(f"{time.strftime('%H:%M')} {key or 'view'}: {summary}")
        self.log("game", f"vision look ({question[:50]}): {summary}")
        return summary + ("; issues: " + "; ".join(f"#{i.get('n')} {str(i.get('problem') or '')[:50]}" for i in issues[:5]) if issues else "")

    def run(self):
        # new scenes: with the AI camera they are checked at once (no need to wait for the host to walk by)
        while not self._stop.wait(5):
            if not self.queue or self.disabled_why:
                continue
            try:
                if self.r2t_available():
                    q = self.queue.pop(0)
                    self.look(f"Check the new scene '{q['name']}' (built by the game master) for placement problems: floating, "
                              f"buried, clipping into houses or each other.", q["key"], q["pos"])
                    continue
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"vision: {e}")
            super_run_once(self)


def super_run_once(v: Vision15):
    """One pass of the V014 logic: look at a queued scene once the host is near it and it is on his screen."""
    import math  # noqa: PLC0415
    now = time.time()
    v.queue = [q for q in v.queue if now - q["t"] < 900]
    st = v.ctx.get("state")
    host = v._host()
    if not host or st is None:
        return
    me = next((p for p in st.players() if p.get("name") == host and p.get("pos")), None)
    if not me:
        return
    for q in list(v.queue):
        if math.dist(me["pos"][:2], q["pos"][:2]) > v.near_m:
            continue
        r = v.ctx["tools"]._q(f'[[0, 0], 0, "{q["key"]}"] call AIZ14_fnc_screenObjs', timeout=5)
        if isinstance(r, dict) and r.get("ok") and len(r.get("objects") or []) >= 3 and not r.get("menu"):
            v.queue.remove(q)
            v.look(f"Check the new scene '{q['name']}' (built by the game master) for placement problems.", q["key"], q["pos"])
            break
