"""V015 tools (a mixin placed BEFORE Tools14): ground awareness.

new  scene_detail     what is inside a scene: water tower, bunker (2 floors), barracks... where a man can stand, who is posted
     move_to_spot     put men on a measured spot of a scene object ("snipers on the water tower", "bunker men on floor 2")
     area_map         the ground around a place at compound scale: walls / sandbag lines, sheds with roofs, gates, helipads,
                      buildings, vehicles, and whether walls close a compound (with its free floor)
     place_vehicle    a vehicle INSIDE the compound / UNDER a shed / ALONG a wall / EXACT spot - tested with its real size
     replace_vehicle  swap a vehicle for another class in the old one's exact place and heading (the old one is removed)
changed
     build_scene      size follows the request (an MG nest is small), the whole footprint must be clear, a smaller scene is
                      tried before giving up, and the answer lists what is inside the scene
     spawn_vehicle / move_vehicle  checked for overlap afterwards and moved clear if they clip
     lookup           "not registered" is not "doesn't exist": scene contents and nearby map objects are searched first
     set_faction      can convert the units already standing near a place; won't switch a side BACK to vanilla because
                      someone complained that units ARE vanilla
     look             'at' a place: the AI's own camera when the R2T extension is installed, else the host's screen only
                      when the target is actually on it (no look spent on a wall of sky)
"""
from __future__ import annotations

import math
import re

from zeus5 import dsl

from zeus12.tools12 import LOC

from .ground import area_text, label_match, scene_text

LOG = [lambda *a: None]
SCENE_KEY = re.compile(r"\bscene (C\d+) built")
VKEY = re.compile(r"\b(V\d{1,5})\b")
VANILLA = re.compile(r"^(vanilla|default|csat|nato|aaf|base game|none)$", re.I)
WANT_VANILLA = re.compile(r"\b(back to|switch (it |them )?to|use|go|make (them|it|em)|want)\s+(the\s+)?vanilla\b", re.I)
SMALL_WANTS = re.compile(r"\b(mg|machine ?gun|nest|sniper|mortar|aa\b|anti.?air|observation|lookout|foxhole|pit|bunker)\b", re.I)
MEDIUM_WANTS = re.compile(r"\b(checkpoint|roadblock|cache|supply|medical|aid|comms|radio)\b", re.I)

T15 = {
    "scene_detail": {"description": "What is INSIDE a scene you built (build_scene key C..): each structure by meaning (water tower, sandbag "
                                    "bunker 2 floors, barracks, cargo tower...), which side of the scene it is on, how many floors / top "
                                    "platform spots it has, and who is posted where. Use it before talking about a scene or fixing guards.",
                     "input_schema": {"type": "object", "properties": {"scene": {"type": "string"}}, "required": ["scene"]}},
    "move_to_spot": {"description": "Put men on a MEASURED spot of a scene object: a group (P..) or a person onto 'top' (roof / tower "
                                    "platform), 'floor N' (0 = ground floor) or 'highest'. object = the # from scene_detail or words "
                                    "('water tower', 'bunker'). For marksmen on towers, guards on a bunker's 2nd floor.",
                     "input_schema": {"type": "object", "properties": {"who": {"type": "string"}, "scene": {"type": "string"},
                                                                       "object": {"type": "string"}, "where": {"type": "string"}},
                                      "required": ["who", "scene", "object"]}},
    "area_map": {"description": "The ground around a place at COMPOUND scale (60-150 m): wall and sandbag lines (length, direction), sheds "
                                "with roofs, gates, helipads, buildings (floors), vehicles - with ids A1, A2... - and whether walls close a "
                                "compound (its size and free floor). Use it before placing anything 'inside the compound', 'under the "
                                "shed', 'along the sandbag wall', or describing a base.",
                 "input_schema": {"type": "object", "properties": {"near": LOC, "radius": {"type": "number"}}, "required": ["near"]}},
    "place_vehicle": {"description": "Park a vehicle precisely, tested with its REAL size against walls, roofs and other vehicles: mode "
                                     "'inside' (inside the walled compound around 'near'), 'under' (under a shed / shelter roof; target = "
                                     "its A.. id from area_map, or the nearest one), 'along' (parallel to a wall / sandbag line, target "
                                     "A.. or nearest), 'exact' (at 'near' with heading), 'near' (closest clear spot). Says DOES_NOT_FIT "
                                     "instead of pretending.",
                      "input_schema": {"type": "object", "properties": {"vehicle": {"type": "string"},
                                                                        "mode": {"type": "string", "enum": ["inside", "under", "along", "exact", "near"]},
                                                                        "near": LOC, "target": {"type": "string"}, "heading": {"type": "number"}},
                                       "required": ["vehicle", "mode"]}},
    "replace_vehicle": {"description": "Swap a vehicle for another kind (words or class) in the OLD ONE'S EXACT PLACE AND HEADING; the old "
                                       "one is removed, AI crew moves over. For 'make the parked vehicles RHS', 'swap the Huey for a "
                                       "Black Hawk'. One call per vehicle.",
                        "input_schema": {"type": "object", "properties": {"vehicle": {"type": "string"}, "with": {"type": "string"}},
                                         "required": ["vehicle", "with"]}},
}


def patch_schemas15(T):
    if "set_faction" in T:
        T["set_faction"]["input_schema"]["properties"]["convert_near"] = dict(LOC, description="also convert the AI already standing within 300 m of this place (e.g. HQ)")
        T["set_faction"]["description"] += (" New spawns of every kind follow (code also swaps any wrong-faction unit right after it spawns). "
                                             "'X are vanilla' from a player is a complaint - re-apply the mod faction / convert_near, never switch to vanilla.")
    if "look" in T:
        T["look"]["input_schema"]["properties"]["at"] = dict(LOC, description="a place / scene to look at (the AI's own camera if installed)")
        T["look"]["description"] = ("See a place: the AI's own camera (R2T extension) when installed - otherwise the host's screen, and only "
                                    "when the place is actually on it. key = a scene to check and repair. Prefer scene_detail / area_map "
                                    "for WHAT is where - look is for how it looks.")
    if "move_vehicle" in T:
        T["move_vehicle"]["description"] += " For INSIDE a compound / UNDER a shed / ALONG a wall use place_vehicle (it knows those places)."
    if "build_scene" in T:
        T["build_scene"]["description"] += (" V015: the whole footprint must stand clear (else a smaller scene / another site / DOES_NOT_FIT); "
                                             "the answer lists what is inside - towers, floors, empty top platforms.")


class Tools15:
    # ------------------------------------------------------------------ helpers
    @property
    def ground(self):
        return self.ctx.get("ground")

    def _scene_info(self, key) -> dict:
        r = self._q(f"[{dsl.sqf_str(key)}] call AIZ15_fnc_sceneInfo", timeout=10)
        if isinstance(r, dict) and r.get("ok"):
            g = self.ground
            if g is not None:
                g.scene(key, r)
            return r
        return {}

    def _ref_pos(self, a, k="near"):
        if a.get(k):
            return list(self._loc(a[k])[:2])
        pls = self.state.players()
        if pls and pls[0].get("pos"):
            return list(pls[0]["pos"][:2])
        return list((getattr(self.state, "base", None) or [0, 0])[:2])

    # ------------------------------------------------------------------ scenes
    def t_build_scene(self, a, who):
        a = dict(a)
        a["want"] = str(a.get("want", "")).replace("_", " ")
        auto_size = not a.get("size")
        if auto_size:
            a["size"] = "small" if SMALL_WANTS.search(a["want"]) else ("medium" if MEDIUM_WANTS.search(a["want"]) else "")
        out = super().t_build_scene(a, who)
        if str(out).startswith(("NO_SPOT", "NO_MATCH")) and a.get("size") != "small":
            out2 = super().t_build_scene(dict(a, size="small"), who)
            if not str(out2).startswith(("NO_SPOT", "NO_MATCH")):
                out = out2 + " [a smaller scene - the bigger ones did not fit without clipping]"
            else:
                out = f"{out} | smaller: {out2}"
        m = SCENE_KEY.search(str(out))
        if m:
            info = self._scene_info(m.group(1))
            if info:
                out += "\nINSIDE: " + scene_text(m.group(1), info)
        return out

    def t_scene_detail(self, a, who):
        key = str(a["scene"]).strip().upper()
        info = self._scene_info(key)
        if not info:
            return f"NOT_FOUND: no scene {key} (scene keys look like C54 - from build_scene)"
        return scene_text(key, info, max_rows=24)

    def t_move_to_spot(self, a, who):
        key = str(a["scene"]).strip().upper()
        info = (self.ground.scenes.get(key) if self.ground is not None else None) or self._scene_info(key)
        if not info:
            return f"NOT_FOUND: no scene {key}"
        idx = label_match(info.get("rows") or [], a["object"])
        if idx is None:
            return f"NO_SUCH_OBJECT: nothing like {a['object']!r} in {key} - scene_detail lists them"
        where = str(a.get("where") or "highest").lower().strip()
        if where not in ("top", "highest") and not where.startswith("floor"):
            where = "highest"
        r = self._q(f"[{dsl.sqf_str(a['who'])}, {dsl.sqf_str(key)}, {idx}, {dsl.sqf_str(where)}] call AIZ15_fnc_toSpot", timeout=10)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        self._scene_info(key)
        return f"{r['moved']} men of {a['who']} now on the {where} of the {r['object']} (#{idx}) in {key} - checked again in 3 s by code."

    # ------------------------------------------------------------------ the local area
    def t_area_map(self, a, who):
        pos = self._ref_pos(a)
        rad = max(40.0, min(150.0, float(a.get("radius") or 90)))
        r = self._q(f"[{dsl.sqf_value([round(pos[0]), round(pos[1])])}, {rad}, {dsl.sqf_value([round(pos[0]), round(pos[1])])}] call AIZ15_fnc_areaMap",
                    spawn=True, timeout=40)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        g = self.ground
        if g is not None:
            g.area, g.area_ref = r, str(a.get("near") or "here")
        return area_text(r, str(a.get("near") or "there"))

    def t_place_vehicle(self, a, who):
        v = str(a["vehicle"]).strip().upper()
        mode = a.get("mode") or "near"
        ref = self._ref_pos(a) if (a.get("near") or mode in ("inside", "exact")) else []
        r = self._q(f"[{dsl.sqf_str(v)}, {dsl.sqf_str(mode)}, {dsl.sqf_value([round(ref[0]), round(ref[1])] if ref else [])}, "
                    f"{dsl.sqf_str(str(a.get('target') or '').upper())}, {float(a['heading']) if a.get('heading') is not None else -1}] call AIZ15_fnc_placeVeh",
                    spawn=True, timeout=45)
        if not (isinstance(r, dict) and r.get("ok")):
            code = (r or {}).get("code") if isinstance(r, dict) else str(r)
            return f"FAILED: {code}. Say so - don't claim it is there. area_map shows what is around."
        if self.reg is not None:
            self.reg.set_state(v, pos=r["pos"])
        where = {"inside": "inside the compound", "under": f"under the {r.get('target') or 'shed'}", "along": f"along the {r.get('target') or 'wall'}",
                 "exact": "on the exact spot", "near": "on the nearest clear spot"}.get(mode, mode)
        return (f"{v} parked {where} at grid {int(r['pos'][0]) // 100:03d}{int(r['pos'][1]) // 100:03d}, heading {r['dir']} "
                f"(moved {r.get('moved')} m; tested {r.get('tried')} spots with its real size)" + (f" - it shifted {r['drift']} m after landing" if r.get("drift", 0) > 1 else ""))

    def t_replace_vehicle(self, a, who):
        v = str(a["vehicle"]).strip().upper()
        w = str(a["with"]).strip()
        cls = w if re.match(r"^[A-Za-z0-9_]+$", w) and "_" in w else None
        dn = w
        if not cls:
            cls, dn, raw = self._class_for(w, "vehicle")
            if not cls:
                return f"NO_MATCH: no vehicle class for {w!r} ({raw}) - try other words"
        old = self.reg.entity(v) if self.reg is not None else None
        r = self._q(f"[{dsl.sqf_str(v)}, {dsl.sqf_str(cls)}] call AIZ15_fnc_replaceVeh", spawn=True, timeout=20)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        if self.reg is not None:
            self.reg.set_state(v, state="deleted", alive=False)
            desc = (old or {}).get("description") or f"{r['name']} (replaced {r['old']})"
            self._register("vehicle", r["key"], r["name"], f"{r['name']} - replaced the {r['old']} in its exact place. {desc[:80]}",
                           (old or {}).get("purpose") or "", (old or {}).get("side") or "", r["pos"], (old or {}).get("area") or "")
        return (f"{r['old']} ({v}) replaced by {r['name']} ({r['key']}) in the same spot and heading {r['dir']}"
                + ("" if r.get("fits") else " - NOTE it is bigger and still touches something; place_vehicle can move it")
                + (f"; {r['crew']} crew moved over" if r.get("crew") else "") + ". The old one is gone.")

    # ------------------------------------------------------------------ vehicles stand clear after spawn / move
    def _clear_vehicle(self, out) -> str:
        if str(out).startswith(("FAILED", "REFUSED", "INVALID", "NO_")):
            return out
        keys = list(dict.fromkeys(VKEY.findall(str(out))))[:1]
        if not keys:
            return out
        k = keys[0]
        c = self._q(f"[{dsl.sqf_str(k)}] call AIZ15_fnc_vehClear", timeout=8)
        if isinstance(c, dict) and c.get("ok") and int(c.get("blocked") or 0) > 0:
            r = self._q(f"[{dsl.sqf_str(k)}, \"near\", {dsl.sqf_value(c['pos'])}, \"\", -1] call AIZ15_fnc_placeVeh", spawn=True, timeout=40)
            if isinstance(r, dict) and r.get("ok"):
                if self.reg is not None:
                    self.reg.set_state(k, pos=r["pos"])
                return f"{out} [it clipped into something - code moved it {r.get('moved')} m to a clear spot]"
            return f"{out} [WARNING: it clips into a wall / object and no clear spot was found nearby]"
        return out

    def t_spawn_vehicle(self, a, who):
        return self._clear_vehicle(super().t_spawn_vehicle(a, who))

    def t_move_vehicle(self, a, who):
        return self._clear_vehicle(super().t_move_vehicle(a, who))

    # ------------------------------------------------------------------ lookup: search the world before "doesn't exist"
    def t_lookup(self, a, who):
        out = super().t_lookup(a, who)
        if not str(out).startswith("NOT IN REGISTRY"):
            return out
        text = str(a.get("text", "")).strip()
        found = []
        g = self.ground
        if g is not None:
            for k, r, info in g.find(text)[:4]:
                found.append(f"{r[1]} (#{r[0]}) in scene {k} {info.get('name', '')}, {r[3]} side, grid {int(info['pos'][0]) // 100:03d}{int(info['pos'][1]) // 100:03d}")
        if not found and len(text) >= 4:
            pls = [p for p in self.state.players() if p.get("pos")]
            centres = [p["pos"][:2] for p in pls[:2]] or [list((getattr(self.state, "base", None) or [0, 0])[:2])]
            seen = set()
            for c in centres:
                rows = self._q(f"[{dsl.sqf_str(text.lower())}, {dsl.sqf_value([round(c[0]), round(c[1])])}, 700] call AIZ15_fnc_findNear", timeout=10)
                for row in rows if isinstance(rows, list) else []:
                    try:
                        label, pos, dist, key, bear = row
                    except (TypeError, ValueError):
                        continue
                    sig = (round(pos[0]), round(pos[1]))
                    if sig in seen:
                        continue
                    seen.add(sig)
                    found.append(f"{label}{' [' + key + ']' if key else ''} at grid {int(pos[0]) // 100:03d}{int(pos[1]) // 100:03d}, {dist} m "
                                 f"{['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'][int(round(bear / 45.0)) % 8]} of a player")
        if found:
            return "NOT A REGISTERED ENTITY, BUT IT EXISTS in the world: " + " | ".join(found[:5])
        return (f"NOT IN REGISTRY and nothing called {text!r} in the known scenes or within 700 m of the players. If a player can see it, "
                f"ask where - don't argue it away.")

    # ------------------------------------------------------------------ factions
    def t_set_faction(self, a, who):
        fac = str(a.get("faction") or "")
        if VANILLA.match(fac.strip()) and not self.god(who):
            cur = str((self.ctx.get("faction_set") or {}).get(a["side"], ""))
            recent = " ".join(list(self.ctx.get("recent_chat") or [])[-8:])
            if cur and not VANILLA.match(cur) and not WANT_VANILLA.search(recent):
                return (f"REFUSED: {a['side']} uses {cur}. Players saying units 'are vanilla' are complaining that some units did NOT get the "
                        f"mod faction - they don't want vanilla. Re-apply {cur} with convert_near (the place those units stand).")
        out = super().t_set_faction(a, who)
        if not str(out).startswith(("FAILED", "REFUSED", "INVALID", "NO_")):
            self.ctx.setdefault("faction_set", {})[a["side"]] = fac
        if a.get("convert_near") and not str(out).startswith(("FAILED", "INVALID", "NO_")):
            c = list(self._loc(a["convert_near"])[:2])
            r = self._q(f"[{dsl.sqf_str(a['side'])}, {dsl.sqf_value([round(c[0]), round(c[1])])}, 300] call AIZ15_fnc_factionConvert", spawn=True, timeout=30)
            if isinstance(r, dict) and r.get("ok"):
                out += f" | converted {r.get('swapped', 0)} {a['side']} units already standing near {a['convert_near']}"
        return out

    # ------------------------------------------------------------------ look
    def t_look(self, a, who):
        v = self.ctx.get("vision")
        if v is None:
            return "INVALID: vision is off (config vision.enabled)"
        at = None
        if a.get("at"):
            try:
                at = list(self._loc(a["at"])[:2])
            except ValueError:
                at = None
        try:
            return v.look(a["question"], a.get("key"), at)
        except TypeError:
            return v.look(a["question"], a.get("key"))


def nearest_dist(a, b) -> float:
    try:
        return math.dist(a[:2], b[:2])
    except (TypeError, ValueError):
        return 1e9
