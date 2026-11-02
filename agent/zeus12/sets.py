"""V012 sets: compositions WITH PEOPLE (sets.json). Like the V011 presets - keep a set as it is, remove optional
items, add up to 3 props - but a set also has actors (posed people of the side) and manned static weapons, and
knows how it is placed (road / open / high ground / building) so a checkpoint is built ACROSS a real road."""
from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).resolve().parent / "sets.json"
POSES = ["guard", "watch", "idle", "sit_ground", "sit_chair", "sit_table", "sit_high", "lean", "lean_table", "briefing",
         "briefing_point", "listen", "kneel", "repair", "repair_prone", "injured", "medic", "civ_idle", "civ_sit",
         "civ_sit_chair", "sad", "hands_up", "captive", "cower", "none"]
MAX_ADD = 3
_DATA: dict | None = None


def data() -> dict:
    global _DATA
    if _DATA is None:
        _DATA = json.loads(PATH.read_text(encoding="utf-8"))
    return _DATA


def sets() -> dict:
    return data()["sets"]


def menu() -> dict:
    out = {}
    for k, s in sets().items():
        core = [it[5] for it in s["items"] if it[4]]
        opt = [it[5] for it in s["items"] if not it[4]]
        out[k] = {"desc": s["desc"], "placed": s["anchor"], "core": core, "optional": opt}
    return out


def compose(name: str, remove=(), add=(), props: dict | None = None, extra_people=()) -> tuple[list, list]:
    """-> (items for AIZ12_fnc_buildSet [[class, [dx,dy,dz], dir, mode, label, pose], ...], notes).
    remove: optional labels to drop. add: prop labels (from the V011 PROPS list). extra_people: [{"pose":..,"role":..}]"""
    s = sets().get(str(name).lower())
    if not s:
        return [], [f"unknown set {name}"]
    notes = []
    rm = {str(x).strip().lower() for x in (remove or []) if str(x).strip()}
    items = []
    for cls, off, d, mode, core, label, pose in s["items"]:
        if label.lower() in rm:
            if core:
                notes.append(f"'{label}' is core - kept")
            else:
                continue
        items.append([cls, list(off), d, mode, label, pose])
    props = props or {}
    ring = [(4.5, 4.5), (-4.5, 4.5), (4.5, -4.5)]
    for i, lab in enumerate([a for a in (add or []) if a][:MAX_ADD]):
        p = props.get(str(lab).lower()) or props.get(str(lab))
        if not p:
            notes.append(f"unknown prop '{lab}' - skipped")
            continue
        cls = p[0] if isinstance(p, (list, tuple)) else p.get("class") if isinstance(p, dict) else str(p)
        dx, dy = ring[i % len(ring)]
        items.append([cls, [dx, dy, 0], 0, "static", str(lab), ""])
    ring2 = [(-3, -3), (3, -3), (0, -4.5), (-4.5, 0)]
    for i, pp in enumerate(list(extra_people or [])[:4]):
        pose = str((pp or {}).get("pose") or "idle")
        if pose not in POSES:
            notes.append(f"unknown pose '{pose}' - idle")
            pose = "idle"
        dx, dy = ring2[i % len(ring2)]
        items.append(["%CIV" if s.get("side") == "civilian" else "%MAN", [dx, dy, 0], 180, "actor", str((pp or {}).get("role") or "person"), pose])
    return items, notes


def sqf_items(items: list) -> list:
    """The exact list the mission builds (drops nothing; kept as a separate step for tests)."""
    return [[c, [float(o[0]), float(o[1]), float(o[2]) if len(o) > 2 else 0.0], float(d), m, lab, pose] for c, o, d, m, lab, pose in items]


def actors_of(items: list) -> int:
    return sum(1 for it in items if it[3] in ("actor", "manned"))
