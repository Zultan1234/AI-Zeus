"""V009 ambience officer: makes a place look lived in, without overdoing it.

The Director decides WHEN and WHAT ("ambience Kavala, occupied town, level 2"). The officer decides WHERE:
code surveys the area (real buildings, roads, open ground), ONE fast model call picks templates and anchors
from that list, code checks the budget and the rules and builds the objects from ready-made templates.
Culture sounds (prayer call, church bells) are not played on demand: they are scheduled at fitting game
times, at most once every ~2 game hours per place.
"""
from __future__ import annotations

import json
import math
import threading
import time

# template -> (anchor kinds it accepts, setting where it fits, short description for the model)
TEMPLATES = {
    "fob": (("building",), ("military", "town", "any"), "base of operations next to a building: camo net, table with laptop+map, crates, sandbags, flag"),
    "command_post": (("inside", "building"), ("military", "town", "any"), "small table with laptop/map/radio (inside a building or next to it)"),
    "checkpoint": (("road",), ("town", "any", "military"), "bar gate, sandbags, cones, warning sign ON a road"),
    "barricade": (("road",), ("town", "any"), "concrete barriers, razor wire, a car wreck across a road"),
    "burning_tyres": (("road",), ("town",), "burning tyre pile with smoke on a town street (unrest)"),
    "burning_wreck": (("road",), ("town", "any"), "burnt-out car still burning, on a road"),
    "campfire": (("open", "building"), ("any",), "campfire with sleeping bags (fighters / refugees resting)"),
    "camp": (("open", "building"), ("any", "military"), "two tents, campfire, crate (a small camp)"),
    "market": (("road",), ("town",), "market stall: table, sacks, crates, baskets on a street"),
    "trash": (("road",), ("town",), "garbage bags, trash barrel, tyres on a street corner"),
    "supply_dump": (("building",), ("military", "any"), "pallets, ammo crates, cargo net next to a building"),
    "sandbag_nest": (("building", "road"), ("military", "town", "any"), "three round sandbag walls (fighting position)"),
    "medical_point": (("building",), ("military", "town", "any"), "tent, stretcher, table with first aid"),
    # V010 decoration v2
    "mortar_pit": (("open", "building"), ("military", "any"), "mortar in a ring of sandbags with ammo boxes (an enemy firebase)"),
    "aa_site": (("open", "building"), ("military", "any"), "anti-air launcher under a camo net with sandbags"),
    "field_hospital": (("building",), ("military", "town", "any"), "medical tent, stretchers, IV stand, supplies (bigger than a medical point)"),
    "refugee_camp": (("open", "building"), ("any", "town"), "three tents around a campfire, sleeping bags, sacks, water (displaced civilians)"),
    "wreck_site": (("road", "open"), ("any", "town"), "burning wrecked armoured vehicle and truck (a past ambush)"),
    "comms_tower": (("building", "open"), ("military", "any"), "small radio mast, generator, table with satellite phone"),
    "fuel_depot": (("building",), ("military", "any"), "fuel barrels, jerrycans, warning sign next to a building"),
    "vehicle_park": (("building", "road"), ("military", "any"), "camo net, tool trolley, engine crane, tyres (a motor pool)"),
    "roadblock_burning": (("road",), ("town", "any"), "concrete barriers with burning tyres and a wrecked car across a road"),
    "sniper_nest": (("building", "open"), ("military", "any", "town"), "small sandbag nest with ammo and binoculars"),
    "ied_lane": (("road",), ("any", "town"), "suspicious junk and a wreck along a road with a warning sign (IED danger)"),
    "observation_post": (("open", "building"), ("military", "any"), "sandbags, small table with map, chair, camo net (lookout)"),
}
ANIM_STYLES = ["guard", "idle", "sit", "briefing", "kneel", "repair", "civ_idle", "civ_sit"]
SOUNDS_NOW = {"radio_chatter", "generator", "alarm"}
SOUNDS_SCHEDULED = {"prayer_call": "muslim", "church_bells": "christian"}
LEVEL_CAP = {1: (2, 1, 1), 2: (3, 2, 1), 3: (5, 3, 2)}          # level -> (items, anim targets, sounds)
PRAYER_HOURS = [5.2, 12.5, 15.8, 18.6]
BELL_HOURS = [9.0, 12.0, 18.0]

AMBIENCE_SYS = """You are the AMBIENCE OFFICER of an Arma 3 game master. Command tells you WHAT feeling an area
needs; you decide WHERE things go, using ONLY the anchors in SURVEY (building keys B.., road ids R.., open ids O..).
Make it believable and SMALL: a human mission maker places a few telling details, not clutter.
Rules:
- Bases, command posts, supply dumps, medical points go next to/inside BUILDINGS (never an open field).
- Checkpoints, barricades, burning tyres, markets, trash go on ROADS; burning tyres/markets/trash only in towns (road in_town).
- Military props near military buildings or where the side's forces are; civilian life (market, trash) in towns.
- Animations make existing groups look alive (guards watch, off-duty sit, officers brief). Only groups in GROUPS HERE.
- Sounds: radio_chatter at a base/command post; alarm ONLY if the intent says alert/attack. prayer_call only if
  CULTURE is muslim, church_bells only if CULTURE is christian - these are scheduled at real times, never spammed.
- Stay within the LIMITS. Fewer is better. Don't repeat what is ALREADY HERE.
Return JSON only:
{"items":[{"template":"<name>","at":"<anchor id>","inside":false,"why":"short"}],
 "anims":[{"target":"<group key>","style":"guard|idle|sit|briefing|kneel|repair|civ_idle|civ_sit"}],
 "sounds":[{"kind":"radio_chatter|generator|alarm|prayer_call|church_bells","at":"<anchor id>"}],
 "summary":"one line: what the place looks like now (other agents repeat only this)"}"""


def setting_of(survey: dict) -> str:
    cats = [b[1] for b in survey.get("buildings") or []]
    if sum(c in ("military", "barracks", "tower") for c in cats) >= 2:
        return "military"
    if (survey.get("houses") or 0) >= 6:
        return "town"
    return "any"


class AmbienceOfficer:
    def __init__(self, ctx, cfg, log=None):
        self.ctx, self.cfg = ctx, cfg
        self.log = log or (lambda *a: None)
        self.placed: list = []                  # [{"template", "pos", "key", "area"}]
        self.calls: list = []                   # times of officer calls
        self.area_last: dict = {}
        self.scheduled: list = []               # culture sounds: {"kind", "pos", "last_hour", "last_t"}
        self._lock = threading.Lock()
        self.a = cfg.get("ambience") or {}

    # ------------------------------------------------------------------ helpers (V011: overridable by decoration v3)
    SYS = AMBIENCE_SYS

    def menu(self, names) -> dict:
        return {k: TEMPLATES[k][2] for k in names}

    def items_for(self, it, tpl):
        return None

    def culture(self) -> str:
        world = str((self.ctx["state"].world or {}).get("worldName") or (self.ctx["state"].state or {}).get("world") or "").lower()
        cmap = {k.lower(): v for k, v in (self.cfg.get("map_culture") or {}).items()}
        return cmap.get(world, cmap.get("default", "none"))

    def anchors(self) -> dict:
        return self.ctx.setdefault("anchors", {})

    def _anchor_id(self, prefix):
        n = self.ctx.get("_anchor_seq", 0) + 1
        self.ctx["_anchor_seq"] = n
        return f"{prefix}{n}"

    def survey(self, pos, radius=250) -> dict:
        tools = self.ctx["tools"]
        r = tools._q(f"[{json.dumps(list(pos[:2]))}, {float(radius)}] call AIZ9_fnc_survey", timeout=12)
        if not isinstance(r, dict) or not r.get("ok"):
            return {}
        an = self.anchors()
        out = {"world": r.get("world"), "daytime": r.get("daytime"), "houses": r.get("houses", 0), "buildings": [], "roads": [], "open": []}
        for b in r.get("buildings") or []:
            key, cat, name, npos, dist, brg, bpos = (b + [None] * 7)[:7]
            an[key] = {"kind": "building", "pos": bpos, "cat": cat, "name": name, "spots": npos}
            out["buildings"].append([key, cat, name, npos, dist, brg])
        for rd in r.get("roads") or []:
            rp, rdir, town, dist = rd
            rid = self._anchor_id("R")
            an[rid] = {"kind": "road", "pos": rp, "dir": rdir, "town": bool(town)}
            out["roads"].append([rid, dist, int(math.degrees(math.atan2(rp[0] - pos[0], rp[1] - pos[1]))) % 360, bool(town)])
        for op in r.get("open") or []:
            oid = self._anchor_id("O")
            an[oid] = {"kind": "open", "pos": op}
            out["open"].append([oid, int(math.dist(op, pos[:2]))])
        return out

    def _near_placed(self, template, pos, within=120):
        with self._lock:
            return any(p["template"] == template and math.dist(p["pos"], pos) < within for p in self.placed)

    # ------------------------------------------------------------------ main entry (the 'ambience' tool)
    def run(self, area_word, pos, intent, level=2, side="", god=False) -> str:
        level = max(1, min(3, int(level or 2)))
        now = time.time()
        key = f"{round(pos[0], -2)}_{round(pos[1], -2)}"
        if not god:
            with self._lock:
                self.calls = [t for t in self.calls if now - t < 1800]
                if len(self.calls) >= int(self.a.get("max_calls_per_30min", 4)):
                    return "REFUSED: ambience was set up 4 times in the last 30 min - enough dressing, let them play."
                last = self.area_last.get(key, 0)
                if now - last < float(self.a.get("area_cooldown_s", 600)):
                    return f"REFUSED: this area got ambience {int(now - last)} s ago."
        with self._lock:
            total = sum(p.get("objects", 0) for p in self.placed)
        if total >= int(self.a.get("max_objects", 160)):
            return f"REFUSED: {total} ambience objects already on the map (cap). Remove old dressing first (delete_object A..)."
        sv = self.survey(pos, float(self.a.get("survey_radius", 250)))
        if not sv:
            return "FAILED: could not survey the area (mission busy?)"
        setting = setting_of(sv)
        culture = self.culture()
        reg = self.ctx.get("registry")
        groups = []
        if reg is not None:
            for e in reg.near(pos, 350, kinds=("squad",), limit=8):
                groups.append({"key": e["key"], "side": e.get("side"), "desc": (e.get("description") or "")[:60]})
        with self._lock:
            here = [p["template"] for p in self.placed if math.dist(p["pos"], pos) < 400]
        n_items, n_anims, n_sounds = LEVEL_CAP[level]
        allowed = self.menu([k for k, v in TEMPLATES.items() if setting in v[1] or "any" in v[1]])
        payload = {"intent": intent, "area": area_word, "setting": setting, "culture": culture,
                   "time_of_day": sv.get("daytime"), "side_here": side or "unknown",
                   "SURVEY": {"buildings [key, type, name, rooms, dist_m, bearing]": sv["buildings"],
                              "roads [id, dist_m, bearing, in_town]": sv["roads"], "open [id, dist_m]": sv["open"]},
                   "GROUPS HERE": groups, "ALREADY HERE": here, "TEMPLATES": allowed,
                   "LIMITS": {"items": n_items, "anim_targets": n_anims, "sounds": n_sounds}}
        t0 = time.time()
        plan = None
        try:
            plan, usage = self.ctx["client"].json_call("role:ambience", self.SYS, payload, int(self.a.get("max_tokens", 700)),
                                                       temperature=(self.cfg.get("temperatures") or {}).get("ambience"))
            self.ctx["trace"].record("ambience", "ambience", [], time.time() - t0, usage.get("input_tokens", 0),
                                     usage.get("output_tokens", 0), usage.get("model", "deepseek-flash"),
                                     cached=usage.get("cache_read_input_tokens", 0))
        except Exception as e:
            self.log("warn", f"ambience officer call failed ({e}) - using the default dressing")
        if not isinstance(plan, dict) or not plan.get("items"):
            plan = self.default_plan(sv, setting, level, intent)
        result = self.deploy(plan, sv, setting, culture, level, side, god, area_word, intent)
        with self._lock:
            self.calls.append(now)
            self.area_last[key] = now
        return result

    def default_plan(self, sv, setting, level, intent) -> dict:
        """No model answer: a small sensible default from the survey."""
        roads = sv.get("roads") or []
        blds = sv.get("buildings") or []
        mil = [b for b in blds if b[1] in ("military", "barracks", "tower")]
        town_roads = [r for r in roads if r[3]]
        items = []
        if setting == "military" and mil:
            items.append({"template": "command_post", "at": mil[0][0], "inside": True})
            if level >= 2 and roads:
                items.append({"template": "checkpoint", "at": roads[0][0]})
        elif town_roads:
            items.append({"template": "trash", "at": town_roads[0][0]})
            if level >= 2 and len(town_roads) > 1:
                items.append({"template": "burning_tyres" if any(w in intent.lower() for w in ("unrest", "riot", "occupied", "war", "fight"))
                              else "market", "at": town_roads[1][0]})
        elif blds:
            items.append({"template": "campfire", "at": blds[0][0]})
        return {"items": items, "anims": [], "sounds": [], "summary": ""}

    def deploy(self, plan, sv, setting, culture, level, side, god, area_word, intent) -> str:
        tools, an = self.ctx["tools"], self.anchors()
        n_items, n_anims, n_sounds = LEVEL_CAP[level]
        done, skipped, used = [], [], set()
        for it in (plan.get("items") or [])[:n_items + 2]:
            if len(done) >= n_items:
                skipped.append(f"{it.get('template')}: over the limit")
                break
            tpl, at = str(it.get("template", "")).lower(), str(it.get("at", "")).strip().upper()
            spec = TEMPLATES.get(tpl)
            a = an.get(at)
            if not spec or not a:
                skipped.append(f"{tpl}@{at}: unknown template/anchor")
                continue
            kinds, settings, _ = spec
            mode = "inside" if (it.get("inside") and a["kind"] == "building" and "inside" in kinds) else a["kind"]
            if mode not in kinds:
                skipped.append(f"{tpl}@{at}: needs {'/'.join(kinds)}, got {a['kind']}")
                continue
            if tpl in ("burning_tyres", "market", "trash") and not a.get("town"):
                skipped.append(f"{tpl}@{at}: not a town street")
                continue
            if at in used or (a["kind"] != "building" and any(p.get("anchor") == at for p in self.placed)):
                skipped.append(f"{tpl}@{at}: that spot is taken")
                continue
            if self._near_placed(tpl, a["pos"]):
                skipped.append(f"{tpl}: already one close by")
                continue
            r = tools.place_composition_raw(tpl, at, side or "", inside=(mode == "inside"), god=god,
                                            description=f"{tpl.replace('_', ' ')} ({it.get('why') or intent})"[:120], area=area_word,
                                            items=self.items_for(it, tpl))
            if isinstance(r, dict) and r.get("ok"):
                with self._lock:
                    self.placed.append({"template": tpl, "pos": r["pos"], "key": r["key"], "area": area_word, "objects": r.get("objects", 0),
                                        "anchor": at, "t": time.time()})
                used.add(at)
                done.append(f"{tpl} {r['key']}@{at}")
            else:
                skipped.append(f"{tpl}@{at}: {r.get('code') if isinstance(r, dict) else r}")
        anims = []
        for a in (plan.get("anims") or [])[:n_anims]:
            style = a.get("style") if a.get("style") in ANIM_STYLES else "idle"
            out = tools.run("ambient_anim", {"target": str(a.get("target", "")), "style": style}, "ambience")
            if out.startswith(("FAILED", "INVALID", "REFUSED", "tool error")):
                skipped.append(f"anim {a.get('target')}: {out[:60]}")
            else:
                anims.append(f"{a.get('target')} {style}")
        snds = []
        for s in (plan.get("sounds") or [])[:n_sounds]:
            kind = str(s.get("kind", "")).lower()
            a = an.get(str(s.get("at", "")).upper()) or {"pos": None}
            pos = a.get("pos")
            if kind in SOUNDS_SCHEDULED:
                if culture != SOUNDS_SCHEDULED[kind]:
                    skipped.append(f"{kind}: not this map's culture ({culture})")
                    continue
                if not pos:
                    skipped.append(f"{kind}: no anchor")
                    continue
                with self._lock:
                    if any(math.dist(x["pos"], pos) < 1500 and x["kind"] == kind for x in self.scheduled):
                        skipped.append(f"{kind}: already scheduled nearby")
                        continue
                    self.scheduled.append({"kind": kind, "pos": pos, "last_hour": None, "last_t": 0})
                snds.append(f"{kind} scheduled (fitting hours only)")
            elif kind in SOUNDS_NOW and pos:
                if kind == "alarm" and not any(w in intent.lower() for w in ("alert", "alarm", "attack", "raid")):
                    skipped.append("alarm: not an alert")
                    continue
                out = tools.run("sound", {"kind": kind, "location": [pos[0], pos[1]], "repeat_s": 45 if kind == "radio_chatter" else 0,
                                          "minutes": 25}, "ambience")
                (snds if not out.startswith(("FAILED", "INVALID", "REFUSED")) else skipped).append(f"{kind}: {out[:70]}")
        summary = str(plan.get("summary") or "").strip()[:200]
        reg = self.ctx.get("registry")
        if reg is not None and (done or snds):
            reg.event("ambience", f"{area_word}: {summary or ', '.join(done)}", "", "ambience")
        cm = self.ctx.get("comms_memory")
        if cm is not None and summary:
            cm.note(f"Ambience {area_word}: {summary}")
        self.log("game", f"ambience {area_word} ({setting}, L{level}): {', '.join(done) or 'nothing'}"
                         + (f"; skipped {len(skipped)}" if skipped else ""))
        return (f"ambience {area_word} ({setting}, culture {culture}): placed {', '.join(done) or 'nothing'}"
                + (f"; anims {', '.join(anims)}" if anims else "") + (f"; sounds {', '.join(snds)}" if snds else "")
                + (f". Skipped: {'; '.join(skipped[:5])}" if skipped else "") + (f". Looks like: {summary}" if summary else ""))

    # ------------------------------------------------------------------ V010: clean-up of dressing nobody will see again
    def cleanup(self, now=None, far_m=None, age_s=None) -> list:
        """Removes compositions more than `far_m` from every player and older than `age_s` (keeps the object cap free
        for the places the players are going to)."""
        now = now or time.time()
        far_m = float(far_m or self.a.get("cleanup_far_m", 1500))
        age_s = float(age_s or self.a.get("cleanup_age_s", 1200))
        pls = [p["pos"][:2] for p in self.ctx["state"].players() if p.get("pos")]
        if not pls:
            return []
        with self._lock:
            old = [p for p in self.placed if now - p.get("t", now) > age_s and min(math.dist(p["pos"], q) for q in pls) > far_m]
        removed = []
        for p in old:
            r = self.ctx["tools"].bridge.query(f'["{p["key"]}"] call AIZ10_fnc_deleteComposition', timeout=5)
            if isinstance(r, dict) and (r.get("ok") or r.get("code") == "NOT_FOUND"):
                with self._lock:
                    if p in self.placed:
                        self.placed.remove(p)
                removed.append(p["key"])
        if removed:
            self.log("game", f"ambience clean-up: removed {', '.join(removed)} (far from everyone)")
        return removed

    # ------------------------------------------------------------------ culture sounds at the right times (code, no model)
    def tick(self):
        if not self.scheduled:
            return
        st = self.ctx["state"].state or {}
        hour = st.get("daytime")
        if hour is None:
            return
        hour = float(hour)
        now = time.time()
        for s in list(self.scheduled):
            hours = PRAYER_HOURS if s["kind"] == "prayer_call" else BELL_HOURS
            due = next((h for h in hours if abs(hour - h) < 0.15), None)
            if due is None or s["last_hour"] == due or now - s["last_t"] < float(self.a.get("culture_min_gap_s", 1200)):
                continue
            pls = [p for p in self.ctx["state"].players() if p.get("pos")]
            if pls and min(math.dist(p["pos"][:2], s["pos"]) for p in pls) > 2500:
                continue                       # nobody close enough to hear it
            s["last_hour"], s["last_t"] = due, now
            out = self.ctx["tools"].run("sound", {"kind": s["kind"], "location": list(s["pos"])}, "ambience")
            self.log("game", f"{s['kind']} at {s['pos']} ({hour:.2f} h): {out[:80]}")
