"""V009 tools: buildings, hostages, intel, hold actions (space bar), ambience, and the default skill library
(the things the V008 skill builder could not make: pylons, time/weather, stamina, Zeus, respawn, arsenal,
civilians getting into vehicles). Mixed into the main Tools class."""
from __future__ import annotations

import math
import re

from zeus5 import dsl


def _sch(props, req=None):
    return {"type": "object", "properties": props, "required": req or []}


LOC = {"type": "string", "description": "town, 'player:<name>', 'HQ', 'grid:162172', building key 'B12', road/open id from a survey, or '[x,y]'"}
SIDE = {"type": "string", "enum": ["east", "west", "independent"]}
BTYPES = ["military", "barracks", "tower", "house", "compound", "church", "mosque", "industrial", "office", "any"]
TEMPLATE_NAMES = ["fob", "command_post", "checkpoint", "barricade", "burning_tyres", "burning_wreck", "campfire", "camp",
                  "market", "trash", "supply_dump", "sandbag_nest", "medical_point"]

T9 = {
    "find_building": {"description": "Real buildings near a place, by type. Returns keys (B12) with rooms count. Use them for "
                                     "garrisons, hostages, intel, bases - missions should use buildings, not open fields.",
                      "input_schema": _sch({"type": {"type": "string", "enum": BTYPES}, "near": LOC, "radius": {"type": "number"},
                                            "count": {"type": "integer"}}, ["type", "near"])},
    "garrison_building": {"description": "Put a group INSIDE one building (its real rooms/windows): barracks, HQ, a sniper "
                                         "nest, a commander with guards. building = key from find_building, or a place (code picks one).",
                          "input_schema": _sch({"building": {"type": "string"}, "building_type": {"type": "string", "enum": BTYPES},
                                                "side": SIDE, "what": {"type": "string", "description": "squad | officer (commander + guards) | unit name/classes"},
                                                "count": {"type": "integer"}, "description": {"type": "string"}, "reason": {"type": "string"}},
                                               ["building", "reason"])},
    "hostage_situation": {"description": "Hostage held inside a building (room farthest from the players) + guards. Players "
                                         "free him with a hold-space action; then he follows the player and gets into vehicles with "
                                         "him. Talkable on direct chat (name/knowledge).",
                          "input_schema": _sch({"building": {"type": "string"}, "building_type": {"type": "string", "enum": BTYPES},
                                                "hostage": {"type": "string", "enum": ["civilian", "woman", "journalist", "pilot", "soldier", "aid_worker"]},
                                                "name": {"type": "string"}, "persona": {"type": "string"}, "knowledge": {"type": "string"},
                                                "guards": {"type": "integer"}, "side": SIDE, "description": {"type": "string"}},
                                               ["building"])},
    "place_intel": {"description": "An intel item (documents/laptop/phone/map/photos/briefcase) on a small table, inside a "
                                   "building if given one. Players take it with hold-space: they get the text as a hint, a map "
                                   "marker appears at 'reveals' (e.g. the next objective) and you get an event.",
                    "input_schema": _sch({"location": LOC, "item": {"type": "string", "enum": ["documents", "laptop", "phone", "map", "photos", "briefcase"]},
                                          "title": {"type": "string"}, "text": {"type": "string", "description": "what the intel says (true facts)"},
                                          "reveals": LOC, "description": {"type": "string"}}, ["location", "text"])},
    "hold_action": {"description": "Add a hold-space interaction to any object/person (search a body, talk, disarm a bomb, "
                                   "use a radio...). When a player completes it you get an event; result_text is shown to him.",
                    "input_schema": _sch({"target": {"type": "string"}, "title": {"type": "string"},
                                          "kind": {"type": "string", "enum": ["search", "talk", "disarm", "use"]},
                                          "seconds": {"type": "number"}, "result_text": {"type": "string"}}, ["target", "title"])},
    "ambience": {"description": "Ask the AMBIENCE OFFICER to dress an area (it picks where; small and believable): e.g. "
                                "'occupied town', 'CSAT outpost', 'quiet village evening', 'unrest', 'refugee camp'. level 1-3 (1 = a "
                                "touch). Use once per area when an operation starts or players arrive - not every cycle.",
                 "input_schema": _sch({"area": LOC, "intent": {"type": "string"}, "level": {"type": "integer"}, "side": SIDE}, ["area", "intent"])},
    "place_composition": {"description": "Place ONE object template yourself: " + ", ".join(TEMPLATE_NAMES) + ". at = building key "
                                         "(next to it / inside=true), road id, or a place (code finds a fitting road/building). Bases "
                                         "are refused in open fields.",
                          "input_schema": _sch({"template": {"type": "string", "enum": TEMPLATE_NAMES}, "at": {"type": "string"},
                                                "inside": {"type": "boolean"}, "side": SIDE, "description": {"type": "string"}}, ["template", "at"])},
    "sound": {"description": "Sound or music: radio_chatter / generator (bases), alarm (alert), prayer_call / church_bells (only "
                             "where it fits), music_calm / music_tension / music_action / music_stop (everyone), stop (sound_id).",
              "input_schema": _sch({"kind": {"type": "string", "enum": ["radio_chatter", "generator", "alarm", "prayer_call", "church_bells",
                                                                         "music_calm", "music_tension", "music_action", "music_stop", "stop"]},
                                    "location": LOC, "repeat_s": {"type": "number"}, "minutes": {"type": "number"},
                                    "sound_id": {"type": "string"}}, ["kind"])},
    "ambient_anim": {"description": "Make a group/unit look alive: guard | idle | sit | briefing | kneel | repair | civ_idle | civ_sit "
                                    "(soldiers drop it when combat starts).",
                     "input_schema": _sch({"target": {"type": "string"}, "style": {"type": "string", "enum": ["guard", "idle", "sit", "briefing", "kneel",
                                                                                                             "repair", "injured", "civ_idle", "civ_sit"]}},
                                          ["target", "style"])},
    "set_pylons": {"description": "Aircraft weapon pylons: at | aa | cas (AT+rockets) | rockets | bombs | guns | empty | copy (from "
                                  "copy_from vehicle) or explicit magazines. vehicle = key, 'vehicle_of:<player>' or 'nearest_vehicle:<player>'.",
                   "input_schema": _sch({"vehicle": {"type": "string"}, "loadout": {"type": "string", "enum": ["at", "aa", "cas", "rockets", "bombs", "guns", "empty", "copy"]},
                                         "copy_from": {"type": "string"}, "magazines": {"type": "array", "items": {"type": "string"}}},
                                        ["vehicle", "loadout"])},
    "set_environment": {"description": "Time of day and weather (everyone): hour/minute, overcast/rain/fog 0-1, transition_s (0 = now).",
                        "input_schema": _sch({"hour": {"type": "number"}, "minute": {"type": "number"}, "overcast": {"type": "number"},
                                              "rain": {"type": "number"}, "fog": {"type": "number"}, "transition_s": {"type": "number"}})},
    "player_state": {"description": "A player (or 'all'): heal | revive | respawn | stamina_off | stamina_on | zeus | unzeus "
                                    "(zeus/unzeus/respawn only on operator/admin order).",
                     "input_schema": _sch({"player": {"type": "string"}, "action": {"type": "string", "enum": ["heal", "revive", "respawn", "stamina_off",
                                                                                                             "stamina_on", "zeus", "unzeus"]}},
                                          ["player", "action"])},
    "arsenal_box": {"description": "Supply box: full (Virtual Arsenal) | ammo | launchers | medical.",
                    "input_schema": _sch({"location": LOC, "kind": {"type": "string", "enum": ["full", "ammo", "launchers", "medical"]}, "side": SIDE},
                                         ["location"])},
    "civilian_order": {"description": "A civilian / freed hostage / npc: get_in (a vehicle key, or the player's / nearest vehicle) | "
                                      "get_out | follow (a player, boards his vehicle too) | join (player's group) | stay.",
                       "input_schema": _sch({"npc": {"type": "string"}, "order": {"type": "string", "enum": ["get_in", "get_out", "follow", "join", "stay"]},
                                             "vehicle": {"type": "string"}, "player": {"type": "string"}}, ["npc", "order"])},
}
OBSERVE9 = {"find_building"}
META9 = {"find_building", "ambient_anim"}
FORCE9 = {"garrison_building", "hostage_situation"}

UNIT_MIX = {
    "east": ["O_Soldier_SL_F", "O_Soldier_F", "O_Soldier_AR_F", "O_Soldier_F", "O_Soldier_LAT_F", "O_soldier_M_F", "O_Soldier_GL_F", "O_Soldier_F"],
    "west": ["B_Soldier_SL_F", "B_Soldier_F", "B_soldier_AR_F", "B_Soldier_F", "B_soldier_LAT_F", "B_soldier_M_F", "B_Soldier_GL_F", "B_Soldier_F"],
    "independent": ["I_Soldier_SL_F", "I_soldier_F", "I_Soldier_AR_F", "I_soldier_F", "I_Soldier_LAT_F", "I_Soldier_M_F", "I_Soldier_GL_F", "I_soldier_F"],
}
OFFICER = {"east": "O_officer_F", "west": "B_officer_F", "independent": "I_officer_F"}
KEY_RE = re.compile(r"^(?:building:|inside:)?([BROA]\d+)$", re.I)
ROAD_TEMPLATES = {"checkpoint", "barricade", "burning_tyres", "burning_wreck", "market", "trash"}
TOWN_TEMPLATES = {"burning_tyres", "market", "trash"}


def q(v) -> str:
    return dsl.sqf_str(str(v))


class Tools9:
    """Mixin for the main Tools class (uses its _q, _loc, _register, _class_for, god, reg, state, ctx, memory)."""

    # ------------------------------------------------------------ anchors
    @property
    def anchors(self) -> dict:
        return self.ctx.setdefault("anchors", {})

    def _remember_buildings(self, rows):
        for b in rows:
            key, cat, name, spots, dist, brg, pos = (list(b) + [None] * 7)[:7]
            self.anchors[key] = {"kind": "building", "pos": pos, "cat": cat, "name": name, "spots": spots}

    def _building(self, ref, btype="any", min_rooms=2):
        """Building key or a place word -> (key, info) - a real building, never a field."""
        m = KEY_RE.match(str(ref).strip())
        if m and m.group(1).upper().startswith("B"):
            k = m.group(1).upper()
            return k, self.anchors.get(k, {"kind": "building"})
        pos = self._loc(ref)
        r = self._q(f"[{q(btype or 'any')}, {dsl.sqf_value(list(pos[:2]))}, 450, 6, {int(min_rooms)}] call AIZ9_fnc_findBuilding", timeout=10)
        if not isinstance(r, dict) or not r.get("ok"):
            if btype not in (None, "any", "house"):
                return self._building(ref, "house", min_rooms)
            raise ValueError(f"no {btype or 'usable'} building near {ref!r} - try another type or place")
        self._remember_buildings(r["buildings"])
        b = r["buildings"][0]
        return b[0], self.anchors[b[0]]

    def _classes(self, what, side, count, officer=False):
        what = str(what or "").strip()
        n = max(1, min(12, int(count or 4)))
        if what and what.lower() not in ("squad", "soldiers", "rifleman", "riflemen", "guards", "officer", "commander", "default"):
            if "," in what or ("_" in what and " " not in what):
                cl = [c.strip() for c in what.split(",") if c.strip()]
            else:
                cls, _, _ = self._class_for(what, "man")
                cl = [cls] if cls else []
            if cl:
                return (cl * n)[:max(n, len(cl))]
        mix = UNIT_MIX.get(side, UNIT_MIX["east"])
        out = (mix * 2)[:n]
        if officer or what.lower() in ("officer", "commander"):
            out = [OFFICER.get(side, "O_officer_F")] + out[:max(0, n - 1)]
        return out

    # ------------------------------------------------------------ buildings / missions
    def t_find_building(self, a, who):
        pos = self._loc(a["near"])
        r = self._q(f"[{q(a['type'])}, {dsl.sqf_value(list(pos[:2]))}, {float(a.get('radius') or 500)}, {int(a.get('count') or 5)}, 2] "
                    f"call AIZ9_fnc_findBuilding", timeout=10)
        if not isinstance(r, dict) or not r.get("ok"):
            return f"NO_BUILDING: no {a['type']} building with rooms within {int(a.get('radius') or 500)} m of {a['near']} - try 'any' or 'house'"
        self._remember_buildings(r["buildings"])
        return "; ".join(f"{b[0]} {b[2]} ({b[1]}, {b[3]} rooms) {b[4]} m @{b[5]}" for b in r["buildings"])

    def t_garrison_building(self, a, who):
        side = a.get("side") or "east"
        bkey, info = self._building(a["building"], a.get("building_type") or "any", 3)
        classes = self._classes(a.get("what"), side, a.get("count") or 4)
        r = self._q(f"[{q(bkey)}, {q(side)}, {dsl.sqf_value(classes)}, false] call AIZ9_fnc_garrisonBuilding")
        if isinstance(r, dict) and r.get("ok"):
            bname = info.get("name") or "building"
            desc = a.get("description") or f"{r['units']} {side} inside the {bname}"
            with self.state._lock:
                self.state.placed[r["group"]] = {"side": side, "units": r["units"], "posture": "garrison", "pos": r["pos"], "where": bkey}
            self._register("squad", r["group"], f"{r['units']}x {side} in {bname}", desc, a.get("reason", ""), side, r["pos"], bkey, r["units"])
            self._attach(who, group=r["group"])
        return self._fmt(r, lambda r: f"group {r['group']}: {r['units']} {side} inside {bkey} ({info.get('name', '')})"
                                      + (f", {r['skippedVisible']} skipped (visible)" if r.get("skippedVisible") else ""))

    def t_hostage_situation(self, a, who):
        side = a.get("side") or "east"
        bkey, info = self._building(a["building"], a.get("building_type") or "house", 3)
        guards = self._classes("", side, int(a.get("guards") if a.get("guards") is not None else 2)) if int(a.get("guards") if a.get("guards") is not None else 2) > 0 else []
        r = self._q(f"[{q(bkey)}, {q(a.get('hostage') or 'civilian')}, {q(a.get('name') or '')}, {dsl.sqf_value(guards)}, {q(side)}] "
                    f"call AIZ9_fnc_hostage")
        if isinstance(r, dict) and r.get("ok"):
            hk, nm = r["hostage"], r["name"]
            know = a.get("knowledge") or "who took him, how many guards there were, that he wants to go home"
            with self.state._lock:
                self.state.npcs[hk] = {"name": nm, "persona": a.get("persona") or "frightened hostage", "knowledge": know}
            look = r.get("description") or ""             # V010: blindfold, task + marker, calls for help
            chat = self.ctx.get("chat")
            if look and chat is not None and hasattr(chat, "push_voice"):
                cs = self.cfg.get("hq_persona", {}).get("callsign", "HQ")
                chat.push_voice("line", {"text": f"All units, {cs}. Hostage confirmed: {look.split(' Free them')[0]}. Task is on your map.",
                                         "identity": "HQ"})
            if self.reg is not None:
                desc = a.get("description") or look or f"{nm}, held hostage in {info.get('name') or 'a building'} ({bkey})"
                self._register("character", hk, nm, desc, "hostage", "civilian", r["pos"], bkey)
                self.reg.add_character(hk, nm, "hostage", a.get("persona") or "frightened hostage", know, pos=r["pos"])
                self.reg.set_state(hk, "captive", source="code")
                if r.get("guards"):
                    self._register("squad", r["guards"], f"{r['guardUnits']} guards", f"guards holding {nm} in {bkey}", "guard hostage",
                                   side, r["pos"], bkey, r["guardUnits"])
            self._attach(who, npc=hk, group=r.get("guards") or None)
        return self._fmt(r, lambda r: f"hostage {r['name']} ({r['hostage']}) held in {bkey} at {r['pos']}"
                                      + (f", guards {r['guards']} ({r['guardUnits']})" if r.get("guards") else ", no guards")
                                      + (f". Task '{r['task']}' on the players' map" if r.get("task") else "")
                                      + ". Players free him with hold-space; he then follows the freeing player and boards vehicles "
                                        "with him; you get events (hostage_freed, hostage_rescued, hostage_died).")

    def t_place_intel(self, a, who):
        loc = str(a["location"]).strip()
        m = KEY_RE.match(loc)
        if m and m.group(1).upper().startswith("B"):
            anchor = ["building", m.group(1).upper()]
        else:
            try:
                bkey, _ = self._building(loc, "any", 1)
                anchor = ["building", bkey]
            except ValueError:
                anchor = ["pos", list(self._loc(loc)[:2])]
        reveal = list(self._loc(a["reveals"])[:2]) if a.get("reveals") else []
        title = a.get("title") or {"laptop": "laptop", "phone": "phone", "map": "marked map", "photos": "photos"}.get(a.get("item"), "documents")
        r = self._q(f"[{dsl.sqf_value(anchor)}, {q(a.get('item') or 'documents')}, {q(title)}, {q(a['text'])}, {dsl.sqf_value(reveal)}] call AIZ9_fnc_intel")
        if isinstance(r, dict) and r.get("ok"):
            self._register("intel", r["key"], title, a.get("description") or f"{title}: {a['text'][:100]}", "intel", "", r["pos"], loc)
        return self._fmt(r, lambda r: f"intel {r['key']} ({title}) placed at {r['pos']}" + (f", reveals {a['reveals']}" if reveal else "")
                                      + ". Players take it with hold-space.")

    def t_hold_action(self, a, who):
        r = self._q(f"[{q(a['target'])}, {q(a['title'])}, {q(a.get('kind') or 'use')}, {float(a.get('seconds') or 4)}, "
                    f"{q(a.get('result_text') or '')}] call AIZ9_fnc_holdAction")
        return self._fmt(r, lambda r: f"hold action '{a['title']}' on {r.get('name')} ({r.get('key')}); completion arrives as an event")

    # ------------------------------------------------------------ ambience
    def t_ambience(self, a, who):
        off = self.ctx.get("ambience")
        if off is None:
            return "INVALID: ambience officer switched off"
        pos = self._loc(a["area"])
        return off.run(str(a["area"]), pos, a["intent"], a.get("level") or 2, a.get("side") or "", self.god(who))

    def place_composition_raw(self, template, at, side="", inside=False, god=False, description="", area="", items=None):
        """Resolve an anchor and build a template. Returns the mission's reply dict."""
        tpl = str(template).lower()
        an = None
        m = KEY_RE.match(str(at).strip())
        if m:
            an = self.anchors.get(m.group(1).upper())
            akey = m.group(1).upper()
            if an is None and akey.startswith("B"):
                an = {"kind": "building"}
        if an is None:
            pos = self._loc(at)
            off = self.ctx.get("ambience")
            sv = off.survey(pos, 220) if off is not None else {}
            if tpl in ROAD_TEMPLATES:
                roads = [r for r in sv.get("roads") or [] if r[3] or tpl not in TOWN_TEMPLATES]
                if not roads:
                    return {"ok": False, "code": "NO_FITTING_ROAD" + (" IN TOWN" if tpl in TOWN_TEMPLATES else "")}
                akey = roads[0][0]
            else:
                bl = sv.get("buildings") or []
                pref = [b for b in bl if b[1] in ("military", "barracks", "tower")] if tpl in ("fob", "command_post", "supply_dump", "sandbag_nest") else []
                if not (pref or bl):
                    return {"ok": False, "code": "NO_BUILDING_NEAR (a base needs buildings)"}
                akey = (pref or bl)[0][0]
            an = self.anchors[akey]
        if an["kind"] == "building":
            anchor = ["inside" if inside else "building", akey]
        elif an["kind"] == "road":
            p, d = an["pos"], float(an.get("dir") or 0)
            if tpl in ("burning_tyres", "trash", "market", "burning_wreck"):
                side_off = 5.5 if tpl != "burning_wreck" else 2
                p = [p[0] + side_off * math.cos(math.radians(d)), p[1] - side_off * math.sin(math.radians(d))]
            anchor = ["pos", list(p[:2]), d]
        else:
            anchor = ["pos", list(an["pos"][:2])]
        if items:                                    # V011 decoration v3: the agent's keep/remove/add choice of a preset
            r = self._q(f"[{q(tpl)}, {dsl.sqf_value(items)}, {dsl.sqf_value(anchor)}, {q(side or 'west')}, {dsl.sqf_value(bool(god))}] "
                        f"call AIZ11_fnc_buildComposition")
        else:
            r = self._q(f"[{q(tpl)}, {dsl.sqf_value(anchor)}, {q(side or 'west')}, {dsl.sqf_value(bool(god))}] call AIZ9_fnc_composition")
        if isinstance(r, dict) and r.get("ok"):
            self._register("ambience", r["key"], tpl.replace("_", " "), description or tpl.replace("_", " "), "ambience", side or "",
                           r["pos"], area or akey)
        return r if isinstance(r, dict) else {"ok": False, "code": str(r)[:120]}

    def t_place_composition(self, a, who):
        r = self.place_composition_raw(a["template"], a["at"], a.get("side") or "", bool(a.get("inside")), self.god(who),
                                       a.get("description") or "", str(a["at"]))
        if isinstance(r, dict) and r.get("ok"):
            off = self.ctx.get("ambience")
            if off is not None:
                with off._lock:
                    off.placed.append({"template": a["template"], "pos": r["pos"], "key": r["key"], "area": str(a["at"]), "objects": r.get("objects", 0)})
        return self._fmt(r, lambda r: f"{a['template']} {r['key']} placed ({r.get('objects')} objects) at {r['pos']}"
                                      + (" inside" if r.get("inside") else ""))

    def t_sound(self, a, who):
        k = a["kind"]
        if k.startswith("music_"):
            r = self._q(f"[{q(k[6:])}] call AIZ9_fnc_music")
            return self._fmt(r, lambda r: f"music {k[6:]}: {r.get('track') or 'stopped'}")
        if k == "stop":
            r = self._q(f"[{q(a.get('sound_id') or '')}] call AIZ9_fnc_stopSound")
            return self._fmt(r, lambda r: "sound stopped")
        if not a.get("location"):
            return "INVALID: this sound needs a location"
        pos = self._loc(a["location"])
        r = self._q(f"[{q(k)}, {dsl.sqf_value(list(pos[:2]))}, {float(a.get('repeat_s') or 0)}, {float(a.get('minutes') or 0) * 60}] call AIZ9_fnc_sound")
        return self._fmt(r, lambda r: f"sound {k} ({r.get('id')}) at {pos[:2]}" + (f", repeating ~{int(a['repeat_s'])} s" if a.get("repeat_s") else ""))

    def t_ambient_anim(self, a, who):
        r = self._q(f"[{q(a['target'])}, {q(a['style'])}] call AIZ9_fnc_ambientAnim")
        return self._fmt(r, lambda r: f"{a['target']}: {r.get('units')} unit(s) {a['style']}")

    # ------------------------------------------------------------ default skill library
    def t_set_pylons(self, a, who):
        r = self._q(f"[{q(self._target(a['vehicle']) if not a['vehicle'].startswith(('vehicle_of:', 'nearest_vehicle:')) else a['vehicle'])}, "
                    f"{q(a['loadout'])}, {q(a.get('copy_from') or '')}, {dsl.sqf_value(list(a.get('magazines') or []))}] call AIZ9_fnc_pylons")
        return self._fmt(r, lambda r: f"{r.get('vehicle')} pylons: {', '.join(r.get('pylons') or []) or 'unchanged'}")

    def t_set_environment(self, a, who):
        def v(k, d=-1):
            x = a.get(k)
            return float(x) if x is not None else d
        r = self._q(f"[{v('hour')}, {v('minute', 0)}, {v('overcast')}, {v('rain')}, {v('fog')}, {v('transition_s', 0)}] call AIZ9_fnc_environment")
        return self._fmt(r, lambda r: f"environment set: time {r.get('daytime')} h")

    def t_player_state(self, a, who):
        if a["action"] in ("zeus", "unzeus", "respawn") and not self.god(who):
            return (f"REFUSED: '{a['action']}' only on an operator/admin order (GOD MODE). Players can't give themselves "
                    f"Zeus or respawn - tell them to ask the operator.")
        pl = a["player"] if a["player"].lower() in ("all", "players", "everyone") else self._target(a["player"]).replace("player:", "")
        r = self._q(f"[{q(pl)}, {q(a['action'])}] call AIZ9_fnc_playerState")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.event("player_state", f"{', '.join(r.get('players') or [])}: {a['action']}", "", "director")
        return self._fmt(r, lambda r: f"{a['action']} -> {', '.join(r.get('players') or [])}")

    def t_arsenal_box(self, a, who):
        pos = self._loc(a["location"])
        r = self._q(f"[{dsl.sqf_value(list(pos[:2]))}, {q(a.get('kind') or 'full')}, {q(a.get('side') or 'west')}] call AIZ9_fnc_arsenalBox")
        if isinstance(r, dict) and r.get("ok"):
            self._register("vehicle", r["vehicle"], f"{a.get('kind') or 'full'} box", f"{a.get('kind') or 'full arsenal'} supply box",
                           "supply", a.get("side") or "west", r["pos"], a["location"])
        return self._fmt(r, lambda r: f"{r['kind']} box {r['vehicle']} at {r['pos']}")

    def t_civilian_order(self, a, who):
        veh = a.get("vehicle") or ""
        r = self._q(f"[{q(a['npc'])}, {q(a['order'])}, {q(veh)}, {q(a.get('player') or '')}] call AIZ9_fnc_civOrder")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None and a["order"] in ("follow", "join"):
            self.reg.set_state(a["npc"], "with players", source="code")
        return self._fmt(r, lambda r: f"{r.get('name')} ({a['npc']}): {a['order']}")
