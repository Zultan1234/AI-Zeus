"""V014: when a story person says a concrete thing exists, MAKE IT EXIST.

V013: Angelos said "my cousin Stavros has an old pickup by the square" - there was none. amsid: "IF THE AI SAYS
THERE IS A PICKUP YOU SHOULD ACTUALLY SPAWN ONE". Now an NPC line that claims a vehicle (pickup, truck, car, van,
tractor, motorbike, boat) - "he has", "there's a ... parked", "by the square" - is checked against the game: if no
such empty vehicle is within 300 m of the speaker, code parks a fitting civilian one near him (out of the players'
sight when possible, by a road or beside a house), unlocked with some fuel, named after its owner ("Stavros's
pickup"), and puts it in the registry and the operation record. Negated / conditional lines are ignored
("nobody has a car", "if I had a truck"). At most `max_per_hour`."""
from __future__ import annotations

import re
import time

from zeus13.truth13 import _sentences, affirmative

VEHICLE = re.compile(r"\b(pick-?up|pickup truck|truck|lorry|car|van|tractor|motorbike|motorcycle|scooter|quad|jeep|offroad|boat|fishing boat)\b", re.I)
CUE = re.compile(r"\b(has|have|got|owns|keeps|there'?s|there is|parked|sits|stands|by the|behind the|next to|in (the|his|her|my) (yard|garage|barn)|"
                 r"take (it|his|mine|my)|you can (take|borrow|use))\b", re.I)
OWNER = re.compile(r"\b([A-Z][a-z]{2,})(?:'s| has| keeps| owns)\b")
CLASSES = {"pickup": ["C_Offroad_01_F", "C_Offroad_02_unarmed_F"], "truck": ["C_Truck_02_transport_F", "C_Van_01_transport_F"],
           "car": ["C_Hatchback_01_F", "C_SUV_01_F", "C_Offroad_01_F"], "van": ["C_Van_01_box_F", "C_Van_02_transport_F", "C_Van_01_transport_F"],
           "tractor": ["C_Tractor_01_F", "C_Offroad_01_F"], "motorbike": ["C_Quadbike_01_F"], "quad": ["C_Quadbike_01_F"],
           "jeep": ["C_Offroad_02_unarmed_F", "C_Offroad_01_F"], "boat": ["C_Boat_Civil_01_F", "C_Rubberboat"]}
NOUN = {"pick-up": "pickup", "pickup truck": "pickup", "lorry": "truck", "motorcycle": "motorbike", "scooter": "motorbike",
        "offroad": "pickup", "fishing boat": "boat"}
NOT_NAMES = {"The", "There", "Yes", "No", "My", "His", "Her", "They", "We", "You", "It", "He", "She", "If", "But", "And", "Well"}


def claimed_vehicle(text: str):
    """-> (noun, owner or "") when an NPC line claims a vehicle exists, else None."""
    for s in _sentences(text):
        m = VEHICLE.search(s)
        if not m or not CUE.search(s) or not affirmative(s):
            continue
        noun = NOUN.get(m.group(1).lower(), m.group(1).lower())
        o = OWNER.search(s)
        owner = o.group(1) if o and o.group(1) not in NOT_NAMES else ""
        return noun, owner
    return None


class ClaimMaker:
    def __init__(self, ctx, cfg, log=None):
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        c = cfg.get("claims") or {}
        self.on = bool(c.get("enabled", True))
        self.max_per_hour = int(c.get("max_per_hour", 3))
        self.made: list = []

    def after_npc_line(self, npc_key: str, npc_name: str, text: str) -> str:
        """Called after an NPC spoke. Returns a note for the logs / Director ('' when nothing was needed)."""
        if not self.on or not npc_key:
            return ""
        got = claimed_vehicle(text)
        if not got:
            return ""
        now = time.time()
        self.made = [t for t in self.made if now - t < 3600]
        if len(self.made) >= self.max_per_hour:
            return ""
        noun, owner = got
        tools = self.ctx["tools"]
        kinds = '["LandVehicle"]' if noun != "boat" else '["Ship"]'
        near = tools._q(f'private _u = ["{npc_key}"] call AIZ12_fnc_unit; if (isNull _u) then {{-1}} else {{ count ((_u nearEntities [{kinds}, 300]) '
                        f'select {{ alive _x && {{({{alive _x}} count crew _x) == 0}} && {{ !(_x isKindOf "Tank") }} }}) }}', timeout=6)
        if isinstance(near, (int, float)) and near != 0:
            return ""                                    # a fitting empty vehicle is already there (or the speaker is gone)
        classes = CLASSES.get(noun, CLASSES["car"])
        cls_list = "[" + ", ".join(f'"{c}"' for c in classes) + "]"
        r = tools._q(f'private _u = ["{npc_key}"] call AIZ12_fnc_unit; private _cls = [{cls_list}] call AIZ13_fnc_pickCls;'
                     f'if (isNull _u || {{_cls isEqualTo ""}}) then {{ createHashMapFromArray [["ok", false]] }} else {{'
                     f'private _p = getPosATL _u; private _rs = (_p nearRoads 120) apply {{ [_x distance2D _u, _x] }}; _rs sort true;'
                     f'private _q = []; {{ if (_q isEqualTo []) then {{ private _rd = _x select 1; private _nx = roadsConnectedTo _rd;'
                     f'private _d = if (_nx isEqualTo []) then {{ getDir _rd }} else {{ _rd getDir (_nx select 0) }};'
                     f'private _c = [(getPosATL _rd) getPos [4.8, _d + 90], 2.6, 6, -1, false, false] call AIZ13_fnc_clearSpot;'
                     f'if (_c isNotEqualTo [] && {{([_c] call AIZ3_fnc_visibleCount) == 0}}) then {{ _q = [_c, _d] }} }} }} forEach (_rs select [0, 12]);'
                     f'if (_q isEqualTo []) then {{ private _c = [_p getPos [15, random 360], 2.6, 25, -1, false, false] call AIZ13_fnc_clearSpot; if (_c isNotEqualTo []) then {{ _q = [_c, random 360] }} }};'
                     f'if (_q isEqualTo []) then {{ createHashMapFromArray [["ok", false]] }} else {{'
                     f'private _v = createVehicle [_cls, (_q select 0) + [0], [], 0, "CAN_COLLIDE"]; _v setDir (_q select 1); _v setFuel (0.3 + random 0.3);'
                     f'_v setVariable ["AIZ5_owned", true]; {{ _x addCuratorEditableObjects [[_v], true] }} forEach allCurators;'
                     f'createHashMapFromArray [["ok", true], ["key", [_v, "V"] call AIZ5_fnc_key], ["cls", _cls], ["pos", [round ((_q select 0) select 0), round ((_q select 0) select 1)]],'
                     f'["dist", round (_v distance2D _u)]] }} }}', timeout=10)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"NOTE: {npc_name} spoke of a {noun} but there was no room to park one - don't send the players to look for it"
        self.made.append(now)
        name = f"{owner}'s {noun}" if owner else f"the {noun} {npc_name} mentioned"
        try:
            tools._register("vehicle", r["key"], name, f"civilian {noun} that {npc_name} told the players about - unlocked, some fuel", "story", "civilian",
                            r["pos"], "")
        except Exception:  # noqa: BLE001
            pass
        rec = self.ctx.get("oprecord")
        if rec is not None:
            rec.fact(f"{name} ({r['key']}) parked {r.get('dist')} m from {npc_name}, made real because {npc_name} said it exists")
        self.log("game", f"claim made real: {npc_name} spoke of {name} -> {r['cls']} {r['key']} parked {r.get('dist')} m away")
        return f"{name} is real now: {r['key']} parked {r.get('dist')} m from {npc_name} at {r['pos']}"
