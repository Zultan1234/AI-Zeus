"""V016 tools (a mixin placed BEFORE Tools15): placements are checked with the AI camera.

changed
     place_vehicle / move_vehicle / replace_vehicle   after the vehicle is placed, one AI-camera picture of it is checked
                      against what was asked (`expect`, in the player's words: "next to the other offroad"). The answer ends
                      with a CAMERA CHECK line - ok, or the problem to fix. While players play this is rare (CamPolicy).
     spawn_vehicle    the same check, but only when `expect` is given or verify = yes
     build_scene / design_operation   mark "setting up an operation" (the camera may check new scenes freely then)
     look             chat roles (Zeus / HQ / game master) may use it ONLY when a player just asked to look / check;
                      the Director's own looks follow the build / play rules
"""
from __future__ import annotations

import re

from zeus5 import dsl

LOG = [lambda *a: None]
VKEY = re.compile(r"\b(V\d{1,5})\b")
FAILED = ("FAILED", "REFUSED", "INVALID", "NO_", "NOT_", "DOES_NOT_FIT", "DUPLICATE")

EXPECT = {"type": "string", "description": "what it should look like when done, in the player's words (e.g. 'parked next to the other "
                                           "offroad', 'under the shed') - the AI camera checks exactly that"}
VERIFY = {"type": "string", "enum": ["auto", "yes", "no"], "description": "camera check afterwards (auto = when it matters)"}


def patch_schemas16(T):
    for n in ("place_vehicle", "move_vehicle", "replace_vehicle", "spawn_vehicle"):
        if n in T:
            props = T[n]["input_schema"].setdefault("properties", {})
            props["expect"] = dict(EXPECT)
            props["verify"] = dict(VERIFY)
            T[n]["description"] += (" V016: afterwards the AI camera checks the result (CAMERA CHECK line) - pass `expect` with what the "
                                    "player asked for. If the check finds a problem, fix it; never tell the players it is fine.")
    if "look" in T:
        T["look"]["description"] = ("See a place or thing with the AI's own camera (a small picture shown ~1 s in the host's corner, then "
                                    "checked by the vision model; the host's view does not move). at = a key (V12, C5, P3), a place or "
                                    "'player:<name>'. Use it when a player ASKS you to look / check how something looks, or when you "
                                    "must see a result. Placement tools already check themselves (CAMERA CHECK) - don't look again "
                                    "after them. WHAT is where comes from scene_detail / area_map / lookup, not from look. During "
                                    "play it is rationed and never used in a fight.")
        T["look"]["input_schema"]["properties"]["at"] = {"type": "string", "description": "key (V.., C.., P.., N..), place, or player:<name>"}


class Tools16:
    # ------------------------------------------------------------------ helpers
    def _key_info(self, key) -> dict:
        r = self._q(f"[{dsl.sqf_str(key)}] call AIZ16_fnc_keyInfo", timeout=6)
        return r if isinstance(r, dict) and r.get("ok") else {}

    def _camera_check(self, key, expect, a, tool) -> str:
        v = self.ctx.get("vision")
        if v is None or not hasattr(v, "cam_ready"):
            return ""
        mode = str(a.get("verify") or "auto").lower()
        if mode == "no":
            return ""
        info = self._key_info(key)
        if not info:
            return ""
        name = info.get("name") or info.get("cls") or key
        what = str(expect or "").strip()
        if not what:
            m = a.get("mode")
            what = {"inside": "inside the walled compound", "under": "under the shed / roof", "along": "parked along the wall",
                    "exact": "on the spot that was asked", "near": "parked on clear ground near the place that was asked"}.get(m, "")
        q = (f"Is the {name} in the centre of the picture standing normally on its wheels / skids, clear of walls, houses and other "
             f"vehicles" + (f", and is it {what}?" if what else "?"))
        purpose = "operator" if (str(getattr(self, '_who', '') or '') == "operator") else "verify"
        try:
            out = v.look(q, None, info["pos"], purpose=purpose, size=float(info.get("r") or 4), view="over", subject=f"the {name} ({key})")
        except Exception as e:  # noqa: BLE001
            return f"\n(camera check failed: {e})"
        if out.startswith("camera not used"):
            return f"\n(camera check skipped - {out[len('camera not used: '):][:120]})"
        if out.startswith("[AI camera]"):
            bad = " issues:" in out or out.startswith("[AI camera] issues")
            return (f"\nCAMERA CHECK: {out}" + (" -> FIX IT (place_vehicle with another mode / target) and say what really happened; "
                                                 "don't tell the players it is right." if bad else ""))
        return f"\n(camera check: {out[:200]})"

    def _with_check(self, out, a, who, tool, key=None):
        if str(out).startswith(FAILED):
            return out
        if not key:
            ks = VKEY.findall(str(out))
            key = ks[-1] if tool == "replace_vehicle" and ks else (ks[0] if ks else None)
        if not key:
            return out
        self._who = who
        try:
            return out + self._camera_check(key, a.get("expect"), a, tool)
        finally:
            self._who = ""

    # ------------------------------------------------------------------ placements, then the camera
    def t_place_vehicle(self, a, who):
        out = super().t_place_vehicle(a, who)
        return self._with_check(out, a, who, "place_vehicle", str(a.get("vehicle", "")).strip().upper() or None)

    def t_move_vehicle(self, a, who):
        return self._with_check(super().t_move_vehicle(a, who), a, who, "move_vehicle")

    def t_replace_vehicle(self, a, who):
        return self._with_check(super().t_replace_vehicle(a, who), a, who, "replace_vehicle")

    def t_spawn_vehicle(self, a, who):
        out = super().t_spawn_vehicle(a, who)
        if a.get("expect") or str(a.get("verify") or "").lower() == "yes":
            return self._with_check(out, a, who, "spawn_vehicle")
        return out

    # ------------------------------------------------------------------ setting up an operation
    def _op_setup(self):
        v = self.ctx.get("vision")
        pol = getattr(v, "policy", None)
        if pol is not None:
            pol.building()

    def t_design_operation(self, a, who):
        self._op_setup()
        return super().t_design_operation(a, who)

    def t_build_scene(self, a, who):
        self._op_setup()
        return super().t_build_scene(a, who)

    # ------------------------------------------------------------------ look
    def t_look(self, a, who):
        v = self.ctx.get("vision")
        if v is None:
            return "INVALID: vision is off (config vision.enabled)"
        pol = getattr(v, "policy", None)
        asked = pol.recently_asked() if pol is not None else None
        w = str(who or "")
        if w.startswith("chat") and not asked:
            return ("REFUSED: no player asked to look. Answer from lookup / sitrep - the camera is only for when a player asks "
                    "you to look or check something.")
        purpose = "operator" if w == "operator" else ("asked" if asked else "director")
        at = a.get("at")
        pos, key, size, subject = None, a.get("key"), None, ""
        if at:
            s = str(at).strip()
            if re.fullmatch(r"[VPNC]\d{1,5}", s.upper()):
                if s.upper().startswith("C"):
                    key = s.upper()
                else:
                    info = self._key_info(s.upper())
                    if info:
                        pos, size, subject = info["pos"], float(info.get("r") or 3), f"the {info.get('name') or info.get('cls')} ({s.upper()})"
            if re.fullmatch(r"\d{6}|\d{8}", s):
                s = f"grid:{s}"                   # V017: a bare grid
            if pos is None and not key:
                try:
                    pos = list(self._loc(s)[:2])
                except ValueError:
                    pos = None
        if w.startswith("chat") and pos is None and not key:
            return ("INVALID: say WHAT to look at - at = a key from lookup (V25, C5...), a place, or player:<name>. "
                    "The camera never just shows the host's own view.")
        try:
            out = v.look(a["question"], key, pos, purpose=purpose, size=size, subject=subject)
        except TypeError:
            out = v.look(a["question"], key, pos)
        if purpose == "asked" and pol is not None and str(out).startswith("[AI camera]"):
            pol.used_on_ask = getattr(pol, "used_on_ask", 0) + 1
            if pol.used_on_ask >= 2:              # V017: one request = up to two looks (V016: one, then refused)
                pol.asked, pol.used_on_ask = None, 0
        return out
