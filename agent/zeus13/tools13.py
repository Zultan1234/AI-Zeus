"""V013 tools (a mixin placed BEFORE Tools12):
  * build_set: built on CLEAR ground (the mission moves it off houses / walls / ruins; V012 built the captive camp into a
    ruined house) and scattered props around it (single objects and small piles, not one heap)
  * scatter_props: the same for any spot (decoration)
  * town_life: how a town lives (none / low / normal / busy, calm / tense / fearful, police, market, parked cars)
  * promise check: radio / gm_say / tell_comms may only describe things that exist (no "two captives" with no captive)
  * god mode / operator: identical orders may repeat ("10 lightning bolts" - V012 refused 9 of them, then claimed 9 landed)
  * one story person = one entity: a second "Dimitris" is refused (use the one that exists)
  * hostages only through hostage_situation (also spawn_units / sets); a "mortar pit" / "roadblock" / "AA site" made of
    plain units is refused when the matching set isn't there (use build_set: V012's "mortar pit" was 2 riflemen)
  * spawn_units: side civilian works (as civilians) and takes names
  * lookup: vehicles show their real state (can move / can fire / crew alive / inside) - V012 said "no damage" for two
    disabled Ifrits
  * npc_say without a speaker from code voices is skipped (V012: the support medic's line came out as the hostage)
"""
from __future__ import annotations

import math
import re
import threading

from zeus5 import dsl

from zeus12 import sets as S
from zeus12.tools12 import LOC

HOSTAGE_WORDS = re.compile(r"\b(hostages?|captives?|prisoners?|kidnapped|abducted|held captive|tied up)\b", re.I)
SET_WORDS = [(re.compile(r"\bmortar\s*(pit|team|position|crew|site)?\b", re.I), "mortar_pit"),
             (re.compile(r"\b(road\s*block|check\s*point|vcp)\b", re.I), "checkpoint"),
             (re.compile(r"\b(aa|anti-?air)\s*(site|position|team|nest)\b", re.I), "aa_site"),
             (re.compile(r"\b(mg|machine\s*gun)\s*(nest|position|bunker)\b", re.I), "mg_nest")]
GUARD_WORDS = re.compile(r"\b(guard(s|ing)?|crew|manning|sentr(y|ies)|protect(s|ing)?|at the|by the|near the)\b", re.I)
VEH_KEY = re.compile(r"\b(V\d{1,5})\b")
SET_TEMPLATES = {"mortar_pit": ("mortar_pit",), "checkpoint": ("checkpoint", "roadblock"), "aa_site": ("aa_site",), "mg_nest": ("mg_nest", "sandbag_nest")}

LOG = [lambda *a: None]          # set by the app (cprint)

T13 = {
    "town_life": {"description": "How a TOWN lives (people only where the story says they are): level none (empty streets - evacuated / "
                                 "enemy held) | low | normal | busy; mood calm | tense | fearful (fearful = few people, shutters down, "
                                 "no market). Walkers, a market with sellers and buyers, a cafe, a beggar, a mechanic, workers, "
                                 "police by their car, parked civilian cars (locked or empty tank; a few can be taken), dogs / hens / "
                                 "goats, sounds at the right spots. Built only while players are near. Every town near the players "
                                 "lives at a low calm level by default - set the op's towns to fit the story.",
                  "input_schema": {"type": "object", "properties": {
                      "town": {"type": "string"}, "level": {"type": "string", "enum": ["none", "low", "normal", "busy"]},
                      "mood": {"type": "string", "enum": ["calm", "tense", "fearful"]}, "police": {"type": "boolean"},
                      "market": {"type": "boolean"}, "cars": {"type": "string", "enum": ["locked", "mixed", "open"]},
                      "reason": {"type": "string"}}, "required": ["town", "level"]}},
    "scatter_props": {"description": "DECORATION: scatter single objects and small piles around a spot so it does not look like one "
                                     "heap and nothing else (crates, barrels, tyres, sandbags, garbage, firewood...). Never inside "
                                     "buildings or on roads. theme military | camp | civil | farm | junk.",
                      "input_schema": {"type": "object", "properties": {
                          "near": LOC, "theme": {"type": "string", "enum": ["military", "camp", "civil", "farm", "junk"]},
                          "count": {"type": "integer"}, "radius": {"type": "number"}}, "required": ["near"]}},
}


def patch_schemas13(T):
    if "spawn_units" in T:
        p = T["spawn_units"]["input_schema"]["properties"]
        if "side" in p and "enum" in p["side"] and "civilian" not in p["side"]["enum"]:
            p["side"]["enum"] = p["side"]["enum"] + ["civilian"]
        p["names"] = {"type": "array", "items": {"type": "string"}, "description": "names for the people (unit 1 gets the first)"}
    if "build_set" in T:
        T["build_set"]["description"] += (" V013: always on clear ground (moved off houses / walls if needed) with props scattered "
                                          "around it; scatter=0 for none.")
        T["build_set"]["input_schema"]["properties"]["scatter"] = {"type": "integer", "description": "props scattered around (0-10, default by set)"}


class Tools13:
    _tl13 = threading.local()

    # ------------------------------------------------------------------ plumbing
    def _q(self, expr, spawn=False, timeout=None):
        extra = getattr(self._tl13, "set_extra", None)
        if extra is not None and "call AIZ12_fnc_buildSet" in expr:
            anchor, scatter = extra
            expr = re.sub(r"\]\s*call AIZ12_fnc_buildSet", f", {dsl.sqf_value(anchor)}, {dsl.sqf_value(scatter)}] call AIZ12_fnc_buildSet", expr, count=1)
            r = super()._q(expr, spawn=spawn, timeout=timeout)
            self._tl13.set_result = r
            return r
        return super()._q(expr, spawn=spawn, timeout=timeout)

    def run(self, name, args, agent_name="director") -> str:
        prev = getattr(self._tl13, "agent", None)
        self._tl13.agent = agent_name
        try:
            if name in ("radio", "gm_say", "tell_comms") and agent_name not in ("pilot", "twists", "operator", "shortcut", "designer"):
                pg = self.ctx.get("promises")
                text = args.get("note") if name == "tell_comms" else args.get("message")
                if pg is not None and isinstance(text, str) and not self.god(agent_name):
                    why = pg.check(text)
                    if why:
                        LOG[0]("warn", f"promise check ({agent_name}): {why[:140]}")
                        return why
            return super().run(name, args, agent_name)
        finally:
            self._tl13.agent = prev

    def _dup(self, name, args):
        who = getattr(self._tl13, "agent", None) or ""
        if who == "operator" or (who and self.god(who)):
            return None                                   # an operator order may repeat the same action on purpose
        return super()._dup(name, args)

    # ------------------------------------------------------------------ sets on clear ground, with scattered props
    def t_build_set(self, a, who):
        name = str(a.get("set", "")).lower()
        spec = S.sets().get(name) or {}
        anchor = spec.get("anchor", "open")
        sc = spec.get("scatter") or ["military", 4]
        n = a.get("scatter")
        n = int(sc[1]) if n is None else max(0, min(10, int(n)))
        if HOSTAGE_WORDS.search(" ".join(str((p or {}).get("role", "")) for p in a.get("people") or [])):
            return "REFUSED: hostages are made with hostage_situation (a real captive: tied, task, freed with hold-space) - not as set people"
        self._tl13.set_extra = (anchor, [sc[0], n] if n > 0 else [])
        self._tl13.set_result = None
        try:
            out = super().t_build_set(a, who)
        finally:
            r = getattr(self._tl13, "set_result", None)
            self._tl13.set_extra = None
            self._tl13.set_result = None
        if isinstance(r, dict) and r.get("ok"):
            notes = []
            if r.get("shifted", 0) >= 4:
                notes.append(f"moved {r['shifted']} m to clear ground (houses / walls in the way)")
            if r.get("dropped"):
                notes.append(f"left out (no room): {', '.join(map(str, r['dropped']))[:80]}")
            if r.get("scattered"):
                notes.append(f"{r['scattered']} props scattered around it")
            if notes:
                out += " [" + "; ".join(notes) + "]"
        elif isinstance(r, dict) and str(r.get("code", "")).startswith("NO_CLEAR_GROUND"):
            out = f"NO_SPOT: {r['code']}"
        return out

    def t_scatter_props(self, a, who):
        pos = self._pos_of(a["near"])
        rad = max(8.0, min(60.0, float(a.get("radius") or 30)))
        n = max(1, min(10, int(a.get("count") or 5)))
        theme = a.get("theme") or "military"
        r = self._q(f"[{dsl.sqf_value(list(pos[:2]))}, 3, {rad}, {dsl.sqf_str(theme)}, {n}, \"\", true] "
                    f"call AIZ13_fnc_scatter", timeout=15)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: scatter ({(r or {}).get('code') if isinstance(r, dict) else str(r)[:80]})"
        off = self.ctx.get("ambience")
        if off is not None and hasattr(off, "placed"):
            import time as _t
            with off._lock:
                off.placed.append({"template": f"scatter_{theme}", "pos": r["pos"], "key": r["key"], "area": str(a["near"]),
                                   "objects": r.get("placed", 0), "t": _t.time()})
        return f"scattered {r.get('placed')} {theme} props around {a['near']} (group {r['key']})"

    # ------------------------------------------------------------------ town life
    def t_town_life(self, a, who):
        life = self.ctx.get("life")
        if life is None:
            return "INVALID: town life is switched off (config life.enabled)"
        return life.set(a["town"], a.get("level", "normal"), a.get("mood", "calm"), a.get("police"), a.get("market"), a.get("cars"),
                        by=str(who))

    # ------------------------------------------------------------------ people
    def _named_twin(self, names) -> str | None:
        """A story person with this name already alive -> the refusal text."""
        reg = self.reg
        if reg is None:
            return None
        for nm in names or []:
            nm = str(nm).strip()
            if len(nm) < 3:
                continue
            try:
                with reg._lock:
                    row = reg.con.execute("SELECT c.key, c.role, e.state, e.x, e.y FROM characters c LEFT JOIN entities e ON e.key=c.key "
                                          "WHERE lower(c.name)=? AND coalesce(e.state,'alive') NOT IN ('dead','destroyed','deleted','gone') "
                                          "LIMIT 1", (nm.lower(),)).fetchone()
            except Exception:  # noqa: BLE001
                row = None
            if row:
                return (f"REFUSED: {nm} already exists ({row[0]}, {row[1] or 'story person'}, {row[2] or 'alive'}). One story person = one "
                        f"person in the game: use {row[0]} (puppet / teleport / brief_npc) instead of making a second {nm}.")
        return None

    def _set_near(self, set_name, pos, r=150) -> bool:
        off = self.ctx.get("ambience")
        tpls = SET_TEMPLATES.get(set_name, (set_name,))
        if off is not None and hasattr(off, "placed"):
            with off._lock:
                if any(p.get("template") in tpls and p.get("pos") and math.dist(p["pos"][:2], pos[:2]) <= r for p in off.placed):
                    return True
        return False

    def _set_guard(self, a, pos, tool) -> str | None:
        txt = f"{a.get('description', '')} {a.get('reason', '')}"
        for rx, set_name in SET_WORDS:
            if rx.search(txt) and pos is not None and not self._set_near(set_name, pos):
                if GUARD_WORDS.search(txt) and self._set_near(set_name, pos, 300):
                    return None
                return (f"REFUSED: a {set_name.replace('_', ' ')} made of plain units is just men standing there (V012: the 'mortar pit' "
                        f"was 2 riflemen). build_set {set_name} first (it has the {'mortar' if set_name == 'mortar_pit' else 'barriers / guns'} "
                        f"and its own crew), then {tool} only for extra guards.")
        return None

    def t_place_units(self, a, who):
        try:
            pos = self._loc(a["location"], a)
        except Exception:  # noqa: BLE001
            pos = None
        if not self.god(who) and who not in ("twists", "designer", "operator"):
            bad = self._set_guard(a, pos, "place_units")
            if bad:
                return bad
        twin = self._named_twin(self._names_for(a))
        if twin and not self.god(who):
            return twin
        return super().t_place_units(a, who)

    def t_spawn_units(self, a, who):
        txt = f"{a.get('what', '')} {a.get('description', '')} {a.get('reason', '')}"
        if HOSTAGE_WORDS.search(txt):
            return ("REFUSED: hostages must be made with hostage_situation (one call per hostage: tied, a task, call-outs, hold-space to "
                    "free, they board vehicles with the players). spawn_units makes soldiers.")
        names = [str(n).strip() for n in (a.get("names") or []) if str(n).strip()]
        twin = self._named_twin(names)
        if twin and not self.god(who):
            return twin
        if str(a.get("side") or "").lower() == "civilian":
            # V012: side civilian was invalid -> the man became an independent soldier "Angelos" who talked like one
            pa = {"composition": "civilians", "count": max(1, min(6, int(a.get("count") or 1))), "location": a["location"],
                  "posture": "wander", "description": a.get("description") or str(a.get("what", "")), "reason": a.get("reason", "")}
            if names:
                pa["names"] = names
            return self.t_place_units(pa, who)
        try:
            pos = self._loc(a["location"])
        except Exception:  # noqa: BLE001
            pos = None
        if not self.god(who) and who not in ("twists", "designer", "operator"):
            bad = self._set_guard(a, pos, "spawn_units")
            if bad:
                return bad
        out = super().t_spawn_units(a, who)
        m = re.search(r"\bgroup (P\d+)", str(out))
        if names and m:
            keys = self._q(f'(units ([{dsl.sqf_str(m.group(1))}] call AIZ10_fnc_grp)) apply {{ [_x, "N"] call AIZ5_fnc_key }}', timeout=6)
            done = []
            for k, nm in zip(keys if isinstance(keys, list) else [], names):
                r = self._q(f"[{dsl.sqf_str(k)}, {dsl.sqf_str(nm)}] call AIZ8_fnc_rename", timeout=5)
                if isinstance(r, dict) and r.get("ok"):
                    done.append(f"{k}={nm}")
                    if self.reg is not None:
                        try:
                            self.reg.add_character(k, nm, "story character", str(a.get("description") or "")[:160], "")
                        except Exception:  # noqa: BLE001
                            pass
            if done:
                out += f" - named {', '.join(done)}"
        return out

    def t_hostage_situation(self, a, who):
        twin = self._named_twin([a.get("name") or a.get("hostage_name") or ""])
        if twin and not self.god(who):
            return twin
        return super().t_hostage_situation(a, who)

    # ------------------------------------------------------------------ honest damage reports
    def t_lookup(self, a, who):
        out = super().t_lookup(a, who)
        keys = list(dict.fromkeys(VEH_KEY.findall(str(out))))[:4]
        if not keys:
            return out
        rows = self._q(f"[{dsl.sqf_value(keys)}] call AIZ13_fnc_vehState", timeout=6)
        if not isinstance(rows, list):
            return out
        lines = []
        for row in rows:
            try:
                k, nm, alive, mv, fire, dmg, crew_alive, crew_in, fuel, wheel, dist = row
            except (TypeError, ValueError):
                continue
            if not nm:
                continue
            if not alive:
                st = "DESTROYED"
            else:
                bits = ["can drive" if mv else "CAN'T MOVE (disabled)", "weapons work" if fire else "WEAPONS OUT"]
                if wheel:
                    bits.append("wheels / tracks shot")
                bits.append(f"{dmg}% damage")
                bits.append(f"{crew_in} inside" + (f" ({crew_alive} alive)" if crew_in else " - crew got out or is gone"))
                st = ", ".join(bits)
            lines.append(f"  {k} {nm}: {st}")
        return out + ("\nVEHICLE STATE (live, from the game):\n" + "\n".join(lines) if lines else "")

    # ------------------------------------------------------------------ voices
    def t_npc_say(self, a, who):
        if who == "pilot" and not a.get("npc"):
            return "skipped: a code voice line without its speaker"
        return super().t_npc_say(a, who)
