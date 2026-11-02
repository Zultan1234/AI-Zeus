"""V011 tools: location knowledge (find_spot, move_vehicle), map drawing (draw_map, clear_map), attach anything
(attach_object now takes any object or vehicle, any orientation; detach_object)."""
from __future__ import annotations

import json
import math
import re

from . import attach as A
from . import presets as P

LOC = {"type": "string", "description": "town, 'player:<name>', 'HQ', 'site:S3', 'grid:162172', key like 'V4'/'B12', or '[x,y]'"}
SPOT_KINDS = ["front", "road", "helipad", "airstrip", "parking", "open", "previous"]
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def _sch(props, req=None):
    return {"type": "object", "properties": props, "required": req or []}


T11 = {
    "find_spot": {"description": "Find a FITTING spot for a vehicle/object, sized to it: front (in front of a player), road (side of the "
                                 "nearest road), helipad (a free helipad), airstrip (the nearest airfield), parking (by a building on a "
                                 "road), open (flat open ground, no trees/buildings), previous (where that vehicle was before it was "
                                 "moved). Returns site:Sx to use in other tools.",
                  "input_schema": _sch({"kind": {"type": "string", "enum": SPOT_KINDS}, "near": LOC,
                                        "for": {"type": "string", "description": "vehicle key (V3) or class name it is for"},
                                        "player": {"type": "string"}}, ["kind"])},
    "move_vehicle": {"description": "Put an EXISTING vehicle (or object) at a fitting spot near a player/place in one step (instant, "
                                    "no crew needed). vehicle = key V3, 'vehicle_of:<player>', or a kind word (heli, car, truck, boat, "
                                    "plane) = that player's last / the nearest free one. to = front | road | helipad | airstrip | parking "
                                    "| open | previous. Refused while players sit inside.",
                     "input_schema": _sch({"vehicle": {"type": "string"}, "to": {"type": "string", "enum": SPOT_KINDS},
                                           "near": LOC, "player": {"type": "string"}, "reason": {"type": "string"}},
                                          ["vehicle", "to", "reason"])},
    "draw_map": {"description": "Draw a short, clean briefing map for the players from a DESCRIPTION (objective, LZ, rally, "
                                "extraction...). The drawer uses the known sites/objectives; code keeps it to a few markers, no "
                                "overlaps, no enemy numbers; suspected enemy areas only after the players got intel. Once per set-up.",
                 "input_schema": _sch({"description": {"type": "string"}, "reason": {"type": "string"}}, ["description"])},
    "clear_map": {"description": "Remove the markers YOU drew (scope 'mine' = this task/operation, 'all' = every AI Zeus marker). "
                                 "Players' own markers are never touched. Only when the plan changed or a player asks.",
                  "input_schema": _sch({"scope": {"type": "string", "enum": ["mine", "all"]}, "reason": {"type": "string"}}, ["reason"])},
    "detach_object": {"description": "Take what is attached to a vehicle off again and set it down next to it (player's request).",
                      "input_schema": _sch({"player": {"type": "string"}, "object": {"type": "string"}}, ["player"])},
}
META11 = {"find_spot", "clear_map"}


def compass(b) -> str:
    return COMPASS[int(((float(b) % 360) + 22.5) // 45) % 8]


def q(v) -> str:
    return '"' + str(v).replace('"', '""') + '"'


class Tools11:
    """Mixin for Tools (uses self._q, self._loc, self._target, self.state, self.ctx, self.god, self.reg, self._register_site)."""

    def _spot(self, kind, near, what="", player=""):
        pos = list(self._loc(near)[:2]) if near else []
        r = self._q(f"[{q(kind)}, {json.dumps(pos)}, {q(what)}, {q(player)}, 1500] call AIZ11_fnc_spot", timeout=10)
        return r if isinstance(r, dict) else {"ok": False, "code": str(r)[:100]}

    def _player_of(self, a, who):
        p = a.get("player") or ""
        if not p and str(who).startswith("player:"):
            p = str(who)[7:]
        if not p:
            pls = self.state.players()
            p = pls[0].get("name", "") if len(pls) == 1 else ""
        return p

    def t_find_spot(self, a, who):
        player = self._player_of(a, who)
        near = a.get("near") or (f"player:{player}" if player else None)
        what = str(a.get("for") or "")
        r = self._spot(a["kind"], near, self._target(what) if re.fullmatch(r"[A-Za-z]+\d+", what) else what, player)
        if not r.get("ok"):
            return f"NO_SPOT: no {a['kind']} spot found near {near or 'the player'} ({r.get('code')}) - try another kind (open, road, front)"
        sid, rec = self._register_site(a["kind"], {"pos": r["pos"], "quality": "fitting", "distFromCenter": r.get("dist", "?"),
                                                    "bearingFromCenter": r.get("bearing", 0), "onRoad": a["kind"] == "road"}, near or "")
        where = f"{r.get('what')}, {r['dist']} m {compass(r.get('bearing', 0))} of {player}" if r.get("dist", -1) >= 0 else r.get("what")
        return f"site:{sid} {r['pos']} - {where}"

    def t_move_vehicle(self, a, who):
        player = self._player_of(a, who)
        v = str(a["vehicle"]).strip()
        name = ""
        if not (re.fullmatch(r"[A-Za-z]+\d+", v) or ":" in v):
            kind = next((k for k, ws in {"heli": ("heli", "chopper", "helicopter", "bird"), "plane": ("plane", "jet"), "boat": ("boat",),
                                          "truck": ("truck",), "car": ("car", "offroad", "jeep", "quad", "vehicle", "ride")}.items()
                         if any(w in v.lower() for w in ws)), "any")
            if not player:
                return "INVALID: say which player (player=...) to find his vehicle"
            r = self._q(f"[{q(player)}, {q(kind)}, 5000] call AIZ11_fnc_bringVehicle", timeout=8)
            if not (isinstance(r, dict) and r.get("ok")):
                return f"NO_VEHICLE: no free {kind} near {player} - spawn_vehicle (crew none) instead"
            v, name = r["key"], r.get("name", "")
        else:
            v = self._target(v)
        near = a.get("near") or (f"player:{player}" if player else None)
        if not near and a["to"] != "previous":
            return "INVALID: near is needed (a player or place) so the vehicle is not put somewhere random"
        s = self._spot(a["to"], near, v, player)
        if not s.get("ok") and a["to"] in ("front", "parking", "helipad"):
            s2 = self._spot("road" if a["to"] != "helipad" else "open", near, v, player)
            if s2.get("ok"):
                s = dict(s2, fallback=True)
        if not s.get("ok"):
            return f"NO_SPOT: no {a['to']} spot near {near} ({s.get('code')})"
        if near and a["to"] != "previous" and not self.god(who):
            ref = self._loc(near)
            if math.dist(ref[:2], s["pos"]) > 1600:
                return f"REFUSED: that {a['to']} is {int(math.dist(ref[:2], s['pos']))} m away - too far; use front/road/open"
        r = self._q(f"[{q(v)}, {json.dumps(s['pos'])}, {s.get('dir', -1)}] call AIZ11_fnc_moveTo", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        if self.reg is not None:
            try:
                self.reg.event("teleport", f"{r.get('moved')} moved {s.get('what')} near {near}", v, "director")
            except Exception:  # noqa: BLE001
                pass
        where = f"{s.get('what')}" + (f", {s['dist']} m {compass(s.get('bearing', 0))} of {player}" if s.get("dist", -1) >= 0 and player else "")
        return f"MOVED {r.get('moved') or name} ({v}) to {s['pos']} - {where}" + (" (fallback spot)" if s.get("fallback") else "")

    def t_draw_map(self, a, who):
        md = self.ctx.get("mapdraw")
        if md is None:
            return "map drawing is off"
        return md.draw(a["description"], who)

    def t_clear_map(self, a, who):
        md = self.ctx.get("mapdraw")
        if md is None:
            return "map drawing is off"
        return md.clear(None if a.get("scope") == "all" else md.owner_of(who), a.get("reason", ""))

    # ------------------------------------------------------------ attach anything
    def attach_any(self, player, text="", obj_hint="", orient=None, where=None):
        """-> (code, message). code OK | NEED_PEOPLE:n | NEED_CRANE | IMPOSSIBLE | NO_OBJECT_NEARBY | ..."""
        f = self._q(f"[{q(player)}, 15] call AIZ10_fnc_actionCheck", timeout=6)
        if not (isinstance(f, dict) and f.get("ok")):
            return "FAILED", "no answer from the mission"
        obj, car, note = A.resolve(text, f, obj_hint or None)
        if note:
            return note, A.reply(note)
        if obj.get("dist", 0) > 12:
            # V012: say which object and how far, so the player knows where to go
            return "OBJECT_TOO_FAR", f"The {obj.get('name', 'object')} is {int(obj.get('dist', 0))} m away - get within 12 m of it first."
        if car.get("dist", 0) > 25:
            return "NO_VEHICLE_NEARBY", A.reply("NO_VEHICLE_NEARBY")
        people = len([p for p in f.get("players") or [] if p.get("dist", 99) <= 10])
        kinds = {v.get("kind") for v in f.get("vehicles") or [] if v.get("dist", 99) <= 30 and v.get("key") != obj.get("key")}
        repair = any(v.get("repair") for v in f.get("vehicles") or [] if v.get("dist", 99) <= 30 and v.get("key") != obj.get("key"))
        ok, code = A.decide(obj.get("mass", 0), people, car.get("kind", ""), kinds, repair)
        if not ok:
            return code, A.reply(code, people)
        orient = orient or A.orient_of(text)
        where = where if where is not None else A.where_of(text)
        r = self._q(f"[{q(obj['key'])}, {q(car['key'])}, {q(orient)}, {q(where or '')}] call AIZ11_fnc_attachAny", timeout=6)
        if not (isinstance(r, dict) and r.get("ok")):
            c = (r or {}).get("code", "FAILED") if isinstance(r, dict) else "FAILED"
            return c, A.reply(c)
        how = {"upside_down": " upside down", "sideways": " on its side"}.get(orient, "")
        spot = {"under": "under", "back": "on the back of"}.get(r.get("where"), "on")
        return "ATTACHED", f"Done - the {r['object']} is{how} {spot} the {r['vehicle']}, strapped down."

    def t_attach_object(self, a, who):
        text = " ".join(str(a.get(k) or "") for k in ("object", "vehicle"))
        if a.get("vehicle"):
            text = f"{a.get('object') or ''} on the {a['vehicle']}"
        hint = a.get("object") if re.fullmatch(r"[A-Z]+\d+", str(a.get("object") or "")) else ""
        code, msg = self.attach_any(a["player"], text, hint, a.get("orient"), a.get("where"))
        return f"{code}: {msg}" if code != "ATTACHED" else f"ATTACHED: {msg}"

    def t_detach_object(self, a, who):
        k = a.get("object") or f"player:{a['player']}"
        r = self._q(f"[{q(self._target(k))}] call AIZ11_fnc_detach", timeout=6)
        if isinstance(r, dict) and r.get("ok"):
            return f"DETACHED {r['object']} from {r['vehicle']}"
        return f"{(r or {}).get('code', 'FAILED') if isinstance(r, dict) else 'FAILED'}"

    # ------------------------------------------------------------ decoration v3: a preset, kept or adjusted
    def t_place_composition(self, a, who):
        tpl = str(a["template"]).lower()
        items, notes = P.compose(tpl, a.get("remove") or [], a.get("add") or []) if tpl in P.presets() else (None, [])
        r = self.place_composition_raw(tpl, a["at"], a.get("side") or "", bool(a.get("inside")), self.god(who),
                                       a.get("description") or "", str(a["at"]), items=items or None)
        if isinstance(r, dict) and r.get("ok"):
            off = self.ctx.get("ambience")
            if off is not None:
                with off._lock:
                    off.placed.append({"template": tpl, "pos": r["pos"], "key": r["key"], "area": str(a["at"]), "objects": r.get("objects", 0)})
            return (f"{tpl} {r['key']} placed ({r.get('objects')} objects) at {r['pos']}" + (" inside" if r.get("inside") else "")
                    + (f" ({'; '.join(notes)})" if notes else ""))
        return f"FAILED: {str(r)[:300]}"


def patch_schemas(T: dict):
    """place_composition: every preset, plus keep/remove/add."""
    pc = T.get("place_composition")
    if not pc:
        return
    names = sorted(P.presets())
    pc["description"] = ("Place ONE preset composition yourself: " + ", ".join(names) + ". Keep it as it is (best); remove = optional "
                         "item labels to leave out, add = up to 3 prop labels. at = building key (next to it / inside=true), road id, "
                         "or a place. Bases are refused in open fields.")
    props = pc["input_schema"]["properties"]
    props["template"] = {"type": "string", "enum": names}
    props["remove"] = {"type": "array", "items": {"type": "string"}}
    props["add"] = {"type": "array", "items": {"type": "string", "enum": sorted(P.props())}}
