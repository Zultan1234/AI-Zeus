"""Assessor (handoff 4 and 5.1): phase belief, features, stand-down and drought, recomputed from the world state.
Deterministic, no model, no actions.

Phase rules (handoff 5.1):
  contact   fire exchanged, casualties or hostile awareness in the last `contact_decay_s`
  recovery  after contact, until `recovery_floor_s` has passed AND the players move again
  staging   every living player inside the base radius, no hostile awareness
  movement  otherwise
When two phases are close the belief is split, and the Desk applies the stricter vetoes of the two.
"""
from __future__ import annotations

from curator.world import World, dist

PHASES = ("staging", "movement", "contact", "recovery", "unknown")
COMBAT_EVENTS = ("killed", "player_hit", "shots")


class Assessor:
    def __init__(self, cfg: dict, start: float):
        self.cfg, self.a = cfg, cfg["assess"]
        self.start = start
        self.last_contact_ev = None      # time of the last contact evidence
        self.contact_since = None
        self.contact_end = None          # when the last contact ended (start of recovery)
        self.recovery_pos = None         # player positions when recovery began
        self.standdown = None            # {"since", "source", "evidence"}
        self.fun_marker = None           # host /fun open (time) or None
        self.mind_sd = None              # (until, why) a stand-down the model declared (time-limited)
        self.funend_t = None
        self.last_meaningful = start
        self.last = None

    # ------------------------------------------------------------------ host markers and mind declarations
    def host_marker(self, kind: str, now: float):
        if kind == "fun":
            self.fun_marker, self.funend_t = now, None
        elif kind == "funend":
            self.fun_marker, self.funend_t = None, now

    def mind_standdown(self, now: float, for_s, why: str):
        """The model may choose to do less (handoff 5.2): a stand-down it declares lasts at most standdown_max_mind_s."""
        try:
            secs = max(0.0, min(float(for_s or 0), float(self.a["standdown_max_mind_s"])))
        except (TypeError, ValueError):
            secs = 0.0
        if secs:
            self.mind_sd = (now + secs, str(why or "")[:160])

    # ------------------------------------------------------------------ the assessment
    def assess(self, w: World, now: float) -> dict:
        a = self.a
        players = w.alive_players()
        names = w.player_names()
        enemies = w.enemies()
        # contact evidence
        evidence = []
        for t, ty, d in w.events_since(now - a["contact_decay_s"], COMBAT_EVENTS):
            if ty == "player_hit":
                evidence.append((t, f"{d.get('player')} hit from {d.get('from')}"))
            elif ty == "killed" and self._fight_death(d, names, w):
                evidence.append((t, d.get("text") or f"{d.get('name')} killed"))
            elif ty == "shots":
                shooter = next((p for p in players if p.get("name") == d.get("player")), None)
                if shooter and any(dist(shooter["pos"], g.get("pos")) <= a["hostile_near_m"] for g in enemies):
                    evidence.append((t, f"{d.get('player')} fired with hostiles near"))
        aware = [g for g in enemies if (g.get("knows") or 0) >= a["awareness_knows"]
                 and any(dist(p["pos"], g.get("pos")) <= a["awareness_dist_m"] for p in players)]
        if aware and w.sit_t >= now - a["contact_decay_s"]:
            evidence.append((w.sit_t, "aware: " + ", ".join(f"{g.get('name') or g.get('id')} knows {g.get('knows')}"
                                                           for g in aware)))
        if evidence:
            t_last = max(t for t, _ in evidence)
            if self.contact_since is None:
                self.contact_since = min(t for t, _ in evidence)
                self.contact_end = None
            self.last_contact_ev = max(self.last_contact_ev or 0, t_last)
            self.last_meaningful = max(self.last_meaningful, t_last)
        in_contact = self.last_contact_ev is not None and now - self.last_contact_ev <= a["contact_decay_s"]
        if not in_contact and self.contact_since is not None:
            self.contact_since = None
            self.contact_end = self.last_contact_ev + a["contact_decay_s"]
            self.recovery_pos = {p.get("name"): p.get("pos") for p in players}
            self.last_meaningful = max(self.last_meaningful, self.contact_end)

        # features
        speeds = [p.get("speed") or 0 for p in players]
        mean_speed = round(sum(speeds) / len(speeds), 1) if speeds else 0.0
        base, radius = self.cfg["base"]["pos"], self.cfg["base"]["radius_m"]
        dists_base = [dist(p["pos"], base) for p in players]
        # at base means standing about there, not flying over it (found in game 2026-11-15: a helicopter at 200 km/h)
        at_base = bool(players) and all(d <= radius for d in dists_base) and \
            all((p.get("speed") or 0) <= 30 and not p.get("air") for p in players)
        near_edge = any(0.8 * radius <= d <= 1.2 * radius for d in dists_base)
        cas = [e for e in w.events_since(now - 300, ("killed",)) if str(e[2].get("name")) in names]
        hits = w.events_since(now - 300, ("player_hit",))
        shots_free = 0
        for t, ty, d in w.events_since(now - 60, ("shots",)):
            shooter = next((p for p in players if p.get("name") == d.get("player")), None)
            if shooter and not any(dist(shooter["pos"], g.get("pos")) <= a["hostile_near_m"] for g in enemies):
                shots_free += int(d.get("shots") or 1)
        nearest = None
        for p in players:
            ne = w.nearest_enemy(p["pos"])
            if ne and (nearest is None or ne[0] < nearest[0]):
                nearest = (round(ne[0]), ne[1].get("name") or ne[1].get("id"))
        disp = 0
        for i, p in enumerate(players):
            for q in players[i + 1:]:
                disp = max(disp, round(dist(p["pos"], q["pos"])))

        # phase
        recovering = False
        if not in_contact and self.contact_end is not None:
            floor_done = now - self.contact_end >= a["recovery_floor_s"]
            moved = mean_speed >= a["moving_kmh"] or any(
                dist(p["pos"], (self.recovery_pos or {}).get(p.get("name"), p["pos"])) > 30 for p in players)
            recovering = not (floor_done and moved)
            if not recovering:
                self.contact_end = None
        fresh = bool(players) and w.sit_t and now - w.sit_t <= 30
        if not fresh and not in_contact:
            top = "unknown"                    # no situation report: say so instead of guessing
        elif in_contact:
            top = "contact"
        elif recovering:
            top = "recovery"
        elif at_base and not aware:
            top = "staging"
        else:
            top = "movement"
        if self.last is not None and self.last["phase"] != top:
            self.last_meaningful = now        # leaving base, a fight starting or ending: something happened
        belief = {k: 0.0 for k in PHASES}
        belief[top] = 1.0
        age = now - self.last_contact_ev if self.last_contact_ev is not None else None
        if top == "contact" and age is not None and age >= 0.66 * a["contact_decay_s"]:
            belief.update(contact=0.5, recovery=0.5)
        elif top in ("staging", "movement") and near_edge:
            belief.update(staging=0.5, movement=0.5)

        # stand-down (sources: host marker, detector; the mind's declaration arrives in P3b)
        sd = self._standdown(w, now, top)
        drought = (top == "movement" and sd is None and now - self.last_meaningful >= a["drought_s"])
        res = {
            "t": now, "phase": top, "belief": belief,
            "features": {
                "since_event_s": round(now - self.last_meaningful), "in_contact": in_contact,
                "contact_since_s": round(now - self.contact_since) if self.contact_since else None,
                "casualties_5min": len(cas), "hits_5min": len(hits), "mean_speed_kmh": mean_speed,
                "in_vehicle": sum(1 for p in players if p.get("vehicle")), "players": len(players),
                "shots_no_hostile_60s": shots_free, "dispersion_m": disp, "at_base": at_base,
                "nearest_enemy": nearest, "aware_groups": [g.get("name") or g.get("id") for g in aware],
            },
            "contact_evidence": [e for _, e in sorted(evidence)[-3:]],
            "standdown": sd, "drought": drought,
            "data_age_s": round(now - w.sit_t, 1) if w.sit_t else None,
        }
        self.last = res
        return res

    @staticmethod
    def _fight_death(d: dict, names: set, w: World) -> bool:
        """A death is contact evidence only when it comes from a fight: a player killed by someone else, or a player
        killing an enemy soldier. A player dying in his own crash is a casualty, not contact (found in game)."""
        victim_is_player = str(d.get("name")) in names or d.get("player") is True
        if victim_is_player:
            by = str(d.get("by") or "")
            return d.get("byPlayer") is False and bool(by or d.get("weapon")) and by != str(d.get("name"))
        if d.get("byPlayer") and d.get("kind") == "man":
            psides = {p.get("side") for p in w.players if p.get("side")}
            return str(d.get("side") or "") not in psides
        return False

    def _standdown(self, w: World, now: float, phase: str):
        a = self.a
        if self.fun_marker is not None:
            self.standdown = {"since": self.fun_marker, "source": "host marker", "evidence": "/fun"}
            return self.standdown
        if self.funend_t is not None and now - self.funend_t < a["standdown_release_s"]:
            return self.standdown or {"since": self.funend_t, "source": "host marker", "evidence": "/funend (decaying)"}
        if self.mind_sd and now < self.mind_sd[0] and phase != "contact":
            return {"since": now, "source": "mind", "evidence": self.mind_sd[1]}
        recent = [s for s in w.signals if s[0] >= now - a["standdown_onset_s"]]
        if self.standdown and self.standdown["source"] == "detector":
            last_sign = max((s[0] for s in w.signals), default=0)
            if now - last_sign < a["standdown_release_s"]:
                return self.standdown
            self.standdown = None
            return None
        if self.standdown and self.standdown["source"] == "host marker":
            self.standdown = None
        if phase != "contact" and len(recent) >= 2:
            self.standdown = {"since": recent[0][0], "source": "detector", "evidence": recent[-1][1]}
            return self.standdown
        return None
