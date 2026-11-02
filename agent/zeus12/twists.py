"""V012 TWIST DECK: what Mahdi did by hand ("put an AA team there") now happens on its own, rarely and fittingly.

Every minute the deck checks the moment. At most one twist every `gap_min` minutes (off / low 25 / normal 15 /
high 9), only while the players are out in the field (an operation runs, or they are far from HQ), never while
they are pinned or badly hurt, and the first one not before 8 minutes into an operation. Code picks a card whose
preconditions fit; the placement comes from the map knowledge (placeFor: ridges, roads, cover - never next to HQ);
the model only writes nothing at all - lines are fixed and short. Each card at most once per session unless the
deck runs out. The Director is told (TWIST: ...) so it can build on it."""
from __future__ import annotations

import math
import random
import re
import threading
import time

LEVELS = {"off": None, "low": 25, "normal": 15, "high": 9}


def _ahead(pos, facing, dist):
    ang = {"north": 0, "north-east": 45, "east": 90, "south-east": 135, "south": 180, "south-west": 225, "west": 270,
           "north-west": 315}.get(str(facing), random.randrange(0, 360))
    r = math.radians(ang)
    return [round(pos[0] + dist * math.sin(r)), round(pos[1] + dist * math.cos(r))]


class TwistDeck(threading.Thread):
    CARDS = ["aa_on_route", "qrf", "mortar", "ied", "sniper", "radio_intercept", "downed_pilot", "convoy", "weather", "defector",
             "civilian_wanders"]

    def __init__(self, ctx, cfg, log=None):
        super().__init__(daemon=True, name="twists")
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        t = cfg.get("twists") or {}
        self.level = str(t.get("level", "normal")).lower()
        self.first_after_min = float(t.get("first_after_min", 8))
        self.used: list = []
        self.last_t = time.time()
        self.history: list = []
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def gap_s(self):
        g = LEVELS.get(self.level, 15)
        return None if g is None else g * 60

    # ------------------------------------------------------------------ the moment
    def view(self) -> dict:
        eyes = self.ctx.get("eyes")
        sits = eyes.get() if eyes is not None else {}
        st = self.ctx.get("state")
        base = list(st.base) if st is not None and getattr(st, "base", None) else None
        mem = self.ctx.get("memory")
        op = mem.operation if mem is not None else None
        pls = [s for s in sits.values() if s.get("ok")]
        far = [s for s in pls if base and math.dist(s.get("pos", base)[:2], base[:2]) > 800]
        flying = [s for s in pls if s.get("activity") == "flying"]
        driving = [s for s in pls if s.get("activity") == "driving"]
        contact = [s for s in pls if any(e.get("dist", 9999) < 300 and (e.get("known") or e.get("heSees")) for e in s.get("enemies") or [])]
        hurt = [s for s in pls if s.get("health") == "badly wounded"]
        trs = []
        if st is not None:
            with st._lock:
                trs = [t for t in getattr(st, "transports", {}).values() if t.get("air") and t.get("stage") not in ("complete", "returned", "failed")]
        return {"sits": pls, "base": base, "op": op, "far": far, "flying": flying, "driving": driving, "contact": contact,
                "hurt": hurt, "air_transport": trs, "op_age_min": (time.time() - op["started"]) / 60 if op else None}

    def due(self, v, now=None) -> bool:
        now = now or time.time()
        gap = self.gap_s()
        if gap is None or not v["sits"]:
            return False
        if not (v["op"] or v["far"]):
            return False
        if v["op_age_min"] is not None and v["op_age_min"] < self.first_after_min:
            return False
        if v["hurt"] or len(v["contact"]) == len(v["sits"]) and len(v["sits"]) > 0 and self.level != "high":
            return False
        return now - self.last_t >= gap

    def fits(self, card, v) -> bool:
        if card == "aa_on_route":
            return bool(v["flying"] or v["air_transport"])
        if card == "ied":
            return bool(v["driving"])
        if card in ("mortar", "qrf"):
            return bool(v["contact"]) or bool(v["op"])
        if card == "sniper":
            return not v["contact"] and not v["driving"] and not v["flying"]
        if card in ("radio_intercept",):
            return bool(v["op"])
        if card in ("downed_pilot", "convoy", "defector", "civilian_wanders"):
            return not v["contact"]
        return True

    def pick(self, v):
        cands = [c for c in self.CARDS if c not in self.used and self.fits(c, v)]
        if not cands:
            cands = [c for c in self.CARDS if self.fits(c, v)]
        if not cands:
            return None
        weights = {"aa_on_route": 5, "qrf": 3, "mortar": 2, "ied": 3, "sniper": 2, "radio_intercept": 3, "downed_pilot": 2,
                   "convoy": 2, "weather": 1, "defector": 1, "civilian_wanders": 1}
        return random.choices(cands, [weights.get(c, 1) for c in cands])[0]

    # ------------------------------------------------------------------ playing a card
    def _run(self, name, args):
        return str(self.ctx["tools"].run(name, args, "twists"))

    def _place(self, kind, near, lo, hi):
        out = self._run("place_for", {"kind": kind, "near": near, "min_m": lo, "max_m": hi})
        return out.split()[0] if out.startswith("site:") else None

    def play(self, card, v) -> tuple:
        """-> (ok, text for the log/Director, line for HQ or '')"""
        s = random.choice(v["flying"] or v["driving"] or v["contact"] or v["sits"])
        name, pos = s.get("player"), s.get("pos") or (v["base"] or [0, 0])
        if card == "aa_on_route":
            ref = _ahead(pos, s.get("facing"), 1800) if v["flying"] else list((v["air_transport"][0].get("drop_pos") or pos)[:2])
            site = self._place("aa", ref, 0, 900)
            if not site:
                return False, "no ridge for an AA site ahead", ""
            out = self._run("build_set", {"set": "aa_site", "at": site, "side": "east", "facing": f"{ref}"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"AA site on the route ({out[:120]})", ""
        if card == "qrf":
            stg = self._run("find_site", {"purpose": "staging", "near": f"player:{name}"})
            frm = stg.split()[0] if stg.startswith("site:") else None
            if not frm:
                return False, "no staging road for a QRF", ""
            out = self._run("qrf", {"from": frm, "to": f"player:{name}", "side": "east", "size": 4, "reason": "twist: QRF"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"QRF from {frm} ({out[:100]})", \
                "All units, heads up - vehicles moving your way. Expect company."
        if card == "mortar":
            site = self._place("mortar", pos, 450, 1100)
            if not site:
                return False, "no hidden mortar spot", ""
            out = self._run("mortar_team", {"location": site, "side": "east", "missions": 2, "reason": "twist: mortar"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"mortar team at {site} ({out[:100]})", ""
        if card == "ied":
            ahead = _ahead(pos, s.get("facing"), 600)
            site = self._place("ambush", ahead, 0, 400)
            if not site:
                return False, "no road ahead for an IED", ""
            out = self._run("ied", {"location": site, "side": "east", "marked": False, "reason": "twist: IED on the road ahead"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"IED ahead at {site}", ""
        if card == "sniper":
            site = self._place("sniper", pos, 350, 800)
            if not site:
                return False, "no sniper hill", ""
            out = self._run("sniper_team", {"location": site, "side": "east", "reason": "twist: sniper"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"sniper team at {site}", ""
        if card == "radio_intercept":
            b = self.ctx.get("bridge")
            r = b.query("[2500] call AIZ12_fnc_groupsBrief", timeout=8) if b is not None else None
            hidden = [g for g in (r or {}).get("groups") or [] if not g.get("knows") and g.get("dist", 0) > 300] if isinstance(r, dict) else []
            if not hidden:
                return False, "nothing true to intercept", ""
            g = hidden[0]
            reg = self.ctx.get("registry")
            where = ""
            if reg is not None:
                try:
                    hit = reg.lookup(g["group"])
                    where = (hit[0].get("area") or "") if hit else ""
                except Exception:  # noqa: BLE001
                    where = ""
            line = f"Intercepted enemy radio traffic - movement {('near ' + where) if where else 'about ' + str(round(g['dist'], -2)) + ' m from you'}. Treat it as likely."
            return True, f"radio intercept about {g['group']}", line
        if card == "downed_pilot":
            site = self._place("lz", pos, 700, 1400)
            if not site:
                return False, "no open ground for a crash site", ""
            out = self._run("downed_aircraft", {"location": site, "enemy_side": "east", "survivors": 1, "reason": "twist: downed pilot"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"downed helicopter at {site}", \
                "All units, Overlord - we lost a helicopter near you. Possible survivor. Enemy will be heading there too."
        if card == "convoy":
            a = self._place("ambush", _ahead(pos, s.get("facing"), 900), 0, 600)
            bb = self._place("checkpoint", _ahead(pos, s.get("facing"), 2200), 0, 900)
            if not (a and bb):
                return False, "no road for a convoy", ""
            out = self._run("convoy", {"from": bb, "to": a, "side": "east", "vehicles": 2, "escort": True, "reason": "twist: enemy convoy"})
            return not out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")), f"enemy convoy {bb} -> {a}", \
                "Overlord: drone has an enemy convoy on the road near you. Your call."
        if card == "weather":
            out = self._run("set_environment", {"overcast": 0.85, "rain": 0.5, "fog": 0.15, "transition_s": 240})
            return not out.startswith(("FAILED", "REFUSED", "INVALID")), "weather turns", ""
        if card == "defector":
            out = self._run("place_units", {"side": "east", "composition": "sentries", "count": 1, "location": f"player:{name}",
                                            "offset_m": 220, "offset_bearing": random.randrange(0, 360), "posture": "hold",
                                            "names": ["Karim"], "description": "an enemy soldier who wants to defect - unarmed, waving",
                                            "reason": "twist: defector"})
            m = re.search(r"\b(N\d+)=", out)
            key = m.group(1) if m else None
            if key:
                self._run("puppet", {"npc": key, "state": "hands_up"})
                self._run("brief_npc", {"npc": key, "name": "Karim", "role": "defector",
                                        "persona": "young conscript, scared, wants out", "knowledge": "where his unit's next position is (true: ask the registry)"})
            return bool(key), f"a defector ({out[:80]})", ""
        if card == "civilian_wanders":
            out = self._run("place_units", {"composition": "civilians", "count": 1, "location": f"player:{name}", "offset_m": 160,
                                            "offset_bearing": random.randrange(0, 360), "posture": "wander",
                                            "description": "a lost local walking into the area", "reason": "twist: civilian"})
            m = re.search(r"\b(N\d+)=", out)
            key = m.group(1) if m else None
            if key:
                self._run("puppet", {"npc": key, "state": "goto", "to": f"player:{name}"})
            return bool(key), "a civilian wanders in", ""
        return False, "unknown card", ""

    def tick(self, now=None):
        v = self.view()
        if not self.due(v, now):
            return None
        card = self.pick(v)
        if not card:
            return None
        self.last_t = time.time()
        ok, text, line = self.play(card, v)
        self.used.append(card)
        self.history = (self.history + [f"{time.strftime('%H:%M')} {card}: {'OK' if ok else 'skipped'} - {text}"])[-20:]
        self.log("op" if ok else "hb", f"twist {card}: {'played' if ok else 'not possible'} - {text}")
        if not ok:
            self.last_t = time.time() - (self.gap_s() or 0) + 120          # try another card in 2 minutes
            return None
        chat, director = self.ctx.get("chat"), self.ctx.get("director")
        if line and chat is not None and hasattr(chat, "push_voice"):
            chat.push_voice("line", {"text": line, "identity": "HQ"})
        if director is not None:
            director.push_internal(f"TWIST played by the deck: {card} - {text}. Build on it if it fits (one line via tell_comms, or hold).")
        return card

    def run(self):
        while not self._stop.is_set():
            self._stop.wait(60)
            st = self.ctx.get("state")
            try:
                if st is None or st.ready():
                    self.tick()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"twists: {e}")
