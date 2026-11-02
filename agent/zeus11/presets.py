"""V011 decoration v3: preset compositions with item lists (presets.json).

The decoration agent picks a PRESET and may keep it as it is (preferred), remove optional items or add up to 3 props
from the PROPS catalogue. compose() turns that choice into the exact item list the mission builds - "like a preset
command, but a preset composition". All of it is code; a wrong label is ignored, never guessed.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

PATH = Path(__file__).resolve().parent / "presets.json"
MAX_ADD = 3
_DATA: dict | None = None


def data() -> dict:
    global _DATA
    if _DATA is None:
        _DATA = json.loads(PATH.read_text(encoding="utf-8"))
    return _DATA


def presets() -> dict:
    return data()["presets"]


def props() -> dict:
    return data()["props"]


def menu(names=None) -> dict:
    """What the model sees: preset -> {desc, core items, optional items}. Short, so the call stays cheap."""
    out = {}
    for k, p in presets().items():
        if names is not None and k not in names:
            continue
        core = sorted({it[5] for it in p["items"] if it[4]})
        opt = sorted({it[5] for it in p["items"] if not it[4]} - set(core))
        out[k] = {"desc": p["desc"], "core": core, "optional": opt}
    return out


def _is_table(cls: str) -> bool:
    return "table" in cls.lower()


def compose(name: str, remove=(), add=()) -> tuple[list, list]:
    """-> (items for AIZ11_fnc_buildComposition [[class, [dx,dy,dz], dir, mode], ...], notes).
    Core items always stay. Removing a table also removes what stands on it. Added props go on a ring around."""
    p = presets().get(str(name).lower())
    if not p:
        return [], [f"unknown preset {name}"]
    notes = []
    rm = {str(x).strip().lower() for x in (remove or []) if str(x).strip()}
    items, dropped_table = [], False
    for cls, off, d, mode, core, label in p["items"]:
        if label.lower() in rm:
            if core:
                notes.append(f"kept {label} (core of {name})")
            else:
                if _is_table(cls):
                    dropped_table = True
                continue
        items.append([cls, list(off), d, mode])
    if dropped_table:
        items = [it for it in items if it[3] != "top"]
    if rm - {it[5].lower() for it in p["items"]}:
        notes.append("not in this preset: " + ", ".join(sorted(rm - {it[5].lower() for it in p["items"]})))
    pr = {k.lower(): v for k, v in props().items()}
    reach = max([math.hypot(it[1][0], it[1][1]) for it in items] or [2.0]) + 2.5
    added = 0
    for lab in list(add or [])[:MAX_ADD + 3]:
        cls = pr.get(str(lab).strip().lower())
        if not cls:
            notes.append(f"no prop called {lab}")
            continue
        if added >= MAX_ADD:
            notes.append(f"{lab}: max {MAX_ADD} added props")
            continue
        ang = math.radians(200 + added * 55)
        items.append([cls, [round(reach * math.sin(ang), 1), round(reach * math.cos(ang), 1), 0], round(math.degrees(ang)) % 360,
                      "sim" if cls.startswith("%") else "static"])
        added += 1
    return items, notes


def anims_for(name: str) -> list:
    p = presets().get(str(name).lower())
    return list(p.get("anims") or []) if p else []


# which preset a freshly created site gets when nobody asked for decoration (code only, $0)
SITE_PRESET = {
    "hostage_situation": "hostage_guard",
    "garrison_building": "guard_post",
    "defend": "sandbag_nest",
    "garrison": "guard_post",
    "objective:destroy": "supply_dump",
    "objective:capture": "observation_post",
    "objective:defend": "sandbag_nest",
    "objective:cache": "supply_dump",
    "objective:intel": "command_post",
}


def site_preset(tool: str, kind: str = "") -> str | None:
    if tool in SITE_PRESET:
        return SITE_PRESET[tool]
    if tool == "place_units":
        return SITE_PRESET.get(kind)
    if tool == "set_objective":
        k = str(kind).lower()
        for key in ("destroy", "capture", "defend", "cache", "intel"):
            if key in k:
                return SITE_PRESET[f"objective:{key}"]
    return None
