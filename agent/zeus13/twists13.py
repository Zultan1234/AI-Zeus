"""V013 TWISTS ON THE WAY: "introduce twists in the operations, especially when traveling".

V012 played at most one card every 15 min, and only one card (an IED) cared about travel. Now a drive or a flight is a
TRIP: once a trip has lasted a little while there is a chance every 20 s (level normal 18 %) that something happens ON
THE WAY - at most one per trip, at least `travel_gap_min` after the last twist. Everything is placed on the road
AHEAD of the players (the mission follows the road network, out of sight), never on top of them:

  car  : checkpoint_ahead (a hostile checkpoint across the road; sometimes the drone warns them), ambush_ahead (a team
         beside the road that holds fire until they are close), ied (on the road ahead), stranded_civilian (a broken-down
         car and a driver waving - sometimes it is bait), livestock (a herd crossing with its shepherd - harmless),
         wreck_ahead (a burnt-out car, bodies), flat_tire (their own car, rare, never in a fight)
  air  : aa_on_route, ground_fire (an MG nest on a ridge along the flight path; the pilot calls it)
  foot : patrol_crossing (an enemy patrol crossing their path), civilian_wanders, sniper
The designer can also put a twist "on": "travel" into the plan: it waits until the players are on the move.
Lines are fixed and short; the Director is told (TWIST: ...) so it can build on it."""
from __future__ import annotations

import random
import re
import time

from zeus12.twists import LEVELS, TwistDeck, _ahead

TRAVEL_CHANCE = {"low": 0.08, "normal": 0.18, "high": 0.3}
CAR_CARDS = ["checkpoint_ahead", "ambush_ahead", "ied", "stranded_civilian", "livestock", "wreck_ahead", "flat_tire"]
AIR_CARDS = ["aa_on_route", "ground_fire"]
FOOT_CARDS = ["patrol_crossing", "civilian_wanders", "sniper"]
WEIGHTS = {"checkpoint_ahead": 3, "ambush_ahead": 3, "ied": 2, "stranded_civilian": 3, "livestock": 2, "wreck_ahead": 2, "flat_tire": 1,
           "aa_on_route": 3, "ground_fire": 3, "patrol_crossing": 3, "civilian_wanders": 1, "sniper": 1}
BAD = ("FAILED", "REFUSED", "INVALID", "NO_", "NOT", "tool error")


class TwistDeck13(TwistDeck):
    CARDS = TwistDeck.CARDS + ["checkpoint_ahead", "ambush_ahead", "stranded_civilian", "livestock", "wreck_ahead", "flat_tire",
                               "ground_fire", "patrol_crossing"]

    def __init__(self, ctx, cfg, log=None):
        super().__init__(ctx, cfg, log)
        t = cfg.get("twists") or {}
        self.travel_gap_min = float(t.get("travel_gap_min", 7))
        self.travel_min_s = float(t.get("travel_min_s", 45))
        self.flat_tire = bool(t.get("flat_tire", True))
        self.trip = {"id": 0, "start": 0.0, "last_seen": 0.0, "kind": "", "twisted": False}
        self.queued: list = []            # cards the designer wants ON THE WAY
        self.rng = random.random

    # ------------------------------------------------------------------ trips
    def travel_kind(self, v) -> str:
        if v["flying"] or v["air_transport"] and any(s.get("activity") == "flying" for s in v["sits"]):
            return "air"
        if v["driving"]:
            return "car"
        return ""

    def update_trip(self, v, now=None) -> dict:
        now = now or time.time()
        kind = self.travel_kind(v)
        tr = self.trip
        if kind:
            if not tr["kind"] or now - tr["last_seen"] > 90 or tr["kind"] != kind:
                self.trip = tr = {"id": tr["id"] + 1, "start": now, "last_seen": now, "kind": kind, "twisted": False}
            tr["last_seen"] = now
        elif tr["kind"] and now - tr["last_seen"] > 90:
            tr["kind"] = ""
        return tr

    def travel_due(self, v, now=None) -> bool:
        now = now or time.time()
        tr = self.update_trip(v, now)
        if not tr["kind"] or tr["twisted"] or now - tr["last_seen"] > 25:
            return False
        if LEVELS.get(self.level) is None or not (v["op"] or v["far"]):
            return False
        if v["hurt"] or v["contact"]:
            return False
        if now - tr["start"] < (self.travel_min_s if tr["kind"] == "car" else 30):
            return False
        if now - self.last_t < self.travel_gap_min * 60:
            return False
        if self.queued:
            return True
        return self.rng() < TRAVEL_CHANCE.get(self.level, 0.18)

    def queue(self, card: str):
        self.queued.append(card)
        self.log("op", f"twist {card} waits until the players are on the move")

    def pick_travel(self, v):
        kind = self.trip["kind"]
        pool = CAR_CARDS if kind == "car" else AIR_CARDS if kind == "air" else FOOT_CARDS
        q = [c for c in self.queued if c in pool or c in ("ied", "qrf", "convoy", "sniper", "radio_intercept")]
        if q:
            self.queued.remove(q[0])
            return q[0]
        cands = [c for c in pool if c not in self.used and (c != "flat_tire" or self.flat_tire)]
        if not cands:
            cands = [c for c in pool if c != "flat_tire"]
        return random.choices(cands, [WEIGHTS.get(c, 1) for c in cands])[0] if cands else None

    # ------------------------------------------------------------------ playing the new cards
    def _q(self, expr, timeout=8):
        b = self.ctx.get("bridge") or getattr(self.ctx.get("tools"), "bridge", None)
        return b.query(expr, timeout=timeout) if b is not None else None

    def _ahead_road(self, name, dist):
        r = self._q(f'["{name}", {int(dist)}] call AIZ13_fnc_aheadRoad', timeout=10)
        if isinstance(r, dict) and r.get("ok") and not r.get("visible"):
            return r
        r2 = self._q(f'["{name}", {int(dist * 1.4)}] call AIZ13_fnc_aheadRoad', timeout=10)
        return r2 if isinstance(r2, dict) and r2.get("ok") and not r2.get("visible") else None

    def _register_person(self, key, name, role, persona, knowledge):
        reg = self.ctx.get("registry")
        if reg is None or not key:
            return
        try:
            reg.add_character(key, name, role, persona, knowledge)
        except Exception:  # noqa: BLE001
            pass

    def play(self, card, v) -> tuple:
        s = random.choice(v["flying"] or v["driving"] or v["contact"] or v["sits"])
        name, pos = s.get("player"), s.get("pos") or (v["base"] or [0, 0])
        if card == "checkpoint_ahead":
            a = self._ahead_road(name, 900)
            if not a:
                return False, "no road ahead out of sight", ""
            out = self._run("build_set", {"set": "checkpoint", "at": list(a["pos"]), "side": "east",
                                          "description": "enemy checkpoint across the road ahead of the players (twist on the way)"})
            ok = not out.startswith(BAD)
            line = "Overlord: drone has what looks like a vehicle checkpoint on your road, about a click ahead. Your call." \
                if ok and self.rng() < 0.5 else ""
            return ok, f"checkpoint ahead at {a['pos']} ({out[:100]})", line
        if card == "ambush_ahead":
            a = self._ahead_road(name, 650)
            if not a:
                return False, "no road ahead out of sight", ""
            side = self._q(f'[{a["pos"]}, {a["dir"]}, 45] call AIZ13_fnc_roadside', timeout=8)
            spot = None
            if isinstance(side, dict):
                spot = side.get("left") or side.get("right")
            if not spot:
                return False, "no cover beside the road ahead", ""
            out = self._run("place_units", {"side": "east", "composition": "fireteam", "location": list(spot[:2]), "posture": "hold",
                                            "description": "ambush team beside the road ahead (twist on the way)", "reason": "twist: ambush ahead"})
            m = re.search(r"\b(P\d+)\b", out)
            if not m:
                return False, f"ambush team failed ({out[:80]})", ""
            self._run("group_play", {"group": m.group(1), "play": "ambush", "trigger_m": 90, "reason": "twist: ambush on the road"})
            return True, f"ambush team {m.group(1)} beside the road at {spot[:2]}", ""
        if card == "ied" and self.trip["kind"] == "car":
            a = self._ahead_road(name, 700)
            if not a:
                return super().play(card, v)
            out = self._run("ied", {"location": list(a["pos"]), "side": "east", "marked": False, "reason": "twist: IED on the road ahead"})
            return not out.startswith(BAD), f"IED on the road ahead at {a['pos']}", ""
        if card == "stranded_civilian":
            a = self._ahead_road(name, 600)
            if not a:
                return False, "no road ahead out of sight", ""
            r = self._q(f'[{a["pos"]}, {a["dir"]}] call AIZ13_fnc_strandedCar', timeout=10)
            if not (isinstance(r, dict) and r.get("ok")):
                return False, f"no room for a stranded car ({r})", ""
            bait = self.rng() < 0.3
            know = ("men with rifles stopped him further up the road and took his phone - they are still out there"
                    if bait else "the road ahead and the nearest villages; he saw nothing dangerous himself")
            self._register_person(r["man"], r["name"], "stranded driver", "a local whose car broke down on the road, nervous, wants help",
                                  know)
            text = f"stranded civilian {r['name']} ({r['man']}) with a broken-down car on the road ahead"
            if bait:
                side = self._q(f'[{a["pos"]}, {a["dir"]}, 70] call AIZ13_fnc_roadside', timeout=8)
                spot = (side or {}).get("right") or (side or {}).get("left") if isinstance(side, dict) else None
                if spot:
                    out = self._run("place_units", {"side": "east", "composition": "fireteam", "location": list(spot[:2]), "posture": "hold",
                                                    "description": "men waiting near the stranded car - the car is bait", "reason": "twist: bait"})
                    m = re.search(r"\b(P\d+)\b", out)
                    if m:
                        self._run("group_play", {"group": m.group(1), "play": "ambush", "trigger_m": 60, "reason": "twist: the car is bait"})
                        text += f"; it is BAIT - ambush team {m.group(1)} waits 70 m off the road"
            return True, text, ""
        if card == "livestock":
            a = self._ahead_road(name, 450)
            if not a:
                return False, "no road ahead out of sight", ""
            r = self._q(f'[{a["pos"]}, {a["dir"]}] call AIZ13_fnc_herd', timeout=8)
            if not (isinstance(r, dict) and r.get("ok")):
                return False, "no herd", ""
            self._register_person(r["shepherd"], r["name"], "shepherd", "an old shepherd moving his goats across the road, unbothered",
                                  "the hills around here, where the goats graze; he keeps away from soldiers")
            return True, f"a herd crossing the road ahead with shepherd {r['name']} ({r['shepherd']})", ""
        if card == "wreck_ahead":
            a = self._ahead_road(name, 650)
            if not a:
                return False, "no road ahead out of sight", ""
            r = self._q(f'[{a["pos"]}, {a["dir"]}, {random.choice([0, 1, 2])}] call AIZ13_fnc_wreck', timeout=8)
            ok = isinstance(r, dict) and r.get("ok")
            return bool(ok), f"burnt-out wreck on the road ahead at {a['pos']}", ""
        if card == "flat_tire":
            r = self._q(f'["{name}"] call AIZ13_fnc_flatTire', timeout=6)
            if not (isinstance(r, dict) and r.get("ok")):
                return False, "not in a car", ""
            return True, f"{name}'s {r.get('vehicle')} got a flat tyre ({r.get('wheel')})", ""
        if card == "ground_fire":
            ref = _ahead(pos, s.get("facing"), 1300)
            site = self._place("overwatch", ref, 0, 700)
            if not site:
                return False, "no ridge along the flight path", ""
            out = self._run("build_set", {"set": "mg_nest", "at": site, "side": "east", "facing": f"{pos[:2]}",
                                          "description": "MG nest on a ridge under the flight path (twist on the way)"})
            ok = not out.startswith(BAD)
            line = "Taking fire from the ridge ahead - hold on, going low!" if ok and v["air_transport"] else ""
            return ok, f"MG nest under the flight path at {site}", line
        if card == "patrol_crossing":
            ahead = _ahead(pos, s.get("facing"), 350)
            out = self._run("place_units", {"side": "east", "composition": "fireteam", "location": ahead, "posture": "patrol",
                                            "radius": 120, "description": "enemy patrol crossing the players' path (twist on the way)",
                                            "reason": "twist: patrol"})
            return not out.startswith(BAD), f"enemy patrol crossing ahead ({out[:80]})", ""
        return super().play(card, v)

    def tick(self, now=None):
        v = self.view()
        if self.travel_due(v, now):
            card = self.pick_travel(v)
            if not card:
                return None
            self.last_t = time.time()
            self.trip["twisted"] = True
            ok, text, line = self.play(card, v)
            self.used.append(card)
            self.history = (self.history + [f"{time.strftime('%H:%M')} {card} (on the way): {'OK' if ok else 'skipped'} - {text}"])[-20:]
            self.log("op" if ok else "hb", f"twist on the way {card}: {'played' if ok else 'not possible'} - {text}")
            if not ok:
                self.trip["twisted"] = False
                self.last_t = time.time() - self.travel_gap_min * 60 + 60      # another try in a minute
                return None
            chat, director = self.ctx.get("chat"), self.ctx.get("director")
            if line and chat is not None and hasattr(chat, "push_voice"):
                ident = "Pilot" if card == "ground_fire" else "HQ"
                chat.push_voice("line", {"text": line, "identity": ident})
            if director is not None:
                director.push_internal(f"TWIST on the way ({self.trip['kind']}): {card} - {text}. It is REAL in the game. "
                                       f"Build on it only if it fits (one line via tell_comms, or hold). Don't announce it to the players.")
            return card
        return super().tick(now)

    def run(self):
        while not self._stop.is_set():
            self._stop.wait(20)
            st = self.ctx.get("state")
            try:
                if st is None or st.ready():
                    v = self.view()
                    if self.travel_kind(v) or time.time() - getattr(self, "_last_full", 0) >= 60:
                        self._last_full = time.time()
                        self.tick()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"twists: {e}")
