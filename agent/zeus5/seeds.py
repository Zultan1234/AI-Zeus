"""Starter library skills: atomic and general. Validated with the same checks as generated skills."""
from __future__ import annotations

from . import dsl, sqfcheck
from .primitives import PRIMITIVE_API_VERSION
from .skillsmith import atomicity_and_generality

SIDE3 = ["east", "west", "independent"]

SEEDS = [
    {
        "skill_id": "send_force_to_position",
        "description": "Spawn 1-2 hidden AI groups out of player sight at a distance band and bearing from a "
                       "target, and send them to it (attack, move, guard). Use for reinforcements, counterattacks, QRF.",
        "inputs": [
            {"name": "target_pos", "type": "position", "description": "where the force goes"},
            {"name": "side", "type": "side", "enum": SIDE3, "default": "east"},
            {"name": "template", "type": "string", "enum": ["inf_fireteam", "inf_squad", "inf_at_team"], "default": "inf_fireteam"},
            {"name": "groups", "type": "integer", "default": 1, "min": 1, "max": 2},
            {"name": "approach_bearing", "type": "number", "default": -1, "description": "bearing FROM target to spawn area; -1 = any"},
            {"name": "spawn_min", "type": "number", "default": 600},
            {"name": "spawn_max", "type": "number", "default": 1000},
            {"name": "min_player_distance", "type": "number", "default": 400},
            {"name": "waypoint_type", "type": "string", "enum": ["SAD", "MOVE", "GUARD"], "default": "SAD"},
            {"name": "max_units", "type": "integer", "default": 12, "min": 1, "max": 16},
        ],
        "implementation": {"dsl_version": "1", "steps": [
            {"op": "call", "id": "find", "primitive": "find_spawn_position",
             "args": {"center": "input.target_pos", "min_distance": "input.spawn_min", "max_distance": "input.spawn_max",
                      "bearing": "input.approach_bearing", "arc": "90", "min_player_distance": "input.min_player_distance",
                      "require_hidden": "true"}, "out": "spot"},
            {"op": "let", "var": "keys", "expr": "[]"},
            {"op": "repeat", "var": "i", "count": "clamp(input.groups, 1, 2)", "max": 2, "body": [
                {"op": "call", "id": "spawn", "primitive": "spawn_group",
                 "args": {"template": "input.template", "side": "input.side",
                          "position": "offset(spot.position, i * 40, spot.bearingFromCenter + 90)",
                          "min_player_distance": "input.min_player_distance", "require_hidden": "true",
                          "max_action_units": "input.max_units"}, "out": "g"},
                {"op": "call", "id": "wp", "primitive": "add_waypoint",
                 "args": {"group": "g.group", "position": "input.target_pos", "type": "input.waypoint_type",
                          "behaviour": "'AWARE'", "combat_mode": "'RED'", "completion_radius": "60"}},
                {"op": "append", "var": "keys", "expr": "g.group"}]},
            {"op": "output", "key": "group_keys", "expr": "keys"}]},
    },
    {
        "skill_id": "withdraw_groups",
        "description": "Pull skill-created groups (keys like G3) back to a fallback position.",
        "inputs": [{"name": "group_keys", "type": "list"}, {"name": "fallback_pos", "type": "position"}],
        "implementation": {"dsl_version": "1", "steps": [
            {"op": "for_each", "var": "k", "list": "input.group_keys", "max": 6, "body": [
                {"op": "call", "id": "withdraw", "primitive": "withdraw_group",
                 "args": {"group": "k", "position": "input.fallback_pos"}}]}]},
    },
]


def seed_library(lib) -> int:
    n = 0
    for s in SEEDS:
        if lib.get(s["skill_id"]) is not None:
            continue
        inputs = {i["name"]: i["type"] for i in s["inputs"]}
        enums = {i["name"]: i["enum"] for i in s["inputs"] if i.get("enum")}
        v = dsl.validate_program(s["implementation"], inputs, max_units=16, input_enums=enums)
        assert v.ok, (s["skill_id"], v.as_dict())
        assert not atomicity_and_generality(s["implementation"]), s["skill_id"]
        body = dsl.translate(s["implementation"], inputs)
        assert sqfcheck.check_body(body)["ok"], s["skill_id"]
        fam = "forces"
        lib.save_skill({"skill_id": s["skill_id"], "version": 1, "name": s["skill_id"], "lifecycle": "validated_offline",
                        "description": s["description"], "implementation": s["implementation"], "sqf_body": body,
                        "contract": {"purpose": s["description"], "inputs": s["inputs"], "family": fam,
                                     "capabilities": v.stats["capabilities"], "enforced_constraints": [],
                                     "postconditions": [], "verification": [],
                                     "worst_case": {"units": v.stats["max_unit_cost"], "vehicles": v.stats["max_vehicles"]}},
                        "primitive_api_version": PRIMITIVE_API_VERSION, "dependencies": v.stats["primitives"],
                        "origin": "seed", "validation_evidence": [{"kind": "seed_validation"}]})
        n += 1
    return n
