"""Assessor (moved from V020P curator/assess.py, unchanged in behaviour): phase belief, features, stand-down and
drought, recomputed from the World. Deterministic, no model, no actions.

The rules themselves live in phase.py, features.py and standdown.py; this class keeps the state between reports
and puts the assessment together in exactly V020P's order. Player groups (elements.py), the session arc (arc.py)
and the party profile's full rules (profile.py) are added in WP7.
"""
from __future__ import annotations

from gm.assess import features as feat
from gm.assess import phase as ph
from gm.assess.phase import COMBAT_EVENTS, PHASES  # noqa: F401  (re-exported)
from gm.assess.standdown import StandDown
from gm.world.places import dist


class Assessor:
    def __init__(self, cfg: dict, start: float):
        self.cfg, self.a = cfg, cfg["assess"]
        self.start = start
        self.last_contact_ev = None      # time of the last contact evidence
        self.contact_since = None
        self.contact_end = None          # when the last contact ended (start of recovery)
        self.recovery_pos = None         # player positions when recovery began
        self.sd = StandDown(self.a)
        self.last_meaningful = start
        self.last = None

    # stand-down state, under V020P's attribute names
    @property
    def standdown(self):
        return self.sd.standdown

    @standdown.setter
    def standdown(self, v):
        self.sd.standdown = v

    @property
    def fun_marker(self):
        return self.sd.fun_marker

    @property
    def funend_t(self):
        return self.sd.funend_t

    @property
    def mind_sd(self):
        return self.sd.mind_sd

    # ------------------------------------------------------------------ host markers and mind declarations
    def host_marker(self, kind: str, now: float):
        self.sd.host_marker(kind, now)

    def mind_standdown(self, now: float, for_s, why: str):
        self.sd.mind(now, for_s, why)

    # ------------------------------------------------------------------ the assessment
    def assess(self, w, now: float) -> dict:
        a = self.a
        players = w.alive_players()
        names = w.player_names()
        enemies = w.enemies()
        evidence, aware = ph.contact_evidence(w, now, a, players, names, enemies)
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

        f = feat.compute(w, now, a, self.cfg["base"], players, names, enemies)
        mean_speed = f["mean_speed"]

        recovering = False
        if not in_contact and self.contact_end is not None:
            floor_done = now - self.contact_end >= a["recovery_floor_s"]
            moved = mean_speed >= a["moving_kmh"] or any(
                dist(p["pos"], (self.recovery_pos or {}).get(p.get("name"), p["pos"])) > 30 for p in players)
            recovering = not (floor_done and moved)
            if not recovering:
                self.contact_end = None
        fresh = bool(players) and w.sit_t and now - w.sit_t <= 30
        top = ph.top_phase(fresh, in_contact, recovering, f["at_base"], aware)
        if self.last is not None and self.last["phase"] != top:
            self.last_meaningful = now        # leaving base, a fight starting or ending: something happened
        belief = ph.belief(top, self.last_contact_ev, now, a, f["near_edge"])

        sd = self.sd.update(w, now, top)
        drought = (top == "movement" and sd is None and now - self.last_meaningful >= a["drought_s"])
        res = {
            "t": now, "phase": top, "belief": belief,
            "features": {
                "since_event_s": round(now - self.last_meaningful), "in_contact": in_contact,
                "contact_since_s": round(now - self.contact_since) if self.contact_since else None,
                "casualties_5min": len(f["cas"]), "hits_5min": len(f["hits"]), "mean_speed_kmh": mean_speed,
                "in_vehicle": sum(1 for p in players if p.get("vehicle")), "players": len(players),
                "shots_no_hostile_60s": f["shots_free"], "dispersion_m": f["disp"], "at_base": f["at_base"],
                "nearest_enemy": f["nearest"], "aware_groups": [g.get("name") or g.get("id") for g in aware],
            },
            "contact_evidence": [e for _, e in sorted(evidence)[-3:]],
            "standdown": sd, "drought": drought,
            "data_age_s": round(now - w.sit_t, 1) if w.sit_t else None,
        }
        self.last = res
        return res

    _fight_death = staticmethod(ph.fight_death)
