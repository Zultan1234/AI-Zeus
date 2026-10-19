"""Offline simulator of the mission-side API (NOT Arma).

Implements the same primitive contracts, action ledger, step idempotency,
cleanup and status semantics as aizeus3_core.sqf / aizeus3_primitives.sqf,
on a toy world (flat terrain, sea outside the map and along the west coast,
visibility = within `vis_range` of a player). Used for:
  * isolated logic tests of generated skills before they touch the engine
  * the offline end-to-end demonstration
  * unit tests of reconciliation / duplicate prevention.
Nothing that passes here is claimed to work in Arma until it runs there.
"""
from __future__ import annotations

import copy
import math
import random

from .dsl import Interpreter, PrimitiveFailure, _offset, _pos3
from .primitives import (BEHAVIOURS, COMBAT_MODES, INF_TEMPLATES, OBJ_STATES, PRIMITIVES, SPEEDS,
                         VEH_TEMPLATES, WP_TYPES)

MAP = 30720.0
SPEED = {"LIMITED": 0.9, "NORMAL": 1.6, "FULL": 2.6}


def _r2(p):
    return [round(p[0]), round(p[1])]


class SimWorld:
    def __init__(self, seed=7, players=None, vis_range=600.0, sea_x=2000.0):
        self.rng = random.Random(seed)
        self.t = 0.0
        self.vis_range = vis_range
        self.sea_x = sea_x
        self.players = players if players is not None else [
            {"uid": "_SP_PLAYER_", "name": "mahdi", "pos": [15400.0, 17100.0, 0.0], "alive": True, "side": "WEST", "damage": 0.0}]
        self.groups: dict[str, dict] = {}
        self.vehicles: dict[str, dict] = {}
        self.objectives: dict[str, dict] = {}
        self.events: list[dict] = []
        self.event_seq = 0
        self.ledger: dict[str, dict] = {}
        self.busy = ""
        self.busy_since = 0.0
        self.cur = ""
        self.gseq = self.vseq = self.snap_seq = 0
        self.faults: dict[str, int] = {}
        self.drop_end_records = 0      # simulate lost bridge replies
        self.stuck_zones: list[tuple[list, float]] = []
        self.max_units_total, self.max_units_per_action, self.max_veh_per_action = 40, 16, 2
        self.markers: set[str] = set()
        self.messages: list[str] = []
        self._combat_clock = 0.0

    # ---------------------------------------------------------------- geometry
    def water(self, p):
        return p[0] < 0 or p[1] < 0 or p[0] > MAP or p[1] > MAP or p[0] < self.sea_x

    def alive_players(self):
        return [p for p in self.players if p["alive"]]

    def nearest_player_dist(self, p):
        d = [math.hypot(p[0] - q["pos"][0], p[1] - q["pos"][1]) for q in self.alive_players()]
        return min(d) if d else 1e9

    def visible_count(self, p):
        return sum(1 for q in self.alive_players() if math.hypot(p[0] - q["pos"][0], p[1] - q["pos"][1]) < self.vis_range)

    def players_center(self):
        pl = self.alive_players()
        if not pl:
            return [0.0, 0.0, 0.0]
        return [sum(p["pos"][0] for p in pl) / len(pl), sum(p["pos"][1] for p in pl) / len(pl), 0.0]

    def owned_units_alive(self):
        return sum(g["alive"] for a in self.ledger.values() for k in a["groups"] if (g := self.groups.get(k)))

    def push_event(self, type_, data, source="engine"):
        self.event_seq += 1
        e = {"seq": self.event_seq, "t": round(self.t), "type": type_, "source": source, "data": data}
        self.events.append(e)
        return e

    # ---------------------------------------------------------------- ledger helpers
    def _a(self):
        if not self.cur or self.cur not in self.ledger:
            raise PrimitiveFailure("LOCALITY_BRIDGE", "NO_ACTIVE_ACTION", "outside runAction")
        return self.ledger[self.cur]

    def _cached(self, step, sig):
        a = self._a()
        if step not in a["steps"]:
            return None
        e = a["steps"][step]
        if e[0] == sig and e[1].get("ok"):
            return copy.deepcopy(e[1])
        self._cleanup_step(a, step)
        return None

    def _store(self, step, sig, res, refs):
        self._a()["steps"][step] = [sig, copy.deepcopy(res), refs]
        return res

    def _cleanup_step(self, a, step):
        for kind, key in a["steps"][step][2]:
            if kind == "group":
                self.groups.pop(key, None)
                a["groups"] = [g for g in a["groups"] if g != key]
            elif kind == "vehicle":
                self.vehicles.pop(key, None)
                a["vehicles"] = [v for v in a["vehicles"] if v != key]
            elif kind == "marker":
                self.markers.discard(key)
                a["markers"] = [m for m in a["markers"] if m != key]
        del a["steps"][step]

    def _fault(self, prim, step):
        if self.faults.get(prim, 0) > 0:
            self.faults[prim] -= 1
            raise PrimitiveFailure("RUNTIME", "FAULT_INJECTED", f"test fault injected into {prim}", step)

    # ---------------------------------------------------------------- primitives
    def call_primitive(self, name, step, args):
        c = PRIMITIVES[name]
        full = {a["name"]: args.get(a["name"], a.get("default")) for a in c["args"]}
        return getattr(self, "p_" + name)(step, **full)

    def find_raw(self, center, min_distance, max_distance, bearing=-1, arc=90, min_player_distance=300,
                 require_hidden=True, prefer_road=False):
        center = _pos3(center)
        if min_distance < 0 or max_distance <= min_distance or max_distance > 5000:
            return {"ok": False, "code": "BAD_DISTANCE_RANGE"}
        rej = {"water": 0, "players": 0, "visible": 0, "slope": 0}
        for tries in range(1, 81):
            b = self.rng.uniform(0, 360) if bearing < 0 else bearing - arc / 2 + self.rng.uniform(0, arc)
            p = _offset(center, min_distance + self.rng.uniform(0, max_distance - min_distance), b)
            if self.water(p):
                rej["water"] += 1
                continue
            if self.nearest_player_dist(p) < min_player_distance:
                rej["players"] += 1
                continue
            if require_hidden and self.visible_count(p) > 0:
                rej["visible"] += 1
                continue
            return {"ok": True, "position": _r2(p), "nearestPlayerDist": round(self.nearest_player_dist(p)),
                    "visibleTo": self.visible_count(p), "distanceFromCenter": round(math.dist(p[:2], center[:2])),
                    "bearingFromCenter": round((math.degrees(math.atan2(p[0] - center[0], p[1] - center[1])) + 360) % 360),
                    "tries": tries}
        return {"ok": False, "code": "NO_VALID_POSITION", "tries": 80, "rejected": rej}

    def p_find_spawn_position(self, step, center, min_distance, max_distance, bearing, arc, min_player_distance,
                              require_hidden, prefer_road):
        sig = [center, min_distance, max_distance, bearing, arc, min_player_distance, require_hidden, prefer_road]
        c = self._cached(step, sig)
        if c is not None:
            return c
        self._fault("find_spawn_position", step)
        r = self.find_raw(*sig)
        if not r["ok"]:
            raise PrimitiveFailure("PRECONDITION", r["code"], f"no spawn position: {r}", step)
        return self._store(step, sig, r, [])

    def _spawn_checks(self, step, side, pos, min_player_distance, require_hidden):
        if side not in ("east", "west", "independent"):
            raise PrimitiveFailure("INVALID_ARGUMENT", "BAD_SIDE", f"side '{side}'", step)
        p = _pos3(pos)
        if self.water(p):
            raise PrimitiveFailure("PRECONDITION", "SPAWN_IN_WATER", str(p), step)
        near = self.nearest_player_dist(p)
        if near < min_player_distance:
            raise PrimitiveFailure("PRECONDITION", "TOO_CLOSE_TO_PLAYERS", f"{round(near)} m < {min_player_distance} m", step)
        vis = self.visible_count(p)
        if require_hidden and vis > 0:
            raise PrimitiveFailure("PRECONDITION", "VISIBLE_TO_PLAYERS", f"{vis} players can see {p}", step)
        return p, near, vis

    def _new_group(self, a, step, side, p, n, kind="infantry"):
        self.gseq += 1
        key = f"G{self.gseq}"
        stuck = any(math.dist(p[:2], z[0][:2]) < z[1] for z in self.stuck_zones)
        self.groups[key] = {"key": key, "side": side.upper() if side != "independent" else "GUER", "alive": n, "pos": list(p),
                            "spawn_pos": list(p), "waypoints": [], "current": 0, "behaviour": "AWARE",
                            "combat_mode": "YELLOW", "speed": "NORMAL", "owner": a["id"], "stuck": stuck,
                            "kind": kind, "spawn_time": self.t}
        a["groups"].append(key)
        return key

    def p_spawn_group(self, step, template, side, position, min_player_distance, require_hidden, max_action_units):
        sig = [template, side, position, min_player_distance, require_hidden, max_action_units]
        c = self._cached(step, sig)
        if c is not None:
            return c
        a = self._a()
        self._fault("spawn_group", step)
        if template not in INF_TEMPLATES:
            raise PrimitiveFailure("INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", f"'{template}' is not a permitted infantry template", step)
        p, near, vis = self._spawn_checks(step, side, position, min_player_distance, require_hidden)
        n = INF_TEMPLATES[template]
        cap = min(max_action_units, self.max_units_per_action)
        if a["unitsCreated"] + n > cap:
            raise PrimitiveFailure("PRECONDITION", "ACTION_UNIT_LIMIT", f"{a['unitsCreated']} + {n} > {cap}", step)
        if self.owned_units_alive() + n > self.max_units_total:
            raise PrimitiveFailure("PRECONDITION", "GLOBAL_UNIT_LIMIT", "", step)
        key = self._new_group(a, step, side, p, 0)
        refs = [["group", key]]
        a["steps"][step] = [sig, {"ok": False, "partial": True}, refs]   # recorded BEFORE units, like SQF
        self._fault("spawn_group_after_group", step)                    # crash mid-way test hook
        self.groups[key]["alive"] = n
        a["unitsCreated"] += n
        res = {"ok": True, "group": key, "count": n, "side": side, "position": _r2(p),
               "nearestPlayerDistAtSpawn": round(near), "visibleToAtSpawn": vis}
        self.push_event("spawned", {"action": a["id"], "group": key, "count": n, "pos": _r2(p)})
        return self._store(step, sig, res, refs)

    def p_spawn_vehicle(self, step, template, side, position, min_player_distance, require_hidden, max_action_units):
        sig = [template, side, position, min_player_distance, require_hidden, max_action_units]
        c = self._cached(step, sig)
        if c is not None:
            return c
        a = self._a()
        self._fault("spawn_vehicle", step)
        if template not in VEH_TEMPLATES:
            raise PrimitiveFailure("INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", f"'{template}' is not a permitted vehicle template", step)
        if len(a["vehicles"]) >= self.max_veh_per_action:
            raise PrimitiveFailure("PRECONDITION", "ACTION_VEHICLE_LIMIT", "", step)
        p, near, vis = self._spawn_checks(step, side, position, min_player_distance, require_hidden)
        if a["unitsCreated"] + VEH_TEMPLATES[template] > min(max_action_units, self.max_units_per_action):
            raise PrimitiveFailure("PRECONDITION", "ACTION_UNIT_LIMIT", "vehicle crew would exceed the action budget", step)
        self.vseq += 1
        vkey = f"V{self.vseq}"
        self.vehicles[vkey] = {"key": vkey, "type": template, "pos": list(p), "alive": True, "owner": a["id"]}
        a["vehicles"].append(vkey)
        crew = VEH_TEMPLATES[template]
        gkey = self._new_group(a, step, side, p, crew, "vehicle")
        a["unitsCreated"] += crew
        res = {"ok": True, "vehicle": vkey, "group": gkey, "crew": crew, "class": template, "position": _r2(p),
               "nearestPlayerDistAtSpawn": round(near), "visibleToAtSpawn": vis}
        self.push_event("spawned", {"action": a["id"], "vehicle": vkey, "group": gkey, "pos": _r2(p)})
        return self._store(step, sig, res, [["vehicle", vkey], ["group", gkey]])

    def _group(self, key, step):
        g = self.groups.get(key)
        if g is None:
            raise PrimitiveFailure("INVALID_ARGUMENT", "UNKNOWN_GROUP", f"no live group '{key}'", step)
        if g["alive"] <= 0:
            raise PrimitiveFailure("PRECONDITION", "GROUP_DEAD", key, step)
        return g

    def p_add_waypoint(self, step, group, position, type, behaviour, combat_mode, speed, completion_radius):
        sig = [group, position, type, behaviour, combat_mode, speed, completion_radius]
        c = self._cached(step, sig)
        if c is not None:
            return c
        self._fault("add_waypoint", step)
        g = self._group(group, step)
        for val, allowed, code in ((type, WP_TYPES, "BAD_WAYPOINT_TYPE"), (behaviour, BEHAVIOURS, "BAD_BEHAVIOUR"),
                                   (combat_mode, COMBAT_MODES, "BAD_COMBAT_MODE"), (speed, SPEEDS, "BAD_SPEED")):
            if str(val).upper() not in allowed:
                raise PrimitiveFailure("INVALID_ARGUMENT", code, str(val), step)
        p = _pos3(position)
        if self.water(p):
            raise PrimitiveFailure("PRECONDITION", "TARGET_IN_WATER", f"waypoint target {_r2(p)} is water", step)
        g["waypoints"].append({"pos": p, "type": type.upper(), "radius": max(5, completion_radius), "speed": speed.upper()})
        res = {"ok": True, "group": group, "index": len(g["waypoints"]), "target": _r2(p)}
        return self._store(step, sig, res, [])

    def p_set_behaviour(self, step, group, behaviour, combat_mode, speed):
        sig = [group, behaviour, combat_mode, speed]
        c = self._cached(step, sig)
        if c is not None:
            return c
        g = self._group(group, step)
        g.update(behaviour=behaviour.upper(), combat_mode=combat_mode.upper(), speed=speed.upper())
        return self._store(step, sig, {"ok": True, "group": group}, [])

    def p_withdraw_group(self, step, group, position):
        sig = [group, position]
        c = self._cached(step, sig)
        if c is not None:
            return c
        g = self._group(group, step)
        p = _pos3(position)
        if self.water(p):
            raise PrimitiveFailure("PRECONDITION", "TARGET_IN_WATER", str(p), step)
        g["waypoints"] = g["waypoints"][: g["current"]] + [{"pos": p, "type": "MOVE", "radius": 30, "speed": "FULL"}]
        return self._store(step, sig, {"ok": True, "group": group, "target": _r2(p)}, [])

    def p_set_objective(self, step, objective_id, name, position, radius, state, create_task):
        sig = [objective_id, name, position, radius, state, create_task]
        c = self._cached(step, sig)
        if c is not None:
            return c
        a = self._a()
        if state not in OBJ_STATES:
            raise PrimitiveFailure("INVALID_ARGUMENT", "BAD_OBJECTIVE_STATE", state, step)
        r = self.objective_upsert(objective_id, name, position, radius, state, "agent")
        refs = [["marker", r["marker"]]] if r["createdMarker"] else []
        if refs:
            a["markers"].append(r["marker"])
        return self._store(step, sig, r, refs)

    def p_send_message(self, step, sender, text):
        sig = [sender, text]
        c = self._cached(step, sig)
        if c is not None:
            return c
        if not text or len(text) > 300:
            raise PrimitiveFailure("INVALID_ARGUMENT", "BAD_TEXT", "text must be 1..300 chars", step)
        self.messages.append(f"{sender}: {text}")
        return self._store(step, sig, {"ok": True}, [])

    def p_zeus_register(self, step):
        a = self._a()
        return {"ok": True, "registered": sum(self.groups[k]["alive"] for k in a["groups"] if k in self.groups), "curators": 1}

    # ---------------------------------------------------------------- objectives
    def objective_upsert(self, oid, name, pos, radius=250, state="enemy", source="agent"):
        mk = "AIZ3_obj_" + oid
        created = mk not in self.markers
        self.markers.add(mk)
        o = self.objectives.setdefault(oid, {"id": oid, "hold": 0, "capturedAt": -1})
        old = o.get("state", "")
        o.update(name=name, pos=_pos3(pos), radius=radius, state=state)
        if old != state:
            if state == "captured":
                o["capturedAt"] = self.t
            self.push_event("objective_state", {"objective": oid, "name": name, "from": old, "to": state}, source)
        return {"ok": True, "objective": oid, "marker": mk, "createdMarker": created, "state": state}

    def force_objective(self, oid, state):
        o = self.objectives.get(oid)
        if not o:
            return {"ok": False, "code": "UNKNOWN_OBJECTIVE"}
        return self.objective_upsert(oid, o["name"], o["pos"], o["radius"], state, "operator_forced")

    # ---------------------------------------------------------------- action runner (mirrors AIZ3_fnc_runAction)
    def run_action(self, aid, skill, version, impl, inputs):
        a = self.ledger.get(aid)
        if a and a["status"] in ("done", "cleaned"):
            return {"event": "reject", "action": aid, "code": "ALREADY_" + a["status"].upper()}
        if self.busy and self.busy != aid and self.t - self.busy_since < 90:
            return {"event": "reject", "action": aid, "code": "BUSY", "busy": self.busy}
        if a is None:
            a = self.ledger[aid] = {"id": aid, "skill": skill, "version": version, "status": "new", "attempt": 0,
                                    "steps": {}, "groups": [], "vehicles": [], "markers": [], "outputs": {},
                                    "error": [], "started": -1, "finished": -1, "unitsCreated": 0}
        a.update(skill=skill, version=version, status="running", started=self.t, error=[])
        a["attempt"] += 1
        self.busy, self.busy_since, self.cur = aid, self.t, aid
        err = []
        try:
            interp = Interpreter(impl, inputs, lambda n, k, args: self.call_primitive(n, k, args), self.players_center)
            a["outputs"].update(interp.run())
        except PrimitiveFailure as e:
            err = e.as_list()
        a["finished"] = self.t
        a["status"] = "failed" if err else "done"
        a["error"] = err
        self.busy = self.cur = ""
        self.push_event("action_" + a["status"], {"action": aid, "skill": skill, "error": err})
        end = self.action_summary(aid)
        end["event"] = "end"
        if self.drop_end_records > 0:
            self.drop_end_records -= 1
            return None     # executed, but the agent never hears about it
        return end

    def action_summary(self, aid):
        a = self.ledger.get(aid)
        if not a:
            return {"action": aid, "exists": False, "ok": True}
        groups = [{"key": k, "exists": k in self.groups, "alive": self.groups[k]["alive"] if k in self.groups else 0,
                   "waypoints": len(self.groups[k]["waypoints"]) if k in self.groups else 0} for k in a["groups"]]
        vehs = [{"key": k, "exists": k in self.vehicles, "alive": self.vehicles.get(k, {}).get("alive", False)} for k in a["vehicles"]]
        return {"ok": True, "action": aid, "exists": True, "skill": a["skill"], "version": a["version"], "status": a["status"],
                "attempt": a["attempt"], "steps": [[k, v[1].get("ok", False), copy.deepcopy(v[1])] for k, v in a["steps"].items()],
                "groups": groups, "vehicles": vehs, "markers": list(a["markers"]), "outputs": copy.deepcopy(a["outputs"]),
                "unitsCreated": a["unitsCreated"], "error": a["error"], "started": a["started"], "finished": a["finished"],
                "busy": self.busy, "now": self.t}

    def cleanup_action(self, aid, only_unseen=True):
        a = self.ledger.get(aid)
        if not a:
            return {"ok": False, "code": "UNKNOWN_ACTION"}
        if self.busy == aid:
            return {"ok": False, "code": "ACTION_RUNNING"}
        kept, deleted = [], 0
        for k in list(a["groups"]):
            g = self.groups.get(k)
            if g and only_unseen and g["alive"] > 0 and self.visible_count(g["pos"]) > 0:
                kept.append(k)
            else:
                deleted += g["alive"] if g else 0
                self.groups.pop(k, None)
        for v in a["vehicles"]:
            self.vehicles.pop(v, None)
        for m in a["markers"]:
            self.markers.discard(m)
        a.update(groups=kept, vehicles=[], markers=[])
        for k in list(a["steps"]):
            if not any(ref[1] in kept for ref in a["steps"][k][2]):
                del a["steps"][k]
        if not kept:
            a["status"] = "cleaned"
        self.push_event("action_cleaned", {"action": aid, "deleted": deleted, "keptVisible": kept})
        return {"ok": True, "deleted": deleted, "keptVisible": kept, "status": a["status"]}

    def abort_action(self, aid):
        a = self.ledger.get(aid)
        if not a:
            return {"ok": False, "code": "UNKNOWN_ACTION"}
        if a["status"] == "running":
            a["status"] = "failed"
            a["error"] = ["TIMEOUT_UNKNOWN", "ABORTED", "aborted by agent after timeout", ""]
        if self.busy == aid:
            self.busy = self.cur = ""
        return self.action_summary(aid)

    # ---------------------------------------------------------------- queries
    def group_info(self, key):
        g = self.groups.get(key)
        if not g:
            return {"ok": False, "code": "UNKNOWN_GROUP", "key": key}
        cur = g["waypoints"][g["current"]]["pos"] if g["current"] < len(g["waypoints"]) else []
        return {"ok": True, "key": key, "side": g["side"], "alive": g["alive"], "pos": _r2(g["pos"]),
                "behaviour": g["behaviour"], "combatMode": g["combat_mode"], "waypoints": len(g["waypoints"]),
                "currentWaypoint": g["current"] + 1, "currentWaypointPos": _r2(cur) if cur else [],
                "ownerAction": g["owner"], "spawnPos": _r2(g["spawn_pos"]),
                "movedFromSpawn": round(math.dist(g["pos"][:2], g["spawn_pos"][:2])), "inVehicle": g["kind"] == "vehicle",
                "isPlayerGroup": False}

    def objectives_list(self):
        out = []
        for o in self.objectives.values():
            pl = sum(1 for p in self.alive_players() if math.dist(p["pos"][:2], o["pos"][:2]) < o["radius"])
            out.append({"id": o["id"], "name": o["name"], "pos": _r2(o["pos"]), "radius": o["radius"], "state": o["state"],
                        "capturedAt": o["capturedAt"], "playersInside": pl, "hostilesInside": 0})
        return out

    def snapshot(self):
        self.snap_seq += 1
        return {
            "snapshot_id": f"S{self.snap_seq}", "t": round(self.t), "daytime": 12.0, "world": "SimAltis", "api_version": "3.0.0-sim",
            "players": [{"uid": p["uid"], "name": p["name"], "alive": p["alive"], "side": p["side"], "group": "X1",
                         "pos": _r2(p["pos"]), "damage": round(p["damage"], 2), "vehicle": "", "behaviour": "AWARE"} for p in self.players],
            "groups": [{k: v for k, v in self.group_info(k).items() if k != "ok"} for k in self.groups if self.groups[k]["alive"] > 0],
            "vehicles": [{"key": v["key"], "type": v["type"], "pos": _r2(v["pos"]), "alive": v["alive"], "side": "EAST",
                          "crew": 0, "damage": 0, "fuel": 1, "ownerAction": v["owner"]} for v in self.vehicles.values()],
            "objectives": self.objectives_list(), "last_event_seq": self.event_seq,
            "recent_events": self.events[-15:], "actions": [[k, a["status"], a["skill"]] for k, a in self.ledger.items()][-15:],
            "budgets": {"v3_units_alive": self.owned_units_alive(), "max_units_total": self.max_units_total,
                        "max_units_per_action": self.max_units_per_action, "max_vehicles_per_action": self.max_veh_per_action,
                        "busy_action": self.busy},
        }

    # ---------------------------------------------------------------- time
    def advance(self, dt, step=5.0):
        t_end = self.t + dt
        while self.t < t_end:
            self.t += step
            for g in self.groups.values():
                if g["alive"] <= 0 or g["stuck"] or g["current"] >= len(g["waypoints"]):
                    continue
                wp = g["waypoints"][g["current"]]
                spd = SPEED.get(wp["speed"], 1.6) * (5 if g["kind"] == "vehicle" else 1)
                d = math.dist(g["pos"][:2], wp["pos"][:2])
                if d <= wp["radius"]:
                    g["current"] += 1
                    continue
                f = min(1.0, spd * step / d)
                g["pos"] = [g["pos"][0] + (wp["pos"][0] - g["pos"][0]) * f, g["pos"][1] + (wp["pos"][1] - g["pos"][1]) * f, 0.0]
            self._combat(step)
            self._objective_tick(step)

    def _objective_tick(self, step):
        """Same rule as AIZ3_fnc_objectiveTick: players inside, <= 1 hostile, held 20 s -> captured."""
        for o in self.objectives.values():
            if o["state"] not in ("enemy", "contested", "neutral", "lost"):
                continue
            inside = [p for p in self.alive_players() if math.dist(p["pos"][:2], o["pos"][:2]) < o["radius"]]
            hostiles = sum(g["alive"] for g in self.groups.values()
                           if g["side"] != "WEST" and math.dist(g["pos"][:2], o["pos"][:2]) < o["radius"])
            if inside and hostiles <= 1:
                o["hold"] = o.get("hold", 0) + step
                if o["hold"] >= 20:
                    o["hold"] = 0
                    self.objective_upsert(o["id"], o["name"], o["pos"], o["radius"], "captured", "engine")
            else:
                o["hold"] = 0

    def _combat(self, step):
        self._combat_clock += step
        if self._combat_clock < 30:
            return
        self._combat_clock = 0
        for g in self.groups.values():
            if g["alive"] <= 0 or g["side"] == "WEST":
                continue
            for p in self.alive_players():
                if math.dist(g["pos"][:2], p["pos"][:2]) < 250:
                    g["alive"] -= 1
                    self.push_event("killed", {"kind": "unit", "side": g["side"], "ownerAction": g["owner"], "killerIsPlayer": True,
                                               "killerSide": "WEST", "pos": _r2(g["pos"])})
                    p["damage"] = min(1.0, p["damage"] + 0.06)
                    if p["damage"] >= 1.0:
                        p["alive"] = False
                        self.push_event("killed", {"kind": "player", "side": "WEST", "ownerAction": "", "killerIsPlayer": False,
                                                   "killerSide": g["side"], "pos": _r2(p["pos"])})
                    break
