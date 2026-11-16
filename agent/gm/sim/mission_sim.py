"""A Python model of the V021 mission: importer, gate, verbs, queries and reports (D1 §3 gm.sim, D9 WP2).

It implements D4 §3 step by step, exactly as aizeus21_gate.sqf does, so the agent can be tested offline against
the same rules, with faults injected. It reads the command files Outbound writes (the same folder, the same
numbering, the same importer rules: AIZ5_HB every 10 s, a missing file skipped after 3 s with AIZ5_GAP) and
produces the same .rpt lines, already cleaned as RptTail delivers them.

Time is the mission clock `t`, advanced by `advance(dt)`. Nothing here touches the real game.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

from gm.link import sqf

CHUNK = 700
SIDES_ENEMY = ("east", "independent", "guer")

# verb -> (lock, max_s, body duration s, nargs, guard kind or None, minimum guard distance)
VERBS = {
    "spawn_object":      ("world", 20, 1.0, 4, "create", 300),
    "remove":            ("world", 20, 0.5, 2, None, 0),
    "selftest_wait":     ("world", 8, None, 1, None, 0),
    "spawn_group":       ("world", 30, 2.0, 7, "create", 300),
    "garrison_building": ("world", 30, 2.0, 7, "create", 300),
    "spawn_vehicle":     ("world", 20, 1.0, 6, "create", 20),
    "set_posture":       ("world", 10, 0.2, 6, "group", 0),
    "move_group":        ("world", 10, 0.2, 8, "group", 0),
    "rest_group":        ("world", 10, 0.2, 8, "group", 0),
    "patrol_route":      ("world", 10, 0.2, 8, "group", 0),
    "speak":             ("none", 5, 0.1, 3, None, 0),
    "set_marker":        ("none", 5, 0.1, 5, None, 0),
    "clear_marker":      ("none", 5, 0.1, 1, None, 0),
    "set_faction":       ("world", 30, 1.0, 2, None, 0),
    "qrf":               ("world", 30, 1.0, 5, "create", 300),
    "convoy":            ("world", 40, 1.0, 6, "create", 300),
    "mortar_team":       ("world", 30, 1.0, 4, "create", 300),
    "sniper_team":       ("world", 30, 1.0, 3, "create", 300),
    "vehicle_patrol":    ("world", 30, 1.0, 4, "create", 300),
    "road_ambush":       ("world", 30, 1.0, 4, "create", 300),
    "ied":               ("world", 20, 0.5, 4, "create", 200),
    "minefield":         ("world", 30, 0.5, 6, "create", 300),
    "hvt":               ("world", 30, 1.0, 5, "create", 300),
    "downed_aircraft":   ("world", 40, 1.0, 4, "create", 300),
    "set_environment":   ("none", 10, 0.1, 6, None, 0),
    "player_state":      ("none", 10, 0.1, 2, None, 0),
    "arsenal_box":       ("world", 15, 0.5, 3, None, 0),
}
POS_INDEX = {"spawn_object": 1, "spawn_vehicle": 1, "spawn_group": 2, "garrison_building": 2}
GROUP_PIECES = {"qrf": 6, "convoy": 6, "mortar_team": 2, "sniper_team": 2, "vehicle_patrol": 3, "road_ambush": 6, "hvt": 4,
                "downed_aircraft": 4}
DISABLED = {"build_set"}
COMPOSITIONS = {"fireteam": 4, "squad": 8, "sentries": 2, "at_team": 3}
POSTURES = ("garrison", "defend", "patrol", "hold", "ambush", "wander")


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class MissionSim:
    def __init__(self, bridge_dir, players=None, epoch="E1-sim", los_m=400.0, seed=1, places=None):
        self.dir = Path(bridge_dir)
        self.t = 0.0
        self.epoch = epoch
        self.lines: list = []
        self.rng = random.Random(seed)
        self.los_m = los_m
        self.players = players if players is not None else [{"name": "mahdi", "pos": [14600.0, 16800.0], "alive": True}]
        self.places = places if places is not None else [
            ["Telos", "NameVillage", [16207, 17297]], ["Kalithea", "NameVillage", [17827, 18129]],
            ["Athira", "NameCity", [14000, 18700]], ["Kavala", "NameCityCapital", [3560, 13000]],
            ["Pyrgos", "NameCityCapital", [16800, 12700]], ["Sofia", "NameCity", [25600, 21300]]]
        self.base = [15193.0, 17347.0]  # AIZ5_fnc_base
        self.groups: dict = {}         # gid -> group
        self.entities: dict = {}       # ref -> {"k": vehicle|object, "pos", "alive", "tag", "cls", "damage"}
        self.markers: dict = {}
        self.factions: dict = {}
        self.key_seq = 0
        self.gid_seq = 100
        # importer
        self.seq = 1
        self.gap_n, self.gap_t = -1, 0.0
        self.next_poll = 0.0
        self.next_hb5 = 0.0
        # gate
        self.claim = ""
        self.ledger: dict = {}
        self.lock = ""
        self.running: dict = {}        # id -> {"done_at", "result", "max_until"}
        self.next_hb = 0.0
        self.next_tags = 30.0
        self.next_status = 0.0
        self.status_seq = 0
        self.sit_seq = 0
        # faults (one-shot unless noted)
        self.faults = {"drop_next_reply": False, "drop_next_command": False, "delay_next_command": False,
                       "duplicate_run_bug": False, "script_error_next": False, "never_return_next": False,
                       "no_gate": False, "silent": False, "silent_gate": False,
                       "fail_after_create_next": False, "skip_next_query_file": False}
        self.delayed: list = []
        self.delay_ids: set = set()       # every copy of these ids arrives only after its notAfter (G-3)
        self.runs_per_id: dict = {}
        self.reports = True            # AIZP_STATUS / SITUATION every 10 s, AIZP_CENSUS every census_s
        self.census_s = 60.0
        self.next_census = 0.0
        self.census_seq = 0
        self.mods = ["cba"]
        self.lines.append(f"AIZP_EPOCH {self.epoch} 0")
        self.lines.append("AIZ12_MISSION AI_ZEUS_TEST_ALTIS_V021 Altis")
        js = json.dumps({"places": [[p[0], p[1], p[2]] for p in self.places]}, separators=(",", ":"))
        self.lines.append(f"AIZEUS_WORLD 0 1 {js}")
        self.lines.append("AIZP_SWITCHES digIn=false unitCheck=false autoCleanup=false legacyImport=false")

    # ================================================================ helpers
    def emit(self, prefix: str, key: str, obj):
        if self.faults["silent"] or (self.faults["silent_gate"] and prefix.startswith("AIZG_")):
            return
        js = json.dumps(obj, separators=(",", ":"))
        n = max(1, math.ceil(len(js) / CHUNK))
        for i in range(n):
            self.lines.append(f"{prefix} {key} {i} {n} {js[i * CHUNK:(i + 1) * CHUNK]}")

    def take_lines(self) -> list:
        out, self.lines = self.lines, []
        return out

    def new_key(self, prefix):
        self.key_seq += 1
        return f"{prefix}{self.key_seq}"

    def alive_players(self):
        return [p for p in self.players if p.get("alive", True)]

    def nearest_player(self, pos):
        ps = self.alive_players()
        return min((dist(p["pos"], pos) for p in ps), default=1e9)

    def los(self, pos):
        return any(dist(p["pos"], pos) < self.los_m for p in self.alive_players())

    def add_group(self, side="east", n=4, pos=(17000.0, 18000.0), name="Alpha", baseline=True, waypoints=None):
        self.gid_seq += 1
        gid = f"2:{self.gid_seq}"
        self.groups[gid] = {"gid": gid, "key": "", "name": name, "side": side, "alive": n, "pos": [float(pos[0]), float(pos[1])],
                            "beh": "SAFE", "cm": "YELLOW", "spd": "NORMAL", "form": "WEDGE", "stance": "AUTO",
                            "wps": [list(w) for w in (waypoints or [])], "cycle": False, "wp_i": 0, "tag": "",
                            "classes": ["O_Soldier_F"] * n, "baseline": baseline}
        return gid

    # ================================================================ time
    def advance(self, dt: float, step: float = 0.2):
        end = self.t + dt
        while self.t < end - 1e-9:
            self.t = min(end, self.t + step)
            self._tick()

    def _tick(self):
        if self.t >= self.next_hb5:
            self.next_hb5 = self.t + 10
            self.lines.append(f"AIZ5_HB {self.seq} dll")
        if self.t >= self.next_poll:
            self.next_poll = self.t + 0.2
            self._import()
        for d in list(self.delayed):
            if self.t >= d[0]:
                self.delayed.remove(d)
                self._execute(d[1])
        self._bodies()
        self._move()
        if not self.faults["no_gate"] and self.t >= self.next_hb:
            self.next_hb = self.t + 2
            self.emit("AIZG_HB", "hb", {"e": self.epoch, "t": round(self.t, 2), "c": self.claim, "f": self.lock})
        if self.t >= self.next_tags:
            self.next_tags = self.t + 30
            self._tags()
        if self.reports and self.t >= self.next_status:
            self.next_status = self.t + 10
            self._reports()
        if self.reports and self.t >= self.next_census:
            self.next_census = self.t + self.census_s
            self._census()
        if not getattr(self, "_packs_sent", False) and self.t >= 1.0 and not self.faults["no_gate"]:
            self._packs_sent = True
            self.emit("AIZG_PACKS", "packs", {"e": self.epoch, "t": round(self.t, 2), "mods": self.mods, "world": "Altis"})

    # ================================================================ importer (aizeus5_core.sqf rules)
    def _import(self):
        for _ in range(4):
            f = self.dir / f"c_{self.seq}.sqf"
            if not f.exists():
                later = [int(p.stem[2:]) for p in self.dir.glob("c_*.sqf") if p.stem[2:].isdigit() and int(p.stem[2:]) > self.seq]
                if not later:
                    self.gap_n = -1
                    return
                if self.gap_n != self.seq:
                    self.gap_n, self.gap_t = self.seq, self.t
                    return
                if self.t - self.gap_t > 3:
                    nxt = min(later)
                    for g in range(self.seq, min(nxt, self.seq + 20)):
                        self.lines.append(f"AIZ5_GAP {g}")
                    self.seq = nxt
                    self.gap_n = -1
                return
            text = f.read_text(encoding="utf-8")
            n = self.seq
            self.seq += 1
            pc = sqf.parse_command(text)
            if self.faults["skip_next_query_file"] and pc is not None and pc["form"] == "query":
                self.faults["skip_next_query_file"] = False           # read past without running, no marker
                continue
            self.gap_n = -1
            self.lines.append(f"AIZ5_BEGIN {n}")
            cmd = sqf.parse_command(text)
            if cmd is None:
                self.lines.append("Error in expression <" + text[:40] + ">")
            elif self.faults["drop_next_command"] and cmd["form"] == "gate":
                self.faults["drop_next_command"] = False
            elif cmd["form"] == "gate" and (self.faults["delay_next_command"] or cmd["id"] in self.delay_ids):
                if self.faults["delay_next_command"]:
                    self.faults["delay_next_command"] = False
                    self.delay_ids.add(cmd["id"])
                self.delayed.append((cmd["not_after"] + 1.0, cmd))
            else:
                self._execute(cmd)
            self.lines.append(f"AIZ5_END {n}")

    def _execute(self, cmd):
        if self.faults["no_gate"]:
            self.lines.append("Error in expression <the gate function> Error Undefined variable")
            return
        if cmd["form"] == "gate":
            self.gate(cmd)
        else:
            self.query(cmd)

    # ================================================================ the gate (D4 §3.2, in order)
    def _ref(self, id_, why):
        self.emit("AIZG_REF", id_, {"id": id_, "why": why, "t": round(self.t, 2)})

    def _end_line(self, id_, e, replay=False):
        if self.faults["drop_next_reply"] and not replay:
            self.faults["drop_next_reply"] = False
            return
        self.emit("AIZG_END", id_, {"id": id_, "st": e["st"], "t": round(e.get("t1") or self.t, 2), "res": e.get("res") or {},
                                    "prod": e.get("prod") or [], "replay": replay})

    def gate(self, c):
        id_, verb, args = c["id"], c["verb"], c["args"]
        if c["epoch"] != self.epoch:                                                     # 1
            return self._ref(id_, "WRONG_EPOCH")
        if self.claim == "":                                                              # 2
            self.claim = c["controller"]
            self.emit("AIZG_CLAIM", "claim", {"e": self.epoch, "c": self.claim, "t": round(self.t, 2)})
        elif self.claim != c["controller"]:
            return self._ref(id_, "WRONG_CONTROLLER")
        e = self.ledger.get(id_)
        if e is not None and not self.faults["duplicate_run_bug"]:                         # 3
            if e["st"] == "running":
                self.emit("AIZG_ACK", id_, {"id": id_, "t": round(self.t, 2)})
            elif e["st"] in ("expired", "cancelled"):
                self._ref(id_, e["st"].upper())
            else:
                self._end_line(id_, e, replay=True)
            return
        if verb == "cancel":                                                              # 4
            tgt = str((args or [""])[0])
            te = self.ledger.get(tgt)
            if te is None:
                self.ledger[tgt] = {"st": "cancelled", "verb": "?", "t0": self.t, "t1": self.t}
                self.ledger[id_] = {"st": "done", "verb": "cancel", "t0": self.t, "t1": self.t, "res": {"cancelled": tgt}, "prod": []}
                return self._end_line(id_, self.ledger[id_])
            self.ledger[id_] = {"st": "error", "verb": "cancel", "t0": self.t, "t1": self.t,
                                "res": {"why": "target " + te["st"]}, "prod": []}
            return self._end_line(id_, self.ledger[id_])
        if self.t > float(c["not_after"]):                                                # 5
            self.ledger[id_] = {"st": "expired", "verb": verb, "t0": self.t, "t1": self.t}
            return self._ref(id_, "EXPIRED")
        if verb in DISABLED:                                                              # 6
            return self._ref(id_, "DISABLED")
        if verb not in VERBS:
            return self._ref(id_, "UNKNOWN_VERB")
        lock, max_s, dur, nargs, guard, gmin = VERBS[verb]
        if not isinstance(args, list) or len(args) != nargs:
            return self._ref(id_, "BAD_ARGS")
        if lock == "world" and self.lock:                                                 # 7
            return self._ref(id_, "BUSY")
        why = self._guard(verb, args, guard, gmin)                                        # 8
        if why:
            return self._ref(id_, "GUARD:" + why)
        self.ledger[id_] = {"st": "running", "verb": verb, "t0": self.t, "t1": None, "res": None, "prod": []}  # 9
        if lock == "world":
            self.lock = id_
        self.emit("AIZG_ACK", id_, {"id": id_, "t": round(self.t, 2)})
        never = verb == "selftest_wait" or self.faults["never_return_next"]
        err = self.faults["script_error_next"]
        self.faults["never_return_next"] = False
        self.faults["script_error_next"] = False
        self.running[id_] = {"verb": verb, "args": args, "done_at": None if never else self.t + (dur or 0),
                             "max_until": self.t + max_s, "error": err}                 # 10

    def _guard(self, verb, args, guard, gmin) -> str:
        if guard == "create":
            pos = args[POS_INDEX.get(verb, 0)]
            g = args[-1] if isinstance(args[-1], list) else ["unseen", 300]
            kind, d = str(g[0]), float(g[1] if len(g) > 1 else 0)
            if kind not in ("unseen", "los_only", "at_base") or d < gmin or (kind != "unseen" and verb != "spawn_vehicle"):
                return "bad_guard"
            if kind == "at_base":
                if d > 800:
                    return "bad_guard"
                return "" if dist(pos, self.base) <= d else "at_base"
            if self.nearest_player(pos) < d or self.los(pos):
                return kind if kind == "unseen" else "los_only"
            if kind == "unseen" and self.nearest_player(pos) < d:
                return "unseen"
        if guard == "group":
            g = self.groups.get(str(args[0]))
            if g is None or g["alive"] <= 0 or g.get("player"):
                return "group_ok"
        return ""

    def _bodies(self):
        for id_, r in list(self.running.items()):
            e = self.ledger[id_]
            if r["done_at"] is not None and self.t >= r["done_at"]:
                del self.running[id_]
                if r["error"]:
                    self.lines.append(f"Error in expression <{r['verb']}> File mpmissions\\aizeus21_verbs.sqf..., line 1")
                    self._finish(id_, e, "aborted", {"why": "body ended without a result"}, [])
                    continue
                self.runs_per_id[id_] = self.runs_per_id.get(id_, 0) + 1
                out = self._run_body(id_, r["verb"], r["args"])
                if out[0] and self.faults["fail_after_create_next"]:
                    self.faults["fail_after_create_next"] = False      # created, then the body reported an error
                    for p in out[2]:
                        self._tag(p, id_)
                    e.update(st="error", t1=self.t, res={"why": "failed after creating"}, prod=out[2])
                    if self.lock == id_:
                        self.lock = ""
                    self._end_line(id_, e)
                    continue
                if out[0]:
                    self._finish(id_, e, "done", out[1], out[2])
                else:
                    self._finish(id_, e, "error", {"why": out[1]}, [])
            elif self.t >= r["max_until"]:
                del self.running[id_]
                self._finish(id_, e, "aborted", {"why": "time limit"}, [])                # 11

    def _finish(self, id_, e, st, res, prod):
        for p in prod:
            self._tag(p, id_)
        e.update(st=st, t1=self.t, res=res, prod=prod)
        if self.lock == id_:
            self.lock = ""                                                                # 12
        self._end_line(id_, e)
        self._tags()

    def _tag(self, p, id_):
        if p["k"] == "group" and p["ref"] in self.groups:
            self.groups[p["ref"]]["tag"] = id_
        elif p["ref"] in self.entities:
            self.entities[p["ref"]]["tag"] = id_
        elif p["k"] == "marker" and p["ref"] in self.markers:
            self.markers[p["ref"]]["tag"] = id_

    # ================================================================ verb bodies
    def _posture(self, g, beh, cm, spd, form, stance):
        m = {"careless": "CARELESS", "safe": "SAFE", "aware": "AWARE", "combat": "COMBAT", "stealth": "STEALTH"}
        if beh:
            g["beh"] = m.get(beh, g["beh"])
        if cm:
            g["cm"] = {"hold_fire": "BLUE", "return_fire": "GREEN", "fire_at_will": "YELLOW"}.get(cm, g["cm"])
        if spd:
            g["spd"] = spd.upper()
        if form:
            g["form"] = {"staggered_column": "STAG COLUMN", "echelon_left": "ECH LEFT", "echelon_right": "ECH RIGHT"}.get(form, form.upper())
        if stance:
            g["stance"] = stance.upper()

    def _run_body(self, id_, verb, a):
        if verb == "spawn_object":
            ref = self.new_key("O")
            self.entities[ref] = {"k": "object", "cls": a[0], "pos": [float(a[1][0]), float(a[1][1])], "alive": True, "tag": "", "damage": 0}
            return True, {"object": ref, "pos": a[1]}, [{"k": "object", "ref": ref}]
        if verb == "remove":
            tag, unseen_only = a[0], bool(a[1])
            removed, skipped = [], []
            for gid, g in list(self.groups.items()):
                if g["tag"] == tag:
                    if unseen_only and (self.los(g["pos"]) or self.nearest_player(g["pos"]) < 200):
                        skipped.append(gid)
                    else:
                        del self.groups[gid]
                        removed.append(gid)
            for ref, en in list(self.entities.items()):
                if en["tag"] == tag:
                    if unseen_only and (self.los(en["pos"]) or self.nearest_player(en["pos"]) < 200):
                        skipped.append(ref)
                    else:
                        del self.entities[ref]
                        removed.append(ref)
            for name, mk in list(self.markers.items()):
                if mk.get("tag") == tag:
                    del self.markers[name]
                    removed.append(name)
            return True, {"removed": removed, "skipped": skipped}, []
        if verb in ("spawn_group", "garrison_building"):
            side, comp, pos, posture, radius, count = a[0], a[1], a[2], a[3], a[4], int(a[5])
            if comp not in COMPOSITIONS:
                return False, "UNKNOWN_COMPOSITION"
            if posture not in POSTURES:
                return False, "BAD_POSTURE"
            n = count if count > 0 else COMPOSITIONS[comp]
            gid = self.add_group(side=side, n=min(n, 12), pos=pos, name=f"GM {self.gid_seq + 1}", baseline=False)
            g = self.groups[gid]
            g["key"] = self.new_key("P")
            g["classes"] = [self.factions.get(side, "O_Soldier_F")] * g["alive"]
            g["posture0"] = posture
            return True, {"group": g["key"], "gid": gid, "units": g["alive"], "pos": pos}, [{"k": "group", "ref": gid}]
        if verb == "spawn_vehicle":
            ref = self.new_key("V")
            pos = [float(a[1][0]) + 3, float(a[1][1])]
            if isinstance(a[-1], list) and a[-1] and a[-1][0] == "at_base" and self.alive_players():
                p = min(self.alive_players(), key=lambda q: dist(q["pos"], a[1]))
                pos = [p["pos"][0], p["pos"][1] + 12]                       # 12 m "in front" (north in the sim)
            self.entities[ref] = {"k": "vehicle", "cls": a[0], "pos": pos, "alive": True,
                                  "tag": "", "damage": 0, "upright": True}
            prod = [{"k": "vehicle", "ref": ref}]
            if a[2] == "ai":
                gid = self.add_group(side=a[3], n=2, pos=a[1], name="crew", baseline=False)
                prod.append({"k": "group", "ref": gid})
            return True, {"vehicle": ref, "class": a[0], "pos": self.entities[ref]["pos"]}, prod
        if verb == "set_posture":
            g = self.groups[a[0]]
            self._posture(g, *a[1:6])
            return True, {"group": a[0]}, []
        if verb in ("move_group", "rest_group"):
            g = self.groups[a[0]]
            self._posture(g, *a[3:8])
            if verb == "rest_group" and a[2]:
                g["wps"] = [list(p) for p in a[2]]
                g["cycle"], g["wp_i"] = True, 0
            else:
                g["wps"] = [] if a[2] == "hold" and verb == "move_group" else [[float(a[1][0]), float(a[1][1])]]
                g["cycle"], g["wp_i"] = False, 0
            return True, {"group": a[0], "distance": round(dist(g["pos"], a[1]))}, []
        if verb == "patrol_route":
            g = self.groups[a[0]]
            self._posture(g, *a[3:8])
            g["wps"] = [[float(p[0]), float(p[1])] for p in a[1]]
            g["cycle"], g["wp_i"] = bool(a[2]), 0
            return True, {"group": a[0], "points": len(a[1])}, []
        if verb == "speak":
            if not a[2] or len(a[2]) > 400:
                return False, "BAD_TEXT"
            self.said = getattr(self, "said", []) + [(a[0], a[1], a[2])]
            return True, {"voice": a[0], "channel": a[1]}, []
        if verb == "set_marker":
            self.markers[a[0]] = {"pos": [float(a[1][0]), float(a[1][1])], "kind": a[2], "text": a[3], "alpha": float(a[4]), "tag": ""}
            return True, {"marker": a[0]}, [{"k": "marker", "ref": a[0]}]
        if verb == "clear_marker":
            existed = self.markers.pop(a[0], None) is not None
            return True, {"marker": a[0], "existed": existed}, []
        if verb == "set_faction":
            self.factions[a[0]] = f"{a[1]}_rifleman"
            return True, {"faction": a[1], "side": a[0]}, []
        if verb in GROUP_PIECES:
            pos = a[0]
            gid = self.add_group(side=str(a[2] if verb in ("qrf", "convoy") else a[1] if verb not in ("vehicle_patrol",) else a[2]),
                                 n=GROUP_PIECES[verb], pos=pos, name=verb, baseline=False)
            prod = [{"k": "group", "ref": gid}]
            if verb in ("qrf", "convoy", "vehicle_patrol"):
                ref = self.new_key("V")
                self.entities[ref] = {"k": "vehicle", "cls": "O_Truck_02_transport_F", "pos": list(pos), "alive": True, "tag": "", "damage": 0}
                prod.append({"k": "vehicle", "ref": ref})
            if verb in ("qrf", "convoy"):
                self.groups[gid]["wps"] = [[float(a[1][0]), float(a[1][1])]]
            return True, {"ok": True, "group": gid}, prod
        if verb in ("ied", "minefield", "arsenal_box"):
            n = int(a[2]) if verb == "minefield" else 1
            prod = []
            for _ in range(n):
                ref = self.new_key("O")
                self.entities[ref] = {"k": "object", "cls": verb, "pos": [float(a[0][0]), float(a[0][1])], "alive": True, "tag": "", "damage": 0}
                prod.append({"k": "object", "ref": ref})
            return True, {"ok": True, "count": n}, prod
        if verb == "set_environment":
            self.env = list(a)
            return True, {"ok": True, "daytime": a[0]}, []
        if verb == "player_state":
            if a[1] not in ("heal", "revive", "stamina_off", "stamina_on"):
                return False, "ACTION_NOT_ALLOWED"
            self.player_states = getattr(self, "player_states", []) + [(a[0], a[1])]
            return True, {"ok": True, "players": [a[0]]}, []
        return False, "NO_BODY"

    # ================================================================ movement and reports
    def _move(self):
        for g in self.groups.values():
            if not g["wps"] or g["alive"] <= 0 or g.get("frozen"):
                continue
            wp = g["wps"][min(g["wp_i"], len(g["wps"]) - 1)]
            d = dist(g["pos"], wp)
            step = 3.0 * 0.2
            if d <= step:
                g["pos"] = [wp[0], wp[1]]
                if g["wp_i"] < len(g["wps"]) - 1:
                    g["wp_i"] += 1
                elif g["cycle"]:
                    g["wp_i"] = 0
            else:
                g["pos"] = [g["pos"][0] + (wp[0] - g["pos"][0]) / d * step, g["pos"][1] + (wp[1] - g["pos"][1]) / d * step]

    def _tags(self):
        items = [{"k": "group", "ref": gid, "gid": gid, "tag": g["tag"], "alive": g["alive"] > 0, "pos": [round(g["pos"][0]), round(g["pos"][1])]}
                 for gid, g in self.groups.items() if g["tag"]]
        items += [{"k": e["k"], "ref": r, "gid": r, "tag": e["tag"], "alive": e["alive"], "pos": [round(e["pos"][0]), round(e["pos"][1])]}
                  for r, e in self.entities.items() if e["tag"]]
        self.emit("AIZG_TAGS", "tags", {"t": round(self.t, 2), "items": items})

    def _reports(self):
        self.status_seq += 1
        self.emit("AIZP_STATUS", str(self.status_seq), {
            "seq": self.status_seq, "epoch": self.epoch, "controller": "", "time": round(self.t, 2), "tick": self.t,
            "mission": "AI_ZEUS_TEST_ALTIS_V021", "world": "Altis", "bridge": "dll",
            "switches": {"digIn": False, "unitCheck": False, "autoCleanup": False, "legacyImport": False},
            "lists": {"playGroups": 0, "puppets": 0, "townsWithLife": 0, "aiz3Busy": ""}, "players": len(self.alive_players()), "units": sum(g["alive"] for g in self.groups.values()),
            "groups": len(self.groups), "census": 0})
        self.sit_seq += 1
        self.emit("AIZP_SITUATION", str(self.sit_seq), {
            "seq": self.sit_seq, "epoch": self.epoch, "time": round(self.t, 2),
            "players": [{"name": p["name"], "side": "WEST", "pos": [round(p["pos"][0]), round(p["pos"][1])], "alive": p.get("alive", True),
                         "damage": 0, "stance": "STAND", "vehicle": p.get("vehicle", ""), "speed": p.get("speed", 0),
                         "vkind": "", "air": False, "upright": 1, "role": "", "type": "B_Soldier_F", "drone": False}
                        for p in self.players],
            "groups": [{"id": gid, "name": g["name"], "side": g["side"].upper(), "alive": g["alive"],
                        "pos": [round(g["pos"][0]), round(g["pos"][1])], "beh": g["beh"], "cm": g["cm"], "spd": g["spd"],
                        "form": g["form"], "wps": len(g["wps"]), "wp": g["wp_i"], "veh": "", "knows": 0, "seen": 0}
                       for gid, g in self.groups.items() if g["alive"] > 0]})

    def _census(self):
        self.census_seq += 1
        self.emit("AIZP_CENSUS", str(self.census_seq), {
            "seq": self.census_seq, "epoch": self.epoch, "time": round(self.t, 2),
            "groups": [{"id": gid, "name": g["name"], "side": g["side"].upper(), "key": g["key"], "alive": g["alive"],
                        "wps": len(g["wps"]), "pos": [round(g["pos"][0]), round(g["pos"][1])], "play": "",
                        "units": [f"{gid}u{i}" for i in range(g["alive"])]} for gid, g in self.groups.items()],
            "vehicles": [[r, e["cls"]] for r, e in self.entities.items() if e["k"] == "vehicle" and e["alive"]]})

    # ================================================================ queries (read-only)
    def query(self, c):
        q, a = c["query"], c["args"]
        r = self._answer(q, a)
        ok = not (isinstance(r, dict) and r.get("_bad"))
        self.emit("AIZG_Q", c["qid"], {"q": c["qid"], "t": round(self.t, 2), "e": self.epoch, "ok": ok, "r": r})

    def _answer(self, q, a):
        if q == "ping":
            return {"e": self.epoch, "t": round(self.t, 2)}
        if q == "gate_status":
            e = self.ledger.get(str(a[0]))
            if e is None:
                return {"st": "unknown", "t": round(self.t, 2)}
            return {"st": e["st"], "res": e.get("res"), "prod": e.get("prod") or [], "t": round(self.t, 2)}
        if q == "tag_census":
            ids = set(a[0]) if a and isinstance(a[0], list) else None
            items = [{"k": "group", "ref": gid, "tag": g["tag"], "alive": g["alive"] > 0, "pos": [round(g["pos"][0]), round(g["pos"][1])], "n": g["alive"]}
                     for gid, g in self.groups.items() if g["tag"] and (ids is None or g["tag"] in ids)]
            items += [{"k": e["k"], "ref": r, "tag": e["tag"], "alive": e["alive"], "pos": [round(e["pos"][0]), round(e["pos"][1])]}
                      for r, e in self.entities.items() if e["tag"] and (ids is None or e["tag"] in ids)]
            items += [{"k": "marker", "ref": n, "tag": m["tag"], "alive": True, "pos": m["pos"]}
                      for n, m in self.markers.items() if m.get("tag") and (ids is None or m["tag"] in ids)]
            return {"items": items}
        if q == "visible":
            pos = a[0]
            return {"nearest_m": round(self.nearest_player(pos)), "los": self.los(pos)}
        if q == "group_state":
            g = self.groups.get(str(a[0]))
            if g is None:
                return {"exists": False}
            return {"exists": True, "alive": g["alive"], "pos": [round(g["pos"][0]), round(g["pos"][1])], "beh": g["beh"],
                    "cm": g["cm"], "spd": g["spd"], "form": g["form"], "stance": g["stance"],
                    "wps": [[round(w[0]), round(w[1]), "MOVE"] for w in g["wps"]] + ([[0, 0, "CYCLE"]] if g["cycle"] else []),
                    "tag": g["tag"], "key": g["key"]}
        if q == "entity_status":
            e = self.entities.get(str(a[0]))
            if e is None:
                g = self.groups.get(str(a[0]))
                if g is None:
                    return {"exists": False}
                return {"exists": True, "kind": "group", "pos": [round(g["pos"][0]), round(g["pos"][1])], "alive": g["alive"] > 0}
            return {"exists": True, "kind": e["k"], "pos": [round(e["pos"][0]), round(e["pos"][1])], "alive": e["alive"],
                    "damage": e.get("damage", 0), "upright": e.get("upright", True), "class": e["cls"]}
        if q == "marker_state":
            m = self.markers.get(str(a[0]))
            return {"exists": m is not None, **({"pos": m["pos"], "text": m["text"], "alpha": m["alpha"]} if m else {})}
        if q == "places_near":
            pos, r = a[0], float(a[1])
            return {"places": [[p[0], p[1], p[2], round(dist(p[2], pos))] for p in self.places if dist(p[2], pos) <= r]}
        if q == "roster":
            return {"players": [{"name": p["name"], "group": "Alpha 1-1", "vehicle": p.get("vehicle", ""), "seat": ""} for p in self.players]}
        if q == "road_points":
            pos, r, n = a[0], float(a[1]), int(a[2])
            return {"points": [[round(pos[0] + r * 0.5 * math.cos(i)), round(pos[1] + r * 0.5 * math.sin(i))] for i in range(n)]}
        if q == "faction_check":
            g = self.groups.get(str(a[0]))
            if g is None:
                return {"exists": False}
            want = self.factions.get(str(a[1]), "")
            return {"exists": True, "classes": g["classes"][:4], "faction": want, "match": (not want) or all(c == want for c in g["classes"])}
        if q == "buildings_near":
            pos = a[0]
            return {"buildings": [[f"B{i}", "house", [round(pos[0] + 20 * i), round(pos[1])], 4] for i in range(3)]}
        return {"_bad": True, "why": "UNKNOWN_QUERY"}
