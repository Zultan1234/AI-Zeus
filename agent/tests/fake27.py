"""Fakes for the V027 dashboard tests and the offline demo: an operation in progress on a made-up island."""
from __future__ import annotations

import math
import sqlite3
import threading
import time

import numpy as np

SIZE = 30720.0


def island(n=200):
    y, x = np.mgrid[0:n, 0:n] / n
    h = 420 * np.exp(-(((x - 0.55) / 0.30) ** 2 + ((y - 0.55) / 0.22) ** 2)) + 160 * np.exp(-(((x - 0.3) / 0.12) ** 2 + ((y - 0.35) / 0.1) ** 2))
    h += 25 * np.sin(x * 40) * np.cos(y * 33) - 60
    return h.astype(np.float32)


def roads():
    out = []
    for i in range(60):
        a = i / 60 * 2 * math.pi
        b = (i + 1) / 60 * 2 * math.pi
        out.append([int(16000 + 7000 * math.cos(a)), int(16500 + 5200 * math.sin(a)), int(16000 + 7000 * math.cos(b)),
                    int(16500 + 5200 * math.sin(b)), 1])
    for i in range(40):
        out.append([9000 + i * 300, 11000 + i * 120, 9300 + i * 300, 11120 + i * 120, 2])
    return out


class Store:
    def __init__(self):
        self.op = {"id": "OP7", "name": "Operation Lost Parcel", "state": "ACTIVE",
                   "contract": {"premise": {"area": "Kalithea", "premise": "A courier's grey case is in a fish warehouse.",
                                            "enemy": "smugglers", "characters": [{"name": "Kostas Vlachos"}]}}}
        self.objs = [
            {"id": "O1", "name": "Search the abandoned van", "status": "done", "kind": "reach", "site": {"pos": [14200, 15800]},
             "prereq": [], "optional": False, "success": {"type": "search_near"}, "intent": ""},
            {"id": "O2", "name": "Meet Kostas at the docks", "status": "active", "kind": "meet", "site": {"pos": [17800, 18150]},
             "prereq": ["O1"], "optional": False, "success": {"type": "talked_to"}, "intent": ""},
            {"id": "O3", "name": "Clear the fish warehouse", "status": "pending", "kind": "clear", "site": {"pos": [18400, 18900]},
             "prereq": ["O2"], "optional": False, "success": {"type": "area_clear"}, "intent": ""},
            {"id": "O4", "name": "Bring the case home", "status": "pending", "kind": "reach", "site": {"pos": [15190, 17350]},
             "prereq": ["O3"], "optional": False, "success": {"type": "players_near"}, "intent": ""}]

    def current_op(self):
        return self.op

    def objectives(self, oid):
        return [dict(o) for o in self.objs]


class Ctl:
    def __init__(self):
        self.store = Store()


class St:
    def __init__(self):
        self.last_t = time.time()

    def players(self):
        return [{"name": "mahdi", "pos": [16600, 17200, 0], "dir": 40, "alive": True},
                {"name": "amsid", "pos": [16450, 17080, 0], "dir": 55, "alive": True, "vehicle": "Offroad"}]

    def ready(self):
        return True

    def snapshot(self):
        return {"state": {"playerCount": 2, "time": "06:42"}, "world": {"worldName": "Altis"}, "tension": {}}

    def resolve(self, v, *a):
        return [15190, 17350]


class Reg:
    def __init__(self):
        self._lock = threading.Lock()
        self.con = sqlite3.connect(":memory:", check_same_thread=False)
        self.con.executescript("""
CREATE TABLE entities (id TEXT, kind TEXT, key TEXT, side TEXT, name TEXT, description TEXT, purpose TEXT, x REAL, y REAL,
  area TEXT, state TEXT, alive INTEGER, created REAL, updated REAL, parent TEXT, extra TEXT);
CREATE TABLE characters (id TEXT, entity TEXT, key TEXT, name TEXT, role TEXT, persona TEXT, knowledge TEXT, secrets TEXT,
  relations TEXT, met INTEGER DEFAULT 0, updated REAL);""")
        now = time.time()
        for k, kind, side, name, x, y, st in [("N33", "character", "civ", "Kostas Vlachos", 17820, 18130, "alive"),
                                              ("N40", "character", "civ", "Benny Marsh", 18420, 18920, "dead"),
                                              ("V7", "vehicle", "west", "Offroad", 16450, 17080, "alive"),
                                              ("V48", "vehicle", "civ", "Van (white?)", 14200, 15800, "alive"),
                                              ("P84", "squad", "east", "4x east sentries", 18350, 18850, "alive"),
                                              ("K31", "intel", "", "Courier's note", 14210, 15810, "taken")]:
            self.con.execute("INSERT INTO entities (id,kind,key,side,name,x,y,state,alive,updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (k, kind, k, side, name, x, y, st, 0 if st == "dead" else 1, now))
        self.con.execute("INSERT INTO characters (id,key,name,role,persona,met) VALUES ('c1','N33','Kostas Vlachos','fisherman','nervous',0)")
        self.con.execute("INSERT INTO characters (id,key,name,role,persona,met) VALUES ('c2','N40','Benny Marsh','courier','wounded',1)")

    def entity(self, k):
        return None

    def near(self, *a, **k):
        return []


class Att:
    def __init__(self):
        self.lock = threading.Lock()
        self.items = {"T12": {"vkey": "V7", "object": "M2 tripod", "vehicle": "Offroad", "where": "bed", "t": time.time()}}


class MF:
    places = [{"name": "Kalithea", "type": "NameVillage", "pos": [17800, 18200]}, {"name": "Gravia", "type": "NameVillage", "pos": [14500, 17600]},
              {"name": "Pyrgos", "type": "NameCityCapital", "pos": [16800, 12700]}, {"name": "factory", "type": "NameLocal", "pos": [15000, 16000]}]


class Plan:
    events = [{"id": "E1", "kind": "diversion", "what": "A farmer's donkey cart blocks the road.", "done": True, "result": "played as livestock"},
              {"id": "E2", "kind": "twist", "what": "The buyer arrives early with two trucks."},
              {"id": "E3", "kind": "relief", "what": "A medic Humvee joins after the first contact."}]


class Leg:
    def __init__(self):
        self.start, self.target, self.len, self.marks, self.fired, self.dropped = [15190, 17350], [17800, 18150], 2700, [1350], 1, 0


class Div:
    legs = {"O2": Leg()}
    played = [{"card": "livestock", "pos": [16500, 17700], "t": time.time(), "text": "a farmer and his goats on the road"}]


def ctx():
    return {"controller": Ctl(), "state": St(), "registry": Reg(), "diversions": Div(),
            "v022": {"plan": Plan(), "attachments": Att(), "features": MF()}}
