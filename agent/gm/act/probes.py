"""Probes (D4 §6.6): a separate look after the mission says `done`. Nothing is claimed before a probe agrees.

Each probe is a task (gm.act.tasks) that asks read-only queries and ends with (ok, evidence): True -> committed,
False -> failed (contradicted), None -> inconclusive (the action stays `reported` and is never claimed).
"""
from __future__ import annotations

import math


def _d(a, b):
    try:
        return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))
    except (TypeError, ValueError, IndexError):
        return 1e9


def _prod(r, kind):
    return [p["ref"] for p in r.products if p.get("k") == kind]


class Probes:
    def __init__(self, registry, tasks, reconcile_ref, clock):
        self.reg, self.tasks, self.clock = registry, tasks, clock
        self.rc = reconcile_ref           # callable -> Reconcile (set after construction)
        self.results: dict = {}           # action id -> (ok, evidence)

    def start(self, r):
        name = self.reg.get(r.verb)["probe"]["name"]
        fn = getattr(self, "p_" + name, None)
        if fn is None:
            return self._finish(r, True, "no probe for this verb: the mission's done is the receipt")
        self.tasks.start(f"probe:{r.id}", fn(r), done=lambda res, r=r: self._finish(r, *res))

    def _finish(self, r, ok, evidence):
        self.results[r.id] = (ok, evidence)
        self.rc().probe_result(r, ok, evidence)

    # ---------------------------------------------------------------- the probes
    def p_none(self, r):
        return True, "no probe (the verb has no lasting effect to look at)"
        yield  # noqa

    def p_delivery(self, r):
        return True, "AIZG_END done is the delivery receipt (the call succeeded on the server)"
        yield  # noqa

    def p_entity_exists(self, r):
        refs = _prod(r, "vehicle") + _prod(r, "object")
        if not refs:
            return False, "the mission returned no vehicle or object"
        want = r.params.get("pos")
        a = yield ("q", "entity_status", [refs[0]], 10)
        if not a or not a.get("exists"):
            return (None if a is None else False), f"entity_status {refs[0]}: {'no answer' if a is None else 'does not exist'}"
        if want and _d(a.get("pos"), want) > 75:
            return False, f"{refs[0]} exists but {round(_d(a.get('pos'), want))} m from the spot"
        if a.get("alive") is False:
            return False, f"{refs[0]} exists but is destroyed"
        return True, f"entity_status: {refs[0]} exists" + (f", {round(_d(a.get('pos'), want))} m from the spot" if want else "")

    def p_tag_empty(self, r):
        tag = r.params.get("tag")
        a = yield ("q", "tag_census", [[tag]], 10)
        if a is None:
            return None, "tag_census: no answer"
        left = [i for i in a.get("items") or [] if i.get("alive")]
        skipped = set((r.result or {}).get("skipped") or [])
        rest = [i for i in left if i.get("ref") not in skipped]
        if rest:
            return False, f"tag_census: {len(rest)} entity(ies) of {tag} still there"
        return True, f"tag_census: nothing of {tag} left" + (f" except {len(skipped)} skipped (seen)" if skipped else "")

    def p_group_created(self, r):
        groups = _prod(r, "group")
        want_n = int(r.params.get("count") or 2)
        if not groups:
            return False, "the mission returned no group"
        a = yield ("q", "tag_census", [[r.id]], 10)
        if a is None:
            return None, "tag_census: no answer"
        gs = [i for i in a.get("items") or [] if i.get("k") == "group" and i.get("alive")]
        if not gs:
            return False, "tag_census: no living group carries this action's tag"
        n = max(int(i.get("n") or 0) for i in gs)
        if n * 2 < want_n:
            return False, f"tag_census: {n} alive, fewer than half of {want_n}"
        pos = r.params.get("from") if r.verb in ("qrf", "convoy") else r.params.get("pos")   # those start at "from"
        near = 200.0 if r.verb not in ("spawn_group", "garrison_building") else float(r.params.get("radius") or 60) + 50
        if pos and min(_d(i.get("pos"), pos) for i in gs) > near:
            return False, "the group is not where it was placed"
        side = r.params.get("side") or "east"
        f = yield ("q", "faction_check", [gs[0]["ref"], side], 10)
        if f is not None and f.get("exists") and f.get("match") is False:
            return False, f"faction_check: classes {f.get('classes')} are not of {f.get('faction')}"
        return True, f"tag_census: group {gs[0]['ref']} with {n} alive" + ("" if f is None else ", faction ok")

    def p_posture_readback(self, r):
        p = r.params.get("posture") or {}
        bad = ["no answer"]
        for _ in range(5):
            a = yield ("q", "group_state", [r.params.get("group")], 10)
            if a is None:
                yield ("sleep", 5)
                continue
            if not a.get("exists"):
                return False, "group_state: the group no longer exists"
            bad = []
            beh = {"careless": "CARELESS", "safe": "SAFE", "aware": "AWARE", "combat": "COMBAT", "stealth": "STEALTH"}
            cm = {"hold_fire": "BLUE", "return_fire": "GREEN", "fire_at_will": "YELLOW"}
            if p.get("behaviour") and a.get("beh") != beh.get(p["behaviour"]):
                bad.append(f"behaviour {a.get('beh')}")
            if p.get("combat_mode") and a.get("cm") != cm.get(p["combat_mode"]):
                bad.append(f"combat mode {a.get('cm')}")
            if p.get("speed") and str(a.get("spd")).upper() != p["speed"].upper():
                bad.append(f"speed {a.get('spd')}")
            if not bad:
                return True, "group_state: posture reads back as ordered"
            yield ("sleep", 5)
        return (None if bad == ["no answer"] else False), "group_state: posture did not read back: " + ", ".join(bad)

    def p_displacement(self, r):
        dest = r.params.get("pos")
        gid = r.params.get("group")
        first = None
        end = self.clock() + float(self.reg.get(r.verb)["probe"]["within_s"])
        while self.clock() < end:
            a = yield ("q", "group_state", [gid], 10)
            if a is not None:
                if not a.get("exists") or not a.get("alive"):
                    return False, "group_state: the group is gone"
                if r.params.get("mode") == "hold":
                    return True, "group_state: holding (waypoints cleared)"
                d = _d(a.get("pos"), dest)
                if d <= 30:
                    return True, f"group_state: within {round(d)} m of the destination"
                if first is None:
                    first = d
                elif first - d >= 10:
                    return True, f"group_state: {round(first - d)} m closer to the destination"
            yield ("sleep", 5)
        return (None if first is None else False), ("group_state: no answer" if first is None
                                                    else f"group_state: not closer to the destination after the probe time")

    def p_waypoints_readback(self, r):
        n = len(r.params.get("points") or [])
        a = yield ("q", "group_state", [r.params.get("group")], 10)
        if a is None:
            return None, "group_state: no answer"
        moves = [w for w in a.get("wps") or [] if len(w) > 2 and w[2] == "MOVE"]
        if len(moves) < n:
            return False, f"group_state: {len(moves)} MOVE waypoints, expected {n}"
        return True, f"group_state: {len(moves)} MOVE waypoints" + (", cycling" if any(len(w) > 2 and w[2] == "CYCLE" for w in a.get("wps") or []) else "")

    def p_marker_state(self, r):
        name = r.params.get("name")
        a = yield ("q", "marker_state", [name], 10)
        if a is None:
            return None, "marker_state: no answer"
        if r.verb == "clear_marker":
            return (not a.get("exists")), ("marker_state: gone" if not a.get("exists") else "marker_state: still there")
        if not a.get("exists"):
            return False, "marker_state: the marker does not exist"
        if _d(a.get("pos"), r.params.get("pos")) > 5:
            return False, "marker_state: the marker is not where it was set"
        if str(a.get("text")) != str(r.params.get("label") or ""):
            return False, "marker_state: the text differs"
        return True, "marker_state: exists, in place, text matches"
