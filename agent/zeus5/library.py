"""Persistent skill library: SQLite (zeus_v3.db) + readable JSON mirror (skills/<id>/v<n>.json).

Stores skills (contract + DSL implementation + generated SQF + evidence), every
execution (technical loop) and every mission outcome (mission loop) SEPARATELY,
plus known failure cases. Retrieval is local TF-IDF + capability/constraint
overlap - no external vector database. Embeddings were not added: the library
is small and contracts use a controlled vocabulary, so lexical + structural
scoring is transparent and sufficient (see README).
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from collections import Counter
from pathlib import Path

LIFECYCLE = ["draft", "validated_offline", "verified_arma", "deprecated"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skills(
  skill_id TEXT NOT NULL, version INTEGER NOT NULL, name TEXT, lifecycle TEXT NOT NULL,
  description TEXT, contract_json TEXT, impl_json TEXT, sqf_body TEXT,
  primitive_api_version TEXT, dependencies_json TEXT, compatibility_json TEXT,
  validation_evidence_json TEXT, parent_version INTEGER, origin TEXT,
  created_at REAL, updated_at REAL, PRIMARY KEY(skill_id, version));
CREATE TABLE IF NOT EXISTS executions(
  action_id TEXT PRIMARY KEY, skill_id TEXT, version INTEGER, intent_json TEXT, params_json TEXT,
  snapshot_id TEXT, snapshot_json TEXT, backend TEXT, status TEXT, attempts INTEGER DEFAULT 0,
  created_entities_json TEXT, diagnostics_json TEXT, verification_json TEXT,
  technical_success INTEGER, failure_category TEXT, started_at REAL, finished_at REAL);
CREATE TABLE IF NOT EXISTS outcomes(
  action_id TEXT PRIMARY KEY, skill_id TEXT, version INTEGER, status TEXT, window_s REAL, due_at REAL,
  expectations_json TEXT, metrics_json TEXT, verdict TEXT, score REAL, summary TEXT, evaluated_at REAL);
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, action_id TEXT, skill_id TEXT, version INTEGER, backend TEXT,
  status TEXT, technical_success INTEGER, error_json TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS failures(
  id INTEGER PRIMARY KEY AUTOINCREMENT, skill_id TEXT, version INTEGER, action_id TEXT,
  category TEXT, code TEXT, detail TEXT, ts REAL);
"""


def _j(v):
    return json.dumps(v, default=str)


def _l(s, default=None):
    if s is None:
        return default
    try:
        return json.loads(s)
    except Exception:
        return default


_WORD = re.compile(r"[a-z][a-z0-9]+")


def _tokens(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower().replace("_", " ")):
        if len(w) > 2:
            out.append(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def open_library(db_path: Path, mirror_dir: Path | None = None) -> "SkillLibrary":
    """Open the library; if the folder cannot host SQLite (e.g. a cloud-synced folder refusing
    file locks -> 'disk I/O error'), fall back to %LOCALAPPDATA%/AIZeusV3 and say so."""
    try:
        return SkillLibrary(db_path, mirror_dir)
    except sqlite3.OperationalError as e:
        import os
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AIZeusV3"
        base.mkdir(parents=True, exist_ok=True)
        alt = base / Path(db_path).name
        from .util import log
        log("warn", f"SQLite cannot use {db_path} ({e}); using {alt} instead (JSON skill mirror stays in {mirror_dir})")
        return SkillLibrary(alt, mirror_dir)


class SkillLibrary:
    def __init__(self, db_path: Path, mirror_dir: Path | None = None):
        self.path = Path(db_path)
        self.mirror = Path(mirror_dir) if mirror_dir else None
        self._lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        self.db.commit()

    # ------------------------------------------------------------ skills
    def next_version(self, skill_id: str) -> int:
        r = self.db.execute("SELECT MAX(version) FROM skills WHERE skill_id=?", (skill_id,)).fetchone()
        return (r[0] or 0) + 1

    def save_skill(self, rec: dict) -> dict:
        now = time.time()
        with self._lock:
            self.db.execute(
                "INSERT OR REPLACE INTO skills VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rec["skill_id"], rec["version"], rec.get("name", rec["skill_id"]), rec.get("lifecycle", "draft"),
                 rec.get("description", ""), _j(rec.get("contract", {})), _j(rec.get("implementation", {})),
                 rec.get("sqf_body", ""), rec.get("primitive_api_version", ""), _j(rec.get("dependencies", [])),
                 _j(rec.get("compatibility", {})), _j(rec.get("validation_evidence", [])),
                 rec.get("parent_version"), rec.get("origin", ""), rec.get("created_at", now), now))
            self.db.commit()
        self._mirror(rec["skill_id"], rec["version"])
        return self.get(rec["skill_id"], rec["version"])

    def _row(self, r) -> dict:
        d = dict(r)
        out = {"skill_id": d["skill_id"], "version": d["version"], "name": d["name"], "lifecycle": d["lifecycle"],
               "description": d["description"], "contract": _l(d["contract_json"], {}),
               "implementation": _l(d["impl_json"], {}), "sqf_body": d["sqf_body"],
               "primitive_api_version": d["primitive_api_version"], "dependencies": _l(d["dependencies_json"], []),
               "compatibility": _l(d["compatibility_json"], {}),
               "validation_evidence": _l(d["validation_evidence_json"], []), "parent_version": d["parent_version"],
               "origin": d["origin"], "created_at": d["created_at"], "updated_at": d["updated_at"]}
        out["execution_history"] = self.execution_summary(d["skill_id"], d["version"])
        out["mission_outcomes"] = self.outcome_summary(d["skill_id"], d["version"])
        out["known_failures"] = self.failures_for(d["skill_id"], d["version"])
        return out

    def get(self, skill_id: str, version: int | None = None) -> dict | None:
        if version is None:
            r = self.db.execute("SELECT * FROM skills WHERE skill_id=? ORDER BY version DESC LIMIT 1", (skill_id,)).fetchone()
        else:
            r = self.db.execute("SELECT * FROM skills WHERE skill_id=? AND version=?", (skill_id, version)).fetchone()
        return self._row(r) if r else None

    def all_latest(self, exclude=("deprecated",)) -> list[dict]:
        rows = self.db.execute(
            "SELECT s.* FROM skills s JOIN (SELECT skill_id, MAX(version) v FROM skills "
            f"WHERE lifecycle NOT IN ({','.join('?' * len(exclude))}) GROUP BY skill_id) m "
            "ON s.skill_id=m.skill_id AND s.version=m.v", tuple(exclude)).fetchall()
        return [self._row(r) for r in rows]

    def set_lifecycle(self, skill_id: str, version: int, state: str, evidence: dict | None = None):
        assert state in LIFECYCLE
        rec = self.get(skill_id, version)
        if rec is None:
            raise KeyError(f"{skill_id} v{version}")
        ev = rec["validation_evidence"]
        if evidence:
            ev.append({**evidence, "ts": time.time(), "lifecycle_to": state})
        with self._lock:
            self.db.execute("UPDATE skills SET lifecycle=?, validation_evidence_json=?, updated_at=? WHERE skill_id=? AND version=?",
                            (state, _j(ev), time.time(), skill_id, version))
            self.db.commit()
        self._mirror(skill_id, version)

    def add_evidence(self, skill_id: str, version: int, evidence: dict):
        rec = self.get(skill_id, version)
        if rec is None:
            return
        ev = rec["validation_evidence"] + [{**evidence, "ts": time.time()}]
        with self._lock:
            self.db.execute("UPDATE skills SET validation_evidence_json=?, updated_at=? WHERE skill_id=? AND version=?",
                            (_j(ev), time.time(), skill_id, version))
            self.db.commit()
        self._mirror(skill_id, version)

    def _mirror(self, skill_id, version):
        if not self.mirror:
            return
        r = self.db.execute("SELECT * FROM skills WHERE skill_id=? AND version=?", (skill_id, version)).fetchone()
        if not r:
            return
        d = self._row(r)
        p = self.mirror / skill_id
        p.mkdir(parents=True, exist_ok=True)
        (p / f"v{version}.json").write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")

    # ------------------------------------------------------------ retrieval
    @staticmethod
    def contract_text(rec: dict) -> str:
        c = rec.get("contract", {})
        parts = [rec.get("name", ""), rec.get("description", ""), c.get("purpose", ""),
                 " ".join(c.get("capabilities", [])),
                 " ".join(x.get("type", "") for x in c.get("enforced_constraints", [])),
                 " ".join(x.get("type", "") for x in c.get("postconditions", [])),
                 " ".join(i.get("name", "") + " " + i.get("description", "") for i in c.get("inputs", []))]
        return " ".join(parts)

    @staticmethod
    def spec_text(spec: dict) -> str:
        return " ".join([spec.get("name", ""), spec.get("purpose", ""), " ".join(spec.get("required_capabilities", [])),
                         " ".join(x.get("type", "") for x in spec.get("constraints", [])),
                         " ".join(x.get("type", "") for x in spec.get("postconditions", [])),
                         " ".join(i.get("name", "") + " " + i.get("description", "") for i in spec.get("inputs", []))])

    def retrieve(self, spec: dict, k: int = 5, min_score: float = 0.05) -> list[dict]:
        """Rank stored skills against a skill SPECIFICATION (Call A output)."""
        cands = self.all_latest()
        if not cands:
            return []
        docs = [Counter(_tokens(self.contract_text(c))) for c in cands]
        q = Counter(_tokens(self.spec_text(spec)))
        n = len(docs)
        df = Counter()
        for d in docs:
            df.update(set(d))
        idf = {t: math.log((n + 1) / (df[t] + 0.5)) + 1 for t in set(df) | set(q)}

        def vec(c):
            return {t: (1 + math.log(f)) * idf.get(t, 1.0) for t, f in c.items()}

        qv = vec(q)
        qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
        req_caps = set(spec.get("required_capabilities", []))
        req_cons = {c.get("type") for c in spec.get("constraints", [])}
        out = []
        for c, d in zip(cands, docs):
            dv = vec(d)
            dn = math.sqrt(sum(v * v for v in dv.values())) or 1.0
            cos = sum(qv[t] * dv.get(t, 0) for t in qv) / (qn * dn)
            caps = set(c["contract"].get("capabilities", []))
            cons = {x.get("type") for x in c["contract"].get("enforced_constraints", [])}
            jac = len(req_caps & caps) / len(req_caps | caps) if (req_caps | caps) else 0.0
            ccov = len(req_cons & cons) / len(req_cons) if req_cons else 1.0
            score = 0.5 * cos + 0.35 * jac + 0.15 * ccov
            if score >= min_score:
                out.append({"score": round(score, 3), "lexical": round(cos, 3), "capability_jaccard": round(jac, 3),
                            "constraint_coverage": round(ccov, 3), "skill": c})
        out.sort(key=lambda x: -x["score"])
        return out[:k]

    @staticmethod
    def candidate_contract(c: dict) -> dict:
        """What the matcher sees: description + contract + evidence summary - never the code."""
        s = c["skill"] if "skill" in c else c
        return {"skill_id": s["skill_id"], "version": s["version"], "name": s["name"], "lifecycle": s["lifecycle"],
                "description": s["description"], "contract": s["contract"],
                "evidence": {"executions": s["execution_history"], "mission_outcomes": s["mission_outcomes"],
                             "known_failures": s["known_failures"][-3:]},
                "retrieval_score": c.get("score")}

    # ------------------------------------------------------------ executions / outcomes
    def record_execution(self, action_id: str, **f):
        with self._lock:
            exists = self.db.execute("SELECT 1 FROM executions WHERE action_id=?", (action_id,)).fetchone()
            cols = {k: (_j(v) if k.endswith("_json") else v) for k, v in f.items()}
            if not exists:
                cols.setdefault("started_at", time.time())
                keys = ["action_id"] + list(cols)
                self.db.execute(f"INSERT INTO executions({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                                [action_id] + list(cols.values()))
            elif cols:
                self.db.execute(f"UPDATE executions SET {', '.join(k + '=?' for k in cols)} WHERE action_id=?",
                                list(cols.values()) + [action_id])
            self.db.commit()

    def execution(self, action_id: str) -> dict | None:
        r = self.db.execute("SELECT * FROM executions WHERE action_id=?", (action_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in list(d):
            if k.endswith("_json"):
                d[k[:-5]] = _l(d.pop(k))
        return d

    def executions(self, limit=20) -> list[dict]:
        rows = self.db.execute("SELECT action_id FROM executions ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.execution(r[0]) for r in rows]

    def record_attempt(self, action_id, skill_id, version, backend, status, tech_ok, error):
        with self._lock:
            self.db.execute("INSERT INTO attempts(action_id, skill_id, version, backend, status, technical_success, error_json, ts) "
                            "VALUES(?,?,?,?,?,?,?,?)", (action_id, skill_id, version, backend, status, 1 if tech_ok else 0,
                                                       _j(error), time.time()))
            self.db.commit()

    def attempts_for(self, action_id) -> list[dict]:
        rows = self.db.execute("SELECT * FROM attempts WHERE action_id=? ORDER BY id", (action_id,)).fetchall()
        return [{**dict(r), "error": _l(dict(r)["error_json"])} for r in rows]

    def execution_summary(self, skill_id, version) -> dict:
        """Technical execution history of one skill version (every attempt, incl. failed ones later repaired)."""
        rows = self.db.execute("SELECT technical_success, backend FROM attempts WHERE skill_id=? AND version=?",
                               (skill_id, version)).fetchall()
        s = {"total": len(rows), "technical_success": 0, "technical_failure": 0, "by_backend": {}}
        for ok, be in rows:
            if ok == 1:
                s["technical_success"] += 1
            elif ok == 0:
                s["technical_failure"] += 1
            s["by_backend"][be] = s["by_backend"].get(be, 0) + 1
        return s

    def open_outcome(self, action_id, skill_id, version, window_s, expectations):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO outcomes(action_id, skill_id, version, status, window_s, due_at, expectations_json) "
                            "VALUES(?,?,?,?,?,?,?)", (action_id, skill_id, version, "pending", window_s,
                                                      time.time() + window_s, _j(expectations)))
            self.db.commit()

    def close_outcome(self, action_id, metrics, verdict, score, summary):
        with self._lock:
            self.db.execute("UPDATE outcomes SET status='evaluated', metrics_json=?, verdict=?, score=?, summary=?, evaluated_at=? "
                            "WHERE action_id=?", (_j(metrics), verdict, score, summary, time.time(), action_id))
            self.db.commit()

    def pending_outcomes(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM outcomes WHERE status='pending'").fetchall()
        return [{**dict(r), "expectations": _l(dict(r)["expectations_json"], [])} for r in rows]

    def outcome(self, action_id) -> dict | None:
        r = self.db.execute("SELECT * FROM outcomes WHERE action_id=?", (action_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["metrics"] = _l(d.pop("metrics_json"), {})
        d["expectations"] = _l(d.pop("expectations_json"), [])
        return d

    def recent_outcomes(self, limit=8) -> list[dict]:
        rows = self.db.execute("SELECT action_id FROM outcomes ORDER BY due_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.outcome(r[0]) for r in rows]

    def outcome_summary(self, skill_id, version) -> dict:
        rows = self.db.execute("SELECT status, verdict, score FROM outcomes WHERE skill_id=? AND version=?",
                               (skill_id, version)).fetchall()
        s = {"pending": 0, "evaluated": 0, "verdicts": {}, "mean_score": None}
        scores = []
        for st, v, sc in rows:
            s[st] = s.get(st, 0) + 1
            if v:
                s["verdicts"][v] = s["verdicts"].get(v, 0) + 1
            if sc is not None:
                scores.append(sc)
        if scores:
            s["mean_score"] = round(sum(scores) / len(scores), 2)
        return s

    def record_failure(self, skill_id, version, action_id, category, code, detail):
        with self._lock:
            self.db.execute("INSERT INTO failures(skill_id, version, action_id, category, code, detail, ts) VALUES(?,?,?,?,?,?,?)",
                            (skill_id, version, action_id, category, code, str(detail)[:1000], time.time()))
            self.db.commit()

    def failures_for(self, skill_id, version) -> list[dict]:
        rows = self.db.execute("SELECT category, code, detail, action_id, ts FROM failures WHERE skill_id=? AND version=? ORDER BY ts",
                               (skill_id, version)).fetchall()
        return [dict(r) for r in rows]
