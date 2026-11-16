"""Vetoes (moved from V020P curator/desk.py, unchanged; numbering is V020P's).

V021 D2 §6.2 renumbers them and adds V8-V12; that is done in WP7 together with the new Desk. Executes nothing.
"""
from __future__ import annotations

from gm.assess.profile import intel_sources
from gm.desk import budgets
from gm.world.places import dist

VETOES = {
    1: "no hostile order toward the players during recovery",
    2: "nothing above rung 1 during stand-down",
    3: "no unsolicited line during contact",
    4: "at most one perceivable GM-initiated change per window",
    5: "no world action while the heartbeat is stale or the loop-switch report is not as expected",
    6: "nothing created where a player could see it or within the minimum distance",
    7: "intel from a source this operation does not allow (e.g. drone reports while players fly their own drone)",
}
PERCEIVABLE = ("move_group", "rest_group", "spawn_vehicle", "speak", "release_intel", "set_posture", "patrol_route", "spawn_group",
               "qrf", "convoy", "mortar_team", "sniper_team", "vehicle_patrol", "road_ambush", "ied", "minefield", "hvt",
               "downed_aircraft")


def active(desk, asmt: dict, now: float) -> list:
    b = asmt["belief"]
    out = []
    if b.get("recovery", 0) > 0:
        out.append(1)
    if asmt.get("standdown"):
        out.append(2)
    if b.get("contact", 0) > 0:
        out.append(3)
    if budgets.window_used(desk, now):
        out.append(4)
    if desk.control is not None:
        v = desk.control.verdict(now)[0]
        if not v.startswith("ISOLATED"):
            out.append(5)
    return out


def check(desk, intent: dict, asmt: dict, w, now: float) -> list:
    """The veto and feasibility report for a draft intent (also the read-only `check` query). Executes nothing."""
    reasons = []
    act = active(desk, asmt, now)
    verb = intent.get("verb")
    rung = int(intent.get("rung") or 1)
    perceivable = bool(intent.get("perceivable", verb in PERCEIVABLE))
    asked = bool(intent.get("reply") or intent.get("on_request"))   # answers a player's own request
    if 1 in act and verb == "move_group" and intent.get("toward_players"):
        reasons.append((1, VETOES[1]))
    if 2 in act and rung > 1 and not asked:
        reasons.append((2, VETOES[2]))
    if 3 in act and verb in ("speak", "release_intel") and not intent.get("reply"):
        reasons.append((3, VETOES[3]))
    if 4 in act and perceivable and not asked:
        reasons.append((4, VETOES[4]))
    if 5 in act and verb not in ("speak", "release_intel"):
        reasons.append((5, VETOES[5]))
    if verb == "release_intel" and str(intent.get("source") or "") not in intel_sources(desk.cfg, w):
        reasons.append((7, VETOES[7]))
    if verb == "spawn_vehicle" and intent.get("at") != "motor_pool" and not intent.get("on_request"):
        reasons.append((0, "a vehicle is only created when a player asked for one (this build)"))
    if verb == "spawn_vehicle":
        pos = intent.get("pos")
        if pos is None or any(dist(p["pos"], pos) < desk.d["min_create_dist_m"] for p in w.alive_players()):
            reasons.append((6, VETOES[6]))
    if verb in ("qrf", "convoy", "mortar_team", "sniper_team", "vehicle_patrol", "road_ambush", "ied", "minefield", "hvt",
                "downed_aircraft"):                            # V021 batch 2: set pieces start away from the players
        far = float(desk.cfg.get("sections", {}).get("build", {}).get("min_build_dist_m", 600))
        start = intent.get("from_pos") if verb in ("qrf", "convoy") else intent.get("pos")
        if start is None or intent.get("pos") is None:
            reasons.append((0, "the place could not be resolved"))
        elif any(dist(p["pos"], start) < far for p in w.alive_players()):
            reasons.append((6, VETOES[6]))
    if verb == "spawn_group":                                  # V021 WP8: created out of sight, never near the players
        pos = intent.get("pos")
        far = float(desk.cfg.get("sections", {}).get("build", {}).get("min_build_dist_m", 600))
        if pos is None or any(dist(p["pos"], pos) < far for p in w.alive_players()):
            reasons.append((6, VETOES[6]))
    if verb in ("move_group", "rest_group", "set_posture", "patrol_route"):
        g = next((g for g in w.enemies() if str(intent.get("group", "")).lower()
                  in (str(g.get("name", "")).lower(), str(g.get("id", "")).lower())), None)
        if g is None:
            reasons.append((0, f"no living enemy group {intent.get('group')!r}"))
        elif "pos" not in intent and verb in ("move_group", "rest_group"):
            reasons.append((0, "destination could not be resolved"))
    return [{"veto": n, "reason": r} for n, r in reasons]
