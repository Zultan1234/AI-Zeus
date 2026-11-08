"""V018 operation store: one SQLite file (ops_v018.db) that is the durable truth about operations.

It keeps apart what V017 mixed up:
  requests   what a player / admin asked for, and where that request stands (RECEIVED -> ... -> SUCCEEDED / FAILED)
  operations the operation contract (premise, policy, approval, lifecycle state, revision) - one row per operation
  objectives objective graph: prerequisites, bound site, success / failure predicates (typed JSON, never code), fallbacks
  elements   planned things (semantic role, spec, actual game keys, build / verification state, required?)
  jobs       every intended world change: idempotency key, attempts, receipt, result keys - retries reuse the key
  facts      subject / predicate / value with source type (authored, planned, observed, visual, belief, claim),
             evidence, time, invalidation and audience
  messages   outbox: what is said to whom, which assertions it rests on, delivery state
  players    roster by uid: name, session, role, capabilities, connected, last seen
  inspections camera evidence by target + geometry version + question (PASS / FAIL / UNKNOWN), cached
  outcomes   campaign continuity: how operations ended, character fates
  notes      short texts (GM playbooks, past outcomes) with FTS5 search when the SQLite build has it (else LIKE)
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, who TEXT, channel TEXT, source TEXT, text TEXT, kind TEXT,
    status TEXT, operation_id TEXT, created REAL, updated REAL, note TEXT);
CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, campaign_id TEXT, name TEXT, state TEXT, revision INTEGER,
    contract TEXT, plan TEXT, approved_by TEXT, session TEXT, created REAL, updated REAL, reason TEXT, checkpoint TEXT);
CREATE TABLE IF NOT EXISTS transitions (operation_id TEXT, t REAL, from_state TEXT, to_state TEXT, why TEXT);
CREATE TABLE IF NOT EXISTS objectives (id TEXT, operation_id TEXT, name TEXT, prereq TEXT, site TEXT, status TEXT,
    success TEXT, failure TEXT, fallbacks TEXT, optional INTEGER, info TEXT, PRIMARY KEY (operation_id, id));
CREATE TABLE IF NOT EXISTS elements (id TEXT, operation_id TEXT, objective_id TEXT, role TEXT, spec TEXT, keys TEXT,
    build TEXT, verify TEXT, required INTEGER, why TEXT, updated REAL, PRIMARY KEY (operation_id, id));
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, operation_id TEXT, element_id TEXT, idem TEXT UNIQUE, tool TEXT,
    args TEXT, status TEXT, attempt INTEGER, seq_before INTEGER, receipt TEXT, result_keys TEXT, created REAL,
    updated REAL, deadline REAL);
CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY AUTOINCREMENT, operation_id TEXT, subject TEXT, predicate TEXT,
    value TEXT, source TEXT, evidence TEXT, observed REAL, invalidated REAL, audience TEXT);
CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, request_id TEXT, operation_id TEXT, audience TEXT, voice TEXT,
    text TEXT, assertions TEXT, state TEXT, attempts INTEGER, created REAL, delivered REAL, receipt TEXT);
CREATE TABLE IF NOT EXISTS players (uid TEXT PRIMARY KEY, name TEXT, session TEXT, role TEXT, caps TEXT, side TEXT,
    grp TEXT, vehicle TEXT, connected INTEGER, first_seen REAL, last_seen REAL, prefs TEXT);
CREATE TABLE IF NOT EXISTS inspections (id TEXT PRIMARY KEY, targets TEXT, version TEXT, question TEXT, pose TEXT,
    t REAL, result TEXT, summary TEXT, evidence TEXT);
CREATE TABLE IF NOT EXISTS outcomes (operation_id TEXT, campaign_id TEXT, name TEXT, result TEXT, summary TEXT,
    fates TEXT, t REAL);
CREATE TABLE IF NOT EXISTS notes_plain (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, body TEXT, t REAL);
"""
TERMINAL_OP = {"ARCHIVED", "FAILED", "CANCELLED"}
TERMINAL_REQ = {"SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED"}


def _j(v):
    return json.dumps(v, default=str)


def _l(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        return default


def new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:6].upper()}"


class OpStore:
    def __init__(self, path):
        self.path = str(path)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL" if self.path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.db.executescript(SCHEMA)
        self.fts = self._try_fts()

    def _try_fts(self) -> bool:
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5(kind, title, body, t UNINDEXED)")
            return True
        except sqlite3.OperationalError:
            return False

    # ------------------------------------------------------------------ helpers
    def tx(self):
        """with store.tx(): several writes commit together (job + its outbox message)."""
        store = self

        class _Tx:
            def __enter__(self_inner):
                store._lock.acquire()
                store.db.execute("BEGIN")
                return store

            def __exit__(self_inner, et, ev, tb):
                try:
                    store.db.execute("ROLLBACK" if et else "COMMIT")
                finally:
                    store._lock.release()
                return False
        return _Tx()

    def _x(self, sql, args=()):
        with self._lock:
            return self.db.execute(sql, args)

    def _one(self, sql, args=()):
        with self._lock:
            r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def _all(self, sql, args=()):
        with self._lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # ------------------------------------------------------------------ requests
    def add_request(self, who, channel, source, text, kind="operation") -> str:
        rid = new_id("R")
        now = time.time()
        self._x("INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?,?)", (rid, who, channel, source, text, kind, "RECEIVED", None, now, now, ""))
        return rid

    def request(self, rid):
        return self._one("SELECT * FROM requests WHERE id=?", (rid,))

    def set_request(self, rid, status=None, operation_id=None, note=None):
        r = self.request(rid)
        if not r:
            return
        self._x("UPDATE requests SET status=?, operation_id=?, note=?, updated=? WHERE id=?",
                (status or r["status"], operation_id or r["operation_id"], note if note is not None else r["note"], time.time(), rid))

    def open_requests(self, kind="operation"):
        return self._all(f"SELECT * FROM requests WHERE kind=? AND status NOT IN ({','.join('?' * len(TERMINAL_REQ))}) ORDER BY created",
                         (kind, *TERMINAL_REQ))

    # ------------------------------------------------------------------ operations
    def add_operation(self, name, contract: dict, session="", campaign_id="") -> str:
        oid = new_id("OP")
        now = time.time()
        self._x("INSERT INTO operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (oid, campaign_id or "", name, "DRAFT", 1, _j(contract), _j({}), "", session, now, now, "", _j({})))
        self._x("INSERT INTO transitions VALUES (?,?,?,?,?)", (oid, now, "", "DRAFT", "created"))
        return oid

    def op(self, oid):
        r = self._one("SELECT * FROM operations WHERE id=?", (oid,))
        if r:
            r["contract"], r["plan"], r["checkpoint"] = _l(r["contract"], {}), _l(r["plan"], {}), _l(r["checkpoint"], {})
        return r

    def current_op(self):
        r = self._one(f"SELECT id FROM operations WHERE state NOT IN ({','.join('?' * len(TERMINAL_OP))}) ORDER BY created DESC LIMIT 1",
                      tuple(TERMINAL_OP))
        return self.op(r["id"]) if r else None

    def ops(self, limit=10):
        return [self.op(r["id"]) for r in self._all("SELECT id FROM operations ORDER BY created DESC LIMIT ?", (limit,))]

    def set_state(self, oid, state, why=""):
        o = self.op(oid)
        if not o or o["state"] == state:
            return
        now = time.time()
        with self.tx():
            self.db.execute("UPDATE operations SET state=?, updated=?, reason=? WHERE id=?", (state, now, why[:300], oid))
            self.db.execute("INSERT INTO transitions VALUES (?,?,?,?,?)", (oid, now, o["state"], state, why[:300]))

    def transitions(self, oid):
        return self._all("SELECT * FROM transitions WHERE operation_id=? ORDER BY t", (oid,))

    def update_op(self, oid, **kw):
        o = self.op(oid)
        if not o:
            return
        for k in ("contract", "plan", "checkpoint"):
            if k in kw:
                kw[k] = _j(kw[k])
        if kw.pop("bump", False):
            kw["revision"] = int(o["revision"]) + 1
        kw["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in kw)
        self._x(f"UPDATE operations SET {cols} WHERE id=?", (*kw.values(), oid))

    # ------------------------------------------------------------------ objectives / elements
    def put_objective(self, oid, ob: dict):
        self._x("INSERT OR REPLACE INTO objectives VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (ob["id"], oid, ob.get("name", ""), _j(ob.get("prereq") or []), _j(ob.get("site") or {}), ob.get("status") or "pending",
                 _j(ob.get("success") or {}), _j(ob.get("failure") or {}), _j(ob.get("fallbacks") or []), int(bool(ob.get("optional"))),
                 _j(ob.get("info") or {})))

    def objectives(self, oid):
        out = []
        for r in self._all("SELECT * FROM objectives WHERE operation_id=? ORDER BY rowid", (oid,)):
            for k in ("prereq", "site", "success", "failure", "fallbacks", "info"):
                r[k] = _l(r[k], {} if k in ("site", "success", "failure", "info") else [])
            r["optional"] = bool(r["optional"])
            out.append(r)
        return out

    def set_objective(self, oid, obj_id, status):
        self._x("UPDATE objectives SET status=? WHERE operation_id=? AND id=?", (status, oid, obj_id))

    def put_element(self, oid, el: dict):
        self._x("INSERT OR REPLACE INTO elements VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (el["id"], oid, el.get("objective_id") or "", el.get("role", ""), _j(el.get("spec") or {}), _j(el.get("keys") or []),
                 el.get("build") or "planned", el.get("verify") or "unverified", int(bool(el.get("required", True))), el.get("why", "") or "", time.time()))

    def elements(self, oid):
        out = []
        for r in self._all("SELECT * FROM elements WHERE operation_id=? ORDER BY rowid", (oid,)):
            r["spec"], r["keys"], r["required"] = _l(r["spec"], {}), _l(r["keys"], []), bool(r["required"])
            out.append(r)
        return out

    def element(self, oid, eid):
        return next((e for e in self.elements(oid) if e["id"] == eid), None)

    def update_element(self, oid, eid, **kw):
        if "spec" in kw:
            kw["spec"] = _j(kw["spec"])
        if "keys" in kw:
            kw["keys"] = _j(kw["keys"])
        kw["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in kw)
        self._x(f"UPDATE elements SET {cols} WHERE operation_id=? AND id=?", (*kw.values(), oid, eid))

    # ------------------------------------------------------------------ jobs (idempotent world changes)
    def job_by_idem(self, idem):
        r = self._one("SELECT * FROM jobs WHERE idem=?", (idem,))
        if r:
            r["args"], r["result_keys"] = _l(r["args"], {}), _l(r["result_keys"], [])
        return r

    def add_job(self, oid, eid, idem, tool, args, deadline_s=600) -> dict:
        j = self.job_by_idem(idem)
        if j:
            return j
        jid = new_id("J")
        now = time.time()
        self._x("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (jid, oid, eid, idem, tool, _j(args), "planned", 0, None, "", _j([]), now, now, now + deadline_s))
        return self.job_by_idem(idem)

    def update_job(self, idem, **kw):
        if "result_keys" in kw:
            kw["result_keys"] = _j(kw["result_keys"])
        kw["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in kw)
        self._x(f"UPDATE jobs SET {cols} WHERE idem=?", (*kw.values(), idem))

    def jobs(self, oid, status=None):
        sql, args = "SELECT * FROM jobs WHERE operation_id=?", [oid]
        if status:
            sql += f" AND status IN ({','.join('?' * len(status))})"
            args += list(status)
        out = []
        for r in self._all(sql + " ORDER BY created", tuple(args)):
            r["args"], r["result_keys"] = _l(r["args"], {}), _l(r["result_keys"], [])
            out.append(r)
        return out

    # ------------------------------------------------------------------ facts
    def add_fact(self, oid, subject, predicate, value, source, evidence="", audience="director"):
        """source: authored | planned | observed | visual | belief | claim"""
        self._x("UPDATE facts SET invalidated=? WHERE operation_id IS ? AND subject=? AND predicate=? AND source=? AND invalidated IS NULL",
                (time.time(), oid, subject, predicate, source))
        self._x("INSERT INTO facts (operation_id, subject, predicate, value, source, evidence, observed, invalidated, audience) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (oid, subject, predicate, _j(value), source, evidence, time.time(), None, audience))

    def facts(self, oid=None, subject=None, source=None, live=True):
        sql, args = "SELECT * FROM facts WHERE 1=1", []
        if oid is not None:
            sql += " AND operation_id=?"
            args.append(oid)
        if subject:
            sql += " AND subject=?"
            args.append(subject)
        if source:
            sql += " AND source=?"
            args.append(source)
        if live:
            sql += " AND invalidated IS NULL"
        out = []
        for r in self._all(sql + " ORDER BY observed", tuple(args)):
            r["value"] = _l(r["value"], r["value"])
            out.append(r)
        return out

    # ------------------------------------------------------------------ messages (outbox)
    def add_message(self, audience, voice, text, request_id="", operation_id="", assertions=None) -> str:
        mid = new_id("M")
        self._x("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (mid, request_id, operation_id, audience, voice, text, _j(assertions or []), "pending", 0, time.time(), None, ""))
        return mid

    def pending_messages(self):
        return self._all("SELECT * FROM messages WHERE state='pending' ORDER BY created")

    def set_message(self, mid, state, receipt="", attempts=None):
        m = self._one("SELECT * FROM messages WHERE id=?", (mid,))
        if not m:
            return
        self._x("UPDATE messages SET state=?, receipt=?, attempts=?, delivered=? WHERE id=?",
                (state, receipt[:200], attempts if attempts is not None else m["attempts"], time.time() if state == "delivered" else None, mid))

    def messages(self, request_id=None, operation_id=None):
        if request_id:
            return self._all("SELECT * FROM messages WHERE request_id=? ORDER BY created", (request_id,))
        if operation_id:
            return self._all("SELECT * FROM messages WHERE operation_id=? ORDER BY created", (operation_id,))
        return self._all("SELECT * FROM messages ORDER BY created")

    # ------------------------------------------------------------------ players
    def upsert_player(self, uid, name, session, side="", grp="", role="", caps=None, vehicle="", connected=True):
        now = time.time()
        old = self._one("SELECT * FROM players WHERE uid=?", (uid,))
        if old:
            self._x("UPDATE players SET name=?, session=?, side=?, grp=?, role=?, caps=?, vehicle=?, connected=?, last_seen=? WHERE uid=?",
                    (name, session, side, grp, role, _j(caps or []), vehicle, int(connected), now, uid))
        else:
            self._x("INSERT INTO players VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (uid, name, session, role, _j(caps or []), side, grp, vehicle, int(connected), now, now, _j({})))
        return not old

    def players(self, connected_only=False):
        out = []
        for r in self._all("SELECT * FROM players" + (" WHERE connected=1" if connected_only else "") + " ORDER BY first_seen"):
            r["caps"], r["prefs"], r["connected"] = _l(r["caps"], []), _l(r["prefs"], {}), bool(r["connected"])
            out.append(r)
        return out

    def mark_disconnected(self, uids_present: set):
        for p in self.players(connected_only=True):
            if p["uid"] not in uids_present:
                self._x("UPDATE players SET connected=0, last_seen=? WHERE uid=?", (time.time(), p["uid"]))

    # ------------------------------------------------------------------ inspections
    def add_inspection(self, targets, version, question, pose, result, summary, evidence=""):
        iid = new_id("I")
        self._x("INSERT INTO inspections VALUES (?,?,?,?,?,?,?,?,?)",
                (iid, _j(sorted(targets)), version, question, _j(pose or {}), time.time(), result, summary[:300], evidence))
        return iid

    def cached_inspection(self, targets, version, question, max_age_s=1800):
        r = self._one("SELECT * FROM inspections WHERE targets=? AND version=? AND question=? AND t>? AND result IN ('PASS','FAIL') "
                      "ORDER BY t DESC LIMIT 1", (_j(sorted(targets)), version, question, time.time() - max_age_s))
        return r

    # ------------------------------------------------------------------ campaign continuity + notes
    def add_outcome(self, oid, campaign_id, name, result, summary, fates=None):
        self._x("INSERT INTO outcomes VALUES (?,?,?,?,?,?,?)", (oid, campaign_id or "", name, result, summary[:600], _j(fates or {}), time.time()))
        self.add_note("outcome", f"{name}: {result}", summary)

    def outcomes(self, campaign_id=None, limit=5):
        if campaign_id:
            return self._all("SELECT * FROM outcomes WHERE campaign_id=? ORDER BY t DESC LIMIT ?", (campaign_id, limit))
        return self._all("SELECT * FROM outcomes ORDER BY t DESC LIMIT ?", (limit,))

    def add_note(self, kind, title, body):
        if self.fts:
            self._x("INSERT INTO notes (kind, title, body, t) VALUES (?,?,?,?)", (kind, title, body, time.time()))
        else:
            self._x("INSERT INTO notes_plain (kind, title, body, t) VALUES (?,?,?,?)", (kind, title, body, time.time()))

    def note_count(self, kind=None):
        tbl = "notes" if self.fts else "notes_plain"
        r = self._one(f"SELECT count(*) AS n FROM {tbl}" + (" WHERE kind=?" if kind else ""), (kind,) if kind else ())
        return int(r["n"]) if r else 0

    def search_notes(self, words: str, kind=None, limit=2):
        terms = [w for w in "".join(c if c.isalnum() else " " for c in str(words).lower()).split() if len(w) > 2][:8]
        if not terms:
            return []
        if self.fts:
            q = " OR ".join(terms)
            sql = "SELECT kind, title, body FROM notes WHERE notes MATCH ?" + (" AND kind=?" if kind else "") + " ORDER BY rank LIMIT ?"
            try:
                return self._all(sql, (q, kind, limit) if kind else (q, limit))
            except sqlite3.OperationalError:
                return []
        rows = self._all("SELECT kind, title, body FROM notes_plain" + (" WHERE kind=?" if kind else ""), (kind,) if kind else ())
        scored = sorted(rows, key=lambda r: -sum(t in (r["title"] + " " + r["body"]).lower() for t in terms))
        return [r for r in scored if any(t in (r["title"] + " " + r["body"]).lower() for t in terms)][:limit]
