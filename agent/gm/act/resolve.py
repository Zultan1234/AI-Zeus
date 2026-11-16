"""References and words -> positions (moved from V020P curator/brief.py, unchanged).

Positions never appear in a prompt: places are named and groups have handles. Python resolves them. Read-only.
"""
from __future__ import annotations

from gm.world.places import DIRS, bearing, dist, offset


def resolve_dest(intent: dict, w):
    """-> (position or None, explanation). Uses `to` (players | group handle | place name) and an optional
    `offset` {"m": metres, "dir": N..NW | toward_players | away_from_players}."""
    if intent.get("verb") == "rest_group":
        g = w.group(intent.get("group"))
        post = w.posts.get(g.get("id")) if g else None
        return (post, "its original post") if post else (None, "no recorded post for that group")
    base = w.resolve(intent.get("to"))
    if base is None:
        return None, f"unknown destination {intent.get('to')!r}"
    off = intent.get("offset") or {}
    m = float(off.get("m") or 0)
    if m:
        direction = str(off.get("dir") or "").upper()
        c = w.players_centre()
        if direction in ("TOWARD_PLAYERS", "AWAY_FROM_PLAYERS") and c:
            b = bearing(base, c)
            direction = b if direction == "TOWARD_PLAYERS" else DIRS[(DIRS.index(b) + 4) % 8]
        if direction not in DIRS:
            return None, f"unknown offset direction {off.get('dir')!r}"
        base = offset(base, m, direction)
    return base, w.describe(base)


def toward_players(intent: dict, w) -> bool:
    """Does this order bring the group closer to the players? (veto 1 in recovery)"""
    g = w.group(intent.get("group"))
    dest, _ = resolve_dest(intent, w)
    c = w.players_centre()
    if not g or dest is None or c is None:
        return False
    return dist(dest, c) < dist(g.get("pos"), c) - 50


# ===================================================================================== V021 WP2-WP8: concrete arguments
# Each verb's contract lists its mission arguments in order (gm/catalog/verbs/<verb>.json mission.args). These
# functions turn an intent's semantic parameters into exactly that list. They never write anything.

SIZES = {"pair": ("sentries", 2), "team": ("fireteam", 4), "squad": ("squad", 8), "section": ("squad", 12)}
STANCE_POSTURE = {"garrison": "garrison", "defend": "defend", "patrol": "patrol", "hold": "hold", "ambush": "ambush"}
POSTURE_KEYS = ("behaviour", "combat_mode", "speed", "formation", "stance")
POSTURE_VALUES = {
    "behaviour": ("careless", "safe", "aware", "combat", "stealth"),
    "combat_mode": ("hold_fire", "return_fire", "fire_at_will"),
    "speed": ("limited", "normal", "full"),
    "formation": ("column", "staggered_column", "wedge", "line", "file", "vee", "echelon_left", "echelon_right", "diamond"),
    "stance": ("auto", "up", "middle", "down"),
}


class ResolveError(ValueError):
    pass


def posture_args(p) -> list:
    """The shared posture object (D4 §4) -> five strings; "" leaves a field unchanged. Unknown values are refused."""
    p = dict(p or {})
    if "combat" in p and "combat_mode" not in p:          # V020P's prompt word
        p["combat_mode"] = p.pop("combat")
    out = []
    for k in POSTURE_KEYS:
        v = str(p.get(k) or "").lower()
        if v and v not in POSTURE_VALUES[k]:
            raise ResolveError(f"posture {k} {v!r} is not one of {', '.join(POSTURE_VALUES[k])}")
        out.append(v)
    return out


def size_to_count(size: str) -> tuple:
    if size not in SIZES:
        raise ResolveError(f"size {size!r} is not one of {', '.join(SIZES)}")
    return SIZES[size]


def xy(pos) -> list:
    try:
        return [round(float(pos[0]), 1), round(float(pos[1]), 1)]
    except (TypeError, ValueError, IndexError):
        raise ResolveError(f"not a position: {pos!r}") from None


def guard(kind: str = "unseen", d: float = 300) -> list:
    return [kind, float(d)]


def build_args(verb: str, p: dict) -> list:
    """Intent parameters (already resolved to ids and positions by the caller) -> the ordered mission arguments."""
    if verb == "spawn_object":
        return [str(p["class"]), xy(p["pos"]), float(p.get("dir", 0)), guard("unseen", p.get("guard_m", 300))]
    if verb == "remove":
        return [str(p["tag"]), bool(p.get("unseen_only", True))]
    if verb == "selftest_wait":
        return [float(p.get("max_s", 8))]
    if verb in ("spawn_group", "garrison_building"):
        comp, n = size_to_count(p.get("size", "team"))
        posture = "garrison" if verb == "garrison_building" else STANCE_POSTURE.get(p.get("stance", "defend"), "defend")
        return [str(p.get("side", "east")), comp, xy(p["pos"]), posture, float(p.get("radius", 60)), int(n),
                guard("unseen", p.get("guard_m", 300))]
    if verb == "spawn_vehicle":
        g = {"los_only": guard("los_only", 20), "at_base": guard("at_base", p.get("base_m", 600))}.get(
            p.get("guard"), guard("unseen", p.get("guard_m", 300)))
        return [str(p["class"]), xy(p["pos"]), "ai" if p.get("crewed") else "none", str(p.get("side", "west")),
                float(p.get("dir", -1)), g]
    if verb == "set_posture":
        return [str(p["group"])] + posture_args(p.get("posture"))
    if verb == "move_group":
        mode = str(p.get("mode") or "move")
        if mode not in ("move", "hold"):
            raise ResolveError(f"mode {mode!r} is not move or hold")
        return [str(p["group"]), xy(p["pos"]), mode] + posture_args(p.get("posture"))
    if verb == "rest_group":
        return [str(p["group"]), xy(p["pos"]), [xy(q) for q in p.get("route") or []]] + posture_args(p.get("posture"))
    if verb == "patrol_route":
        pts = [xy(q) for q in p.get("points") or []]
        if not 2 <= len(pts) <= 6:
            raise ResolveError("a patrol route needs 2 to 6 points")
        return [str(p["group"]), pts, bool(p.get("cycle", True))] + posture_args(p.get("posture"))
    if verb == "speak":
        if p.get("voice") not in ("hq", "zeus", "admin"):
            raise ResolveError("voice must be hq, zeus or admin")
        return [p["voice"], str(p.get("channel") or {"hq": "side", "zeus": "global"}.get(p["voice"], "admin")), str(p["text"])[:400]]
    if verb == "set_marker":
        return [str(p["name"]), xy(p["pos"]), str(p.get("kind") or "info"), str(p.get("label") or ""), float(p.get("alpha", 1))]
    if verb == "clear_marker":
        return [str(p["name"])]
    if verb == "set_faction":
        return [str(p["side"]), str(p["faction"])]
    side = str(p.get("side", "east"))
    g = guard("unseen", p.get("guard_m", 300))
    if verb == "qrf":
        return [xy(p["from"]), xy(p["pos"]), side, int(p.get("size", 6)), g]
    if verb == "convoy":
        return [xy(p["from"]), xy(p["pos"]), side, max(2, min(4, int(p.get("count", 3)))), bool(p.get("escort", True)), g]
    if verb == "mortar_team":
        return [xy(p["pos"]), side, max(1, min(4, int(p.get("missions", 2)))), g]
    if verb in ("sniper_team",):
        return [xy(p["pos"]), side, g]
    if verb == "vehicle_patrol":
        return [xy(p["pos"]), float(p.get("radius", 2500)), side, g]
    if verb == "road_ambush":
        return [xy(p["pos"]), side, max(2, min(10, int(p.get("size", 6)))), g]
    if verb == "ied":
        return [xy(p["pos"]), side, bool(p.get("marked", False)), guard("unseen", 200)]
    if verb == "minefield":
        t = str(p.get("type", "ap"))
        return [xy(p["pos"]), float(p.get("radius", 40)), max(3, min(30, int(p.get("count", 12)))), t if t in ("ap", "at") else "ap",
                bool(p.get("marked", True)), g]
    if verb == "hvt":
        return [xy(p["pos"]), side, str(p.get("name", ""))[:30], max(1, min(6, int(p.get("guards", 3)))), g]
    if verb == "downed_aircraft":
        return [xy(p["pos"]), side, max(1, min(4, int(p.get("survivors", 2)))), g]
    if verb == "set_environment":
        def n(k, d=-1.0):
            v = p.get(k)
            return float(v) if v is not None else d
        return [n("hour"), n("minute", 0.0), n("overcast"), n("rain"), n("fog"), n("transition_s", 0.0)]
    if verb == "player_state":
        a = str(p.get("action", ""))
        if a not in ("heal", "revive", "stamina_off", "stamina_on"):
            raise ResolveError(f"player_state {a!r}: only heal, revive, stamina_off, stamina_on")
        return [str(p["player"]), a]
    if verb == "arsenal_box":
        k = str(p.get("kind", "full"))
        return [xy(p["pos"]), k if k in ("full", "ammo", "medical", "launchers") else "full", str(p.get("side", "west"))]
    raise ResolveError(f"no argument builder for {verb!r}")
