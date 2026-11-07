"""Build zeus14/compositions.json from composition sources.

Sources:
  1. ZEC "Zeus and Eden Templates" (Steam Workshop 642912021, by 2600K and contributors), as shipped in ALiVE.OS
     (GPL-2, github.com/ALiVEOS/ALiVE.OS, addons/composition_a3 + composition_alive): CfgGroups >> Empty classes.
  2. Eden compositions (.sqe) from the Steam Workshop folder and the Arma profile "compositions" folders - see
     zeus14/sqe.py; those are imported by the agent at start, not by this script.

Usage:  python tools/convert_compositions.py <path to ALiVE.OS/addons> zeus14/compositions.json
Each composition becomes:
  {"id", "name", "group": military|guerrilla|civilian, "env": urban|desert|woodland|pacific, "category", "source",
   "objects": [[class, dx, dy, dz, dir], ...], "radius", "size": [w, l], "tags": [...]}
The agent filters by the map's environment, matches tags to what is asked for, and the mission places it."""
from __future__ import annotations

import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zeus14.cfgparse import parse, tokens  # noqa: E402
from zeus14.library import tags_for  # noqa: E402

ENVS = {"": "urban", "desert": "desert", "pacific": "pacific", "woodland": "woodland"}


def strings(path: Path) -> dict:
    out = {}
    try:
        root = ET.parse(path).getroot()
    except Exception:  # noqa: BLE001
        return out
    for k in root.iter("Key"):
        e = k.find("English")
        if k.get("ID") and e is not None and e.text:
            out[k.get("ID").upper()] = e.text.strip()
    return out


def name_of(v, st):
    v = str(v or "").lstrip("$")
    if v.upper().startswith("STR_"):
        return st.get(v.upper(), re.sub(r"(?<!^)(?=[A-Z])", " ", v.split("_")[-1]))
    return v


def walk(node, st, path, out, source):
    for cname, child in node["_classes"].items():
        objs = [c for k, c in child["_classes"].items() if k.lower().startswith("object") and "vehicle" in c]
        if objs:
            raw = []
            for o in objs:
                p = o.get("position") or [0, 0, 0]
                p = (list(p) + [0, 0, 0])[:3]
                raw.append([str(o["vehicle"]), round(float(p[0]), 2), round(float(p[1]), 2), round(float(p[2]), 2),
                            round(float(o.get("dir", 0)) % 360, 1), int(o.get("side", 8))])
            cx = sum(o[1] for o in raw) / len(raw)
            cy = sum(o[2] for o in raw) / len(raw)
            objects = [[o[0], round(o[1] - cx, 2), round(o[2] - cy, 2), o[3], o[4]] + ([o[5]] if o[5] != 8 else []) for o in raw]
            xs = [o[1] for o in objects]
            ys = [o[2] for o in objects]
            radius = max(math.hypot(o[1], o[2]) for o in objects) + 2
            group_key = path[0].lower() if path else "misc"
            grp, _, env = group_key.partition("_")
            category = name_of(path[1] if len(path) > 1 else "", st) if len(path) > 1 else ""
            cat_raw = path[1] if len(path) > 1 else ""
            name = name_of(child.get("name", cname), st)
            out.append({
                "id": f"zec_{grp}_{ENVS.get(env, env)}_{cname}".lower(),
                "name": name, "group": grp, "env": ENVS.get(env, env), "category": re.sub(r"(?<!^)(?=[A-Z])", " ", cat_raw).strip(),
                "source": source, "objects": objects, "radius": round(radius, 1),
                "size": [round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1)],
                "tags": tags_for(name, cat_raw + " " + category, objects),
            })
        elif child["_classes"]:
            walk(child, st, path + [cname], out, source)


def main(addons: Path, dest: Path):
    out = []
    for comp, source in (("composition_a3", "ZEC (Zeus and Eden Templates) via ALiVE.OS"), ("composition_alive", "ALiVE.OS")):
        base = addons / comp
        if not (base / "CfgGroups.hpp").exists():
            continue
        st = strings(base / "stringtable.xml")
        toks = tokens(base / "CfgGroups.hpp", base)
        root, _ = parse(toks)
        empty = root["_classes"]["CfgGroups"]["_classes"]["Empty"]
        walk(empty, st, [], out, source)
    seen, uniq = set(), []
    for c in out:
        if c["id"] in seen:
            continue
        seen.add(c["id"])
        uniq.append(c)
    dest.write_text(json.dumps({"_doc": "Composition library for AI Zeus V014. Sources: ZEC - Zeus and Eden Templates (2600K and "
                                        "contributors, Steam Workshop 642912021) and ALiVE.OS compositions (GPL-2, ALiVE mod team), "
                                        "converted by tools/convert_compositions.py. Objects: [class, dx, dy, dz, dir(, side)] "
                                        "relative to the centre.", "compositions": uniq}, separators=(",", ":")), encoding="utf-8")
    return uniq


if __name__ == "__main__":
    res = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(len(res), "compositions")
