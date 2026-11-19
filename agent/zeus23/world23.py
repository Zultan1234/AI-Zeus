"""V023: what the agent keeps track of beyond V020's registry.

Attachments   what is attached to what (the game is asked; this is the agent's copy, refreshed after every attach,
              detach and attachments call). Zeus never again says "strapped down" about a crate lying on the ground.
MapFeatures   what each named place really has (docks, industry, fuel, military, airfield, church, ...), surveyed once
              per map by the mission (AIZ23_fnc_mapFeatures) and cached in sites/map_features_<world>.json.
              Handles like "feature:docks@Kavala" resolve to the real centre of those piers.
Markers       the purposeful map markers Zeus placed (objective, meet, rally, danger, route, info), one per purpose and
              subject, replaced when they move and removed when done.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from pathlib import Path

FEATURE_WORDS = {
    "docks": ["dock", "docks", "harbour", "harbor", "port", "pier", "piers", "quay", "wharf", "marina", "shipyard", "jetty",
              "fishing boats", "ferry", "smuggl"],
    "industry": ["factory", "warehouse", "industrial", "plant", "workshop", "depot"],
    "fuel": ["fuel", "refinery", "gas station", "petrol", "tanker"],
    "airfield": ["airfield", "airport", "airstrip", "hangar", "runway"],
    "military": ["military base", "barracks", "army base", "outpost", "garrison"],
    "church": ["church", "chapel", "monastery", "priest"],
    "castle": ["castle", "fortress", "citadel"],
    "hospital": ["hospital", "clinic"],
    "market": ["market", "bazaar", "shop"],
    "lighthouse": ["lighthouse"],
    "power": ["power plant", "power station", "substation", "solar farm", "wind farm"],
    "quarry": ["quarry", "mine shaft", "mining"],
    "stadium": ["stadium"],
}


def needed_features(text: str) -> list:
    t = " " + str(text or "").lower() + " "
    out = []
    for kind, words in FEATURE_WORDS.items():
        for w in words:
            if re.search(r"\b" + re.escape(w), t):
                out.append(kind)
                break
    return out


class Attachments:
    def __init__(self):
        self.lock = threading.Lock()
        self.items: dict = {}          # object key -> {vkey, object, vehicle, where, t}

    def set(self, okey, vkey, oname="", vname="", where=""):
        with self.lock:
            if vkey:
                self.items[okey] = {"vkey": vkey, "object": oname, "vehicle": vname, "where": where, "t": time.time()}
            else:
                self.items.pop(okey, None)

    def refresh(self, rows, keys_asked=None):
        """rows: [[okey, oname, vkey, vname, where]] from AIZ23_fnc_attachments (the game's truth)."""
        seen = set()
        for okey, oname, vkey, vname, where in rows or []:
            seen.add(okey)
            self.set(okey, vkey, oname, vname, where or (self.items.get(okey) or {}).get("where", ""))
        if keys_asked is not None:
            with self.lock:
                for k in list(self.items):
                    if k in keys_asked and k not in seen:
                        self.items.pop(k, None)

    def of_vehicle(self, vkey) -> list:
        with self.lock:
            return [(k, v) for k, v in self.items.items() if v["vkey"] == vkey]

    def line(self, key) -> str:
        with self.lock:
            a = self.items.get(key)
            on = [(k, v) for k, v in self.items.items() if v["vkey"] == key]
        out = []
        if a:
            out.append(f"{key} is ATTACHED to {a['vehicle']} ({a['vkey']}){', ' + a['where'] if a['where'] else ''}")
        if on:
            out.append(f"{key} CARRIES: " + ", ".join(f"{v['object']} ({k}{', ' + v['where'] if v['where'] else ''})" for k, v in on))
        return "; ".join(out)

    def view(self) -> str:
        with self.lock:
            if not self.items:
                return "nothing is attached to anything"
            return "\n".join(f"- {v['object']} ({k}) attached to {v['vehicle']} ({v['vkey']}){', ' + v['where'] if v['where'] else ''}"
                             for k, v in self.items.items())


class MapFeatures:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.places: list = []         # [{name, type, pos, kinds: {kind: [count, [x,y], water_m]}}]
        self.ready = False
        if self.path.exists():
            try:
                self._set(json.loads(self.path.read_text(encoding="utf-8")).get("places") or [])
            except Exception:              # noqa: BLE001
                pass

    def _set(self, rows):
        out = []
        for r in rows:
            if isinstance(r, dict):
                out.append(r)
            elif isinstance(r, (list, tuple)) and len(r) >= 4:
                out.append({"name": r[0], "type": r[1], "pos": r[2], "kinds": r[3] or {}})
        self.places = out
        self.ready = bool(out)

    def store(self, rows, world=""):
        self._set(rows)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"world": world, "t": time.strftime("%Y-%m-%d %H:%M"), "places": self.places},
                                        ensure_ascii=False), encoding="utf-8")

    def _good(self, kind, info) -> bool:
        n, _c, water = (list(info) + [0, None, 9999])[:3]
        if kind == "docks":
            return n >= 3 and float(water) <= 120          # piers that really meet the sea
        return n >= (2 if kind in ("industry", "military", "market") else 1)

    def has(self, place: str) -> list:
        p = self.get(place)
        return sorted(k for k, v in (p or {}).get("kinds", {}).items() if self._good(k, v)) if p else []

    def get(self, place: str):
        pl = str(place or "").strip().lower()
        return next((p for p in self.places if str(p["name"]).lower() == pl), None)

    def where(self, kind: str, place: str):
        """[x,y] centre of that kind in that place, or None."""
        p = self.get(place)
        if not p:
            return None
        info = (p.get("kinds") or {}).get(kind)
        return list(info[1]) if info and self._good(kind, info) else None

    def with_kind(self, kind: str, near=None, limit=6) -> list:
        rows = []
        for p in self.places:
            info = (p.get("kinds") or {}).get(kind)
            if info and self._good(kind, info):
                d = math.dist(near[:2], info[1]) if near else 0
                rows.append((d, p, info))
        rows.sort(key=lambda r: r[0])
        return rows[:limit]

    def resolve(self, text: str):
        """'feature:docks@Kavala' -> [x,y]."""
        m = re.match(r"^feature:([a-z]+)@(.+)$", str(text or "").strip(), re.I)
        if not m:
            return None
        return self.where(m.group(1).lower(), m.group(2).strip())

    def describe(self, kind, near=None, limit=6) -> str:
        rows = self.with_kind(kind, near, limit)
        if not rows:
            return f"NO_PLACE: no surveyed place on this map has {kind}"
        out = []
        for d, p, info in rows:
            extra = f", sea {int(info[2])} m" if kind == "docks" else ""
            out.append(f"feature:{kind}@{p['name']} - {kind} of {p['name']} ({p['type']}): {info[0]} pieces, centre {info[1]}{extra}"
                       + (f", {int(d)} m away" if near else ""))
        return "\n".join(out)


class Markers:
    """Purposeful markers: one per (purpose, subject); moving a subject moves its marker."""
    STYLE = {"objective": ("mil_objective", "ColorRed"), "meet": ("mil_join", "ColorBlue"), "rally": ("mil_flag", "ColorGreen"),
             "danger": ("mil_warning", "ColorOrange"), "route": ("mil_arrow2", "ColorBlue"), "info": ("mil_dot", "ColorBlack"),
             "extract": ("mil_end", "ColorGreen"), "target": ("mil_destroy", "ColorRed"), "unknown": ("hd_unknown", "ColorBlack")}

    def __init__(self):
        self.items: dict = {}          # name -> {purpose, subject, label, pos, t}
        self.seq = 0

    def name_for(self, purpose, subject) -> str:
        for n, m in self.items.items():
            if m["purpose"] == purpose and m["subject"] == subject:
                return n
        self.seq += 1
        return f"aiz11_v23_{purpose}_{self.seq}"

    def view(self) -> str:
        return "\n".join(f"- {m['purpose']}: {m['label']} at {m['pos']} ({n})" for n, m in self.items.items()) or "no markers placed"
