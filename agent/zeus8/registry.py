"""V008 world registry: the single source of truth about what exists in the game (SQLite).

Why: in V007 the briefing said "refugees by the well" (no well), the refugees said they were goat farmers,
and "Marek" was named before he existed and then shown in game as "Nikos". Each AI call invented its own
details. Now:
  * every placement (a squad, a vehicle, a civilian group, an encounter, an objective) is ONE entity with a
    description and purpose written once, when it is placed;
  * characters have a name (= their in-game name), role, persona, what they know, secrets, relations;
  * STATE (alive / dead / destroyed / captured / gone, position, alive count) is written by CODE from the game,
    never by a model - so "dead things believed alive" can't happen;
  * an EVENT LOG (placed, killed, met, task done...) is the shared timeline.
Only the Director (through tools) and code write here; Comms only reads.
Facts are never compressed - prompts get a short view built by code (near the players / mentioned names).
"""
from __future__ import annotations

import json
import re
import math
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS entities (
  id TEXT PRIMARY KEY, kind TEXT, key TEXT, side TEXT, name TEXT, description TEXT, purpose TEXT,
  x REAL, y REAL, area TEXT, state TEXT, alive INTEGER, created REAL, updated REAL, parent TEXT, extra TEXT);
CREATE INDEX IF NOT EXISTS ent_key ON entities(key);
CREATE TABLE IF NOT EXISTS characters (
  id TEXT PRIMARY KEY, entity TEXT, key TEXT, name TEXT, role TEXT, persona TEXT, knowledge TEXT,
  secrets TEXT, relations TEXT, met INTEGER DEFAULT 0, updated REAL);
CREATE INDEX IF NOT EXISTS chr_key ON characters(key);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, kind TEXT, text TEXT, entity TEXT, source TEXT, important INTEGER);
"""
DEAD_STATES = ("dead", "destroyed", "deleted", "gone")


def open_db(path: Path, fresh=True, log=None):
    """SQLite in the agent folder; OneDrive folders sometimes refuse SQLite locks -> fall back to %LOCALAPPDATA%."""
    cands = [Path(path)]
    alt = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "AIZeus" / Path(path).name
    cands.append(alt)
    last = None
    for p in cands:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            if fresh and p.exists():
                p.unlink()
            con = sqlite3.connect(str(p), check_same_thread=False, timeout=5)
            con.executescript(SCHEMA)
            con.commit()
            if p != cands[0] and log:
                log("warn", f"world registry: SQLite could not use {cands[0]} - using {p}")
            return con, p
        except (sqlite3.Error, OSError) as e:
            last = e
    con = sqlite3.connect(":memory:", check_same_thread=False)
    con.executescript(SCHEMA)
    if log:
        log("warn", f"world registry kept in memory only ({last})")
    return con, None


def grid(pos):
    return f"{int(pos[0]) // 100:03d}{int(pos[1]) // 100:03d}" if pos else "?"


class Registry:
    def __init__(self, path: Path | None = None, fresh=True, log=None):
        self._lock = threading.RLock()
        if path is None:
            self.con = sqlite3.connect(":memory:", check_same_thread=False)
            self.con.executescript(SCHEMA)
            self.path = None
        else:
            self.con, self.path = open_db(path, fresh, log)
        self.con.row_factory = sqlite3.Row
        self._n = {"E": 0, "C": 0}
        self.listeners: list = []          # callables(event dict) for important events

    def _id(self, p):
        self._n[p] += 1
        return f"{p}{self._n[p]}"

    # ------------------------------------------------------------- writes (Director tools + code)
    def add_entity(self, kind, key="", name="", description="", purpose="", side="", pos=None, area="", parent="",
                   extra=None, state="alive", alive=None) -> str:
        with self._lock:
            if key:
                row = self.con.execute("SELECT id FROM entities WHERE key=? AND state NOT IN ('deleted')", (key,)).fetchone()
                if row:
                    self.con.execute("UPDATE entities SET description=COALESCE(NULLIF(?,''),description), purpose=COALESCE(NULLIF(?,''),purpose),"
                                     " name=COALESCE(NULLIF(?,''),name), updated=? WHERE id=?", (description, purpose, name, time.time(), row["id"]))
                    self.con.commit()
                    return row["id"]
            eid = self._id("E")
            now = time.time()
            self.con.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (eid, kind, key, side, name, description, purpose, pos[0] if pos else None, pos[1] if pos else None,
                              area, state, alive, now, now, parent, json.dumps(extra or {})))
            self.con.commit()
        self.event("placed", f"{kind} {name or key}: {description or purpose}"[:200], eid, "code", important=False)
        return eid

    def add_character(self, key, name, role="", persona="", knowledge="", secrets="", relations="", entity="", pos=None) -> str:
        with self._lock:
            row = self.con.execute("SELECT id FROM characters WHERE key=?", (key,)).fetchone() if key else None
            now = time.time()
            if row:
                self.con.execute("UPDATE characters SET name=COALESCE(NULLIF(?,''),name), role=COALESCE(NULLIF(?,''),role),"
                                 " persona=COALESCE(NULLIF(?,''),persona), knowledge=COALESCE(NULLIF(?,''),knowledge),"
                                 " secrets=COALESCE(NULLIF(?,''),secrets), relations=COALESCE(NULLIF(?,''),relations), updated=? WHERE id=?",
                                 (name, role, persona, knowledge, secrets, relations, now, row["id"]))
                self.con.commit()
                cid = row["id"]
            else:
                cid = self._id("C")
                if not entity:
                    entity = self.add_entity("character", key, name, persona or role, role, "civilian", pos)
                self.con.execute("INSERT INTO characters VALUES (?,?,?,?,?,?,?,?,?,0,?)",
                                 (cid, entity, key, name, role, persona, knowledge, secrets, relations, now))
                self.con.commit()
            if name and key:
                self.con.execute("UPDATE entities SET name=? WHERE key=?", (name, key))
                self.con.commit()
            return cid

    def set_state(self, key, state=None, alive=None, pos=None, source="code"):
        """Code-only: the live check and game events call this. Logs a transition event."""
        with self._lock:
            row = self.con.execute("SELECT * FROM entities WHERE key=? ORDER BY created DESC LIMIT 1", (key,)).fetchone()
            if not row:
                return None
            old = row["state"]
            new = state or old
            self.con.execute("UPDATE entities SET state=?, alive=COALESCE(?,alive), x=COALESCE(?,x), y=COALESCE(?,y), updated=? WHERE id=?",
                             (new, alive, pos[0] if pos else None, pos[1] if pos else None, time.time(), row["id"]))
            self.con.commit()
        if new != old:
            self.event(new, f"{row['kind']} {row['name'] or key} is now {new}", row["id"], source,
                       important=new in DEAD_STATES or new == "captured")
        return new

    def mark_met(self, key):
        with self._lock:
            self.con.execute("UPDATE characters SET met=1 WHERE key=?", (key,))
            self.con.commit()

    def event(self, kind, text, entity="", source="code", important=False):
        with self._lock:
            self.con.execute("INSERT INTO events (t, kind, text, entity, source, important) VALUES (?,?,?,?,?,?)",
                             (time.time(), kind, text[:300], entity, source, int(bool(important))))
            self.con.commit()
        ev = {"kind": kind, "text": text, "entity": entity, "source": source, "important": important}
        if important:
            for f in list(self.listeners):
                try:
                    f(ev)
                except Exception:
                    pass
        return ev

    # ------------------------------------------------------------- reads
    def entity(self, key_or_id):
        with self._lock:
            r = self.con.execute("SELECT * FROM entities WHERE key=? OR id=? ORDER BY created DESC LIMIT 1", (key_or_id, key_or_id)).fetchone()
            return dict(r) if r else None

    def live_keys(self, limit=60) -> list:
        with self._lock:
            rows = self.con.execute("SELECT key FROM entities WHERE key!='' AND state NOT IN ('dead','destroyed','deleted','gone') "
                                    "ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
            return [r["key"] for r in rows]

    def lookup(self, text, limit=4) -> list:
        """V011: the whole phrase first; then any key in it ("Laptop V26" -> V26); then its single words
        ("Dr. Ilse Varga" -> varga). V010 failed on every compound query and the models concluded things didn't exist."""
        hits = self._lookup1(text, limit)
        if hits:
            return hits
        seen, out = set(), []
        keys = re.findall(r"\b[A-Z]{1,3}\d{1,4}\b", str(text))
        words = [w for w in re.findall(r"[A-Za-z][\w'-]{2,}", str(text))
                 if w.lower() not in {"the", "and", "with", "near", "dr", "mr", "mrs", "group", "squad", "civilians", "intel"}]
        for part in keys + sorted(words, key=len, reverse=True):
            for h in self._lookup1(part, limit):
                k = (h.get("_type"), h.get("key"), h.get("name"))
                if k not in seen:
                    seen.add(k)
                    out.append(h)
            if len(out) >= limit:
                break
        return out[:limit]

    def _lookup1(self, text, limit=4) -> list:
        """By name / key / description words - characters first."""
        q = f"%{str(text).strip().lower()}%"
        with self._lock:
            chars = self.con.execute(
                "SELECT c.*, e.state, e.x, e.y, e.area FROM characters c LEFT JOIN entities e ON e.key=c.key "
                "WHERE lower(c.name) LIKE ? OR lower(c.key)=? OR lower(c.role) LIKE ? OR lower(c.persona) LIKE ? LIMIT ?",
                (q, str(text).strip().lower(), q, q, limit)).fetchall()
            ents = self.con.execute(
                "SELECT * FROM entities WHERE (lower(name) LIKE ? OR lower(key)=? OR lower(description) LIKE ? OR lower(kind)=?) "
                "AND kind!='character' ORDER BY updated DESC LIMIT ?", (q, str(text).strip().lower(), q, str(text).strip().lower(), limit)).fetchall()
        return [dict(r) | {"_type": "character"} for r in chars] + [dict(r) | {"_type": "entity"} for r in ents]

    def view(self, center=None, mentioned=(), radius=2500, limit=12, include_dead=False) -> str:
        """Compact lines for prompts: nearest/mentioned first, dead ones only if asked (or recently died)."""
        with self._lock:
            ents = [dict(r) for r in self.con.execute("SELECT * FROM entities WHERE state!='deleted'").fetchall()]
            chars = {r["key"]: dict(r) for r in self.con.execute("SELECT * FROM characters").fetchall()}
        now = time.time()
        ment = [m.lower() for m in mentioned if m]
        rows = []
        for e in ents:
            dead = e["state"] in DEAD_STATES
            if dead and not include_dead and now - (e["updated"] or 0) > 300:
                continue
            d = math.dist(center[:2], (e["x"], e["y"])) if center and e["x"] is not None else 1e9
            c = chars.get(e["key"]) if e["key"] else None
            name = (c or {}).get("name") or e["name"] or e["key"]
            hit = any(m in (name or "").lower() or m == (e["key"] or "").lower() for m in ment)
            if d > radius and not hit and e["kind"] not in ("objective",):
                continue
            rows.append((0 if hit else (2 if e["kind"] in ("ambience", "building") else 1), d, e, c, name))
        rows.sort(key=lambda r: (r[0], r[1]))
        out = []
        for _, d, e, c, name in rows[:limit]:
            where = f"grid {grid((e['x'], e['y']))}" if e["x"] is not None else "?"
            if c:
                line = (f"- {name} [{e['key']}] {c.get('role') or 'person'} | {e['state']} | {where}"
                        f"{' | met' if c.get('met') else ''} | {(c.get('persona') or '')[:80]} | knows: {(c.get('knowledge') or 'nothing special')[:140]}"
                        + (f" | relations: {c['relations'][:60]}" if c.get("relations") else ""))
            else:
                alive = f" ({e['alive']} alive)" if e["alive"] is not None else ""
                line = (f"- {e['kind']} {name} [{e['key'] or e['id']}] {e['side'] or ''} | {e['state']}{alive} | {where}"
                        f" | {(e['description'] or e['purpose'] or '')[:120]}")
            out.append(line)
        return "\n".join(out) or "(nothing placed near the players)"

    def near(self, pos, radius=350, kinds=None, limit=8) -> list:
        """V009: live entities near a position (for the ambience officer)."""
        with self._lock:
            ents = [dict(r) for r in self.con.execute("SELECT * FROM entities WHERE state NOT IN ('dead','destroyed','deleted','gone')").fetchall()]
        out = [(math.dist(pos[:2], (e["x"], e["y"])), e) for e in ents
               if e["x"] is not None and (not kinds or e["kind"] in kinds)]
        return [e for d, e in sorted(out, key=lambda t: t[0]) if d <= radius][:limit]

    def recent_events(self, n=8, important_only=False) -> str:
        with self._lock:
            rows = self.con.execute("SELECT * FROM events " + ("WHERE important=1 " if important_only else "") +
                                    "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return "\n".join(f"[{time.strftime('%H:%M', time.localtime(r['t']))}] {r['text']}" for r in reversed(rows)) or "(none)"

    def counts(self) -> dict:
        with self._lock:
            return {k: self.con.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in ("entities", "characters", "events")}
