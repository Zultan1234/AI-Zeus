"""Scenario population (D5 §2): what makes the world worth driving through when no operation runs.

The home area (named places within `build.home_area_km` of the base, outside the base radius) is planned once per
epoch as soon as L3 is licensed, from the density template. Items are built one at a time in the prep lane, each
only while its position is at least `build.min_build_dist_m` from every player and out of sight (the mission's
`unseen` guard decides at the moment of execution). A failed item tries up to 4 positions, then is dropped. Nothing
is said. Checkpoints need build_set, which is disabled in V021.0, so they are skipped.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from gm.desk import intents

HERE = Path(__file__).resolve().parent.parent
TEMPLATES = HERE / "catalog" / "templates" / "population"
SIZE_N = {"pair": 2, "team": 4, "squad": 8}
TOWN_TYPES = ("NameVillage", "NameCity", "NameCityCapital")


def _d(a, b):
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _off(p, m, deg):
    r = math.radians(deg)
    return [round(p[0] + m * math.sin(r), 1), round(p[1] + m * math.cos(r), 1)]


@dataclass
class Item:
    id: str
    role: str
    place: str
    spots: list
    size: str = "team"
    status: str = "planned"          # planned | building | routing | done | dropped | skipped
    tries: int = 0
    action: str = ""
    group: str = ""
    route: list = field(default_factory=list)
    why: str = ""


class Population:
    def __init__(self, cfg: dict, executor, rec=None, clock=None):
        b = (cfg.get("sections") or cfg).get("build") or {}
        self.min_dist = float(b.get("min_build_dist_m", 600))
        self.home_km = max(float(b.get("home_area_km", 3.5)), 4.0)
        self.max_units = int(b.get("max_gm_units", 60))
        self.enabled = bool(b.get("population", True))
        self.min_from_base = 1500.0
        self.ex, self.rec, self.clock = executor, rec, clock
        self.items: list = []
        self.density = None
        self.epoch = None
        self.enemy_side = "east"

    # ---------------------------------------------------------------- plan (deterministic)
    def plan(self, world, base: dict, density: str, epoch: str, enemy_side: str = "east"):
        self.density, self.epoch, self.enemy_side = density, epoch, enemy_side
        slots = json.loads((TEMPLATES / f"{density}.json").read_text(encoding="utf-8"))["slots"]
        bpos, brad = base["pos"], float(base.get("radius_m", 400))
        # only real towns, 1.5 km to home_area_km from the base (2026-11-16 in game: "Terminal", a local name at the
        # airport, was garrisoned next to the players' base)
        inner = max(self.min_from_base, brad + 300)
        named = [p for p in world.places if p.get("pos") and str(p.get("type", "")) in TOWN_TYPES]
        towns = sorted([p for p in named if inner <= _d(p["pos"], bpos) <= self.home_km * 1000], key=lambda p: _d(p["pos"], bpos))
        if len(towns) < 2:
            towns = sorted([p for p in named if _d(p["pos"], bpos) >= inner], key=lambda p: _d(p["pos"], bpos))[:4]
        items, n = [], 0
        def add(role, place, spots, size):
            nonlocal n
            n += 1
            items.append(Item(f"pop{n}", role, place["name"], spots, size))
        for i in range(slots.get("garrison", 0)):
            if i < len(towns):
                t = towns[i]
                add("garrison", t, [t["pos"]] + [_off(t["pos"], 60, a) for a in (0, 120, 240)], "team")
        for i in range(slots.get("foot_patrol", 0)):
            t = towns[(i + 1) % len(towns)] if towns else None
            if t:
                add("foot_patrol", t, [_off(t["pos"], 400, a) for a in (45, 135, 225, 315)], "team")
        for i in range(slots.get("motor_patrol", 0)):
            if len(towns) >= 2:
                a, b2 = towns[0], towns[1]
                add("motor_patrol", a, [_off(a["pos"], 250, ang) for ang in (90, 180, 270, 0)], "pair")
                items[-1].route = [a["pos"], b2["pos"]]
        for i in range(slots.get("reserve", 0)):
            if towns:
                t = towns[0]
                away = math.degrees(math.atan2(t["pos"][0] - bpos[0], t["pos"][1] - bpos[1]))
                add("reserve", t, [_off(t["pos"], m, away + s) for m in (1200, 1500) for s in (-20, 20)], "team")
        for i in range(slots.get("checkpoint", 0)):
            it = Item(f"pop{len(items) + 1}", "checkpoint", towns[0]["name"] if towns else "", [], "team",
                      status="skipped", why="build_set is disabled in V021.0")
            items.append(it)
        for i in range(slots.get("overwatch", 0)):
            if towns:
                t = towns[0]
                add("overwatch", t, [_off(t["pos"], 700, a) for a in (30, 150, 270, 330)], "pair")
        self.items = items
        if self.rec is not None:
            self.rec.write("population", what="planned", density=density, epoch=epoch,
                           items=[{"id": i.id, "role": i.role, "place": i.place, "status": i.status} for i in items])
        return items

    # ---------------------------------------------------------------- build, one item at a time
    def gm_units(self) -> int:
        return sum(SIZE_N.get(i.size, 4) for i in self.items if i.status in ("building", "routing", "done"))

    def step(self, world, store):
        if not self.enabled or not self.items:
            return
        busy = next((i for i in self.items if i.status in ("building", "routing")), None)
        if busy is not None:
            self._follow(busy, world, store)
            return
        players = [p["pos"] for p in world.alive_players()]
        for nxt in [i for i in self.items if i.status == "planned"]:
            if self.gm_units() + SIZE_N.get(nxt.size, 4) > self.max_units:
                self._end(nxt, "dropped", "desk.max_gm_units reached")
                continue
            while nxt.tries < len(nxt.spots):
                spot = nxt.spots[nxt.tries]
                if players and min(_d(spot, p) for p in players) < self.min_dist:
                    break                               # too close now: this item waits, the next one may go
                nxt.tries += 1
                if self._submit(nxt, spot):
                    return
            else:
                self._end(nxt, "dropped", "no position left")

    def _submit(self, it: Item, spot) -> bool:
        purpose = f"population:{self.epoch}:{it.id}:{it.tries}"
        if it.role == "garrison":
            i = intents.make("garrison_building", purpose, "prep", by="build", side=self.enemy_side, size=it.size,
                             pos=spot, radius=60, count=SIZE_N[it.size])
        elif it.role == "motor_patrol":
            i = intents.make("spawn_vehicle", purpose, "prep", by="build", **{"class": self._car(), "pos": spot,
                             "crewed": True, "side": self.enemy_side, "what": "car"})
        else:
            stance = "patrol" if it.role == "foot_patrol" else "hold"
            i = intents.make("spawn_group", purpose, "prep", by="build", side=self.enemy_side, size=it.size, stance=stance,
                             pos=spot, radius=40, count=SIZE_N[it.size])
        r = self.ex.submit(i)
        if isinstance(r, dict):
            it.why = r.get("refused") or "duplicate"
            return False
        it.status, it.action = "building", r.id
        return True

    def _car(self):
        return getattr(self, "car_class", None) or "O_MRAP_02_F"

    def _follow(self, it: Item, world, store):
        r = store.get(it.action)
        if r is None or r.open:
            return
        if it.status == "building":
            if r.state != "committed":
                it.status = "planned"                   # the next spot (a refusal or a failure)
                return
            it.group = next((p["ref"] for p in r.products if p.get("k") == "group"), "")
            if it.role in ("foot_patrol", "motor_patrol") and it.group:
                center = it.spots[it.tries - 1]
                pts = it.route or [_off(center, 250, a) for a in (0, 120, 240)]
                if len(pts) < 2:
                    pts = pts + [_off(center, 250, 180)]
                i = intents.make("patrol_route", f"population:{self.epoch}:{it.id}:route", "prep", by="build",
                                 group=it.group, points=pts, cycle=True, posture={"behaviour": "safe", "speed": "limited"})
                rr = self.ex.submit(i)
                if not isinstance(rr, dict):
                    it.status, it.action = "routing", rr.id
                    return
            self._end(it, "done", r.history[-1][2])
        elif it.status == "routing":
            self._end(it, "done", "route " + r.state)

    def _end(self, it: Item, status: str, why: str):
        it.status, it.why = status, why
        if self.rec is not None:
            self.rec.write("population", what=status, item=it.id, role=it.role, place=it.place, why=str(why)[:160],
                           group=it.group)

    def summary(self) -> str:
        if not self.items:
            return "population: not planned"
        c = {}
        for i in self.items:
            c[i.status] = c.get(i.status, 0) + 1
        return f"population {self.density}: " + ", ".join(f"{v} {k}" for k, v in sorted(c.items()))
