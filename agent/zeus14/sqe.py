"""Eden composition (.sqe) importer.

Workshop compositions (Steam\\steamapps\\workshop\\content\\107410\\<id>\\composition.sqe) and compositions saved in
Eden (Documents\\Arma 3 - Other Profiles\\<profile>\\compositions\\<name>\\composition.sqe, also "Arma 3\\compositions")
become library entries like the ZEC ones: objects relative to the centre, [class, dx, dy, dz, dir(, side)].

Eden stores a position as [x, altitude, y] and angles in radians [pitch, yaw, roll]; groups and layers nest their
items in "Entities". Units keep their side so the scene can bring its own people."""
from __future__ import annotations

import math
import re
from pathlib import Path

from .cfgparse import TOKEN, parse

SIDES = {"west": 1, "east": 0, "independent": 2, "guer": 2, "civilian": 3, "empty": 8}


def _items(node) -> list:
    out = []
    items = node["_classes"].get("Entities") or node["_classes"].get("items") or node["_classes"].get("Items") or {"_classes": {}}
    for _, it in items["_classes"].items():
        dt = str(it.get("dataType", "")).lower()
        if dt == "object":
            pi = it["_classes"].get("PositionInfo") or {}
            pos = (list(pi.get("position") or [0, 0, 0]) + [0, 0, 0])[:3]
            ang = (list(pi.get("angles") or [0, 0, 0]) + [0, 0, 0])[:3]
            out.append({"type": it.get("type", ""), "x": float(pos[0]), "y": float(pos[2]), "z": float(pos[1]),
                        "dir": math.degrees(float(ang[1])) % 360, "side": SIDES.get(str(it.get("side", "Empty")).lower(), 8),
                        "atl": bool(int(it.get("atlOffset", 0) or 0) == 0)})
        elif dt in ("group", "layer", "logic") or it["_classes"].get("Entities"):
            out.extend(_items(it))
    return out


def parse_sqe(text: str) -> list:
    toks = []
    for t in TOKEN.findall(text):
        if not t.startswith(("//", "/*", "#")):
            toks.append(t)
    root, _ = parse(toks)
    objs = _items(root)
    return [o for o in objs if o["type"]]


def to_entry(objs: list, name: str, source: str, ident: str) -> dict | None:
    if not objs:
        return None
    cx = sum(o["x"] for o in objs) / len(objs)
    cy = sum(o["y"] for o in objs) / len(objs)
    zmin = min(o["z"] for o in objs)
    objects = []
    for o in objs:
        dz = round(o["z"] - zmin, 2) if not o.get("atl") else 0.0
        row = [o["type"], round(o["x"] - cx, 2), round(o["y"] - cy, 2), dz, round(o["dir"], 1)]
        if o["side"] != 8:
            row.append(o["side"])
        objects.append(row)
    radius = max(math.hypot(r[1], r[2]) for r in objects) + 2
    from .library import tags_for  # noqa: PLC0415
    return {"id": "sqe_" + re.sub(r"[^a-z0-9]+", "_", ident.lower()).strip("_")[:60], "name": name, "group": "custom", "env": "any",
            "category": "Imported", "source": source, "objects": objects, "radius": round(radius, 1),
            "size": [round(max(r[1] for r in objects) - min(r[1] for r in objects), 1), round(max(r[2] for r in objects) - min(r[2] for r in objects), 1)],
            "tags": tags_for(name, "", objects)}


def scan(dirs) -> list:
    """Every composition.sqe under the given folders -> library entries (bad files are skipped)."""
    out = []
    for d in dirs or []:
        try:
            t = str(d)
            if t.startswith("~"):
                t = str(Path.home()) + t[1:]          # "~\OneDrive\Documents\..." on Windows
            p = Path(t)
            if not p.exists():
                continue
        except Exception:  # noqa: BLE001  (no home folder / bad path)
            continue
        for f in list(p.rglob("composition.sqe"))[:400]:
            try:
                name = f.parent.name
                hdr = f.parent / "header.sqe"
                if hdr.exists():
                    m = re.search(r'name\s*=\s*"([^"]+)"', hdr.read_text(encoding="utf-8", errors="replace"))
                    if m:
                        name = m.group(1)
                e = to_entry(parse_sqe(f.read_text(encoding="utf-8", errors="replace")), name, f"Eden/workshop: {f.parent}", f"{f.parent.name}_{name}")
                if e:
                    out.append(e)
            except Exception:  # noqa: BLE001
                continue
    return out
