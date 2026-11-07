"""V014 COMPOSITION LIBRARY: hand-made scenes instead of objects typed in by a model.

* ZEC "Zeus and Eden Templates" (Steam Workshop 642912021 - 2600K and contributors) and ALiVE.OS compositions
  (GPL-2), converted to zeus14/compositions.json by tools/convert_compositions.py: ~540 scenes per terrain style
  (checkpoints, roadblocks, camps, outposts, field HQs, forts, supply depots, medical, comms, fuel, helipads...).
* Eden / workshop compositions (.sqe) found in the folders of config "compositions.dirs" are added at start.
* The agent picks by what is asked (tags), side style (military / guerrilla / civilian), size and the map's terrain
  style; the mission fits, spawns, verifies and repairs it (aizeus14.sqf AIZ14_fnc_compPlace).
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

TAG_WORDS = {
    "checkpoint": ["checkpoint", "roadblock", "barricade", "vcp", "gate"],
    "roadblock": ["roadblock", "barricade", "road block"],
    "camp": ["camp", "bivouac", "tent", "hideout"],
    "outpost": ["outpost", "post", "observation", "op "],
    "hq": ["hq", "headquarter", "command", "fieldhq", "field hq", "tactical operations"],
    "fort": ["fort", "bunker", "fortif", "strongpoint", "trench"],
    "supplies": ["suppl", "cache", "ammo", "storage", "depot", "logistic", "warehouse"],
    "medical": ["medical", "hospital", "aid", "triage", "field hospital"],
    "comms": ["comms", "radio", "antenna", "relay", "communication"],
    "heliport": ["heli", "helipad", "landing", "lz"],
    "airport": ["airport", "airfield", "hangar", "runway"],
    "fuel": ["fuel", "refuel", "petrol", "gas station"],
    "mortar": ["mortar", "artillery", "firebase", "fire base", "howitzer"],
    "aa": ["aa ", "anti air", "anti-air", "sam", "air defen"],
    "crashsite": ["crash", "wreck"],
    "construction": ["construction", "building site", "crane"],
    "power": ["power", "generator", "solar", "transformer"],
    "marine": ["marine", "pier", "boat", "harbour", "harbor", "dock"],
    "training": ["training", "range", "course", "shooting"],
    "settlement": ["settlement", "village", "house", "slum", "shack", "town", "market", "farm"],
    "industrial": ["industrial", "factory", "mining", "mine", "quarry"],
    "rail": ["rail", "train"],
    "interior": ["interior", "room", "office", "barracks"],
    "sniper": ["sniper", "overwatch"],
    "mg": ["mg ", "machine gun", "hmg", "gun nest", "nest"],
}
CATEGORY_TAGS = {"airports": "airport", "camps": "camp", "checkpoints": "checkpoint", "comms": "comms", "construction": "construction",
                 "crashsites": "crashsite", "fieldhq": "hq", "fort": "fort", "fuel": "fuel", "heliports": "heliport", "hq": "hq",
                 "marine": "marine", "medical": "medical", "outposts": "outpost", "power": "power", "supplies": "supplies",
                 "supports": "mortar", "training": "training", "settlements": "settlement", "industrial": "industrial",
                 "mining": "industrial", "rail": "rail", "general": "settlement", "interiors": "interior"}

def tags_for(name: str, category: str, objects: list) -> list:
    low = f" {name.lower()} {category.lower()} "
    tags = set()
    for tag, words in TAG_WORDS.items():
        if any(w in low for w in words):
            tags.add(tag)
    ct = CATEGORY_TAGS.get(category.lower().replace(" ", ""))
    if ct:
        tags.add(ct)
    cls = " ".join(o[0].lower() for o in objects)
    if "mortar" in cls:
        tags.add("mortar")
    if "bargate" in cls:
        tags.add("checkpoint")
    if any(w in cls for w in ("tent", "campfire", "fireplace", "sleeping_bag")):
        tags.add("camp")
    if any(w in cls for w in ("_aa_", "titan_aa", "_aa_f", "zu23", "static_aa")):
        tags.add("aa")
    if any(w in cls for w in ("hmg", "gmg", "_mg_", "m2", "dshk", "kord")):
        tags.add("mg")
    if any(w in cls for w in ("medical", "stretcher", "firstaid", "medkit", "bodybag")):
        tags.add("medical")
    return sorted(tags)



# the map's look -> the terrain styles to prefer (first = best)
ENV_FOR_WORLD = {"altis": ["urban", "desert"], "stratis": ["urban", "desert"], "malden": ["urban", "woodland"], "tanoa": ["pacific"],
                 "enoch": ["woodland"], "livonia": ["woodland"], "takistan": ["desert"], "zargabad": ["desert"], "chernarus": ["woodland"],
                 "vr": ["urban"]}
WANT_TAGS = {
    "checkpoint": ["checkpoint"], "roadblock": ["roadblock", "checkpoint"], "camp": ["camp"], "hideout": ["camp"],
    "outpost": ["outpost"], "observation post": ["outpost"], "hq": ["hq"], "command post": ["hq"], "fob": ["hq", "fort", "outpost"],
    "base": ["hq", "fort"], "bunker": ["fort"], "fort": ["fort"], "mortar": ["mortar"], "artillery": ["mortar"], "aa": ["aa"],
    "air defence": ["aa"], "medical": ["medical"], "aid station": ["medical"], "hospital": ["medical"], "supply": ["supplies"],
    "cache": ["supplies"], "depot": ["supplies"], "fuel": ["fuel"], "comms": ["comms"], "radio": ["comms"], "helipad": ["heliport"],
    "lz": ["heliport"], "mg nest": ["mg", "fort"], "machine gun": ["mg"], "sniper": ["sniper", "outpost"], "crash site": ["crashsite"],
    "wreck": ["crashsite"], "construction": ["construction"], "training": ["training"], "village": ["settlement"], "shack": ["settlement"],
}
SIZE = {"small": (0, 13), "medium": (11, 24), "large": (20, 60)}


class CompositionLibrary:
    def __init__(self, path=None, extra_dirs=None, log=None):
        self.log = log or (lambda *a: None)
        self.items: list = []
        self.by_id: dict = {}
        p = Path(path) if path else Path(__file__).with_name("compositions.json")
        try:
            self.items = json.loads(p.read_text(encoding="utf-8"))["compositions"]
        except Exception as e:  # noqa: BLE001
            self.log("warn", f"composition library not loaded ({e})")
        if extra_dirs:
            from .sqe import scan  # noqa: PLC0415
            imported = scan(extra_dirs)
            self.items.extend(imported)
            if imported:
                self.log("system", f"compositions: {len(imported)} imported from Eden / workshop folders")
        self.by_id = {c["id"]: c for c in self.items}

    def __len__(self):
        return len(self.items)

    def get(self, cid):
        return self.by_id.get(str(cid))

    @staticmethod
    def style_for(side: str, want: str = "") -> list:
        w = str(want).lower()
        if any(x in w for x in ("insurgent", "guerrilla", "rebel", "militia", "improvised", "improvized", "bandit", "cartel", "partisan")):
            return ["guerrilla", "military"]
        if str(side).lower() == "civilian" or any(x in w for x in ("civilian", "village", "farm", "construction", "market")):
            return ["civilian", "guerrilla"]
        return ["military", "guerrilla"]

    def tags_wanted(self, want: str) -> list:
        w = " " + str(want).lower() + " "
        out = []
        for k, tags in sorted(WANT_TAGS.items(), key=lambda kv: -len(kv[0])):
            if k in w:
                out.extend(t for t in tags if t not in out)
        if not out:
            out = [t for t in TAG_WORDS if t in w]
        return out

    def search(self, want: str, side: str = "east", size: str = "", world: str = "altis", max_radius: float = 0, n: int = 5,
               exclude=(), rnd=random.random) -> list:
        tags = self.tags_wanted(want)
        styles = self.style_for(side, want)
        envs = ENV_FOR_WORLD.get(str(world).lower(), ["urban"])
        lo, hi = SIZE.get(str(size).lower(), (0, 99))
        words = [x for x in re.findall(r"[a-z]{3,}", str(want).lower()) if x not in ("the", "and", "with", "for")]
        scored = []
        for c in self.items:
            if c["id"] in exclude:
                continue
            if c["env"] not in envs and c["env"] != "any":
                continue
            if max_radius and c["radius"] > max_radius:
                continue
            s = 0.0
            hit = [t for t in tags if t in c["tags"]]
            if tags and not hit:
                continue
            s += 10 * len(hit)
            nm = (c["name"] + " " + c["category"]).lower()
            s += sum(3 for w in words if w in nm)
            s += 6 if c["group"] == styles[0] else (2 if c["group"] in styles else -8)
            s += 4 if c["env"] == envs[0] else 0
            if lo <= c["radius"] <= hi:
                s += 5
            elif size:
                s -= 6
            s += 3 if c["group"] == "custom" else 0
            s += rnd() * 3                                 # variety: not always the same checkpoint
            scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [c for _, c in scored[:n]]

    @staticmethod
    def line(c) -> str:
        kinds = ", ".join(c["tags"][:4]) or c["category"]
        return f"{c['id']}: {c['name']} ({c['group']}, {c['category'] or 'misc'}) - {len(c['objects'])} objects, {round(c['radius'])} m across-radius, {kinds}"

    @staticmethod
    def objects_sqf(c, max_objects=160) -> list:
        return [list(o[:5]) for o in c["objects"][:max_objects]]
