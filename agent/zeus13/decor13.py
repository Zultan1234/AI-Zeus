"""V013 decoration: not everything in one heap.

* The decoration plan has "scatter": single objects and small piles spread around a spot (crates, barrels, tyres,
  sandbags, garbage, firewood...). If the plan forgets, code scatters a few around each composition it placed.
* Compositions dressed by code for created sites (auto-decorate) get a few scattered props too.
* Clean-up never removes dressing that the story still uses: anything attached to an open task, anything within the
  running operation's area, and sets whose crew is still alive (V012 removed the captives' camp "far from everyone"
  while HQ was still sending the players there).
"""
from __future__ import annotations

import json
import math
import time

from zeus12.decor12 import SYS12, DecorationOfficer12

THEMES = ["military", "camp", "civil", "farm", "junk"]
SYS13 = SYS12.replace(
    ' "summary":',
    ' "scatter":[{"at":"<anchor id>","theme":"military|camp|civil|farm|junk","count":4}],\n "summary":', 1) + """
SCATTER (V013): a real place is never one heap and nothing else around it. Add 1-3 "scatter" entries: single objects and
small piles (a few crates, a barrel pile, tyres, a sandbag pair, garbage, firewood) spread 5-30 m around the places you
dress. Theme by place: military (bases, checkpoints), camp (hideouts, bivouacs), civil (town streets, yards), farm
(villages, farms), junk (abandoned / wrecked places). 3-6 each. Code keeps them out of houses and off the roads."""


def theme_for(setting: str, template: str = "") -> str:
    t = str(template).lower()
    if any(w in t for w in ("camp", "campfire", "bivouac", "hideout")):
        return "camp"
    if any(w in t for w in ("market", "trash", "tyre", "barricade_civ")):
        return "civil"
    return {"military": "military", "town": "civil"}.get(str(setting), "military")


class DecorationOfficer13(DecorationOfficer12):
    SYS = SYS13

    def _scatter(self, pos, theme, count, parent=""):
        tools = self.ctx["tools"]
        r = tools._q(f"[{json.dumps([round(pos[0]), round(pos[1])])}, 4, 30, \"{theme}\", {int(count)}, \"{parent}\", true] call AIZ13_fnc_scatter",
                     timeout=12)
        if isinstance(r, dict) and r.get("ok"):
            if not parent:
                with self._lock:
                    self.placed.append({"template": f"scatter_{theme}", "pos": r["pos"], "key": r["key"], "area": "",
                                        "objects": r.get("placed", 0), "t": time.time()})
            return r.get("placed", 0)
        return 0

    def deploy(self, plan, sv, setting, culture, level, side, god, area_word, intent) -> str:
        before = len(self.placed)
        out = super().deploy(plan, sv, setting, culture, level, side, god, area_word, intent)
        made = []
        an = self.anchors()
        for s in (plan.get("scatter") or [])[:3]:
            a = an.get(str(s.get("at", "")).upper())
            if not a:
                continue
            th = s.get("theme") if s.get("theme") in THEMES else theme_for(setting)
            n = self._scatter(a["pos"], th, max(2, min(8, int(s.get("count") or 4))))
            if n:
                made.append(f"{n} {th} at {s.get('at')}")
        if not made:
            with self._lock:
                new = [p for p in self.placed[before:] if not str(p.get("template", "")).startswith(("scatter_", "people"))]
            for p in new[:3]:
                n = self._scatter(p["pos"], theme_for(setting, p.get("template", "")), 3 + int(level or 1), p.get("key", ""))
                if n:
                    made.append(f"{n} around {p.get('template')}")
        if made:
            out += "; scattered: " + "; ".join(made)
            self.log("game", f"  decoration scatter: {'; '.join(made)}")
        return out

    def _dress(self, preset, anchor, gkey, pos, tool, args):
        before = len(self.placed)
        super()._dress(preset, anchor, gkey, pos, tool, args)
        with self._lock:
            new = self.placed[before:]
        for p in new[:1]:
            n = self._scatter(p["pos"], theme_for("military" if (args.get("side") or "east") != "civilian" else "town", preset), 4, p.get("key", ""))
            if n:
                self.log("game", f"  auto-decorate: {n} props scattered around {preset}")

    # ------------------------------------------------------------------ clean-up that keeps what the story uses
    def protected(self, p) -> bool:
        key = p.get("key")
        board = self.ctx.get("board")
        if board is not None and key:
            try:
                for t in board.open():
                    if key in json.dumps(t.get("refs") or {}):
                        return True
            except Exception:  # noqa: BLE001
                pass
        mem = self.ctx.get("memory")
        op = getattr(mem, "operation", None) if mem is not None else None
        if op and op.get("area_pos") and p.get("pos") and math.dist(p["pos"][:2], op["area_pos"][:2]) < 2500:
            return True
        reg = self.ctx.get("registry")
        if reg is not None and p.get("set") and key:
            try:
                with reg._lock:
                    row = reg.con.execute("SELECT count(*) FROM entities WHERE area=? AND kind='squad' AND state NOT IN "
                                          "('dead','destroyed','deleted','gone') AND coalesce(alive,1)>0", (str(p.get("area", "")),)).fetchone()
                if row and row[0]:
                    return True
            except Exception:  # noqa: BLE001
                pass
        return False

    def cleanup(self, now=None, far_m=None, age_s=None) -> list:
        with self._lock:
            keep = [p for p in self.placed if self.protected(p)]
            self.placed = [p for p in self.placed if p not in keep]
        try:
            return super().cleanup(now, far_m, age_s)
        finally:
            with self._lock:
                self.placed.extend(keep)
