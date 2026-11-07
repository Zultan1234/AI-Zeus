"""V014 SITE DATABASE: the model chooses among MEASURED places instead of inventing coordinates.

The mission measures an area once (aizeus14.sqf AIZ14_fnc_siteScan): open ground and its free radius, clearings in
woods, courtyards between houses, straight road segments (width, free shoulders, bridges skipped), junctions, hills,
landing zones and buildings (real size, storeys, positions). The result is cached per map in sites/sites_<world>.json,
so the next session starts with it. A background pass measures towns near the players while nothing else happens.

sites(near, purpose) returns 3-5 summaries such as
  site:X41 - road: straight 7 m road, free shoulders both sides, 140 m from the nearest house, 1.2 km NE of Gravia
and every tool accepts "site:X41". Sites in use (a composition sits there) are marked and skipped.
"""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

# purpose -> (site kinds, test(site) -> ok, prefer: callable(site) -> score bonus)
def _free(n):
    return lambda s: s["freeR"] >= n


PURPOSES = {
    "checkpoint": (["road"], lambda s: s["roadW"] >= 5 and s["extra"] in (1, 2, 3), lambda s: (6 if s["extra"] == 3 else 0) + min(s["nearHouse"], 120) / 20),
    "roadblock": (["road", "junction"], lambda s: s["roadW"] >= 4, lambda s: min(s["nearHouse"], 120) / 20),
    "ambush": (["road"], lambda s: True, lambda s: min(s["nearHouse"], 200) / 25),
    "camp": (["clearing", "open"], _free(10), lambda s: (8 if s["kind"] == "clearing" else 0) + min(s["nearHouse"], 300) / 40),
    "hideout": (["clearing", "open"], _free(7), lambda s: (8 if s["kind"] == "clearing" else 0) + min(s["nearHouse"], 300) / 30),
    "outpost": (["open", "lz", "hill"], lambda s: s["freeR"] >= 10 or s["kind"] == "hill", lambda s: s["freeR"] / 4),
    "hq": (["lz", "open"], _free(16), lambda s: s["freeR"] / 3 - s["slope"] / 3),
    "fob": (["lz", "open"], _free(16), lambda s: s["freeR"] / 3 - s["slope"] / 3),
    "mortar": (["open", "clearing", "courtyard"], _free(7), lambda s: min(s["nearHouse"], 150) / 30),
    "aa": (["hill", "open", "lz"], lambda s: s["kind"] == "hill" or s["freeR"] >= 10, lambda s: 6 if s["kind"] == "hill" else 0),
    "sniper": (["hill"], lambda s: True, lambda s: 0),
    "overwatch": (["hill"], lambda s: True, lambda s: 0),
    "lz": (["lz", "open"], _free(16), lambda s: s["freeR"] / 2 - s["slope"]),
    "staging": (["open", "lz", "clearing"], _free(10), lambda s: s["freeR"] / 4),
    "market": (["courtyard", "open"], _free(7), lambda s: 8 - min(s["nearHouse"], 40) / 5),
    "medical": (["open", "courtyard", "lz"], _free(10), lambda s: s["freeR"] / 4),
    "supplies": (["open", "clearing", "courtyard"], _free(7), lambda s: 0),
    "building": (["building"], lambda s: True, lambda s: 0),
    "hostage": (["building"], lambda s: True, lambda s: min(s["nearHouse"] if s["nearHouse"] else 50, 80) / 10),
    "intel": (["building"], lambda s: True, lambda s: 0),
    "any": (["open", "clearing", "courtyard", "lz", "road", "hill", "junction"], lambda s: True, lambda s: 0),
}
WORD_PURPOSE = [("checkpoint", "checkpoint"), ("roadblock", "roadblock"), ("road block", "roadblock"), ("ambush", "ambush"),
                ("camp", "camp"), ("hideout", "hideout"), ("outpost", "outpost"), ("observation", "outpost"), ("command", "hq"),
                ("hq", "hq"), ("fob", "fob"), ("base", "fob"), ("mortar", "mortar"), ("artillery", "mortar"), ("aa", "aa"),
                ("anti-air", "aa"), ("sniper", "sniper"), ("overwatch", "overwatch"), ("landing", "lz"), ("lz", "lz"),
                ("helipad", "lz"), ("staging", "staging"), ("market", "market"), ("medical", "medical"), ("hospital", "medical"),
                ("supply", "supplies"), ("cache", "supplies"), ("depot", "supplies"), ("hostage", "hostage"), ("intel", "intel"),
                ("building", "building"), ("house", "building")]
FIELDS = ["kind", "pos", "freeR", "slope", "roadDist", "roadW", "dir", "nearHouse", "extra"]


def purpose_of(text: str) -> str:
    t = " " + str(text).lower() + " "
    for w, p in WORD_PURPOSE:
        if w in t:
            return p
    return "any"


class SiteDB:
    def __init__(self, ctx, cfg, folder: Path, log=None):
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        c = cfg.get("sites") or {}
        self.scan_radius = float(c.get("scan_radius_m", 450))
        self.bg_every = float(c.get("background_every_s", 120))
        self.folder = Path(folder)
        self.world = ""
        self.data = {"areas": [], "sites": [], "used": {}}
        self.seq = 0
        self._lock = threading.RLock()
        self._stop = threading.Event()

    # ------------------------------------------------------------------ storage
    def path(self) -> Path:
        return self.folder / f"sites_{(self.world or 'unknown').lower()}.json"

    def load(self, world: str):
        self.world = world or "unknown"
        try:
            self.data = json.loads(self.path().read_text(encoding="utf-8"))
            self.data.setdefault("used", {})
            self.seq = max([int(s["id"][1:]) for s in self.data["sites"] if str(s.get("id", "")).startswith("X")] or [0])
            self.log("system", f"sites: {len(self.data['sites'])} measured places on {self.world} from the cache")
        except Exception:  # noqa: BLE001
            self.data = {"areas": [], "sites": [], "used": {}}
        self._publish(self.data["sites"])

    def save(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self.path().write_text(json.dumps(self.data, separators=(",", ":")), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            self.log("warn", f"sites: could not save the cache ({e})")

    def _publish(self, sites):
        """Every tool resolves "site:X12" through the world state's site table."""
        st = self.ctx.get("state")
        if st is None:
            return
        for s in sites:
            st.sites[s["id"]] = {"pos": list(s["pos"]), "purpose": s["kind"], "note": self.describe(s, with_place=False)}

    # ------------------------------------------------------------------ measuring
    def covered(self, pos, r=None) -> bool:
        r = r or self.scan_radius
        return any(math.dist(a["c"], pos[:2]) + r * 0.5 <= a["r"] for a in self.data["areas"])

    def scan(self, pos, radius=None, force=False) -> int:
        radius = float(radius or self.scan_radius)
        if not force and self.covered(pos, radius):
            return 0
        tools = self.ctx.get("tools")
        if tools is None:
            return 0
        r = tools._q(f"[[{round(pos[0])}, {round(pos[1])}], {int(radius)}] call AIZ14_fnc_siteScan", spawn=True, timeout=90)
        if not isinstance(r, list):
            self.log("warn", f"sites: scan at {[round(pos[0]), round(pos[1])]} failed ({str(r)[:80]})")
            return 0
        new = []
        with self._lock:
            for row in r:
                if not isinstance(row, list) or len(row) < 9:
                    continue
                s = dict(zip(FIELDS, row[:9]))
                if any(math.dist(o["pos"], s["pos"]) < 12 and o["kind"] == s["kind"] for o in self.data["sites"]):
                    continue
                self.seq += 1
                s["id"] = f"X{self.seq}"
                new.append(s)
            self.data["sites"].extend(new)
            self.data["areas"].append({"c": [round(pos[0]), round(pos[1])], "r": radius, "t": time.time()})
        self._publish(new)
        self.save()
        self.log("game", f"sites: measured {len(new)} places around {self._place_word(pos)}")
        return len(new)

    # ------------------------------------------------------------------ using
    def _place_word(self, pos) -> str:
        st = self.ctx.get("state")
        try:
            near = st.places_near(pos, 1) if st is not None else []
        except Exception:  # noqa: BLE001
            near = []
        if near:
            d, name, b = near[0][0], near[0][1], near[0][4]
            if d < 300:
                return f"in {name}"
            comp = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((((b + 180) % 360) + 22.5) // 45) % 8]
            return f"{round(d / 100) / 10} km {comp} of {name}"
        return f"grid {int(pos[0] / 100):03d}{int(pos[1] / 100):03d}"

    def describe(self, s, with_place=True) -> str:
        k = s["kind"]
        if k == "road":
            sh = {1: "a free shoulder on the left", 2: "a free shoulder on the right", 3: "free shoulders both sides"}.get(s["extra"], "no shoulders")
            txt = f"road: straight {s['roadW']} m road, {sh}, {s['nearHouse']} m from the nearest house, heading {s['dir']}"
        elif k == "junction":
            txt = f"junction of {s['extra']} roads, {s['roadW']} m wide, {s['nearHouse']} m from the nearest house"
        elif k == "building":
            e = s["extra"] if isinstance(s["extra"], list) else []
            txt = (f"building: {e[2] if len(e) > 2 else '?'}-storey {e[0] if e else ''} {e[5] if len(e) > 5 else 'house'}, "
                   f"{max(e[1]) if len(e) > 1 and e[1] else '?'} x {min(e[1][:2]) if len(e) > 1 and e[1] else '?'} m, {e[3] if len(e) > 3 else '?'} positions"
                   + (", ruined" if len(e) > 6 and e[6] else ""))
        elif k == "hill":
            txt = f"hill top, {s['extra']} m high, {s['roadDist']} m from a road"
        else:
            word = {"open": "open ground", "clearing": "clearing in the trees", "courtyard": "courtyard between houses", "lz": "flat open ground (landing zone)"}.get(k, k)
            txt = f"{word}, {s['freeR']} m free radius, slope {s['slope']}%, {s['nearHouse']} m from houses, road {s['roadDist']} m away"
        used = self.data["used"].get(s["id"])
        if used:
            txt += f" [IN USE by {used['by']}]"
        return f"site:{s['id']} - {txt}" + (f", {self._place_word(s['pos'])}" if with_place else "")

    def query(self, near, purpose="any", n=5, min_m=0, max_m=1500, exclude_used=True, scan=True) -> list:
        purpose = purpose if purpose in PURPOSES else purpose_of(purpose)
        kinds, ok, prefer = PURPOSES.get(purpose, PURPOSES["any"])
        if scan and not self.covered(near, max(250, min(max_m, self.scan_radius))):
            self.scan(near, max(300, min(max_m, 700)))
        with self._lock:
            cands = []
            for s in self.data["sites"]:
                if s["kind"] not in kinds:
                    continue
                d = math.dist(s["pos"], near[:2])
                if d < min_m or d > max_m:
                    continue
                if exclude_used and s["id"] in self.data["used"]:
                    continue
                try:
                    if not ok(s):
                        continue
                    sc = prefer(s) - d / max(max_m, 1) * 4
                except Exception:  # noqa: BLE001
                    continue
                cands.append((sc, s))
        cands.sort(key=lambda x: -x[0])
        picks = [s for _, s in cands[: n * 3]]
        # out of the players' sight first (hostile scenes are never built in view)
        vis = self._visible([s["pos"] for s in picks])
        picks = [s for s, v in zip(picks, vis) if not v] + [s for s, v in zip(picks, vis) if v]
        return picks[:n]

    def _visible(self, positions) -> list:
        tools = self.ctx.get("tools")
        if not positions or tools is None:
            return [False] * len(positions)
        r = tools._q(f"{json.dumps([[round(p[0]), round(p[1])] for p in positions])} apply {{ ([_x] call AIZ3_fnc_visibleCount) > 0 }}", timeout=8)
        return r if isinstance(r, list) and len(r) == len(positions) else [False] * len(positions)

    def mark_used(self, site_id: str, by: str):
        sid = str(site_id).replace("site:", "").upper()
        with self._lock:
            if any(s["id"] == sid for s in self.data["sites"]):
                self.data["used"][sid] = {"by": by, "t": time.time()}
        self.save()

    def site(self, ref):
        sid = str(ref).replace("site:", "").strip().upper()
        with self._lock:
            return next((s for s in self.data["sites"] if s["id"] == sid), None)

    # ------------------------------------------------------------------ background: measure towns near the players
    def run(self):
        while not self._stop.wait(self.bg_every):
            try:
                st = self.ctx.get("state")
                if st is None or not st.ready():
                    continue
                pls = [p["pos"] for p in st.players() if p.get("pos")]
                if not pls:
                    continue
                todo = []
                for pl in st.places if hasattr(st, "places") else []:
                    if str(pl[1]).lower() not in ("namevillage", "namecity", "namecitycapital", "namelocal"):
                        continue
                    if min(math.dist(pl[2][:2], q[:2]) for q in pls) <= 2500 and not self.covered(pl[2]):
                        todo.append(pl)
                if todo:
                    todo.sort(key=lambda pl: min(math.dist(pl[2][:2], q[:2]) for q in pls))
                    self.scan(todo[0][2])
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"sites: background scan: {e}")

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="sites").start()

    def stop(self):
        self._stop.set()
