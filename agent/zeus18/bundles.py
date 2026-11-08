"""V018 tool bundles: the Director gets the tools for what it is doing now, not all ~100.

  order    (a new order / god mode / an internal event): look + talk + build + live  (~45)
  followup / routine (nothing new happened):          look + talk + a few live tools  (~16)
Legacy tools whose job has a better canonical tool are hidden from the models (they still exist for internal callers,
e.g. the phase runner): place_units -> spawn_units / garrison_building / build_scene; find_site / find_spots /
find_spot / place_for / survey -> sites + area_map; place_composition -> build_scene; ambient_anim -> pose;
zeus_action / tactical_action / group_behaviour -> group_play; use_skill / create_skill -> the general tools.
config tools.legacy = true gives the old full list back.
"""
from __future__ import annotations

OBSERVE = ["lookup", "sitrep", "journal", "sites", "scene_detail", "area_map", "describe_building", "look", "operation_status", "find_vehicles",
           "find_class"]
TALK = ["radio", "gm_say", "npc_say", "tell_comms", "remember", "hold", "complete_order"]
BUILD = ["request_operation", "design_operation", "build_scene", "compositions", "spawn_units", "garrison_building", "spawn_vehicle",
         "place_vehicle", "move_vehicle", "replace_vehicle", "move_to_spot", "place_intel", "hostage_situation", "brief_npc", "set_objective",
         "draw_map", "clear_map", "set_faction", "delete_object", "set_properties", "teleport", "ambience", "scatter_props", "build_set",
         "hold_action"]
LIVE = ["assign_task", "cancel_task", "group_play", "passive", "surrender", "interrogate", "qrf", "nearby_help", "smite", "civ_react",
        "puppet", "pose", "town_life", "set_environment", "player_state", "arsenal_box", "set_permissions", "sound", "civilian_order",
        "attach_object", "detach_object", "set_pylons", "animate", "reveal_intel", "convoy", "road_ambush", "mortar_team", "sniper_team",
        "ied", "minefield", "vehicle_patrol", "hvt", "downed_aircraft", "defend_position", "build_course", "describe"]
LIVE_SMALL = ["assign_task", "group_play", "passive", "nearby_help", "smite", "civ_react", "set_permissions"]
LEGACY = {"place_units", "find_site", "find_spots", "find_spot", "place_for", "survey", "place_composition", "ambient_anim", "zeus_action",
          "tactical_action", "group_behaviour", "use_skill", "create_skill", "civilian_life", "encounter", "change_arsenal", "cleanup_unseen",
          "start_operation", "end_operation", "get_player_context", "move_group", "send_support", "transport", "set_criteria", "task_note"}


def director_bundle(cfg, allowed: list, trigger: str, ctx=None) -> list:
    """allowed = what V017's director_tools(cfg) permits (feature switches); -> the subset for this call."""
    if (cfg.get("tools") or {}).get("legacy"):
        return list(allowed)
    want = OBSERVE + TALK + (BUILD + LIVE if trigger in ("order", "clock") else LIVE_SMALL)
    if ctx is not None and ctx.get("god_mode"):
        want = OBSERVE + TALK + BUILD + LIVE
    ok = set(allowed) | {"request_operation", "operation_status"}
    out, seen = [], set()
    for n in want:
        if n in ok and n not in seen:
            out.append(n)
            seen.add(n)
    return out
