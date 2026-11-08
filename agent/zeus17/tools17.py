"""V017 tools (a mixin placed BEFORE Tools16).

Locations now accept what the agent actually has in hand (V016 playtest: "park the HEMTT next to the Marshall" failed
with `unknown location 'V2'`, a parking spot `A4` from area_map was refused, and Zeus passed a bare grid "161172"):
  * entity keys   V12 / P3 / N7  -> where that thing is right now (asked from the game)
  * scene keys    C5             -> the scene's centre
  * area-map ids  A4             -> that wall / shed / gate / building from the last area_map
  * bare grids    161172 / 16101720 -> grid:161172
"""
from __future__ import annotations

import math
import re

from zeus5 import dsl

KEY = re.compile(r"^[VPN]\d{1,5}$")
SCENE = re.compile(r"^C\d{1,5}$")
AREA = re.compile(r"^A\d{1,4}$")
GRID = re.compile(r"^\d{6}$|^\d{8}$|^\d{10}$")


class Tools17:
    def _loc(self, v, a=None):
        try:
            return super()._loc(v, a)
        except ValueError:
            p = self._loc17(v)
            if p is None:
                raise
            a = a or {}
            off = float(a.get("offset_m") or 0)
            if off:
                b = math.radians(float(a.get("offset_bearing") or 0))
                p = [p[0] + off * math.sin(b), p[1] + off * math.cos(b)]
            return p

    def _loc17(self, v):
        s = str(v or "").strip().strip("'\"").upper()
        if s.startswith("GRID:") or s.startswith("PLAYER:"):
            return None
        if GRID.match(s):
            try:
                return super()._loc(f"grid:{s}")
            except ValueError:
                return None
        if KEY.match(s):
            r = self._q(f"[{dsl.sqf_str(s)}] call AIZ16_fnc_keyInfo", timeout=6)
            if isinstance(r, dict) and r.get("ok") and r.get("pos"):
                return [float(r["pos"][0]), float(r["pos"][1])]
            ent = None
            reg = self.ctx.get("registry")
            if reg is not None:
                try:
                    ent = reg.entity(s)
                except Exception:  # noqa: BLE001
                    ent = None
            if ent and ent.get("pos"):
                return [float(ent["pos"][0]), float(ent["pos"][1])]
            return None
        g = self.ctx.get("ground")
        if g is None:
            return None
        if SCENE.match(s):
            sc = g.scenes.get(s)
            if sc and sc.get("pos"):
                return [float(sc["pos"][0]), float(sc["pos"][1])]
            return None
        if AREA.match(s):
            area = getattr(g, "area", None) or {}
            for kind in ("walls", "sheds", "gates", "helipads", "buildings", "vehicles"):
                for row in area.get(kind) or []:
                    if row and str(row[0]).upper() == s and len(row) > 2 and isinstance(row[2], (list, tuple)):
                        return [float(row[2][0]), float(row[2][1])]
        return None
