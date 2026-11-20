"""V025 DIVERSIONS ON THE WAY - they really happen now.

The V024 playtest: the plan's diversions were timed events ("after 4 min", "when O1 is done"), so the broken-down car
fell due while the players were inside the warehouse (the brain rightly said "not now") and the farmer's cart fell due
when they were already back at HQ. Nothing happened on the drive.

Now the CODE owns the diversions:
* every operation owes `diversions` of them (default 2, at most 3) - the plan's diversion events first, in order;
* one is played only while the players are TRAVELLING (a car on the move, or a group on foot that has covered ground):
  far from HQ (> 500 m), far from the current objective (> 650 m), no contact, nobody badly hurt, at least
  `gap_s` after the last one; then it is placed on the road AHEAD of them, out of sight (V013's tested cards:
  stranded_civilian, checkpoint_ahead, ambush_ahead, ied, livestock, wreck_ahead, patrol_crossing) or the new bomber;
* the plan text decides the card ("donkey cart" -> livestock, "broken car" -> stranded_civilian ...); the brain is then
  told what is really in the game so it can dress it to match the plan (a name, a line) - never announced;
* sometimes (question_marks, default 0.4) a small black "?" is put on the map at the spot; it goes when they get there.
Bombers only when the story has insurgents/bombers (or config v025.bombers = "always").
"""
from __future__ import annotations

import math
import random
import re
import time

from zeus5.dsl import sqf_value as sqv
from zeus13.twists13 import TwistDeck13

BAD = ("FAILED", "REFUSED", "INVALID", "NO_", "NOT", "tool error")
CARD_RX = [
    ("bomber", re.compile(r"\b(suicide|bomber|vest)\b", re.I)),
    ("livestock", re.compile(r"\b(goats?|sheep|herd|donkey|cart|livestock|cattle|cows?|shepherd)\b", re.I)),
    ("checkpoint_ahead", re.compile(r"\b(checkpoint|roadblock|road block)\b", re.I)),
    ("ambush_ahead", re.compile(r"\bambush", re.I)),
    ("ied", re.compile(r"\b(ied|roadside bomb|mine|explosive)\b", re.I)),
    ("wreck_ahead", re.compile(r"\b(wreck|burn(ing|t|ed)?[- ]out|burning car|crash)\b", re.I)),
    ("patrol_crossing", re.compile(r"\bpatrol\b", re.I)),
    ("stranded_civilian", re.compile(r"\b(broken[- ]down|stranded|flat|flag|wav|help|hitch|charger|selling|lost|wounded|injured|"
                                     r"civilian|farmer|driver|teen|kid|woman|man)\w*", re.I)),
]
DIVERSION_RX = re.compile(r"\b(on the (way|road)|en route|roadside|beside the road|along the (coast )?road|flags? (them|the players) down|"
                          r"waves? (them|the players) down|broken[- ]down|stranded|donkey|cart|goats?|sheep|herd|checkpoint|wreck|"
                          r"refugees?|hitch|bomber|selling)\b", re.I)
STORY_BOMBERS = re.compile(r"\b(insurgen\w*|jihad\w*|suicide|bomber|extremist\w*|militant\w*|terror\w*)\b", re.I)
CAR_CARDS = ["stranded_civilian", "checkpoint_ahead", "livestock", "ambush_ahead", "wreck_ahead", "ied"]
FOOT_CARDS = ["stranded_civilian", "livestock", "patrol_crossing"]


def card_for(text: str, allowed: set) -> str:
    for card, rx in CARD_RX:
        if card in allowed and rx.search(text or ""):
            return card
    return ""


def is_diversion_text(text: str) -> bool:
    return bool(DIVERSION_RX.search(text or ""))


class Diversions(TwistDeck13):
    """Uses TwistDeck13's tested cards; only the timing and the choice are new."""

    def __init__(self, ctx, cfg, log=None):
        super().__init__(ctx, cfg, log)
        c = cfg.get("v025") or {}
        self.owed_min = int(c.get("diversions", 2))
        self.div_gap = float(c.get("diversion_gap_s", 150))
        self.qmarks = float(c.get("question_marks", 0.4))
        self.bombers = str(c.get("bombers", "story"))
        self.op_id = None
        self.played: list = []          # [{"t", "card", "text", "eid", "pos", "marker"}]
        self.last_t = 0.0
        self.live_t = 0.0
        self.track: dict = {}           # player -> [(t, pos)]
        self.since: float = 0.0         # conditions held since
        self.rng = random.random

    # ------------------------------------------------------------------ the operation
    def reset(self, op_id):
        self.op_id, self.played, self.last_t, self.live_t, self.since = op_id, [], 0.0, time.time(), 0.0

    def _ctl_op(self):
        ctl = self.ctx.get("controller")
        cur = ctl.store.current_op() if ctl is not None else None
        return ctl, cur

    def _plan_diversions(self) -> list:
        v = self.ctx.get("v022") or {}
        plan = v.get("plan")
        evs = getattr(plan, "events", []) if plan is not None else []
        return [e for e in evs if e.get("kind") == "diversion"]

    def owed(self) -> int:
        return max(self.owed_min, min(3, len(self._plan_diversions())))

    def story_text(self) -> str:
        v = self.ctx.get("v022") or {}
        parts = []
        of = v.get("opfile")
        try:
            parts += [of.briefing(), of.behavior(), of.zeus_only()] if of is not None else []
        except Exception:                                   # noqa: BLE001
            pass
        _ctl, cur = self._ctl_op()
        prem = ((cur or {}).get("contract") or {}).get("premise") or {}
        parts += [str(prem.get("premise") or ""), str(prem.get("enemy") or "")]
        parts += [str(e.get("what") or "") for e in self._plan_diversions()]
        return " ".join(parts)

    def bombers_ok(self) -> bool:
        if self.bombers == "always":
            return True
        if self.bombers in ("never", "off"):
            return False
        return bool(STORY_BOMBERS.search(self.story_text()))

    # ------------------------------------------------------------------ where are they
    def _objective_pos(self, ctl, cur):
        try:
            objs = ctl.store.objectives(cur["id"])
        except Exception:                                   # noqa: BLE001
            return None
        act = [o for o in objs if o["status"] == "active" and not o.get("optional")] or [o for o in objs if o["status"] == "active"]
        if not act:
            return None
        p = ((act[0].get("site") or {}).get("pos") or [])[:2]
        return p or None

    def moving(self, players, now) -> bool:
        """A player covered 120 m+ in the last 60 s (car or foot)."""
        out = False
        for p in players:
            nm, pos = p.get("name"), p.get("pos")
            if not nm or not pos:
                continue
            tr = [x for x in self.track.get(nm, []) if now - x[0] <= 75] + [(now, list(pos[:2]))]
            self.track[nm] = tr
            old = [x for x in tr if now - x[0] >= 45]
            if old and math.dist(old[0][1], pos[:2]) >= 120:
                out = True
        return out

    def due(self, now=None) -> tuple[bool, str]:
        now = now or time.time()
        ctl, cur = self._ctl_op()
        if not cur or cur.get("state") != "ACTIVE":
            if self.op_id is not None:
                self._clear_marks()
            self.op_id = None
            return False, "no live operation"
        if cur["id"] != self.op_id:
            self.reset(cur["id"])
        if len(self.played) >= self.owed():
            return False, "all diversions played"
        st = self.ctx.get("state")
        pls = [p for p in (st.players() if st is not None else []) if p.get("pos") and p.get("alive", True)]
        if not pls:
            return False, "no players"
        moving = self.moving(pls, now)
        if now - self.live_t < 60 or now - self.last_t < self.div_gap:
            return False, "too soon"
        try:
            hq = st.resolve("HQ")
        except Exception:                                   # noqa: BLE001
            hq = None
        obj = self._objective_pos(ctl, cur)
        lead = pls[0]
        if hq and all(math.dist(p["pos"][:2], hq[:2]) < 500 for p in pls):
            return False, "still at HQ"
        if obj and any(math.dist(p["pos"][:2], obj) < 650 for p in pls):
            return False, "at the objective"
        if not moving:
            self.since = 0.0
            return False, "not travelling"
        v = self.view()
        if v["hurt"] or v["contact"]:
            self.since = 0.0
            return False, "contact / hurt"
        if not self.since:
            self.since = now
        if now - self.since < 15:
            return False, "settling"
        _ = lead
        return True, ""

    # ------------------------------------------------------------------ choosing and playing
    def next_card(self, v) -> tuple[str, dict | None]:
        driving = bool(v.get("driving"))
        pool = set(CAR_CARDS if driving else FOOT_CARDS)
        if self.bombers_ok():
            pool.add("bomber")
        done_ids = {p.get("eid") for p in self.played}
        for e in self._plan_diversions():
            if e.get("id") in done_ids or e.get("done"):
                continue
            c = card_for(str(e.get("what") or ""), pool) or ("stranded_civilian" if "stranded_civilian" in pool else sorted(pool)[0])
            return c, e
        used = {p["card"] for p in self.played}
        cands = [c for c in (CAR_CARDS if driving else FOOT_CARDS) if c not in used and c != "ied"] or list(pool)
        if "bomber" in pool and "bomber" not in used and self.rng() < 0.35:
            return "bomber", None
        return random.choice(cands), None

    def play_bomber(self, v) -> tuple:
        s = random.choice(v["driving"] or v["sits"])
        a = self._ahead_road(s.get("player"), 550)
        if not a:
            return False, "no road ahead out of sight", ""
        r = self._q(f'[{sqv(list(a["pos"][:2]))}, {float(a.get("dir") or 0)}] call AIZ25_fnc_bomber', timeout=10)
        if not (isinstance(r, dict) and r.get("ok")):
            return False, f"no bomber ({r})", ""
        self._register_person(r["man"], r["name"], "suicide bomber", "a civilian in a heavy black vest, sweating, praying under his breath",
                              "nothing he will say - he runs at the nearest soldier when they are close")
        return True, (f"a suicide bomber {r['name']} ({r['man']}) waits beside the road ahead at {r['pos']} - a civilian in a heavy "
                      f"black vest; he runs at the nearest player when they are ~140 m away"), ""

    def _mark(self, pos) -> str:
        name = f"aiz11_v25_q_{len(self.played)}_{int(time.time()) % 10000}"
        item = [name, "ICON", "hd_unknown", "ColorBlack", [round(pos[0]), round(pos[1])], [0.7, 0.7], "", 0.9, "Solid", 0]
        r = self._q(f"[{sqv([item])}] call AIZ11_fnc_mapDraw", timeout=6)
        return name if r is not None else ""

    def _clear_marks(self, only_near=None):
        names = []
        for p in self.played:
            if p.get("marker") and (only_near is None or only_near(p)):
                names.append(p["marker"])
                p["marker"] = ""
        if names:
            self._q(f"[{sqv(names)}] call AIZ11_fnc_mapDelete", timeout=6)

    def tick(self, now=None):
        now = now or time.time()
        if self.played:                                     # a "?" goes when they reach it or after 10 min
            st = self.ctx.get("state")
            pls = [p for p in (st.players() if st is not None else []) if p.get("pos")]
            self._clear_marks(lambda p: now - p["t"] > 600 or (p.get("pos") and any(math.dist(q["pos"][:2], p["pos"][:2]) < 90 for q in pls)))
        ok_due, why = self.due(now)
        if not ok_due:
            return None
        if self.rng() > 0.6:
            return None
        v = self.view()
        card, ev = self.next_card(v)
        if not card:
            return None
        self.trip = {"id": self.trip["id"] + 1, "start": now - 60, "last_seen": now, "kind": "car" if v["driving"] else "foot",
                     "twisted": False}
        if not v["sits"]:
            return None
        ok, text, line = self.play_bomber(v) if card == "bomber" else self.play(card, v)
        self.last_t = time.time()
        if not ok:
            self.log("hb", f"V025 diversion {card}: not possible now - {text}")
            self.last_t = time.time() - self.div_gap + 45             # try again soon
            return None
        pos = None
        m = re.search(r"\[(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)", text)
        if m:
            pos = [float(m.group(1)), float(m.group(2))]
        rec = {"t": time.time(), "card": card, "text": text, "eid": (ev or {}).get("id"), "pos": pos, "marker": ""}
        if pos and self.rng() < self.qmarks:
            rec["marker"] = self._mark(pos)
        self.played.append(rec)
        self.used.append(card)
        self.history = (self.history + [f"{time.strftime('%H:%M')} diversion {card}: {text}"])[-20:]
        self.log("op", f"V025 diversion {len(self.played)}/{self.owed()} on the way: {card} - {text}"
                       + (" ('?' on the map)" if rec["marker"] else ""))
        runner = (self.ctx.get("v022") or {}).get("events")
        if ev is not None and runner is not None:
            try:
                runner.mark(ev["id"], f"played on the way as {card}: {text[:160]}", True)
            except Exception:                               # noqa: BLE001
                pass
        if line:
            chat = self.ctx.get("chat")
            if chat is not None and hasattr(chat, "push_voice"):
                chat.push_voice("line", {"text": line, "identity": "HQ"})
        d = self.ctx.get("director")
        if d is not None:
            plan_txt = f" The plan's diversion {ev['id']}: \"{str(ev.get('what'))[:240]}\" - dress it to match (brief_npc: name, " \
                       f"persona, what he knows/wants), but do NOT move or rebuild it." if ev else ""
            d.push_internal(f"DIVERSION on the way ({rec['card']}): {text}. It is REAL in the game, ahead of the players and out of "
                            f"sight.{plan_txt} Do not announce it; let them find it. Hold unless something needs a line.")
        return card

    def run(self):
        while not self._stop.is_set():
            self._stop.wait(10)
            try:
                st = self.ctx.get("state")
                if st is None or st.ready():
                    self.tick()
            except Exception as e:                          # noqa: BLE001
                self.log("warn", f"V025 diversions: {e}")


def normalise_plan(d: dict, owed: int = 2) -> list:
    """Planner output -> diversion events labelled as such; at least `owed` of them. -> notes"""
    notes = []
    ev = d.get("events") or []
    kinds = [e.get("kind") for e in ev]
    for e in ev:
        k = e.get("kind")
        if k in ("pressure", "atmosphere") and kinds.count(k) > 1 and is_diversion_text(str(e.get("what") or "")) \
                and sum(1 for x in ev if x.get("kind") == "diversion") < 3:
            kinds.remove(k)
            e["kind"] = "diversion"
            notes.append(f"{e.get('id')} is a diversion on the way (was {k})")
    n = sum(1 for e in ev if e.get("kind") == "diversion")
    defaults = ["A local on the roadside waves the players down: his car broke down and his kid is sick. Help costs two minutes.",
                "Something on the road ahead slows them down - a herd crossing, a wreck or a checkpoint, whatever fits the area.",
                "A teenager by the road tries to sell them phone chargers and knows one useful rumour."]
    i = 0
    while n < owed and i < len(defaults):
        eid = f"D{i + 1}"
        while any(x.get("id") == eid for x in ev):
            eid += "x"
        ev.append({"id": eid, "kind": "diversion", "when": {"manual": True}, "what": defaults[i], "telegraph": "", "hq_learns": "",
                   "fire_in_contact": False})
        notes.append(f"{eid} added: a diversion on the way")
        n += 1
        i += 1
    d["events"] = ev
    return notes
