"""Task board: every order or promise that takes time in the game becomes a tracked task.

A task has success criteria (checked by code - see verifier.py), a status, and a PUBLIC
status line. Comms may only describe what the public status says, so HQ can no longer
say "the engineers are behind you" unless the verifier measured them there.

Statuses: planned -> active -> done | failed | escalated | cancelled
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

OPEN = ("planned", "active")
CLOSED = ("done", "failed", "escalated", "cancelled")


class TaskBoard:
    def __init__(self, path: Path | None = None):
        self._lock = threading.RLock()
        self._tasks: dict = {}
        self._n = 0
        self._path = Path(path) if path else None
        self.listeners: list = []      # callables(task, event) - status changes

    # ------------------------------------------------------------- create / update
    def create(self, kind, goal, requested_by="director", players=None, deadline_min=None, max_attempts=2,
               location=None, details="") -> dict:
        with self._lock:
            self._n += 1
            tid = f"T{self._n}"
            now = time.time()
            t = {"id": tid, "kind": kind, "goal": goal, "details": details, "requested_by": requested_by,
                 "players": list(players or []), "location": location, "status": "planned",
                 "public": "being planned", "criteria": [], "refs": {}, "attempts": 0,
                 "max_attempts": int(max_attempts), "created": now, "updated": now,
                 "deadline": now + float(deadline_min) * 60 if deadline_min else None,
                 "deadline_min": deadline_min, "history": [], "last_check": None, "plan": ""}
            self._tasks[tid] = t
            self._log(t, f"created: {goal}")
            self._save()
        self._notify(t, "created")
        return dict(t)

    def get(self, tid) -> dict | None:
        with self._lock:
            t = self._tasks.get(str(tid).strip().upper())
            return json.loads(json.dumps(t, default=str)) if t else None

    def _raw(self, tid):
        return self._tasks.get(str(tid).strip().upper())

    def _log(self, t, text):
        t["history"] = (t["history"] + [f"{time.strftime('%H:%M:%S')} {text}"])[-20:]
        t["updated"] = time.time()

    def log(self, tid, text):
        with self._lock:
            t = self._raw(tid)
            if t:
                self._log(t, text)
                self._save()

    def set_status(self, tid, status, public=None, note=None):
        with self._lock:
            t = self._raw(tid)
            if not t:
                return None
            old = t["status"]
            t["status"] = status
            if public is not None:
                t["public"] = public
            self._log(t, f"{old} -> {status}" + (f": {note}" if note else ""))
            self._save()
            snap = dict(t)
        if old != status:
            self._notify(snap, status)
        return snap

    def set_public(self, tid, public):
        with self._lock:
            t = self._raw(tid)
            if t and t["public"] != public:
                t["public"] = public
                t["updated"] = time.time()

    def set_criteria(self, tid, criteria: list):
        with self._lock:
            t = self._raw(tid)
            if t:
                t["criteria"] = list(criteria)
                self._log(t, f"criteria: {len(criteria)} checks")
                self._save()

    def add_criteria(self, tid, criteria: list):
        with self._lock:
            t = self._raw(tid)
            if t:
                have = {json.dumps({k: v for k, v in c.items() if k != "source"}, sort_keys=True) for c in t["criteria"]}
                for c in criteria:
                    if json.dumps({k: v for k, v in c.items() if k != "source"}, sort_keys=True) not in have:
                        t["criteria"].append(c)
                    elif c.get("source") == "default":       # same check written by the officer -> mark it as code-owned
                        for o in t["criteria"]:
                            if {k: v for k, v in o.items() if k != "source"} == {k: v for k, v in c.items() if k != "source"}:
                                o["source"] = "default"

    def find_similar(self, kind, players, words=(), window_s=300) -> dict | None:
        """V007 duplicate guard: an open task of the same kind for the same players (or one finished in the
        last few minutes) - HQ asked command twice for the same QRF in the V006 playtest."""
        now = time.time()
        players = {str(p).lower() for p in players or []}
        for t in reversed(self.all()):
            if t["kind"] != kind or t["status"] == "cancelled":
                continue
            recent = t["status"] in OPEN or (t["status"] == "done" and now - t["updated"] < window_s)
            if not recent:
                continue
            tp = {str(p).lower() for p in t.get("players") or []}
            if players and tp and not (players & tp):
                continue
            goal = (t.get("goal", "") + " " + t.get("details", "")).lower()
            if words and not any(w in goal for w in words):
                continue
            return t
        return None

    def attach(self, tid, **refs):
        with self._lock:
            t = self._raw(tid)
            if t:
                for k, v in refs.items():
                    if v:
                        t["refs"][k] = v
                self._save()

    def set_field(self, tid, key, value):
        with self._lock:
            t = self._raw(tid)
            if t:
                t[key] = value

    def bump_attempt(self, tid) -> int:
        with self._lock:
            t = self._raw(tid)
            if not t:
                return 0
            t["attempts"] += 1
            return t["attempts"]

    def record_check(self, tid, check: dict):
        with self._lock:
            t = self._raw(tid)
            if t:
                t["last_check"] = check

    # ------------------------------------------------------------- queries
    def all(self) -> list:
        with self._lock:
            return [json.loads(json.dumps(t, default=str)) for t in self._tasks.values()]

    def open(self) -> list:
        return [t for t in self.all() if t["status"] in OPEN]

    def active_count(self) -> int:
        return len(self.open())

    def recent(self, seconds=600) -> list:
        now = time.time()
        return [t for t in self.all() if t["status"] in OPEN or now - t["updated"] < seconds]

    def promise_backed(self, window_s=180) -> bool:
        """True if some task exists that HQ may talk about (open, or closed in the last few minutes)."""
        now = time.time()
        return any(t["status"] in OPEN or now - t["updated"] < window_s for t in self.all())

    def for_prompt(self, audience="director", limit=8) -> str:
        ts = self.recent()[-limit:]
        if not ts:
            return "TASKS: none"
        lines = []
        for t in ts:
            left = ""
            if t.get("deadline") and t["status"] in OPEN:
                left = f", {max(0, int(t['deadline'] - time.time())) // 60} min left"
            if audience == "comms":
                lines.append(f"  [{t['id']}] {t['goal']} - STATUS: {t['status']} - {t['public']}")
            else:
                lines.append(f"  [{t['id']}] {t['kind']}: {t['goal']} | {t['status']} (attempt {t['attempts']}/{t['max_attempts']}{left})"
                             f" | {t['public']}" + (f" | refs {t['refs']}" if t["refs"] else ""))
        head = ("TASKS (verified by code - this is the ONLY truth about support, transport and reinforcements):"
                if audience == "comms" else "TASK BOARD:")
        return head + "\n" + "\n".join(lines)

    # ------------------------------------------------------------- plumbing
    def _notify(self, t, event):
        for f in list(self.listeners):
            try:
                f(t, event)
            except Exception:
                pass

    def _save(self):
        if not self._path:
            return
        try:
            self._path.write_text(json.dumps(list(self._tasks.values()), indent=1, default=str))
        except OSError:
            pass
