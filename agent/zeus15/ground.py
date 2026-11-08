"""V015 ground awareness on the agent side: what is inside each scene, the local area map, and short text views of both.

The mission measures (aizeus15.sqf); this file turns the numbers into lines a model can use and keeps them:
  scenes[key] = {"name", "pos", "rows": [[index, label, kind, side, dist, floors, tops]...], "props", "posted", "t"}
  area        = the last area map {compound, walls, sheds, gates, helipads, buildings, vehicles}
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque

KIND_WORD = {"tower": "tower", "bunker": "bunker", "building": "building", "wall": "wall", "gun": "gun", "shed": "shed",
             "tent": "tent", "gate": "gate", "helipad": "helipad", "vehicle": "vehicle"}


def grid(pos) -> str:
    try:
        return f"{int(pos[0]) // 100:03d}{int(pos[1]) // 100:03d}"
    except (TypeError, ValueError, IndexError):
        return "?"


def compass(b) -> str:
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int(round(float(b) / 45.0)) % 8]


def scene_text(key: str, info: dict, max_rows: int = 14) -> str:
    """'C112 Checkpoint Towers (grid 160173): #3 water tower (west side) - top platform: 2 spots, nobody up there; ...'"""
    rows = info.get("rows") or []
    posted = info.get("posted") or []
    by_idx: dict = {}
    for p in posted:
        try:
            by_idx.setdefault(int(p[0]), []).append(p)
        except (TypeError, ValueError, IndexError):
            continue
    parts = []
    for r in rows[:max_rows]:
        try:
            idx, label, kind, side, dist, floors, tops = r[:7]
        except ValueError:
            continue
        where = "centre" if side == "centre" else f"{side} side"
        bits = [f"#{idx} {label} ({where})"]
        if kind in ("tower", "bunker", "building"):
            sp = []
            if floors:
                sp.append(f"{floors} floor{'s' if floors > 1 else ''}")
            if tops:
                sp.append(f"top platform {tops} spot{'s' if tops > 1 else ''}")
            if not floors and not tops:
                sp.append("no place to stand inside")
            men = by_idx.get(int(idx), [])
            if men:
                where_men = ", ".join(sorted({(m[2] if m[2] != "floor" else f"floor {m[3]}") for m in men if len(m) >= 4}))
                sp.append(f"{len(men)} posted ({where_men})")
            elif kind == "tower" and tops:
                sp.append("NOBODY UP THERE - good marksman spot")
            bits.append(" - " + ", ".join(sp))
        elif kind == "gun":
            men = by_idx.get(int(idx), [])
            bits.append(" - manned" if men else " - EMPTY gun")
        parts.append("".join(bits))
    props = info.get("props") or []
    ptxt = ", ".join(f"{n}x {lab}" for lab, n in sorted(props, key=lambda x: -x[1])[:5]) if props else ""
    return (f"{key} {info.get('name', 'scene')} (grid {grid(info.get('pos'))}): " + "; ".join(parts)
            + (f". Props: {ptxt}" if ptxt else "") + ". Move men with move_to_spot(scene, object #, top/floor N).")


def area_text(r: dict, ref_name: str = "there") -> str:
    out = []
    c = r.get("compound") or []
    if c:
        out.append(f"COMPOUND around {ref_name}: about {c[0]} x {c[1]} m inside the walls, centre grid {grid(c[2])}, ~{c[3]} m2 free floor "
                   f"(place_vehicle mode 'inside' uses it)")
    else:
        out.append(f"No closed compound around {ref_name} (walls don't close a ring, or it is open ground)")
    for w in (r.get("walls") or [])[:8]:
        i, label, pos, axis, ln, dist, bear = w[:7]
        out.append(f"{i} {label} {ln} m long, runs {compass(axis)}-{compass((axis + 180) % 360)}, {dist} m {compass(bear)} of {ref_name}")
    for s in (r.get("sheds") or [])[:5]:
        i, label, pos, d, w, ln, rh, dist, bear = s[:9]
        roof = f"roof {rh} m high" if rh and rh > 0 else "no roof found"
        out.append(f"{i} {label} {w} x {ln} m, {roof}, {dist} m {compass(bear)} (place_vehicle mode 'under', target {i})")
    for g in (r.get("gates") or [])[:3]:
        out.append(f"{g[0]} {g[1]} {g[3]} m {compass(g[4])}")
    for h in (r.get("helipads") or [])[:3]:
        out.append(f"{h[0]} helipad {h[2]} m {compass(h[3])}")
    for b in (r.get("buildings") or [])[:6]:
        i, label, pos, floors, ln, dist, bear = b[:7]
        tops = b[7] if len(b) > 7 else 0
        out.append(f"{i} {label} ({floors} floor{'s' if floors != 1 else ''}{', roof / top spots' if tops else ''}) {dist} m {compass(bear)}")
    for v in (r.get("vehicles") or [])[:8]:
        i, name, vk, pos, d, dist, bear = v[:7]
        out.append(f"{i} {name}{' [' + vk + ']' if vk else ''} {dist} m {compass(bear)}, facing {compass(d)}")
    return "\n".join(out)


def label_match(rows: list, words: str):
    """'water tower' -> the row index of that object in a scene manifest (or None)."""
    w = str(words).lower().strip()
    if not w:
        return None
    m = re.match(r"#?(\d+)$", w)
    if m:
        return int(m.group(1))
    best = None
    for r in rows:
        lab = str(r[1]).lower()
        if w in lab or lab in w:
            return int(r[0])
        if best is None and any(t in lab for t in re.findall(r"[a-z]{4,}", w)):
            best = int(r[0])
    return best


class Ground:
    """Keeps scene manifests and the last area map; the Director sees a short summary each cycle."""

    def __init__(self, log=None):
        self.log = log or (lambda *a: None)
        self.scenes: dict = {}
        self.area: dict = {}
        self.area_ref = ""
        self.fixes: deque = deque(maxlen=20)
        self._lock = threading.Lock()

    def scene(self, key, info: dict):
        with self._lock:
            self.scenes[key] = {**info, "t": time.time()}
            if len(self.scenes) > 30:
                for k in sorted(self.scenes, key=lambda k: self.scenes[k]["t"])[:5]:
                    self.scenes.pop(k, None)

    def find(self, words: str):
        """objects of that meaning inside known scenes -> [(scene key, row)]"""
        w = str(words).lower()
        out = []
        with self._lock:
            for k, info in self.scenes.items():
                for r in info.get("rows") or []:
                    lab = str(r[1]).lower()
                    if w in lab or (len(lab) > 3 and lab in w):
                        out.append((k, r, info))
        return out

    def fixed(self, text: str):
        self.fixes.append(f"{time.strftime('%H:%M')} {text}")

    def brief(self, n_scenes: int = 3) -> str:
        with self._lock:
            recent = sorted(self.scenes.items(), key=lambda kv: -kv[1]["t"])[:n_scenes]
            lines = [scene_text(k, v, max_rows=8) for k, v in recent]
            fixes = list(self.fixes)[-3:]
        out = ""
        if lines:
            out += "SCENES (what is inside, measured):\n" + "\n".join(lines)
        if fixes:
            out += ("\n" if out else "") + "UNITS FIXED BY CODE (after they spawned): " + " | ".join(fixes)
        return out
