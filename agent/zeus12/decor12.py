"""V012 decoration: the decoration officer now also controls PEOPLE and their poses.

* anims use the V012 pose library (guards, watching, sitting on chairs / the ground / at tables, leaning, briefing,
  listening, kneeling, repairing, wounded, medics treating, civilians idling / sitting / sad ...) through AIZ12_fnc_pose.
* "people": the officer may add a few posed people to a spot (a mechanic under a truck, two men talking by a car, an old
  man on a chair by the market) - built as actor-only sets, side-correct, with their own group.
"""
from __future__ import annotations

import json
import math
import time

from zeus9 import ambience as amb9
from zeus11 import decor as d11
from zeus11.decor import DecorationOfficer

from . import sets as S

POSES = [p for p in S.POSES if p not in ("none", "hands_up", "captive", "cower")]
amb9.ANIM_STYLES[:] = sorted(set(amb9.ANIM_STYLES) | set(POSES))

SYS12 = d11.SYS3.replace(
    ' "anims":[{"target":"<group key>","style":"guard|idle|sit|briefing|kneel|repair|civ_idle|civ_sit"}],',
    ' "anims":[{"target":"<group key>","style":"' + "|".join(POSES) + '"}],\n'
    ' "people":[{"at":"<anchor id>","side":"east|west|independent|civilian","poses":["repair","lean"],"why":"short"}],'
) + """
PEOPLE (V012): you may add up to 2 small groups of posed people where a human mission maker would (a mechanic
repairing a truck, two guards leaning by a gate, an old man sitting by the market, a medic treating a wounded man).
1-3 people each, side-correct (civilians in towns), never in the middle of a road. Sit poses get a chair by code."""


class DecorationOfficer12(DecorationOfficer):
    SYS = SYS12

    def deploy(self, plan, sv, setting, culture, level, side, god, area_word, intent) -> str:
        out = super().deploy(plan, sv, setting, culture, level, side, god, area_word, intent)
        made = []
        an = self.anchors()
        for p in (plan.get("people") or [])[:2]:
            a = an.get(str(p.get("at", "")).upper())
            if not a:
                continue
            poses = [x for x in (p.get("poses") or []) if x in POSES][:3] or ["idle"]
            sd = p.get("side") if p.get("side") in ("east", "west", "independent", "civilian") else (side or "civilian")
            cls = "%CIV" if sd == "civilian" else "%MAN"
            base = list(a["pos"][:2])
            d = float(a.get("dir") or 0)
            if a.get("kind") == "road":                                   # beside the road, not on it
                base = [base[0] + 6 * math.cos(math.radians(d)), base[1] - 6 * math.sin(math.radians(d))]
            items = [[cls, [i * 1.6 - 1.6, 0, 0], 180 + i * 40, "actor", f"{pp} person", pp] for i, pp in enumerate(poses)]
            r = self.ctx["tools"]._q(f"['people', {json.dumps(items)}, {json.dumps([round(base[0]), round(base[1])])}, {d}, "
                                     f"\"{sd}\", \"\", {str(bool(god)).lower()}] call AIZ12_fnc_buildSet", timeout=10)
            if isinstance(r, dict) and r.get("ok"):
                made.append(f"{len(poses)} {sd} ({', '.join(poses)}) at {p.get('at')}")
                with self._lock:
                    self.placed.append({"template": "people", "pos": r["pos"], "key": r["key"], "area": area_word, "objects": len(poses),
                                        "t": time.time()})
        if made:
            out += "; people: " + "; ".join(made)
            self.log("game", f"  decoration people: {'; '.join(made)}")
        return out
