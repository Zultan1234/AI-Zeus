"""Granting (D2 §8, WP7): a final decision's allowed intents become real actions - but only what the current acting
level allows. Below a verb's level the intent stays a shadow ("would"), exactly as in WP0.

Every world change goes to the executor as an Intent made here (ST-6: intents come from gm.desk). Every line goes
through the voice (gm.speak.voice: silence gate, rendering, post-check, outbox). A Zeus line about a request says
only what an action record supports: "your quad is at the motor pool" is said after the spawn is committed, never
before.
"""
from __future__ import annotations

import math

from gm.desk import intents

LANE = {"policy (request rule)": "reply", "policy (reply rule)": "reply"}


def _d(a, b):
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


class Granter:
    def __init__(self, hands, world, standing: dict, say=None, rec=None):
        self.h, self.w, self.say, self.rec = hands, world, say or (lambda *a: None), rec
        self.base = (standing or {}).get("base.json") or {"pos": [15193, 17347], "radius_m": 400, "motor_pool": []}
        self.followups: dict = {}         # action id -> (kind, fill, purpose, decision)
        self.given: dict = {}             # player name -> the action id of the vehicle given to him at base
        self.word = None                  # callable(ctx, on_text) set by the Session: the model writes Zeus's line
        self.posts = {}

    # ---------------------------------------------------------------- one decision
    def grant(self, d: dict, asmt: dict, now: float) -> list:
        """-> one result per intent: {"verb", "result": "sent a-..|shadow ...|dropped ..."}."""
        out = []
        if d.get("outcome") not in ("ACT", "SPEAK"):
            return out
        lane = LANE.get(d.get("decided_by"), "deliberate")
        for n, it in enumerate(d.get("intents") or []):
            if it.get("vetoes"):
                out.append({"verb": it.get("verb"), "result": "vetoed"})
                continue
            verb = it.get("verb")
            fn = getattr(self, "_" + str(verb), None)
            if fn is None:
                out.append({"verb": verb, "result": f"shadow: {verb} has no granting rule"})
                continue
            try:
                res = fn(it, d, f"{d['id']}:{n}", lane, asmt, now)
            except (KeyError, ValueError, TypeError) as e:
                res = f"not granted: {e}"
            out.append({"verb": verb, "result": res})
        if self.rec is not None and out:
            self.rec.write("intent", decision=d["id"], results=out, level=self.h.levels.current())
        return out

    def _submit(self, verb, purpose, lane, decision, **params) -> str:
        if not self.h.can(verb) and lane != "selftest":
            return f"shadow: level {self.h.levels.current()} does not allow {verb}"
        r = self.h.ex.submit(intents.make(verb, purpose, lane, decision=decision, **params))
        if isinstance(r, dict):
            return f"not granted: {r.get('refused') or 'duplicate of ' + str(r.get('duplicate_of'))}"
        return f"sent {r.id}"

    def _gid(self, it) -> str:
        g = self.w.group(it.get("group"))
        if g is None:
            raise ValueError(f"no group {it.get('group')!r}")
        return str(g["id"])

    # ---------------------------------------------------------------- verbs
    def _move_group(self, it, d, purpose, lane, asmt, now):
        if "pos" not in it:
            return "not granted: no destination"
        return self._submit("move_group", purpose, lane, d["id"], group=self._gid(it), pos=it["pos"],
                            mode=str(it.get("mode") or "move"), posture=it.get("posture") or {})

    def _rest_group(self, it, d, purpose, lane, asmt, now):
        gid = self._gid(it)
        post = self.h.ex.posts.get(gid) or {"pos": self.w.posts.get(gid), "route": []}
        if not post.get("pos"):
            return "not granted: no recorded post"
        return self._submit("rest_group", purpose, lane, d["id"], group=gid, pos=post["pos"], route=post.get("route") or [],
                            posture=post.get("posture") or {})

    def _set_posture(self, it, d, purpose, lane, asmt, now):
        return self._submit("set_posture", purpose, lane, d["id"], group=self._gid(it), posture=it.get("posture") or {})

    def _patrol_route(self, it, d, purpose, lane, asmt, now):
        pts = []
        for p in it.get("points") or []:
            pos = self.w.resolve(p) if isinstance(p, str) else p
            if pos is None:
                return f"not granted: unknown route point {p!r}"
            pts.append(pos)
        return self._submit("patrol_route", purpose, lane, d["id"], group=self._gid(it), points=pts,
                            cycle=bool(it.get("cycle", True)), posture=it.get("posture") or {})

    def _spawn_group(self, it, d, purpose, lane, asmt, now):
        if "pos" not in it:
            return "not granted: no place"
        size = str(it.get("size") or "team")
        stance = str(it.get("stance") or {"garrison": "garrison", "patrol": "patrol"}.get(str(it.get("role")), "hold"))
        verb = "garrison_building" if stance == "garrison" else "spawn_group"
        side = ((self.h.style.get("factions") or {}).get("enemy_side")) or "east"
        return self._submit(verb, purpose, lane, d["id"], side=side, size=size, stance=stance, pos=it["pos"],
                            radius=60, count={"pair": 2, "team": 4, "squad": 8}.get(size, 4))

    # ---------------------------------------------------------------- V020 set pieces and services (batch 2)
    def _enemy_side(self):
        return ((self.h.style.get("factions") or {}).get("enemy_side")) or "east"

    def _piece(self, it, d, purpose, lane, asmt, now):
        v = it["verb"]
        if "pos" not in it:
            return "not granted: no place"
        p = {k: it[k] for k in ("size", "count", "missions", "radius", "marked", "type", "name", "guards", "survivors",
                                "escort") if k in it}
        if v == "convoy" and "vehicles" in it:
            p["count"] = it["vehicles"]
        if v in ("qrf", "convoy"):
            if "from_pos" not in it:
                return "not granted: no starting place"
            p["from"] = it["from_pos"]
        return self._submit(v, purpose, lane, d["id"], side=self._enemy_side(), pos=it["pos"], **p)

    _qrf = _convoy = _mortar_team = _sniper_team = _vehicle_patrol = _road_ambush = _ied = _minefield = _hvt = \
        _downed_aircraft = _piece

    def _requester(self, d):
        who = str((d.get("line") or {}).get("who") or "")
        p = next((x for x in self.w.alive_players() if str(x.get("name")) == who), None)
        return who, p

    def _v020_order(self, it, d, purpose, lane, asmt, now):
        """owner 2026-11-16: V020's own tools carry the order out (gm/v020tools via the app)."""
        if getattr(self, "v20", None) is None:
            return "not granted: the V020 tools are off"
        who = str((d.get("line") or {}).get("who") or "")
        return self.v20(str(it.get("order") or ""), who, d)

    def _set_environment(self, it, d, purpose, lane, asmt, now):
        return self._submit("set_environment", purpose, "reply", d["id"],
                            **{k: it[k] for k in ("hour", "minute", "overcast", "rain", "fog") if k in it})

    def _player_state(self, it, d, purpose, lane, asmt, now):
        who, _ = self._requester(d)
        return self._submit("player_state", purpose, "reply", d["id"], player=str(it.get("player") or who), action=it.get("action"))

    def _arsenal_box(self, it, d, purpose, lane, asmt, now):
        who, p = self._requester(d)
        if p is None:
            return "not granted: no player position"
        pos = [p["pos"][0] + 4, p["pos"][1] + 4]
        return self._submit("arsenal_box", purpose, "reply", d["id"], pos=pos, kind=str(it.get("kind") or "full"))

    def _release_intel(self, it, d, purpose, lane, asmt, now):
        if not self.h.can("speak"):
            return f"shadow: level {self.h.levels.current()} does not allow speech"
        r = self.h.voice.release_intel(str(it.get("fact") or ""), str(it.get("where") or ""), str(it.get("source") or "a report"),
                                       purpose, asmt=asmt, decision=d["id"])
        return f"dropped: {r['dropped']}" if isinstance(r, dict) and "dropped" in r else (
            f"sent {r.id}" if not isinstance(r, dict) else f"not granted: {r.get('refused')}")

    def _spawn_vehicle(self, it, d, purpose, lane, asmt, now):
        side = "west"
        words = str(it.get("what") or it.get("kind") or "quad")
        cls = self.h.packs.class_for_words(words, side) or self.h.packs.class_for_words("quad", side) or "B_Quadbike_01_F"
        label = next((k for k in ("hatchback", "quad", "offroad", "pickup", "van", "truck", "mrap", "humvee", "hunter", "jeep",
                                  "car") if k in words.lower()), "quad")
        if it.get("at") == "motor_pool":
            # owner 2026-11-16: at base the vehicle appears about 12 m in front of the player who asked, even in view;
            # the mission's at_base guard keeps this inside the base area. The player's previous empty vehicle goes.
            who = str(it.get("who") or "")
            p = next((x for x in self.w.alive_players() if str(x.get("name")) == who), None) or \
                (self.w.alive_players() or [None])[0]
            if p is None:
                return "not granted: no player position"
            self._replace_previous(who, d, now)
            res = self._submit("spawn_vehicle", purpose, "reply", d["id"], **{"class": cls, "pos": p["pos"], "crewed": False,
                               "side": side, "guard": "at_base", "base_m": 600, "what": label})
            if res.startswith("sent "):
                self.followups[res[5:]] = ("vehicle_at_base", {"what": label, "who": who, "spots": [], "try": 0}, purpose, d["id"])
            return res
        if "pos" not in it:
            return "not granted: no place for the vehicle"
        res = self._submit("spawn_vehicle", purpose, "reply", d["id"], **{"class": cls, "pos": it["pos"], "crewed": False,
                           "side": side, "guard": "far", "what": label})
        if res.startswith("sent "):
            self.followups[res[5:]] = ("vehicle_field", {"what": label, "spots": [], "try": 0}, purpose, d["id"])
        return res

    def _replace_previous(self, who: str, d, now):
        """One requested vehicle per player at base: the previous one is removed when a new one is asked for (the
        mission never removes a vehicle with a player in it)."""
        old = self.given.pop(who, None)
        if old:
            self._submit("remove", f"{d['id']}:replace:{old}", "reply", d["id"], tag=old, unseen_only=False)

    def _motor_pool_spots(self) -> list:
        """standing/base.json motor_pool spots first; otherwise a ring around the base (120-220 m), nearest first. Each is
        tried in turn: the mission's los_only guard refuses a spot a player can see, and the next one is tried."""
        spots = [s for s in self.base.get("motor_pool") or [] if isinstance(s, list) and len(s) >= 2]
        b = self.base.get("pos") or [15193, 17347]
        if not spots:
            spots = [[round(b[0] + r * math.sin(math.radians(a))), round(b[1] + r * math.cos(math.radians(a)))]
                     for r in (120, 220) for a in range(0, 360, 45)]
        players = [p["pos"] for p in self.w.alive_players()]
        if players:
            c = players[0]
            spots = sorted([s for s in spots if min(_d(s, p) for p in players) >= 25], key=lambda s: _d(s, c))
        return spots[:12]

    def _speak(self, it, d, purpose, lane, asmt, now):
        if not self.h.can("speak"):
            return f"shadow: level {self.h.levels.current()} does not allow speech"
        if it.get("voice") == "hq":
            r = self.h.voice.hq_answer(str(it.get("answers") or "enemy_presence"), str(it.get("about") or ""), purpose,
                                       asmt=asmt, decision=d["id"], to=str((d.get("line") or {}).get("who") or ""))
        else:
            p = str(it.get("purpose") or "")
            if "after it exists" in p:
                return "waits for the vehicle (said after the spawn is committed)"
            kind = "vehicle_no" if "short no" in p else ("cannot" if "cannot" in p else "banter")
            if self.word is not None:
                ctx = self.word_context(d, p, kind)
                self.word(ctx, lambda text, d=d, purpose=purpose, kind=kind, asmt=asmt: self._said_word(text, d, purpose, kind, asmt))
                return "asked the model for Zeus's words"
            r = self.h.voice.zeus(kind, purpose, reply=bool(it.get("reply")), asmt=asmt, decision=d["id"],
                                  to=str((d.get("line") or {}).get("who") or ""))
        if isinstance(r, dict):
            return f"dropped: {r.get('dropped') or r.get('refused')}"
        return f"sent {r.id}"

    # ---------------------------------------------------------------- Zeus's own words (Word)
    CANNOT_YET = ["full operations with several objectives, a briefing and a debrief (single set pieces like a downed aircraft or an HVT hunt are possible)", "helicopter or truck transport",
                  "screenshots and the AI camera", "building camps, checkpoints or roadblocks", "real voice over the radio"]

    def can_do_now(self) -> list:
        lv = self.h.levels.current()
        out = []
        if lv >= 2:
            out += ["answer you out of character in global chat", "let HQ (Overlord) answer questions on side chat",
                    "pass HQ intel about the enemy now and then", "move or re-task the enemy groups that are out there"]
        if lv >= 3:
            out += ["give you a vehicle at base, right in front of you (quad, hatchback, offroad, van, truck, MRAP)",
                    "heal or revive you, turn stamina off, change the time of day or the weather, drop an arsenal or ammo box",
                    "set up a quick reaction force, a convoy, a mortar team, a sniper team, an armed vehicle patrol, a road "
                    "ambush, an IED or a minefield, a high-value target to hunt, or a downed aircraft to rescue",
                    "leave a vehicle somewhere out in the field if you really need one",
                    "populate the area around the base with enemy garrisons, patrols and a reserve"]
        if lv >= 3 and getattr(self, "v20", None) is not None:
            out += ["almost anything a human Zeus can do with the V020 toolbox: attach objects, lightning, any object or "
                    "vehicle, teleport, helicopter or truck transport, a look through the host's screen, compositions, "
                    "civilians, operations with objectives, map drawings"]
        if lv < 2:
            out += ["watch the session (acting is not licensed yet)"]
        return out

    def word_context(self, d: dict, purpose: str, kind: str) -> dict:
        line = d.get("line") or {}
        if not line.get("text"):                         # a decision of the Desk's own: the last thing a player said
            last = [c for _, c in list(self.w.chat) if c.get("is_player")][-1:]
            line = {"text": last[0].get("text"), "who": last[0].get("who")} if last else {}
        said = [f"{v}: {t}" for _, v, t in self.h.outbox.delivered[-4:]]
        who = line.get("who") or ""
        return {"player_line": line.get("text") or "", "player": who,
                "history_with_player": self.h.memory.card(who) if who else {},
                "interpretation": d.get("interpretation") or {}, "purpose": purpose or d.get("reason") or "",
                "what_happened": said, "can_do_now": self.can_do_now(),
                "cannot_yet": [] if getattr(self, "v20", None) is not None else self.CANNOT_YET,
                "kind": kind, "_id": d.get("id")}

    def reply_unmet(self, d: dict, asmt):
        """A player's request the model did not act on: one honest Zeus line (Word, or the 'cannot' phrasing)."""
        purpose = (f"the player's request was not carried out ({str(d.get('reason') or '')[:120]}); say so in one line "
                   f"and offer one thing from can_do_now that fits")
        if self.word is not None:
            ctx = self.word_context(d, purpose, "cannot")
            self.word(ctx, lambda text, d=d, asmt=asmt: self._said_word(text, d, f"{d['id']}:unmet", "cannot", asmt))
        else:
            self.h.voice.zeus("cannot", f"{d['id']}:unmet", reply=True, asmt=asmt, decision=d["id"],
                              to=str((d.get("line") or {}).get("who") or ""))

    def _said_word(self, text, d, purpose, kind, asmt):
        to = str((d.get("line") or {}).get("who") or "")
        if not text:
            r = self.h.voice.zeus(kind, purpose, reply=True, asmt=asmt, decision=d["id"], to=to)
        else:
            r = self.h.voice.line("zeus", text, purpose, reply=True, asmt=asmt, kind="word", decision=d["id"], to=to)
        if self.rec is not None:
            self.rec.write("intent", decision=d["id"], results=[{"verb": "speak", "result":
                           (f"dropped: {r.get('dropped') or r.get('refused')}" if isinstance(r, dict) else f"sent {r.id}")}],
                           level=self.h.levels.current())

    def _where(self, pos, kind) -> str:
        """At base: distance and direction from the nearest player ("about 200 m NE of you"). In the field: the place."""
        if not pos:
            return "near you"
        ps = self.w.alive_players()
        if kind == "vehicle_at_base" and ps:
            p = min(ps, key=lambda q: _d(q["pos"], pos))["pos"]
            if _d(p, pos) < 30:
                return "right in front of you"
            dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
            b = math.degrees(math.atan2(pos[0] - p[0], pos[1] - p[1])) % 360
            return f"about {int(round(_d(p, pos), -1))} m {dirs[int((b + 22.5) // 45) % 8]} of you"
        return self.w.describe(pos)

    # ---------------------------------------------------------------- follow-ups after evidence
    def on_terminal(self, r):
        f = self.followups.pop(r.id, None)
        if f is None:
            return
        kind, fill, purpose, decision = f
        if r.state == "not_executed" and fill.get("spots"):           # refused (seen, busy...): the next spot
            spot, rest = fill["spots"][0], fill["spots"][1:]
            n = fill["try"] + 1
            res = self._submit("spawn_vehicle", f"{purpose}:{n}", "reply", decision, **{"class": fill.get("class"), "pos": spot,
                               "crewed": False, "side": "west", "guard": "los_only", "what": fill.get("what")})
            if res.startswith("sent "):
                self.followups[res[5:]] = (kind, dict(fill, spots=rest, try_=n, **{"try": n}), purpose, decision)
                return
        if r.state != "committed":
            self.h.voice.zeus("vehicle_no", purpose + ":say", reply=True, decision=decision)
            return
        if kind == "vehicle_at_base" and fill.get("who") is not None:
            self.given[fill.get("who")] = r.id
            self.h.memory.add_fact(fill.get("who"), f"was given a {fill.get('what', 'vehicle')} at base")
        pos = next((p.get("pos") for p in [r.result or {}] if p.get("pos")), None) or (r.params or {}).get("pos")
        where = self._where(pos, kind)
        self.h.voice.zeus(kind, purpose + ":say", reply=True, decision=decision, what=fill.get("what", "vehicle"), where=where,
                          to=str(fill.get("who") or ""))
