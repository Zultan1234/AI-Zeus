"""V012 tools: eyes (sitrep, journal, survey, place_for), sets with people (build_set), poses, the puppet controller,
commander plays - and fixes to older tools:
  * place_units takes the people's NAMES (set when they spawn: "Yannis" is Yannis, not "Petros")
  * hostile forces are never put next to HQ (an AA team is moved to a ridge away from it)
  * a helicopter for the players goes on a real helipad - or a field helipad is built for it
  * one transport per pickup; a crewed helicopter on a transport is never teleported ("wheels down" while hovering)
  * intel goes on a table / into a building / next to a body - never the middle of a street
  * a checkpoint, an AA site, a mortar pit... are built where they belong (road / ridge / behind cover), with people
  * an NPC can't promise to walk somewhere unless the puppet controller really moves him
"""
from __future__ import annotations

import json
import math
import re
import threading
import time

from zeus5 import dsl

from . import sets as S
from .eyes import render_sitrep

LOC = {"type": "string", "description": "town, 'player:<name>', 'HQ', 'site:S3', 'grid:162172', a key like 'N5'/'P3'/'B12', or '[x,y]'"}
PLACE_KINDS = ["aa", "sniper", "overwatch", "checkpoint", "roadblock", "ambush", "lz", "mortar", "intel", "camp", "hostage"]
PUPPET_STATES = ["follow", "lead", "goto", "board", "disembark", "idle", "talk", "hands_up", "captive", "kneel", "cower", "flee", "sit",
                 "pose", "release"]
PLAYS = ["bound", "flank", "ambush", "hunt", "fall_back", "sniper_relocate", "suppress", "clear_building", "assault", "hold", "release"]
HELI_WORDS = re.compile(r"heli|chopper|little ?bird|ah-?6|mh-?6|ah-?1|ah-?64|ghost ?hawk|uh-?80|huey|uh-?1|pawnee|hummingbird|orca|"
                        r"mohawk|taru|huron|ch-?47|black ?hawk|uh-?60|mi-?8|mi-?24|ka-?\d|hellcat|wildcat|blackfoot|kajman|\bair\b", re.I)
AA_WORDS = re.compile(r"\b(aa|anti-?air|igla|titan|stinger|strela|sam|manpads)\b|_aa_|soldier_aa", re.I)
HQ_ATTACK = re.compile(r"attack (?:on )?(?:the )?(?:hq|base)|(?:hq|base) (?:attack|assault|raid)|assault (?:the )?(?:hq|base)|"
                       r"hit (?:the )?(?:hq|base)|mortar (?:the )?(?:hq|base)|defend (?:the )?(?:hq|base)", re.I)
MOVE_PROMISE = re.compile(r"\b(?:i'?ll|i will|let me|let'?s|lets|i can)\s+(?:walk|take|show|lead|go|come|bring|follow|get in|board|move)\b|"
                          r"\bfollow me\b|\bthis way\b|\bcome with me\b|\bi'?m (?:coming|going|walking|leaving|on my way)\b|\bi walk\b", re.I)
NAMED_RE = re.compile(r"\bnamed ([A-Z][a-z]{2,})\b|^([A-Z][a-z]{2,}),")
KEY_LIKE = re.compile(r"^[A-Z]{1,2}\d{1,4}$")


def q(v) -> str:
    return dsl.sqf_str(str(v))


def _sch(props, req=None):
    return {"type": "object", "properties": props, "required": req or []}


T12 = {
    "sitrep": {"description": "EYES: the TRUE situation of a player right now - where (place, building, vehicle seat), what he looks at, "
                              "who can see him and whom he can see, health/ammo, what he is doing, vehicles around him (empty = parked, "
                              "not enemies), his last combat moments. Use it instead of guessing.",
               "input_schema": _sch({"player": {"type": "string"}})},
    "journal": {"description": "EYES: the combat journal - how players fought (who killed whom, weapon, range, headshot, whether the "
                               "victim saw it coming; players hit and from where; their shooting).",
                "input_schema": _sch({"minutes": {"type": "number"}})},
    "survey": {"description": "MAP KNOWLEDGE of an area: helipads, airfields, checkpoint-ready road segments, hilltops, open landing "
                              "ground, buildings by kind, tables (for intel). Cached.",
               "input_schema": _sch({"near": LOC, "radius": {"type": "number"}}, ["near"])},
    "place_for": {"description": "The RIGHT spot for a thing, judged by code: aa (ridge with a view, far from HQ) | sniper | overwatch | "
                                 "checkpoint/roadblock (a straight road segment) | ambush (road with cover) | lz (a real helipad first) | "
                                 "mortar (behind cover, no line of sight) | intel (a table indoors / top floor) | camp (hidden in trees) | "
                                 "hostage (a quiet house). Hostile spots are out of the players' sight and away from HQ. "
                                 "Returns site:Sx + a one-line report - check the report before using it.",
                  "input_schema": _sch({"kind": {"type": "string", "enum": PLACE_KINDS}, "near": LOC,
                                        "min_m": {"type": "number"}, "max_m": {"type": "number"}}, ["kind", "near"])},
    "build_set": {"description": "Build a SET - a composition WITH PEOPLE, placed where it belongs: " + "; ".join(
        f"{k} ({v['desc'][:70]})" for k, v in S.sets().items()) + ". Guards are posed, machine guns manned. at = site:Sx from "
        "place_for, a town, or a road/building anchor; code finds the exact spot (road / ridge / cover). remove = optional "
        "item labels, add = up to 3 props, people = extra posed people [{role, pose}]. group = an existing group key to man it.",
                  "input_schema": _sch({"set": {"type": "string", "enum": list(S.sets())}, "at": LOC, "side": {"type": "string", "enum": ["east", "west", "independent", "civilian"]},
                                        "group": {"type": "string"}, "facing": {"type": "string", "description": "a location the set faces (default: the threat)"},
                                        "remove": {"type": "array", "items": {"type": "string"}}, "add": {"type": "array", "items": {"type": "string"}},
                                        "people": {"type": "array", "items": {"type": "object"}}, "description": {"type": "string"}}, ["set", "at"])},
    "pose": {"description": "Make people LOOK alive: a unit or group plays poses from a tested library: " + ", ".join(S.POSES)
                            + " ('none' ends it). Soldiers break out of the pose when a fight starts. A list of styles is spread over the group.",
             "input_schema": _sch({"target": {"type": "string"}, "style": {"type": "string"},
                                   "styles": {"type": "array", "items": {"type": "string"}}, "max": {"type": "integer"}}, ["target"])},
    "puppet": {"description": "DIRECT CONTROL of a civilian / hostage / prisoner / captive (Arma's AI no longer moves him): follow (a "
                              "player, boards and leaves vehicles with him) | lead (walks ahead to 'to', waits for the player) | goto | "
                              "board (a vehicle) | disembark | idle | talk (faces the player) | hands_up | captive (tied, sitting) | kneel | "
                              "cower | flee | sit | pose (style) | release. Movement is CONFIRMED: the answer says MOVING or NOT MOVING. "
                              "An NPC may only say he is walking somewhere AFTER this says MOVING.",
               "input_schema": _sch({"npc": {"type": "string"}, "state": {"type": "string", "enum": PUPPET_STATES},
                                     "player": {"type": "string"}, "to": LOC, "vehicle": {"type": "string"},
                                     "style": {"type": "string"}}, ["npc", "state"])},
    "group_play": {"description": "COMMANDER: hand an enemy group a PLAY the mission runs directly (fair: it only uses what the group "
                                  "knows): bound | flank | ambush (hold fire until close) | hunt (last known position) | fall_back | "
                                  "sniper_relocate | suppress | clear_building | assault | hold | release. The commander also does "
                                  "this by itself near the players.",
                   "input_schema": _sch({"group": {"type": "string"}, "play": {"type": "string", "enum": PLAYS}, "target": LOC,
                                         "trigger_m": {"type": "number"}, "reason": {"type": "string"}}, ["group", "play"])},
}
OBSERVE12 = {"sitrep", "journal", "survey"}
META12 = {"sitrep", "journal", "survey", "place_for"}


def patch_schemas12(T):
    """Older tools get the V012 parameters."""
    if "place_units" in T:
        T["place_units"]["input_schema"]["properties"]["names"] = {
            "type": "array", "items": {"type": "string"},
            "description": "names for the people placed (unit 1 gets the first): a story person like 'Yannis' MUST be named here"}
        T["place_units"]["description"] += " names=['Yannis'] gives a story person his name when he spawns."
    if "place_intel" in T:
        T["place_intel"]["input_schema"]["properties"]["on"] = {
            "type": "string", "description": "where exactly: table (a table indoors) | building (top floor) | body:<key> (next to a person/body) | ground"}
    if "ambient_anim" in T:
        T["ambient_anim"]["description"] = "Old name of pose: a unit/group plays a pose (" + ", ".join(S.POSES[:12]) + "...)."


class Tools12:
    """Mixin placed BEFORE the Tools class (overrides call super())."""
    _tl = threading.local()

    def _q(self, expr, spawn=False, timeout=None):
        names = getattr(self._tl, "names", None)
        if names and "AIZ5_fnc_placeGroup" in expr:
            # V011 SQF took 7 arguments; V012 adds the people's names as the 8th
            expr = re.sub(r"\]\s*call AIZ5_fnc_placeGroup", f", {dsl.sqf_value(names)}] call AIZ5_fnc_placeGroup", expr, count=1)
        return super()._q(expr, spawn=spawn, timeout=timeout)

    # ------------------------------------------------------------------ helpers
    def _hq(self):
        b = self.state.ensure_base() if hasattr(self.state, "ensure_base") else getattr(self.state, "base", None)
        return list(b[:2]) if b else None

    def _hq_min(self):
        return float((self.cfg.get("placement") or {}).get("hq_exclusion_m", 1200))

    @staticmethod
    def _hostile(side):
        return str(side or "east").lower() in ("east", "independent", "resistance", "guer", "opfor")

    def _pos_of(self, word):
        """A location word, or the position of a unit/vehicle key (N5, P3, V7)."""
        w = str(word).strip()
        if KEY_LIKE.match(w.upper()) and not w.upper().startswith(("S",)):
            r = self._q(f'[getPosATL ([{q(w.upper())}] call AIZ12_fnc_unit)] select 0', timeout=5)
            if isinstance(r, list) and len(r) >= 2 and (r[0] or r[1]):
                return [round(r[0]), round(r[1]), 0]
        return self._loc(w)

    def _place_raw(self, kind, pos, lo=0, hi=1500, hostile=True, hq_min=None):
        hq_min = self._hq_min() if hq_min is None else hq_min
        r = self._q(f"[{q(kind)}, {dsl.sqf_value(list(pos[:2]))}, {float(lo)}, {float(hi)}, {float(hq_min)}, {dsl.sqf_value(bool(hostile))}] "
                    f"call AIZ12_fnc_placeFor", timeout=20)
        if isinstance(r, dict) and r.get("ok") and not (isinstance(r.get("pos"), list) and len(r["pos"]) >= 2):
            return {"ok": False, "code": "NO_POSITION"}
        return r if isinstance(r, dict) else {"ok": False, "code": str(r)[:100]}

    def _site_from(self, kind, r, ref):
        rec = {"pos": r["pos"], "quality": "fitting", "dir": r.get("dir", 0), "report": r.get("report", ""), "distFromCenter": "?",
               "bearingFromCenter": 0, "onRoad": kind in ("checkpoint", "roadblock", "ambush")}
        sid, rec2 = self._register_site(kind, rec, ref)
        with self.state._lock:
            s = self.state.sites.get(sid)
            if s is not None:
                s["label"] = f"{kind}: {r.get('report', '')}"
                s["dir"] = r.get("dir", 0)
                s.update({k: r[k] for k in ("helipad", "table", "building", "inside", "seesTarget", "z") if k in r})
        return sid

    def _site(self, word):
        w = str(word).strip()
        if w.lower().startswith("site:"):
            with self.state._lock:
                return dict(self.state.sites.get(w[5:].upper()) or self.state.sites.get(w[5:]) or {})
        return {}

    # ------------------------------------------------------------------ eyes
    def t_sitrep(self, a, who):
        eyes = self.ctx.get("eyes")
        if eyes is None:
            r = self._q(f"[{q(a.get('player', ''))}] call AIZ12_fnc_sitrep", timeout=8)
            return render_sitrep(r) or f"FAILED: {str(r)[:120]}"
        if a.get("player"):
            s = eyes.get(a["player"], max_age=4)
            return render_sitrep(s) or f"NOT_FOUND: no player called {a['player']!r}"
        return eyes.text()

    def t_journal(self, a, who):
        j = self.ctx.get("journal")
        sec = float(a.get("minutes") or 5) * 60
        if j is not None and j.recent(sec, 1):
            return "COMBAT JOURNAL:\n" + j.render(sec, 14)
        r = self._q(f"[{sec}, 14] call AIZ12_fnc_journal", timeout=6)
        lines = (r or {}).get("lines") if isinstance(r, dict) else None
        return "COMBAT JOURNAL:\n" + ("\n".join(f"  {x}" for x in lines) if lines else "  (no fighting yet)")

    def t_survey(self, a, who):
        pos = self._loc(a["near"])
        rad = max(200.0, min(2500.0, float(a.get("radius") or 1000)))
        cat = self.ctx.setdefault("catalog", {})
        key = (round(pos[0], -2), round(pos[1], -2), int(rad))
        r = cat.get(key)
        if r is None:
            r = self._q(f"[{dsl.sqf_value(list(pos[:2]))}, {rad}] call AIZ12_fnc_scanArea", timeout=30)
            if not (isinstance(r, dict) and r.get("ok")):
                return f"FAILED: survey ({str(r)[:100]})"
            cat[key] = r
        hp = [f"{p[0]} ({'free' if p[2] else 'taken'})" for p in r.get("helipads") or []]
        return (f"SURVEY {a['near']} r{int(rad)} m (HQ at {r.get('hq')}):\n"
                f"  helipads: {', '.join(hp) or 'none'}; airfields: {r.get('airfields') or 'none'}\n"
                f"  checkpoint-ready roads [pos, dir, type]: {r.get('roads') or 'none'}\n"
                f"  hilltops [pos, height]: {r.get('hills') or 'none'}\n"
                f"  open landing ground: {[o[0] for o in r.get('open') or []] or 'none'}\n"
                f"  buildings by kind: {r.get('buildings')}; military buildings: {r.get('military') or 'none'}\n"
                f"  tables indoors (for intel): {r.get('tables') or 'none'}")

    def t_place_for(self, a, who):
        pos = self._pos_of(a["near"])
        kind = a["kind"]
        dflt = {"aa": (300, 1500), "sniper": (300, 800), "overwatch": (150, 700), "checkpoint": (0, 600), "roadblock": (0, 600),
                "ambush": (150, 900), "lz": (0, 500), "mortar": (450, 1100), "intel": (0, 250), "camp": (150, 900), "hostage": (0, 500)}[kind]
        hostile = kind not in ("lz", "intel")
        r = self._place_raw(kind, pos, a.get("min_m", dflt[0]), a.get("max_m", dflt[1]), hostile)
        if not r.get("ok") and kind in ("aa", "sniper", "overwatch", "camp", "mortar", "ambush", "checkpoint", "roadblock"):
            r = self._place_raw(kind, pos, a.get("min_m", dflt[0]), float(a.get("max_m", dflt[1])) * 1.8, hostile)
        if not r.get("ok"):
            return f"NO_SPOT: no {kind} spot near {a['near']} ({r.get('code')}) - widen max_m or try another place"
        sid = self._site_from(kind, r, str(a["near"]))
        return f"site:{sid} {r['pos']} - {r.get('report', '')}" + (" (a real helipad)" if r.get("helipad") else "")

    # ------------------------------------------------------------------ sets with people
    def t_build_set(self, a, who):
        name = str(a["set"]).lower()
        spec = S.sets().get(name)
        if not spec:
            return f"INVALID: unknown set {name!r} - one of {', '.join(S.sets())}"
        side = a.get("side") or spec.get("side") or ("east" if spec.get("hostile") else "west")
        hostile = self._hostile(side) and spec.get("hostile", True)
        at = a["at"]
        site = self._site(at) if isinstance(at, str) else {}
        pos, d, report = None, None, ""
        if site:
            pos, d, report = list(site["pos"][:2]), site.get("dir"), site.get("label", "")
        anchor = spec["anchor"]
        if pos is None:
            ref = list(at[:2]) if isinstance(at, (list, tuple)) else self._pos_of(at)
            if anchor == "building":
                b = self._q(f"['any', {dsl.sqf_value(list(ref[:2]))}, 300, 3, 2] call AIZ9_fnc_findBuilding", timeout=10)
                bk = (b.get("buildings") or [[None]])[0][0] if isinstance(b, dict) and b.get("ok") else None
                bs = self._q(f"[{q(bk)}] call AIZ12_fnc_besideBuilding", timeout=6) if bk else None
                if isinstance(bs, dict) and bs.get("ok"):
                    pos, d, report = bs["pos"], bs.get("dir"), f"beside building {bk}"
            if pos is None:
                kind = spec.get("placement") or "camp"
                r = self._place_raw(kind, ref, 0, 450 if anchor == "road" else 600, hostile)
                if not r.get("ok"):
                    r = self._place_raw(kind, ref, 0, 1200, hostile)
                if not r.get("ok"):
                    return f"NO_SPOT: no place for a {name} near {at} ({r.get('code')}) - try another location or place_for first"
                pos, d, report = r["pos"], r.get("dir"), r.get("report", "")
                if hostile and r.get("report", "").find("VISIBLE") >= 0:
                    return f"REFUSED: the only {name} spot near {at} is visible to the players - pick another place"
        if a.get("facing"):
            try:
                f = self._pos_of(a["facing"]) if not str(a["facing"]).startswith("[") else json.loads(a["facing"])
                if anchor != "road":
                    d = math.degrees(math.atan2(f[0] - pos[0], f[1] - pos[1])) % 360
            except Exception:  # noqa: BLE001
                pass
        if d is None or (anchor != "road" and not a.get("facing")):
            ref2 = None
            pls = self.state.players()
            if hostile and pls:
                ref2 = [sum(p["pos"][0] for p in pls) / len(pls), sum(p["pos"][1] for p in pls) / len(pls)]
            elif not hostile and self._hq():
                ref2 = self._hq()
            if ref2 is not None and anchor != "road":
                d = math.degrees(math.atan2(ref2[0] - pos[0], ref2[1] - pos[1])) % 360
        d = float(d or 0)
        props = {k.lower(): v for k, v in (S.data().get("props") or {}).items()}
        if not props:
            try:
                from zeus11 import presets as P
                props = {k.lower(): v for k, v in P.props().items()}
            except Exception:  # noqa: BLE001
                props = {}
        items, notes = S.compose(name, a.get("remove") or [], a.get("add") or [], props, a.get("people") or [])
        god = bool(self.god(who) or a.get("_god"))
        if hostile and self._hq() and math.dist(pos[:2], self._hq()) < self._hq_min() and not god \
                and not HQ_ATTACK.search(f"{a.get('description', '')}"):
            return (f"REFUSED: {name} would be {int(math.dist(pos[:2], self._hq()))} m from HQ - enemy positions stay "
                    f"{int(self._hq_min())} m away (use place_for, or say it is an attack on the base)")
        r = self._q(f"[{q(name)}, {dsl.sqf_value(S.sqf_items(items))}, {dsl.sqf_value(list(pos[:2]))}, {d}, {q(side)}, "
                    f"{q(a.get('group') or '')}, {dsl.sqf_value(god)}] call AIZ12_fnc_buildSet", timeout=15)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {name}: {(r or {}).get('code') if isinstance(r, dict) else str(r)[:100]}"
        desc = a.get("description") or spec["desc"]
        self._register("ambience", r["key"], name.replace("_", " "), desc, "set", side, r["pos"], str(at))
        if r.get("group"):
            self._register("squad", r["group"], f"{name.replace('_', ' ')} crew ({side})", f"the people of the {name.replace('_', ' ')}: {desc[:80]}",
                           "set", side, r["pos"], str(at), len(r.get("actors") or []))
            with self.state._lock:
                self.state.placed[r["group"]] = {"side": side, "units": len(r.get("actors") or []), "posture": "set", "pos": r["pos"], "where": str(at)}
        off = self.ctx.get("ambience")
        if off is not None and hasattr(off, "placed"):
            with off._lock:
                off.placed.append({"template": name, "pos": r["pos"], "key": r["key"], "area": str(at), "objects": r.get("objects", 0),
                                   "t": time.time(), "set": True})
        self._attach(who, set=r["key"], group=r.get("group") or None)
        self.memory.beat("set", f"{name} {r['key']} @ {r['pos']}")
        return (f"{name} {r['key']} built at {r['pos']} facing {int(d)}: {r.get('objects')} objects, {len(r.get('actors') or [])} people"
                + (f" (group {r['group']})" if r.get("group") else "") + (f". {report}" if report else "")
                + (f". Notes: {'; '.join(notes)}" if notes else ""))

    def place_composition_raw(self, template, at, side="", inside=False, god=False, description="", area="", items=None):
        """V012: a template that is now a SET (with people) is built as a set; open-ground presets no longer need buildings."""
        tpl = str(template).lower()
        if tpl in S.sets() and not inside and items is None:
            out = self.t_build_set({"set": tpl, "at": at, "side": side or "east", "description": description, "_god": bool(god)}, "ambience")
            m = re.search(r"\b(C\d+) built at \[(-?\d+), (-?\d+)\]", out)
            if m:
                return {"ok": True, "key": m.group(1), "pos": [int(m.group(2)), int(m.group(3))], "objects": 0, "set": True}
            return {"ok": False, "code": out[:120]}
        r = super().place_composition_raw(template, at, side, inside, god, description, area, items)
        if isinstance(r, dict) and not r.get("ok") and str(r.get("code", "")).startswith(("NO_BUILDING_NEAR", "OPEN_FIELD", "NO_FITTING_ROAD")):
            try:
                from zeus11 import presets as P
                anchors = (P.presets().get(tpl) or {}).get("anchors") or []
            except Exception:  # noqa: BLE001
                anchors = []
            if "open" in anchors or tpl in ("sandbag_nest", "guard_post", "mortar_pit", "aa_site", "camp", "campfire", "observation_post", "sniper_nest"):
                pos = self._loc(at) if not isinstance(at, (list, tuple)) else list(at)
                anchor = ["pos", list(pos[:2])]
                if items:
                    r = self._q(f"[{q(tpl)}, {dsl.sqf_value(items)}, {dsl.sqf_value(anchor)}, {q(side or 'west')}, true] call AIZ11_fnc_buildComposition")
                else:
                    r = self._q(f"[{q(tpl)}, {dsl.sqf_value(anchor)}, {q(side or 'west')}, true] call AIZ9_fnc_composition")
                if isinstance(r, dict) and r.get("ok"):
                    self._register("ambience", r["key"], tpl.replace("_", " "), description or tpl.replace("_", " "), "ambience", side or "",
                                   r["pos"], area or str(at))
        return r if isinstance(r, dict) else {"ok": False, "code": str(r)[:120]}

    # ------------------------------------------------------------------ poses
    def t_pose(self, a, who):
        styles = [s for s in (a.get("styles") or []) if s] or [a.get("style") or "idle"]
        bad = [s for s in styles if s not in S.POSES]
        if bad:
            return f"INVALID: unknown pose {bad[0]!r} - one of {', '.join(S.POSES)}"
        r = self._q(f"[{q(a['target'])}, {dsl.sqf_value(styles if len(styles) > 1 else styles[0])}, {int(a.get('max') or 4)}] call AIZ12_fnc_pose")
        return self._fmt(r, lambda r: f"{a['target']}: {r.get('units')} unit(s) posed ({r.get('style')})")

    def t_ambient_anim(self, a, who):
        style = {"sit": "sit_ground", "civ_sit": "civ_sit"}.get(a.get("style"), a.get("style") or "idle")
        if style not in S.POSES:
            style = "idle"
        return self.t_pose({"target": a["target"], "style": style}, who)

    # ------------------------------------------------------------------ puppet controller
    def t_puppet(self, a, who):
        st = a["state"]
        npc = str(a["npc"]).strip()
        player = a.get("player") or (str(who)[7:] if str(who).startswith("player:") else "")
        arg = player
        arg2 = ""
        if st in ("lead", "goto"):
            if not a.get("to"):
                return "INVALID: lead/goto need 'to' (a place, grid, site or a person's key)"
            p = self._pos_of(a["to"])
            arg2 = [round(p[0]), round(p[1])]
            if st == "goto":
                arg = arg2
        elif st == "board":
            arg = a.get("vehicle") or player
        elif st == "pose":
            arg2 = a.get("style") or "idle"
        r = self._q(f"[{q(npc)}, {q(st)}, {dsl.sqf_value(arg) if isinstance(arg, list) else q(arg)}, "
                    f"{dsl.sqf_value(arg2) if isinstance(arg2, list) else q(arg2)}] call AIZ12_fnc_puppet", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else str(r)[:100]}"
        key = r.get("npc") or npc
        moving = None
        if st in ("follow", "lead", "goto", "board", "flee"):
            time.sleep(float((self.cfg.get("puppet") or {}).get("confirm_s", 2.5)))
            s = self._q(f"[{q(key)}] call AIZ12_fnc_puppetStatus", timeout=5)
            if isinstance(s, dict) and s.get("ok"):
                moving = s.get("moved", 0) >= 1 or s.get("speed", 0) > 0 or bool(s.get("inVehicle")) or (st == "follow" and s.get("dist", 99) <= 5)
        pup = self.ctx.setdefault("puppets", {})
        pup[key] = pup[npc] = {"state": st, "t": time.time(), "moving": moving if moving is not None else st not in ("follow", "lead", "goto", "board")}
        if self.reg is not None and st in ("follow", "board"):
            try:
                self.reg.set_state(key, "with players", source="code")
            except Exception:  # noqa: BLE001
                pass
        head = {True: "MOVING", False: "NOT MOVING yet (the controller keeps trying)", None: "DONE"}[moving]
        return f"{head}: {r.get('name') or key} ({key}) -> {st}" + (f" with {r['player']}" if r.get("player") and st in ("follow", "lead", "talk") else "") \
            + (f" into {r['vehicle']}" if r.get("vehicle") else "")

    def t_civilian_order(self, a, who):
        st = {"get_in": "board", "get_out": "disembark", "stay": "idle", "join": "follow", "follow": "follow"}.get(a["order"], "follow")
        out = self.t_puppet({"npc": a["npc"], "state": st, "player": a.get("player") or "", "vehicle": a.get("vehicle") or ""}, who)
        return out + f" (order {a['order']})"

    def t_npc_say(self, a, who):
        msg = str(a.get("message") or "")
        if MOVE_PROMISE.search(msg) and self.feat("puppet_gate"):
            key = a.get("npc") or (self.ctx.get("current_npc") or {}).get(a.get("player") or who, "")
            p = (self.ctx.get("puppets") or {}).get(key) or {}
            if not (p.get("moving") and p.get("state") in ("follow", "lead", "goto", "board") and time.time() - p.get("t", 0) < 120):
                return ("REFUSED: he says he is going somewhere but nothing moves him. FIRST puppet(npc, state=lead|follow|goto|board, "
                        "to/player=...), and only when it answers MOVING, say it. If he won't go, have him say so instead.")
        return super().t_npc_say(a, who)

    # ------------------------------------------------------------------ commander
    def t_group_play(self, a, who):
        tgt = a.get("target") or ""
        if tgt and not str(tgt).lower().startswith("player:") and not KEY_LIKE.match(str(tgt).upper()):
            p = self._loc(tgt)
            tgt_sqf = dsl.sqf_value([round(p[0]), round(p[1])])
        else:
            tgt_sqf = q(tgt)
        r = self._q(f"[{q(a['group'])}, {q(a['play'])}, {tgt_sqf}, {float(a.get('trigger_m') or 60)}] call AIZ12_fnc_play", timeout=6)
        return self._fmt(r, lambda r: f"group {r.get('group')} ({r.get('units', '?')} men): {r.get('play')}")

    # ------------------------------------------------------------------ fixed older tools
    def _names_for(self, a) -> list:
        names = [str(n).strip() for n in (a.get("names") or []) if str(n).strip()]
        if names:
            return names[:12]
        if a.get("composition") == "civilians" and int(a.get("count") or 1) <= 2:
            m = NAMED_RE.search(str(a.get("description") or "")) or NAMED_RE.search(str(a.get("reason") or ""))
            if m:
                return [m.group(1) or m.group(2)]
        return []

    def _hq_check(self, pos, side, text, who, what):
        """-> None (fine) or a refusal for hostiles next to HQ."""
        hq = self._hq()
        if not hq or not self._hostile(side) or self.god(who) or HQ_ATTACK.search(text or ""):
            return None
        d = math.dist(pos[:2], hq)
        if d < self._hq_min():
            return (f"REFUSED: {what} would be {int(d)} m from HQ - enemy forces stay {int(self._hq_min())} m away from the base "
                    f"unless the order is an attack on the base. Use place_for (aa / sniper / camp / ambush ...) to get a fitting spot.")
        return None

    def t_place_units(self, a, who):
        names = self._names_for(a)
        side = a.get("side") or ("civilian" if a.get("composition") == "civilians" else "east")
        try:
            pos = self._loc(a["location"], a)
        except ValueError:
            pos = None
        if pos is not None:
            bad = self._hq_check(pos, side, f"{a.get('reason', '')} {a.get('description', '')}", who, f"{a.get('composition')}")
            if bad:
                return bad
        if not names:
            return super().t_place_units(a, who)
        self._tl.names = names
        try:
            out = super().t_place_units(a, who)
        finally:
            self._tl.names = None
        if self.reg is not None:
            for m in re.finditer(r"\b(N\d+)=(\w+)", out):
                try:
                    desc = str(a.get("description") or "")
                    self.reg.add_character(m.group(1), m.group(2), "story character" if m.group(2) in names else "",
                                           desc[:160] if m.group(2) in names else "local civilian", "only everyday local life")
                except Exception:  # noqa: BLE001
                    pass
        return out

    def t_spawn_units(self, a, who):
        side = a.get("side") or "east"
        pos = self._loc(a["location"])
        txt = f"{a.get('what', '')} {a.get('description', '')}"
        if self._hostile(side) and AA_WORDS.search(txt):
            hq = self._hq()
            if hq and math.dist(pos[:2], hq) < max(self._hq_min(), 1500) and not HQ_ATTACK.search(f"{a.get('reason', '')} {a.get('description', '')}"):
                r = self._place_raw("aa", pos, 0, 1800, True, hq_min=1500)
                if r.get("ok"):
                    a = dict(a, location=list(r["pos"]))
                    out = super().t_spawn_units(a, who)
                    return out + f" [moved to a ridge away from HQ: {r.get('report', '')}]"
                return "REFUSED: no AA spot away from HQ near there - place_for(kind=aa, near=<the route>) first"
        bad = self._hq_check(pos, side, f"{a.get('reason', '')} {a.get('description', '')}", who, f"{a.get('what')}")
        if bad:
            return bad
        return super().t_spawn_units(a, who)

    def t_spawn_vehicle(self, a, who):
        """A helicopter for the players goes on a real helipad - or a field helipad is built on open ground."""
        if a.get("crew", "none") == "none" and HELI_WORDS.search(str(a.get("what", ""))) and not str(a.get("location", "")).lower().startswith("site:"):
            try:
                ref = self._loc(a["location"])
            except ValueError:
                ref = None
            if ref is not None:
                r = self._place_raw("lz", ref, 0, 600, False, hq_min=0)
                if r.get("ok"):
                    sid = self._site_from("lz", r, str(a["location"]))
                    note = ""
                    if not r.get("helipad"):
                        b = self.t_build_set({"set": "field_helipad", "at": f"site:{sid}", "side": a.get("side") or "west",
                                              "description": "field helipad for the players' helicopter", "_god": True}, who)
                        note = " on a new field helipad" if not b.startswith(("FAILED", "REFUSED", "NO_", "INVALID")) else ""
                    out = super().t_spawn_vehicle(dict(a, location=f"site:{sid}"), who)
                    return out + (" - on a real helipad" if r.get("helipad") else note)
        return super().t_spawn_vehicle(a, who)

    def t_transport(self, a, who):
        names = set(a.get("passengers") or [p.get("name") for p in self.state.players()])
        with self.state._lock:
            active = [(k, t) for k, t in self.state.transports.items()
                      if t.get("stage") not in ("complete", "returned", "failed") and names & set(t.get("passengers") or [])]
        if active and not a.get("force_new"):
            k, t = active[0]
            return (f"REFUSED: transport {k} ({t.get('name')}) is already running for {', '.join(sorted(names & set(t.get('passengers') or [])))} "
                    f"(stage {t.get('stage')}{', ' + t['note'] if t.get('note') else ''}). The mission keeps landing it by itself - "
                    f"report its real state, don't send a second one.")
        return super().t_transport(a, who)

    def t_move_vehicle(self, a, who):
        v = str(a.get("vehicle", "")).strip().upper()
        with self.state._lock:
            busy = [k for k, t in self.state.transports.items() if str(t.get("vehicle", "")).upper() == v and t.get("stage") not in ("complete", "returned", "failed")]
        if busy:
            return (f"REFUSED: {v} is flown by an AI pilot on transport {busy[0]} - teleporting it doesn't land it (V011: 'wheels down' "
                    f"while it hovered). The mission retries the landing by itself; tell the players it is setting down.")
        if KEY_LIKE.match(v):
            st = self._q(f'[["{v}"]] call AIZ6_fnc_status', timeout=5)
            it = ((st or {}).get("items") or {}).get(v, {}) if isinstance(st, dict) else {}
            if it.get("kind") == "air" and int(it.get("crew") or 0) > 0 and not it.get("landed", True):
                return f"REFUSED: {v} is in the air with an AI crew - move_vehicle is for parked vehicles."
        return super().t_move_vehicle(a, who)

    def t_place_intel(self, a, who):
        on = str(a.get("on") or "").lower()
        loc = str(a["location"]).strip()
        anchor = None
        where = ""
        if on.startswith("body:"):
            anchor = ["body", on[5:].upper()]
            where = "next to " + on[5:].upper()
        elif re.match(r"^[Bb]\d+$", loc) or on == "ground":
            anchor = None                                  # the V011 path (a building key / plain ground) is fine
        else:
            try:
                pos = self._pos_of(loc)
                r = self._place_raw("intel", pos, 0, 250, False, hq_min=0)
            except ValueError:
                r = {"ok": False}
            if r.get("ok"):
                if r.get("table") and on in ("", "table"):
                    anchor, where = ["table", r["table"]], "on a table indoors"
                elif r.get("building"):
                    anchor, where = ["building", r["building"]], "inside a building"
        if anchor is None:
            return super().t_place_intel(a, who)
        reveal = list(self._loc(a["reveals"])[:2]) if a.get("reveals") else []
        title = a.get("title") or {"laptop": "laptop", "phone": "phone", "map": "marked map", "photos": "photos"}.get(a.get("item"), "documents")
        r = self._q(f"[{dsl.sqf_value(anchor)}, {q(a.get('item') or 'documents')}, {q(title)}, {q(a['text'])}, {dsl.sqf_value(reveal)}] call AIZ9_fnc_intel")
        if isinstance(r, dict) and r.get("ok"):
            self._register("intel", r["key"], title, a.get("description") or f"{title}: {a['text'][:100]}", "intel", "", r["pos"], loc)
        return self._fmt(r, lambda r: f"intel {r['key']} ({title}) placed {r.get('where') or where} at {r['pos']}"
                                      + (f", reveals {a['reveals']}" if reveal else "") + ". Players take it with hold-space.")

    def t_find_site(self, a, who):
        if a.get("purpose") == "lz":
            try:
                pos = self._loc(a["near"])
                r = self._place_raw("lz", pos, a.get("min_m", 0), a.get("max_m", 450), False, hq_min=0)
            except ValueError:
                r = {"ok": False}
            if r.get("ok") and r.get("helipad"):
                sid = self._site_from("lz", r, str(a["near"]))
                return f"site:{sid} {r['pos']} - a real helipad. {r.get('report', '')}"
        return super().t_find_site(a, who)

    def t_lookup(self, a, who):
        out = super().t_lookup(a, who)
        tg = self.ctx.get("topics")
        if tg is not None and str(out).startswith("NOT IN REGISTRY"):
            tg.miss(a.get("text", ""))
        return out
