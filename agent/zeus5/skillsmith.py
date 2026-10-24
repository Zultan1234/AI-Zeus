"""SkillSmith - creates NEW skills on demand, and only atomic, general ones.

A skill is ONE capability with ALL situation-specific values as parameters:
    good:  send_force_to_position(target_pos, approach_bearing, side, template, groups, ...)
    bad:   announce_objective_and_spawn_civilians       (compound -> two separate skills)
    bad:   announce_telos_objective                     (specific -> talk_in_chat(message=...))

Pipeline (cheap first, the model only when needed):
  1. request checks (no LLM): name shape, no "_and_" compounds, built-in tool already
     covers it, an existing library skill already covers it  -> answer immediately
  2. ONE coder call (plain-JSON reply) writes the Skill DSL program
  3. validation: DSL validator (types, enums, bounded loops, unit budget), atomicity
     (one capability family), generality (no hard-coded positions/text/ids),
     SQF translation + identifier whitelist, isolated logic test in the simulator
  4. up to N repair calls with the concrete errors, then save as validated_offline.
The first successful run in Arma promotes it to verified_arma.
"""
from __future__ import annotations

import copy
import json
import re
import time

from . import dsl, sqfcheck
from .library import SkillLibrary
from .primitives import INF_TEMPLATES, PRIMITIVE_API_VERSION, PRIMITIVES, api_doc_for_prompt
from .sim import SimWorld

# Primitive -> capability family. A skill may use primitives from ONE family only.
FAMILY = {
    "find_spawn_position": "forces", "spawn_group": "forces", "spawn_vehicle": "forces",
    "add_waypoint": "forces", "set_behaviour": "forces", "withdraw_group": "forces", "zeus_register": "forces",
    "set_objective": "objectives",
    "send_message": "communication",
}
# Families (or ideas) that built-in tools already cover - creating a skill for them is refused.
BUILTIN_COVERAGE = [
    # V009 default library (checked first; matched on the skill NAME only - V008 matched the purpose text and sent
    # pylons to change_arsenal, curator to attach_object and the clock to radio)
    (r"\b(pylon|pylons|hardpoint|hardpoints|loadout pylons)\b", "set_pylons", "set_pylons(vehicle, loadout)"),
    (r"\b(time|clock|night|daytime|date|weather|rain|fog|overcast)\b", "set_environment",
     "set_environment(hour, minute, overcast, rain, fog)"),
    (r"\b(stamina|fatigue|heal|revive|respawn|curator|zeus)\b", "player_state", "player_state(player, action)"),
    (r"\b(arsenal|supply box|ammo box|crate)\b", "arsenal_box", "arsenal_box(location, kind)"),
    (r"\b(hostage|hostages|captive|prisoner)\b", "hostage_situation", "hostage_situation(building, hostage, name, guards)"),
    (r"\b(intel|documents|laptop)\b", "place_intel", "place_intel(location, item, text, reveals)"),
    (r"\b(barracks|garrison building)\b", "garrison_building / find_building", "garrison_building(building, side, what, count)"),
    (r"\b(ambience|ambient|decor|decorate|decoration|props|tyres|tires|checkpoint|roadblock)\b",
     "ambience / place_composition", "ambience(area, intent, level) or place_composition(template, at)"),
    (r"\b(sound|sounds|music|song|alarm|siren|prayer|bells)\b", "sound", "sound(kind, location)"),
    (r"\b(animation|animations|sit|sitting|idle)\b", "ambient_anim", "ambient_anim(target, style)"),
    (r"\b(board|embark|get in)\b", "civilian_order", "civilian_order(npc, order, vehicle, player)"),
    (r"\b(interaction|interact|hold action)\b", "hold_action", "hold_action(target, title, kind)"),
    (r"\b(chat|talk|say|message|announce|radio|brief|inform|tell|notify|hint|broadcast|narrate)\b", "radio / gm_say / npc_say",
     "radio(message), gm_say(message, display), npc_say(npc, message)"),
    (r"\b(civilian|civilians|person|people|garrison|place units|station|occupy|populate)\b", "place_units",
     "place_units(side, composition, location, posture)"),
    (r"\b(transport|extract|extraction|pickup|pick up|airlift|ferry|taxi)\b", "transport",
     "transport(passengers, pickup, dropoff, vehicle)"),
    (r"\b(attach|tow|load cargo)\b", "attach_object", "attach_object(player, object, vehicle)"),
    (r"\b(arsenal|loadout|equipment|weapon swap)\b", "change_arsenal", "change_arsenal(target, role, ...)"),
    (r"\b(ambush|overwatch|flank|artillery|smoke|flare|cleanup|pull back|set skill)\b", "zeus_action",
     "zeus_action(action=...)"),
]
TEXTLIKE_ARGS = {"text", "name", "objective_id", "sender"}
POSITION_ARGS = {"position", "center"}
NAME_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+){0,5}$")
PARAM_TYPES = {"number", "integer", "string", "bool", "position", "side", "list"}

CODER_SYS = """You write ONE skill for an Arma 3 AI game master in a restricted JSON language (Skill DSL).
The skill must be ATOMIC (one capability) and GENERAL (every situation-specific value comes from
a parameter: positions, texts, names, ids, sides, counts). Do not hard-code places, messages or ids.
Only call the primitives listed. Keep it short and bounded. Reply with ONE JSON object:
{"implementation": {"dsl_version":"1","steps":[...]}, "verification": [...], "notes": "..."}
verification: technical checks, objects with "check" in groups_spawned{min,max}, units_spawned{min,max},
vehicles_spawned{min,max}, waypoints_assigned{min_per_group}, spawn_hidden, spawn_min_player_distance{value},
objective_updated, output_present{key}. Values may be "input.<name>".
Expression values are JSON strings: "'SAD'" is an SQF string literal, "60" a number, "input.side" a parameter.
Valid JSON only - no comments, no trailing commas.
Never call send_message (messaging is not part of skills). Every skill must call at least one primitive."""

DSL_REFERENCE = """SKILL DSL v1
{"dsl_version":"1","steps":[ statements ]}
 {"op":"let","var":"name","expr":"<expr>"}
 {"op":"call","id":"step_id","primitive":"<primitive>","args":{"arg":"<expr>",...},"out":"var"}   (step ids unique)
 {"op":"if","cond":"<expr>","then":[...],"else":[...]}
 {"op":"repeat","var":"i","count":"<expr>","max":<1..6>,"body":[...]}
 {"op":"for_each","var":"x","list":"<expr>","max":<1..6>,"body":[...]}
 {"op":"append","var":"list_var","expr":"<expr>"}
 {"op":"assert","cond":"<expr>","code":"UPPER_CODE","message":"..."}
 {"op":"output","key":"name","expr":"<expr>"}
expressions: numbers, 'strings', true/false, [a,b], input.<param>, <var>, <var>.<field>,
 + - * / %, == != < <= > >=, and or not, offset(pos,dist,bearing) distance(a,b) bearing(a,b)
 players_center() min max clamp round floor abs norm_bearing len(list) item(list,i) str(x)
Variables are block scoped. A failing primitive aborts the skill; completed steps are cached, so a
re-run never repeats a finished identical step."""


# =====================================================================
# request checks (no model call)
# =====================================================================
def check_request(req: dict, library: SkillLibrary) -> dict | None:
    """Returns a refusal dict, or None if a new skill may be generated."""
    name = str(req.get("name", "")).strip().lower()
    purpose = str(req.get("purpose", ""))
    params = req.get("parameters") or []
    if not NAME_RE.match(name):
        return {"ok": False, "reason": "BAD_NAME", "message": "name must be short snake_case, e.g. send_force_to_position"}
    if "_and_" in name or re.search(r"\band then\b|\bthen also\b", purpose.lower()):
        return {"ok": False, "reason": "COMPOUND",
                "message": "skills must be atomic: split this into separate skills (or existing tools) and call them one after another in the same turn"}
    if any(ch.isdigit() for ch in name):
        return {"ok": False, "reason": "NOT_GENERAL", "message": "name must not contain numbers/specific values - make them parameters"}
    if not params:
        return {"ok": False, "reason": "NOT_GENERAL", "message": "a general skill needs parameters for its situation-specific values"}
    for p in params:
        if not NAME_RE.match(str(p.get("name", ""))) or p.get("type") not in PARAM_TYPES:
            return {"ok": False, "reason": "BAD_PARAMETER",
                    "message": f"parameter {p} needs a snake_case name and a type in {sorted(PARAM_TYPES)}"}
    text = name.replace("_", " ").lower()                 # V009: the NAME decides (purpose text caused false matches)
    for pat, tool, sig in BUILTIN_COVERAGE:
        if re.search(pat, text):
            return {"ok": False, "reason": "BUILTIN_EXISTS", "use": tool,
                    "message": f"already covered by the built-in tool {sig}; call it directly (several tools may be called in one turn)"}
    spec_like = {"name": name, "purpose": purpose, "required_capabilities": [],
                 "inputs": [{"name": p["name"], "description": p.get("description", "")} for p in params]}
    for c in library.retrieve(spec_like, k=1, min_score=0.0):
        if c["lexical"] >= 0.55:
            s = c["skill"]
            return {"ok": False, "reason": "SKILL_EXISTS", "use": s["skill_id"],
                    "message": f"existing skill covers this: {signature(s)} - call use_skill"}
    return None


def signature(rec: dict) -> str:
    ps = []
    for i in rec["contract"].get("inputs", []):
        s = f"{i['name']}:{i['type']}"
        if i.get("enum"):
            s += "{" + "|".join(map(str, i["enum"])) + "}"
        if "default" in i:
            s += f"={json.dumps(i['default'])}"
        ps.append(s)
    return f"{rec['skill_id']}({', '.join(ps)})"


def catalog_text(library: SkillLibrary) -> str:
    rows = []
    for s in sorted(library.all_latest(), key=lambda r: r["skill_id"]):
        tag = {"verified_arma": "verified", "validated_offline": "new"}.get(s["lifecycle"], s["lifecycle"])
        rows.append(f"- {signature(s)} [{tag}] : {s['description']}")
    return "\n".join(rows) or "(no library skills yet)"


# =====================================================================
# validation of generated code
# =====================================================================
def _calls(impl):
    out = []

    def walk(b):
        for st in b or []:
            if isinstance(st, dict):
                if st.get("op") == "call":
                    out.append(st)
                for k in ("then", "else", "body"):
                    walk(st.get(k))
    walk(impl.get("steps", []))
    return out


def atomicity_and_generality(impl: dict) -> list[str]:
    issues = []
    calls = _calls(impl)
    fams = {FAMILY.get(c.get("primitive"), "?") for c in calls}
    if len(fams) > 1:
        issues.append(f"COMPOUND: uses capability families {sorted(fams)} - a skill may only use ONE "
                      f"(forces | objectives); split it")
    if "communication" in fams:
        issues.append("send_message is not allowed in skills: messaging is the built-in talk_in_chat tool")
    for c in calls:
        for arg, val in (c.get("args") or {}).items():
            v = str(val).strip()
            if arg in TEXTLIKE_ARGS and v.startswith("'"):
                issues.append(f"NOT_GENERAL: {c.get('id')}.{arg} is hard-coded ({v}); take it from a parameter")
            if arg in POSITION_ARGS and re.fullmatch(r"\[\s*-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?(\s*,\s*-?\d+(\.\d+)?)?\s*\]", v):
                issues.append(f"NOT_GENERAL: {c.get('id')}.{arg} is a hard-coded position; take it from a parameter")
    if not calls:
        issues.append("the skill calls no primitive")
    return issues


def validate(impl: dict, inputs: dict, enums: dict, limits: dict) -> tuple[list[str], dict]:
    v = dsl.validate_program(impl, inputs, max_units=limits.get("max_units", 16),
                             max_vehicles=limits.get("max_vehicles", 2), input_enums=enums)
    if not v.ok:
        return [f"{i.category}: {i.path}: {i.message}" for i in v.issues], v.stats
    issues = atomicity_and_generality(impl)
    if issues:
        return issues, v.stats
    body = dsl.translate(impl, inputs)
    chk = sqfcheck.check_body(body)
    if not chk["ok"]:
        return [f"SYNTAX: {m}" for m in chk["lexical"] + chk["identifiers"] + chk["sqflint_errors"]], v.stats
    return [], {**v.stats, "sqf_body": body}


def logic_test(impl: dict, inputs: dict, args: dict, players: list) -> list[str]:
    """Run once in the toy simulator (no terrain knowledge) + idempotent re-submit check."""
    from .verify_lite import verify_summary
    w = SimWorld(seed=13, players=[{"uid": "p", "name": p.get("name", "p"), "pos": [p["pos"][0], p["pos"][1], 0.0],
                                    "alive": True, "side": "WEST", "damage": 0.0} for p in players] or None)
    w.sea_x = -1.0
    end = w.run_action("T1", "candidate", 0, impl, args)
    if end is None or end.get("status") != "done":
        e = (end or {}).get("error") or []
        return [f"LOGIC_TEST {e[0] if e else '?'}/{e[1] if len(e) > 1 else '?'}: {e[2] if len(e) > 2 else ''} (step {e[3] if len(e) > 3 else ''})"]
    again = w.run_action("T1", "candidate", 0, impl, args)
    if not again or again.get("event") != "reject":
        return ["LOGIC_TEST: re-submitting the same action was not idempotent"]
    return verify_summary(end, impl)


class SkillSmith:
    def __init__(self, library: SkillLibrary, llm_json, cfg: dict, log=print, trace=None):
        """llm_json(system, user_payload, max_tokens) -> dict  (plain-JSON reply)."""
        self.lib, self.llm_json, self.cfg, self.log, self.trace = library, llm_json, cfg, log, trace

    def _limits(self):
        return {"max_units": self.cfg.get("max_units_per_action", 16), "max_vehicles": 2}

    def create(self, req: dict, players: list, resolve) -> dict:
        refusal = check_request(req, self.lib)
        if refusal:
            self.log("skill", f"create_skill '{req.get('name')}' refused: {refusal['reason']}")
            return refusal
        params = [dict(p) for p in req["parameters"]]
        inputs = {p["name"]: p["type"] for p in params}
        enums = {p["name"]: p["enum"] for p in params if p.get("enum")}
        example = req.get("example_args") or {}
        try:
            args = fill_and_check_params(params, example, resolve)
        except ValueError as e:
            return {"ok": False, "reason": "BAD_EXAMPLE_ARGS", "message": f"example_args invalid: {e}"}
        payload = {"skill_name": req["name"], "purpose": req.get("purpose", ""),
                   "parameters": params, "example_args": args,
                   "primitive_api": api_doc_for_prompt(), "dsl_reference": DSL_REFERENCE,
                   "templates": list(INF_TEMPLATES)}
        diags, prev, history = [], None, []
        attempts = 1 + int(self.cfg.get("skill_repair_attempts", 2))
        for n in range(1, attempts + 1):
            p = payload if not diags else {**payload, "previous_attempt": prev, "errors_to_fix": diags}
            try:
                out = self.llm_json(CODER_SYS, p, int(self.cfg.get("coder_max_tokens", 6000)))
                impl = out.get("implementation") if isinstance(out, dict) else None
                if not isinstance(impl, dict):
                    raise ValueError("reply has no 'implementation' object")
            except Exception as e:
                diags, prev = [f"OUTPUT: {e}"], None
                history.append({"attempt": n, "errors": diags})
                self.log("skill", f"coder attempt {n}/{attempts}: {diags[0][:160]}")
                continue
            issues, stats = validate(impl, inputs, enums, self._limits())
            if not issues:
                issues = logic_test(impl, inputs, args, players)
            history.append({"attempt": n, "errors": issues})
            if self.trace:
                self.trace({"stage": "skill_attempt", "skill": req["name"], "attempt": n, "impl": impl, "errors": issues})
            if not issues:
                rec = self._save(req, params, impl, out.get("verification", []), stats, history)
                self.log("skill", f"created {signature(rec)} after {n} attempt(s)")
                return {"ok": True, "skill": rec["skill_id"], "version": rec["version"], "signature": signature(rec),
                        "message": f"skill ready: call use_skill('{rec['skill_id']}', params)", "attempts": n}
            self.log("skill", f"coder attempt {n}/{attempts} rejected: {issues[0][:160]}")
            diags, prev = issues[:8], impl
        return {"ok": False, "reason": "GENERATION_FAILED", "message": f"no valid skill after {attempts} attempts; "
                f"last errors: {diags[:3]}. Use existing tools instead.", "history": history}

    def repair(self, rec: dict, diagnostics: list, args: dict, players: list) -> dict | None:
        """One repair call after an engine failure; returns the new record or None."""
        params = rec["contract"]["inputs"]
        inputs = {p["name"]: p["type"] for p in params}
        enums = {p["name"]: p["enum"] for p in params if p.get("enum")}
        payload = {"skill_name": rec["skill_id"], "purpose": rec["description"], "parameters": params,
                   "example_args": args, "previous_attempt": rec["implementation"], "errors_to_fix": diagnostics,
                   "note": "This failed while running in Arma. Fix only what the errors show; keep unchanged step ids.",
                   "primitive_api": api_doc_for_prompt(), "dsl_reference": DSL_REFERENCE}
        try:
            out = self.llm_json(CODER_SYS, payload, int(self.cfg.get("coder_max_tokens", 6000)))
            impl = out["implementation"]
        except Exception as e:
            self.log("skill", f"repair call failed: {e}")
            return None
        issues, stats = validate(impl, inputs, enums, self._limits())
        if not issues:
            issues = logic_test(impl, inputs, args, players)
        if issues:
            self.log("skill", f"repair rejected: {issues[0][:160]}")
            return None
        req = {"name": rec["skill_id"], "purpose": rec["description"]}
        new = self._save(req, params, impl, out.get("verification", []), stats,
                         [{"repair_of": rec["version"], "diagnostics": diagnostics}], parent=rec)
        self.log("skill", f"repaired {rec['skill_id']} -> v{new['version']}")
        return new

    def _save(self, req, params, impl, verification, stats, history, parent=None) -> dict:
        sid = req["name"].lower()
        caps = sorted({c for st in _calls(impl) for c in PRIMITIVES.get(st["primitive"], {}).get("capabilities", [])})
        fam = sorted({FAMILY.get(st["primitive"], "?") for st in _calls(impl)})
        contract = {"purpose": req.get("purpose", ""), "inputs": copy.deepcopy(params), "capabilities": caps,
                    "family": fam[0] if fam else "?", "enforced_constraints": [], "postconditions": [],
                    "verification": verification or [], "worst_case": {"units": stats.get("max_unit_cost", 0),
                                                                       "vehicles": stats.get("max_vehicles", 0)}}
        rec = {"skill_id": sid, "version": self.lib.next_version(sid), "name": sid, "lifecycle": "validated_offline",
               "description": req.get("purpose", ""), "contract": contract, "implementation": impl,
               "sqf_body": stats.get("sqf_body", ""), "primitive_api_version": PRIMITIVE_API_VERSION,
               "dependencies": stats.get("primitives", []), "compatibility": {"maps": "any", "mods": "none"},
               "validation_evidence": [{"kind": "offline_validation", "ts": time.time(), "history": history}],
               "parent_version": (parent or {}).get("version"), "origin": "repair" if parent else "create_skill"}
        return self.lib.save_skill(rec)


# =====================================================================
# parameters
# =====================================================================
def fill_and_check_params(params: list, given: dict, resolve) -> dict:
    """Type-check skill arguments, fill defaults, resolve position references. Raises ValueError."""
    given = dict(given or {})
    names = {p["name"] for p in params}
    unknown = set(given) - names
    if unknown:
        raise ValueError(f"unknown parameter(s) {sorted(unknown)}; expected {sorted(names)}")
    out = {}
    for p in params:
        n, t = p["name"], p["type"]
        if n not in given:
            if "default" in p:
                out[n] = p["default"]
                continue
            raise ValueError(f"missing parameter '{n}' ({t})")
        v = given[n]
        if t == "position":
            v = resolve(v)
            if v is None:
                raise ValueError(f"'{n}': could not resolve position {given[n]!r} "
                                 f"(use [x,y], 'players', 'player:<name>', 'place:<town>' or 'grid:<6 digits>')")
        elif t in ("number", "integer"):
            try:
                v = float(v)
                v = int(round(v)) if t == "integer" else v
            except (TypeError, ValueError):
                raise ValueError(f"'{n}' must be a number, got {v!r}")
        elif t == "bool":
            if isinstance(v, str):
                v = v.strip().lower() in ("true", "1", "yes")
            v = bool(v)
        elif t in ("string", "side"):
            v = str(v).lower() if t == "side" else str(v)
        elif t == "list" and not isinstance(v, list):
            v = [v]
        if p.get("enum") and v not in p["enum"]:
            raise ValueError(f"'{n}' must be one of {p['enum']}, got {v!r}")
        if "min" in p and isinstance(v, (int, float)) and v < p["min"] or "max" in p and isinstance(v, (int, float)) and v > p["max"]:
            raise ValueError(f"'{n}' must be within {p.get('min')}..{p.get('max')}, got {v}")
        out[n] = v
    return out
