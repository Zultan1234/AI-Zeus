"""Primitive API contracts - the single source of truth.

Every generated skill may only call the primitives listed here. The SQF
implementations live in the mission (aizeus3_primitives.sqf); the offline
simulator (sim.py) implements the same contracts in Python.

Each contract declares typed arguments (in SQF positional order), outputs,
preconditions, locality, failure codes and side effects. `docs/primitives.md`
is generated from this file (python zeus_v3.py --docs).
"""
from __future__ import annotations

PRIMITIVE_API_VERSION = "3.0.0"

INF_TEMPLATES = {"inf_fireteam": 4, "inf_squad": 8, "inf_at_team": 4}
VEH_TEMPLATES = {"mrap_hmg": 3, "truck_transport": 2}
SIDES = ["east", "west", "independent"]
WP_TYPES = ["MOVE", "SAD", "GUARD", "HOLD", "SENTRY"]
BEHAVIOURS = ["CARELESS", "SAFE", "AWARE", "COMBAT", "STEALTH"]
COMBAT_MODES = ["BLUE", "GREEN", "WHITE", "YELLOW", "RED"]
SPEEDS = ["LIMITED", "NORMAL", "FULL"]
OBJ_STATES = ["neutral", "enemy", "contested", "captured", "lost"]

# Capability vocabulary used by skill specs, contracts and the matcher.
CAPABILITIES = {
    "find_hidden_spawn_position": "pick a land position at a distance/bearing band that no player can see",
    "spawn_infantry_group": "create an AI infantry group from a permitted template",
    "spawn_vehicle": "create a crewed vehicle from a permitted template",
    "assign_waypoints": "give a group movement / attack orders",
    "set_group_behaviour": "change behaviour, combat mode and speed of a group",
    "withdraw_group": "pull a group back to a fallback position",
    "manage_objectives": "create or update objectives and their map markers/tasks",
    "send_message": "send a text message to all players",
    "zeus_register": "make created entities editable by Zeus curators",
}

# Structured constraint vocabulary (spec constraints are matched by type).
CONSTRAINT_TYPES = {
    "min_player_distance": "value = metres; every spawn must be at least this far from every player",
    "not_visible_to_players": "no spawn point may be visible to any player at spawn time",
    "max_units": "value = max units created by the action",
    "max_vehicles": "value = max vehicles created by the action",
    "approach_bearing": "value = bearing (deg) the force must come FROM relative to the target; tolerance = +/- deg",
    "spawn_distance_from_target": "min/max = metres between spawn point and target",
    "side": "value = side of created forces",
    "no_vehicles": "action must not create vehicles",
}

POSTCONDITION_TYPES = {
    "groups_spawned": "min/max groups created by the action",
    "units_spawned": "min/max units created by the action",
    "waypoints_assigned": "min_per_group = waypoints added to every created group",
    "spawn_hidden": "visibleToAtSpawn == 0 for every spawn",
    "spawn_min_player_distance": "value = nearest player distance at spawn >= value",
    "groups_move_toward": "created groups reduce distance to target during the observation window (mission outcome)",
    "arrive_near": "radius/within_s: created groups get within radius of target (mission outcome)",
    "message_sent": "a message was sent to players",
    "objective_updated": "an objective was created/updated",
}
# postconditions that can be checked right after execution (technical loop)
TECHNICAL_POSTCONDITIONS = {"groups_spawned", "units_spawned", "waypoints_assigned", "spawn_hidden",
                            "spawn_min_player_distance", "message_sent", "objective_updated"}


def _a(name, type_, required=True, default=None, **kw):
    d = {"name": name, "type": type_, "required": required}
    if default is not None:
        d["default"] = default
    d.update(kw)
    return d


PRIMITIVES: dict[str, dict] = {
    "find_spawn_position": {
        "sqf": "AIZ3_fnc_pFindSpawnPos",
        "kind": "step",
        "capabilities": ["find_hidden_spawn_position"],
        "args": [
            _a("center", "position"),
            _a("min_distance", "number", min=0, max=4900),
            _a("max_distance", "number", min=50, max=5000),
            _a("bearing", "number", False, -1, min=-1, max=360, doc="-1 = any direction"),
            _a("arc", "number", False, 90, min=1, max=360),
            _a("min_player_distance", "number", False, 300, min=50, max=3000),
            _a("require_hidden", "bool", False, True),
            _a("prefer_road", "bool", False, False),
        ],
        "outputs": {"position": "position", "nearestPlayerDist": "number", "visibleTo": "number",
                    "distanceFromCenter": "number", "bearingFromCenter": "number", "tries": "number"},
        "preconditions": ["max_distance > min_distance", "at least one candidate on land, flat, far enough and hidden"],
        "locality": "server; read-only engine queries (surfaceIsWater, isFlatEmpty, terrainIntersectASL, checkVisibility)",
        "failures": [("PRECONDITION", "NO_VALID_POSITION", "80 samples all rejected (rejection counts returned)"),
                     ("PRECONDITION", "BAD_DISTANCE_RANGE", "invalid distance band")],
        "side_effects": "none (result cached in the action ledger so a retry reuses the same point)",
        "unit_cost": 0,
    },
    "spawn_group": {
        "sqf": "AIZ3_fnc_pSpawnGroup",
        "kind": "step",
        "capabilities": ["spawn_infantry_group"],
        "args": [
            _a("template", "string", enum=list(INF_TEMPLATES)),
            _a("side", "side", enum=SIDES),
            _a("position", "position"),
            _a("min_player_distance", "number", False, 300, min=50, max=3000),
            _a("require_hidden", "bool", False, True),
            _a("max_action_units", "number", False, 16, min=1, max=16, doc="fail if the action would exceed this many units"),
        ],
        "outputs": {"group": "group_ref", "count": "number", "side": "string", "position": "position",
                    "nearestPlayerDistAtSpawn": "number", "visibleToAtSpawn": "number"},
        "preconditions": ["position on land", "nearest player >= min_player_distance (re-checked at execution)",
                          "not visible to any player if require_hidden (re-checked at execution)",
                          "per-action and global unit budgets not exceeded", "template classes loaded (isClass)"],
        "locality": "server; createGroup/createUnit are global-effect; the group is server-local",
        "failures": [("INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", ""), ("INVALID_ARGUMENT", "BAD_SIDE", ""),
                     ("MISSING_CAPABILITY", "TEMPLATE_UNAVAILABLE", "classes not loaded"),
                     ("PRECONDITION", "SPAWN_IN_WATER", ""), ("PRECONDITION", "TOO_CLOSE_TO_PLAYERS", ""),
                     ("PRECONDITION", "VISIBLE_TO_PLAYERS", ""), ("PRECONDITION", "ACTION_UNIT_LIMIT", ""),
                     ("PRECONDITION", "GLOBAL_UNIT_LIMIT", ""), ("RUNTIME", "GROUP_LIMIT", ""),
                     ("RUNTIME", "NO_UNITS_CREATED", "")],
        "side_effects": "creates 1 group + N units owned by the action (ledger records the group BEFORE units are created)",
        "unit_cost": "template",
    },
    "spawn_vehicle": {
        "sqf": "AIZ3_fnc_pSpawnVehicle",
        "kind": "step",
        "capabilities": ["spawn_vehicle"],
        "args": [
            _a("template", "string", enum=list(VEH_TEMPLATES)),
            _a("side", "side", enum=SIDES),
            _a("position", "position"),
            _a("min_player_distance", "number", False, 400, min=50, max=3000),
            _a("require_hidden", "bool", False, True),
            _a("max_action_units", "number", False, 16, min=1, max=16),
        ],
        "outputs": {"vehicle": "string", "group": "group_ref", "crew": "number", "class": "string",
                    "position": "position", "nearestPlayerDistAtSpawn": "number", "visibleToAtSpawn": "number"},
        "preconditions": ["as spawn_group", "per-action vehicle limit"],
        "locality": "server; BIS_fnc_spawnVehicle; crew group is server-local",
        "failures": [("INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", ""), ("MISSING_CAPABILITY", "TEMPLATE_UNAVAILABLE", ""),
                     ("PRECONDITION", "ACTION_VEHICLE_LIMIT", ""), ("PRECONDITION", "TOO_CLOSE_TO_PLAYERS", ""),
                     ("PRECONDITION", "VISIBLE_TO_PLAYERS", ""), ("RUNTIME", "VEHICLE_NOT_CREATED", "")],
        "side_effects": "creates 1 vehicle + crew group owned by the action",
        "unit_cost": "template",
    },
    "add_waypoint": {
        "sqf": "AIZ3_fnc_pAddWaypoint",
        "kind": "step",
        "capabilities": ["assign_waypoints"],
        "args": [
            _a("group", "group_ref"),
            _a("position", "position"),
            _a("type", "string", False, "MOVE", enum=WP_TYPES),
            _a("behaviour", "string", False, "AWARE", enum=BEHAVIOURS),
            _a("combat_mode", "string", False, "YELLOW", enum=COMBAT_MODES),
            _a("speed", "string", False, "NORMAL", enum=SPEEDS),
            _a("completion_radius", "number", False, 30, min=5, max=500),
        ],
        "outputs": {"group": "group_ref", "index": "number", "target": "position"},
        "preconditions": ["group exists, has alive units and is server-local", "target position on land"],
        "locality": "server (group must be local to the server)",
        "failures": [("INVALID_ARGUMENT", "UNKNOWN_GROUP", ""), ("LOCALITY_BRIDGE", "NOT_SERVER_LOCAL", ""),
                     ("PRECONDITION", "GROUP_DEAD", ""), ("PRECONDITION", "TARGET_IN_WATER", ""),
                     ("INVALID_ARGUMENT", "BAD_WAYPOINT_TYPE", ""), ("RUNTIME", "WAYPOINT_NOT_ADDED", "")],
        "side_effects": "appends one waypoint to the group",
        "unit_cost": 0,
    },
    "set_behaviour": {
        "sqf": "AIZ3_fnc_pSetBehaviour",
        "kind": "step",
        "capabilities": ["set_group_behaviour"],
        "args": [
            _a("group", "group_ref"),
            _a("behaviour", "string", False, "AWARE", enum=BEHAVIOURS),
            _a("combat_mode", "string", False, "YELLOW", enum=COMBAT_MODES),
            _a("speed", "string", False, "NORMAL", enum=SPEEDS),
        ],
        "outputs": {"group": "group_ref"},
        "preconditions": ["group exists, alive, server-local"],
        "locality": "server",
        "failures": [("INVALID_ARGUMENT", "UNKNOWN_GROUP", ""), ("LOCALITY_BRIDGE", "NOT_SERVER_LOCAL", "")],
        "side_effects": "changes group behaviour/combat mode/speed",
        "unit_cost": 0,
    },
    "withdraw_group": {
        "sqf": "AIZ3_fnc_pWithdrawGroup",
        "kind": "step",
        "capabilities": ["withdraw_group"],
        "args": [_a("group", "group_ref"), _a("position", "position")],
        "outputs": {"group": "group_ref", "target": "position"},
        "preconditions": ["group exists, alive, server-local", "fallback position on land"],
        "locality": "server",
        "failures": [("INVALID_ARGUMENT", "UNKNOWN_GROUP", ""), ("PRECONDITION", "TARGET_IN_WATER", "")],
        "side_effects": "deletes the group's remaining waypoints and adds one MOVE",
        "unit_cost": 0,
    },
    "set_objective": {
        "sqf": "AIZ3_fnc_pSetObjective",
        "kind": "step",
        "capabilities": ["manage_objectives"],
        "args": [
            _a("objective_id", "string"),
            _a("name", "string"),
            _a("position", "position"),
            _a("radius", "number", False, 250, min=50, max=1500),
            _a("state", "string", False, "enemy", enum=OBJ_STATES),
            _a("create_task", "bool", False, False),
        ],
        "outputs": {"objective": "string", "marker": "string", "state": "string"},
        "preconditions": ["valid state"],
        "locality": "server; markers created on the server are global; BIS_fnc_taskCreate is global/JIP",
        "failures": [("INVALID_ARGUMENT", "BAD_OBJECTIVE_STATE", "")],
        "side_effects": "creates/updates objective + 2 markers (+ task); emits objective_state event on change",
        "unit_cost": 0,
    },
    "send_message": {
        "sqf": "AIZ3_fnc_pMessage",
        "kind": "step",
        "capabilities": ["send_message"],
        "args": [_a("sender", "string", False, "HQ"), _a("text", "string")],
        "outputs": {},
        "preconditions": ["1..300 characters"],
        "locality": "server -> remoteExec systemChat to all machines",
        "failures": [("INVALID_ARGUMENT", "BAD_TEXT", "")],
        "side_effects": "chat line on every client (cached: never re-sent on retry)",
        "unit_cost": 0,
    },
    "zeus_register": {
        "sqf": "AIZ3_fnc_pZeusRegister",
        "kind": "step",
        "capabilities": ["zeus_register"],
        "args": [],
        "outputs": {"registered": "number", "curators": "number"},
        "preconditions": [],
        "locality": "server (addCuratorEditableObjects must run on the server)",
        "failures": [],
        "side_effects": "makes the action's entities editable in Zeus (also done automatically at action end)",
        "unit_cost": 0,
    },
}

# Pure functions allowed inside DSL expressions -> (arg types, return type, SQF template)
EXPR_FUNCTIONS = {
    "offset": (["position", "number", "number"], "position", "([{0}, {1}, {2}] call AIZ3_fnc_offset)"),
    "distance": (["position", "position"], "number", "([{0}, {1}] call AIZ3_fnc_dist2d)"),
    "bearing": (["position", "position"], "number", "([{0}, {1}] call AIZ3_fnc_bearing)"),
    "players_center": ([], "position", "(call AIZ3_fnc_playersCenter)"),
    "min": (["number", "number"], "number", "(({0}) min ({1}))"),
    "max": (["number", "number"], "number", "(({0}) max ({1}))"),
    "clamp": (["number", "number", "number"], "number", "((({0}) max ({1})) min ({2}))"),
    "round": (["number"], "number", "(round ({0}))"),
    "floor": (["number"], "number", "(floor ({0}))"),
    "abs": (["number"], "number", "(abs ({0}))"),
    "norm_bearing": (["number"], "number", "(((({0}) % 360) + 360) % 360)"),
    "len": (["list"], "number", "(count ({0}))"),
    "item": (["list", "number"], "any", "([{0}, {1}] call AIZ3_fnc_item)"),
    "str": (["any"], "string", "(str ({0}))"),
}

# SQF identifiers the translator may emit (used by the static SQF checker).
ALLOWED_SQF_FUNCTIONS = sorted({p["sqf"] for p in PRIMITIVES.values()} | {
    "AIZ3_fnc_runAction", "AIZ3_fnc_get", "AIZ3_fnc_offset", "AIZ3_fnc_dist2d", "AIZ3_fnc_bearing",
    "AIZ3_fnc_playersCenter", "AIZ3_fnc_item", "AIZ3_fnc_assert", "AIZ3_fnc_out", "AIZ3_fnc_query",
    "AIZ3_fnc_cleanupAction", "AIZ3_fnc_abortAction", "AIZ3_fnc_qActionStatus", "AIZ3_fnc_qGroup",
    "AIZ3_fnc_qObjectives", "AIZ3_fnc_snapshot", "AIZ3_fnc_qNearestPlace", "AIZ3_fnc_checkSpawnSafety",
    "AIZ3_fnc_findSpawnPosRaw", "AIZ3_fnc_forceObjectiveState", "AIZ3_fnc_injectFault", "AIZ3_fnc_setLimits",
})


def template_cost(template: str | None) -> int:
    if template in INF_TEMPLATES:
        return INF_TEMPLATES[template]
    if template in VEH_TEMPLATES:
        return VEH_TEMPLATES[template]
    return max(INF_TEMPLATES.values())  # unknown/non-literal: assume worst case


def api_doc_for_prompt() -> str:
    """Compact primitive API description given to the specifier and coder roles."""
    lines = [f"PRIMITIVE API v{PRIMITIVE_API_VERSION} (server-side, idempotent per action step)"]
    for name, p in PRIMITIVES.items():
        args = []
        for a in p["args"]:
            s = f"{a['name']}:{a['type']}"
            if "enum" in a:
                s += "{" + "|".join(a["enum"]) + "}"
            if not a["required"]:
                s += f"={a.get('default')}"
            args.append(s)
        outs = ", ".join(f"{k}:{v}" for k, v in p["outputs"].items()) or "-"
        lines.append(f"- {name}({', '.join(args)}) -> {{{outs}}}  caps={p['capabilities']}")
        if p["preconditions"]:
            lines.append(f"    pre: {'; '.join(p['preconditions'])}")
        if p["failures"]:
            lines.append("    fails: " + ", ".join(f"{c}/{k}" for c, k, _ in p["failures"]))
    lines.append("EXPRESSION FUNCTIONS: " + ", ".join(
        f"{n}({', '.join(a)})->{r}" for n, (a, r, _) in EXPR_FUNCTIONS.items()))
    lines.append("CAPABILITIES: " + ", ".join(CAPABILITIES))
    lines.append("CONSTRAINT TYPES: " + "; ".join(f"{k}: {v}" for k, v in CONSTRAINT_TYPES.items()))
    lines.append("POSTCONDITION TYPES: " + "; ".join(f"{k}: {v}" for k, v in POSTCONDITION_TYPES.items()))
    return "\n".join(lines)


def render_markdown() -> str:
    out = [f"# Primitive API contracts (v{PRIMITIVE_API_VERSION})", "",
           "Generated from `zeus3/primitives.py`. SQF implementations: `aizeus3_primitives.sqf` in the mission.",
           "", "All step primitives: `[stepKey, args...] call <sqf>`; must run inside `AIZ3_fnc_runAction`; "
           "idempotent per (action, stepKey, args); throw `[category, code, message, stepKey]` on failure.", ""]
    for name, p in PRIMITIVES.items():
        out.append(f"## `{name}`  →  `{p['sqf']}`")
        out.append(f"*Capabilities:* {', '.join(p['capabilities'])}  ")
        out.append(f"*Locality:* {p['locality']}  ")
        out.append(f"*Side effects:* {p['side_effects']}")
        out.append("")
        out.append("| # | arg | type | required | default | allowed |")
        out.append("|---|---|---|---|---|---|")
        for i, a in enumerate(p["args"], 1):
            allowed = ", ".join(a.get("enum", [])) or (f"{a.get('min','')}..{a.get('max','')}" if "min" in a else "")
            out.append(f"| {i} | {a['name']} | {a['type']} | {a['required']} | {a.get('default','')} | {allowed} |")
        out.append("")
        out.append("**Outputs:** " + (", ".join(f"`{k}`: {v}" for k, v in p["outputs"].items()) or "none"))
        out.append("")
        if p["preconditions"]:
            out.append("**Preconditions:** " + "; ".join(p["preconditions"]))
            out.append("")
        if p["failures"]:
            out.append("**Failures:** " + "; ".join(f"`{c}/{k}`" + (f" ({m})" if m else "") for c, k, m in p["failures"]))
            out.append("")
    out.append("## Expression functions")
    for n, (a, r, t) in EXPR_FUNCTIONS.items():
        out.append(f"- `{n}({', '.join(a)}) -> {r}`  → `{t}`")
    out.append("")
    out.append("## Vocabularies")
    for title, d in (("Capabilities", CAPABILITIES), ("Constraint types", CONSTRAINT_TYPES),
                     ("Postcondition types", POSTCONDITION_TYPES)):
        out.append(f"### {title}")
        for k, v in d.items():
            out.append(f"- `{k}` — {v}")
        out.append("")
    return "\n".join(out)
