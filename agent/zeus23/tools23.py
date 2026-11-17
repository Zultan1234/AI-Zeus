"""V023 tools and the rules wrapped around every tool call.

New or replaced tools: attach_object, detach_object, attachments, map_features, directions, mark, place_intel (a
vehicle can hold the intel), plus V022's.
Rules (checked before a tool runs; the brain is told why when something is refused):
  * no pop-in: outside a reply to a player who asked for something, nothing is created at a player's position or where
    a player can see it (the mission is asked);
  * a vehicle given to a player is his: it is not replaced, moved away or deleted unless he asks;
  * an NPC who leads walks to the real destination, never "to the player", and the route is drawn on the map;
  * the camera may also be used to verify (attachments, placements, scenes), at most once every 40 s, never in a fight.
"""
from __future__ import annotations

import json
import math
import re
import time
import types

from zeus5.runtime import cprint
from zeus23.world23 import Markers

KEY = re.compile(r"^[A-Z]{1,3}\d{1,5}$")
CREATE = {"spawn_vehicle", "spawn_units", "place_units", "place_intel", "build_scene", "place_composition", "arsenal_box",
          "garrison_building", "scatter_props", "encounter"}
EXEMPT = ("operator", "controller18", "comms18", "pilot", "brain:ack", "v023")
ASKED_RX = re.compile(r"\b(spawn|give|get me|bring|drop|place|put|make|build|create|need|want|can (you|i)|could you|send|"
                      r"crate|vehicle|car|truck|quad|heli|box|ammo)\b", re.I)
CHANGE_RX = re.compile(r"\b(replace|swap|another|different|other one|remove|delete|get rid|change|wrong|not this|move it|"
                       r"move the)\b", re.I)
WHERE = ["bed", "roof", "back", "front", "side", "under", "inside"]

T23 = {
    "attach_object": {"description": "Attach an object to a vehicle (or any object to another) BY KEY - e.g. a crate into the bed "
                                     "of a pickup. object and vehicle are keys from lookup / spawn results (V20, T16, V8). where: "
                                     "bed (load bed of a pickup or truck), roof, back (behind it), front, side, under (slung "
                                     "under a helicopter), inside (hidden in it). The game is asked afterwards whether it really "
                                     "is attached; only say it is when this says ATTACHED (verified).",
                      "input_schema": {"type": "object", "properties": {
                          "object": {"type": "string"}, "vehicle": {"type": "string"},
                          "where": {"type": "string", "enum": WHERE},
                          "orient": {"type": "string", "enum": ["normal", "upside_down", "sideways"]},
                          "player": {"type": "string"}}, "required": ["object", "vehicle"]}},
    "detach_object": {"description": "Take an attached object off (by key); it is put down behind the vehicle.",
                      "input_schema": {"type": "object", "properties": {"object": {"type": "string"},
                                                                         "player": {"type": "string"}}, "required": ["object"]}},
    "attachments": {"description": "What is attached to what right now (read from the game). keys = check only these; "
                                   "empty = everything near the players.",
                    "input_schema": {"type": "object", "properties": {"keys": {"type": "array", "items": {"type": "string"}}}}},
    "map_features": {"description": "Where this map REALLY has docks/harbours, industry, fuel, military, airfield, church, "
                                    "hospital, castle, market, lighthouse, power, quarry, stadium. Returns handles like "
                                    "feature:docks@Kavala that any location argument accepts. Use it before placing anything "
                                    "that belongs somewhere specific (a dock scene goes on real piers, not in a field).",
                     "input_schema": {"type": "object", "properties": {
                         "kind": {"type": "string", "enum": ["docks", "industry", "fuel", "military", "airfield", "church", "hospital",
                                                             "castle", "market", "lighthouse", "power", "quarry", "stadium"]},
                         "near": {"type": "string"}}, "required": ["kind"]}},
    "directions": {"description": "Real directions from one place to another for a player or an NPC guide: distance, compass "
                                  "direction, places passed on the way and what is there; optionally draws the route on the map "
                                  "(mark=true). Use this before anyone explains the way - never guess left/right.",
                   "input_schema": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"},
                                                                      "mark": {"type": "boolean"}, "label": {"type": "string"}},
                                    "required": ["from", "to"]}},
    "mark": {"description": "Put ONE purposeful marker on the players' map (objective, meet, rally, danger, route, extract, target, "
                            "info) - the same purpose+subject moves its old marker instead of adding clutter. remove=true takes "
                            "it away when it is done. route needs 'to' as well (draws a line).",
             "input_schema": {"type": "object", "properties": {
                 "purpose": {"type": "string", "enum": list(Markers.STYLE)}, "at": {"type": "string"},
                 "to": {"type": "string"}, "label": {"type": "string"}, "subject": {"type": "string"},
                 "remove": {"type": "boolean"}}, "required": ["purpose", "at"]}},
}


def install(ctx, cfg, v):
    import zeus_v020 as z  # noqa: PLC0415
    tools = ctx["tools"]
    T = z.T
    old_place_intel = dict(T.get("place_intel") or {})
    T.update(T23)
    if old_place_intel:
        pi = json.loads(json.dumps(old_place_intel))
        pi["description"] = (pi.get("description", "") + " V023: location may be a VEHICLE key (V56) - the intel is then IN the "
                             "vehicle and players search it with hold-space at the doors; say where in it with 'hidden_in' "
                             "(e.g. 'taped under the dash').")
        pi.setdefault("input_schema", {}).setdefault("properties", {})["hidden_in"] = {"type": "string"}
        T["place_intel"] = pi
    z.META |= {"attachments", "map_features", "directions", "mark", "attach_object", "detach_object"}   # repeatable
    v["attachments"] = v.get("attachments")
    v["markers"] = Markers()
    v.setdefault("delivered", {})
    v["look_t"] = 0.0

    def add(name, fn):
        setattr(tools, "t_" + name, types.MethodType(fn, tools))

    def key_of(self, s, who=""):
        """A key from a key, a registry name, or 'player:x' (his vehicle)."""
        s = str(s or "").strip()
        if KEY.match(s.upper()):
            return s.upper()
        reg = self.ctx.get("registry")
        if reg is not None:
            hits = [h for h in reg.lookup(s, 4) if h.get("key")]
            if hits:
                return hits[0]["key"]
        return s if s.startswith("player:") else ""

    # ------------------------------------------------------------ attach
    def t_attach_object(self, a, who):
        ok_, vk = key_of(self, a["object"], who), key_of(self, a["vehicle"], who)
        if not ok_ or not vk:
            return ("WHICH: give KEYS (from lookup or the spawn result), e.g. object V20, vehicle V8. "
                    f"Could not find '{a['object'] if not ok_ else a['vehicle']}'.")
        where = a.get("where") or ""
        r = self._q(f"[{json.dumps(ok_)}, {json.dumps(vk)}, {json.dumps(where)}, {json.dumps(a.get('orient') or 'normal')}] call AIZ23_fnc_attach",
                    timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        att = v.get("attachments")
        if att is not None and r.get("verified"):
            att.set(r["okey"], r["vkey"], r["object"], r["vehicle"], r["where"])
        reg = self.ctx.get("registry")
        if reg is not None:
            try:
                reg.event("attached", f"{r['object']} ({r['okey']}) attached to {r['vehicle']} ({r['vkey']}), {r['where']}", r["okey"], "director")
            except Exception:                              # noqa: BLE001
                pass
        if not r.get("verified"):
            return f"NOT_VERIFIED: the game does not report {r['okey']} attached to {r['vkey']} - do not say it is"
        return (f"ATTACHED (verified in the game): {r['object']} ({r['okey']}) is attached to {r['vehicle']} ({r['vkey']}), "
                f"{r['where']}. It moves with the vehicle.")

    def t_detach_object(self, a, who):
        k = key_of(self, a["object"], who)
        if not k:
            return f"WHICH: no key for '{a['object']}' - use attachments to see what is attached"
        r = self._q(f"[{json.dumps(k)}] call AIZ23_fnc_detach", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"{(r or {}).get('code', 'FAILED') if isinstance(r, dict) else 'FAILED'}"
        att = v.get("attachments")
        if att is not None:
            att.set(r["okey"], "")
        return f"DETACHED {r['object']} ({r['okey']}) from {r['vehicle']} ({r['vkey']}); it is on the ground behind it"

    def t_attachments(self, a, who):
        keys = [key_of(self, k) for k in a.get("keys") or []]
        keys = [k for k in keys if k]
        r = self._q(f"[{json.dumps(keys)}] call AIZ23_fnc_attachments", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        att = v.get("attachments")
        if att is not None:
            att.refresh(r.get("items"), set(keys) if keys else None)
        rows = r.get("items") or []
        if not rows:
            return "nothing attached" + (f" ({', '.join(keys)} lie free)" if keys else " near the players")
        return "\n".join(f"{o} ({ok}) " + (f"attached to {vn} ({vk}){', ' + w if w else ''}" if vk else "NOT attached")
                         for ok, o, vk, vn, w in rows)

    # ------------------------------------------------------------ map knowledge
    def t_map_features(self, a, who):
        mf = v.get("features")
        if mf is None or not mf.ready:
            return "NOT_READY: the map survey has not run yet (it runs once when the mission is up)"
        near = None
        if a.get("near"):
            try:
                near = list(self._loc(a["near"])[:2])
            except ValueError:
                near = None
        return mf.describe(a["kind"], near)

    def t_directions(self, a, who):
        try:
            p0 = list(self._loc(a["from"])[:2])
            p1 = list(self._loc(a["to"])[:2])
        except ValueError as e:
            return f"INVALID: {e}"
        d = math.dist(p0, p1)
        brg = (math.degrees(math.atan2(p1[0] - p0[0], p1[1] - p0[1])) + 360) % 360
        from zeus_v020 import compass  # noqa: PLC0415
        steps, seen = [], set()
        n = max(1, int(d // 400))
        for i in range(1, n + 1):
            pt = [p0[0] + (p1[0] - p0[0]) * i / (n + 1), p0[1] + (p1[1] - p0[1]) * i / (n + 1)]
            try:
                near = self.state.places_near(pt, 1)
            except Exception:                              # noqa: BLE001
                near = []
            for row in near or []:
                nm = row[1] if isinstance(row, (list, tuple)) else row.get("name")
                dd = row[0] if isinstance(row, (list, tuple)) else 0
                if nm and nm not in seen and dd < 700:
                    seen.add(nm)
                    steps.append(f"past {nm} (about {int(math.dist(p0, pt))} m in)")
        mf = v.get("features")
        dest = ""
        if mf is not None and mf.ready:
            try:
                nm = self.state.places_near(p1, 1)
                town = (nm[0][1] if isinstance(nm[0], (list, tuple)) else nm[0].get("name")) if nm else ""
                has = mf.has(town) if town else []
                dest = f" The destination is in/near {town}" + (f" (it has: {', '.join(has)})" if has else "") + "." if town else ""
            except Exception:                              # noqa: BLE001
                dest = ""
        out = (f"From {a['from']} to {a['to']}: {int(d)} m, heading {compass(brg)} ({int(brg)} deg)."
               + (" On the way: " + "; ".join(steps[:5]) + "." if steps else "") + dest)
        if a.get("mark"):
            out += " " + t_mark(self, {"purpose": "route", "at": a["from"], "to": a["to"], "label": a.get("label") or f"to {a['to']}",
                                       "subject": f"{a['from']}->{a['to']}"}, who)
        return out

    def t_mark(self, a, who):
        mk = v["markers"]
        purpose = a["purpose"]
        subject = str(a.get("subject") or a.get("label") or a["at"])
        name = mk.name_for(purpose, subject)
        if a.get("remove"):
            self._q(f"[[{json.dumps(name)}, {json.dumps(name + '_l')}]] call AIZ11_fnc_mapDelete", timeout=6)
            mk.items.pop(name, None)
            return f"marker {name} removed"
        try:
            p = list(self._loc(a["at"])[:2])
        except ValueError as e:
            return f"INVALID: {e}"
        typ, col = Markers.STYLE.get(purpose, Markers.STYLE["info"])
        label = str(a.get("label") or purpose)[:48]
        items = []
        if purpose == "route" and a.get("to"):
            try:
                p1 = list(self._loc(a["to"])[:2])
            except ValueError as e:
                return f"INVALID: {e}"
            mid = [(p[0] + p1[0]) / 2, (p[1] + p1[1]) / 2]
            ln = math.dist(p, p1) / 2
            dirn = (math.degrees(math.atan2(p1[0] - p[0], p1[1] - p[1])) + 360) % 360
            items.append([name + "_l", "RECTANGLE", "", col, mid, [4, ln], "", 0.8, "Solid", dirn])
            items.append([name, "ICON", "mil_end", col, p1, [1, 1], label, 1, "Solid", 0])
        else:
            items.append([name, "ICON", typ, col, p, [1, 1], label, 1, "Solid", 0])
        r = self._q(f"[{json.dumps(items)}] call AIZ11_fnc_mapDraw", timeout=6)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        mk.items[name] = {"purpose": purpose, "subject": subject, "label": label, "pos": [round(x) for x in p], "t": time.time()}
        return f"marker '{label}' ({purpose}) at {[round(x) for x in p]}" + (" with the route drawn" if purpose == "route" else "")

    # ------------------------------------------------------------ intel inside a vehicle
    old_intel = tools.t_place_intel

    def t_place_intel(self, a, who):
        loc = str(a.get("location") or "").strip()
        k = loc.upper() if KEY.match(loc.upper()) and loc.upper().startswith("V") else ""
        if not k and str(a.get("on") or "").upper().startswith("V") and KEY.match(str(a.get("on")).upper()):
            k = str(a["on"]).upper()
        if not k:
            return old_intel(a, who)
        reveal = list(self._loc(a["reveals"])[:2]) if a.get("reveals") else []
        title = a.get("title") or "documents"
        hid = a.get("hidden_in") or "in the cab"
        r = self._q(f"[{json.dumps(k)}, {json.dumps(title)}, {json.dumps(a.get('text') or '')}, {json.dumps(reveal)}, "
                    f"{json.dumps(hid)}] call AIZ23_fnc_vehicleIntel", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        self._register("intel", f"{k}-intel", title, f"{title} hidden {hid} of {r.get('vehicle')} ({k}): {str(a.get('text'))[:100]}",
                       "intel", "", r.get("pos"), k)
        return (f"intel '{title}' is now {hid} of the {r.get('vehicle')} ({k}) at {r.get('pos')}: players get the prompt "
                f"'Search the {r.get('vehicle')}' at its doors (hold space). It is IN the vehicle - nothing lies on the ground.")

    # ------------------------------------------------------------ locations: feature handles and live keys
    old_loc = tools._loc

    def _loc(self, val, a=None):
        sv = str(val).strip() if isinstance(val, str) else ""
        if sv.lower().startswith("feature:"):
            mf = v.get("features")
            p = mf.resolve(sv) if mf is not None else None
            if p is None:
                raise ValueError(f"unknown feature {sv!r} - map_features lists the real ones (e.g. feature:docks@Kavala)")
            return [float(p[0]), float(p[1])]
        if re.fullmatch(r"OBJ\d+", sv.upper()):
            sv = "objective:" + sv.upper()
            return old_loc(sv, a)
        if KEY.match(sv.upper()) and sv.upper()[0] in "VTKNPC" and not sv.isdigit():
            r = self._q(f'private _o = [{json.dumps(sv.upper())}] call AIZ11_fnc_objOf; if (isNull _o) then {{[]}} else {{getPosATL _o}}',
                        timeout=5)
            if isinstance(r, list) and len(r) >= 2 and (r[0] or r[1]):
                return [float(r[0]), float(r[1])]
        return old_loc(val, a)

    tools._loc = types.MethodType(_loc, tools)

    for n, f in (("attach_object", t_attach_object), ("detach_object", t_detach_object), ("attachments", t_attachments),
                 ("map_features", t_map_features), ("directions", t_directions), ("mark", t_mark), ("place_intel", t_place_intel)):
        add(n, f)

    # ------------------------------------------------------------ the rules around every call
    inner = tools.run

    def run(name, args, agent_name="director"):
        args = dict(args or {})
        an = str(agent_name or "")
        if not an.startswith(EXEMPT) and not tools.god(an):
            why = _check(ctx, v, tools, name, args, an)
            if why:
                cprint("warn", f"V023 rule: {name} -> {why[:120]}")
                return why
        if name == "look" and an.startswith("chat"):
            out = inner(name, args, an)
            if str(out).startswith("REFUSED: no player asked to look"):
                now = time.time()
                if now - v["look_t"] >= 40 and not _in_fight(ctx):
                    v["look_t"] = now
                    return inner(name, args, "director")     # V023: verifying with the camera is allowed, rarely
            return out
        out = inner(name, args, agent_name)
        return _after(ctx, v, name, args, an, out)

    tools.run = run


def _in_fight(ctx) -> bool:
    try:
        t = (ctx["state"].snapshot() or {}).get("tension") or {}
        return bool(t.get("closeHostiles") or str(t.get("contactBearing") or "none") != "none")
    except Exception:                                      # noqa: BLE001
        return False


def _turn(ctx) -> dict:
    """What the brain is doing on THIS thread (NPC chat runs on another thread and has no turn: it never 'was asked')."""
    import threading  # noqa: PLC0415
    return (ctx.get("v023_turns") or {}).get(threading.get_ident()) or {}


def set_turn(ctx, turn: dict | None):
    import threading  # noqa: PLC0415
    ctx.setdefault("v023_turns", {})[threading.get_ident()] = turn or {}


def _check(ctx, v, tools, name, args, agent) -> str:
    turn = _turn(ctx)
    asked = turn.get("kind") == "chat" and bool(ASKED_RX.search(turn.get("text") or ""))
    if name in CREATE:
        loc = str(args.get("location") or args.get("at") or args.get("near") or args.get("where") or "")
        if loc.lower().startswith("player:") and not asked:
            return ("REFUSED (no pop-in): nobody asked for this right here, so it must not appear next to a player. Place it out "
                    "of sight - ahead of them, inside a building, behind cover (sites with min_m 150, map_features) - or, for "
                    "something that should already have been there, put it where they have not looked yet.")
        if not asked and loc and not loc.lower().startswith("player:"):
            try:
                pos = list(tools._loc(loc)[:2])
                r = tools._q(f"[{json.dumps(pos)}] call AIZ23_fnc_seen", timeout=5)
                if isinstance(r, dict) and int(r.get("seen") or 0) > 0:
                    return ("REFUSED (no pop-in): a player can see that spot right now. Choose a spot out of their sight (sites "
                            "near it with min_m, a building, the far side of a hill) or wait until they move on.")
            except Exception:                              # noqa: BLE001
                pass
    if name in ("replace_vehicle", "delete_object", "move_vehicle", "place_vehicle"):
        tgt = str(args.get("vehicle") or args.get("target") or "").upper()
        own = v["delivered"].get(tgt)
        if own and time.time() - own["t"] < 1800:
            said = turn.get("text") or ""
            if not (turn.get("kind") == "chat" and turn.get("who") == own["who"] and (CHANGE_RX.search(said) or name == "move_vehicle")):
                return (f"REFUSED: {tgt} was given to {own['who']} and he did not ask to change it. Leave it as it is; if "
                        "something about it seems off, ask him.")
    if name == "puppet" and str(args.get("state")) in ("lead", "goto") and str(args.get("to") or "").lower().startswith("player:") \
            and str(args.get("state")) == "lead":
        return ("REFUSED: 'lead' walks the NPC TO THE DESTINATION while the player follows - 'to' must be where they are going "
                "(an objective, a key, grid:xxxyyy, feature:docks@Town), not the player. Use directions first to know the way.")
    return ""


def _after(ctx, v, name, args, agent, out):
    s = str(out)
    turn = _turn(ctx)
    if name == "spawn_vehicle" and "spawned" in s and turn.get("kind") == "chat":
        m = re.search(r"key (V\d+)", s)
        loc = str(args.get("location") or "")
        if m and (loc.startswith("player:") or ASKED_RX.search(turn.get("text") or "")):
            v["delivered"][m.group(1)] = {"who": turn.get("who") or loc.split(":", 1)[-1], "t": time.time()}
    if name == "replace_vehicle" and "replaced by" in s:
        m = re.search(r"\((V\d+)\) replaced by .*\((V\d+)\)", s)
        if m and m.group(1) in v["delivered"]:
            v["delivered"][m.group(2)] = v["delivered"].pop(m.group(1))
    if name == "puppet" and str(args.get("state")) == "lead" and "MOVING" in s and args.get("to"):
        try:
            ctx["tools"].t_mark({"purpose": "route", "at": str(args.get("npc")), "to": str(args["to"]),
                                 "label": "follow your guide", "subject": f"lead {args.get('npc')}"}, "v023")
        except Exception:                                  # noqa: BLE001
            pass
    att = v.get("attachments")
    if name in ("lookup", "sitrep") and att is not None:
        extra = [att.line(k) for k in dict.fromkeys(re.findall(r"\b[VTK]\d{1,5}\b", s))]
        extra = [x for x in extra if x]
        if extra:
            out = s + "\nATTACHMENTS (from the game): " + "; ".join(extra)
    return out
