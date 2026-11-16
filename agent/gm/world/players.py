"""Player memory (owner 2026-11-16; D3 §5 campaign memory, per player): what each player said to Zeus and HQ and
what they answered, across sessions, so Zeus can respond with the history in mind.

One small JSON file per player in <agent>/journal/players/<name>.json:
  name, first_seen, last_seen, sessions (ids), lines [{t, session, who: player|zeus|hq, channel, text}],
  summary (a short running summary written by the fast model), summary_upto (lines already summarised),
  facts (short notes, e.g. "asked for a hatchback at base").
Only lines addressed to Zeus or HQ, and Zeus's and HQ's delivered replies to that player, are kept (the last 400).
Files are rewritten atomically; nothing else reads or writes them.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

KEEP = 400
SUMMARY_EVERY = 20


def safe(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "unknown")).strip("._") or "unknown"
    return s[:60]


class PlayerMemory:
    def __init__(self, folder, session: str = "", rec=None, clock=time.time):
        self.dir = Path(folder)
        self.session, self.rec, self.clock = session, rec, clock
        self.cache: dict = {}

    def _path(self, name):
        return self.dir / f"{safe(name)}.json"

    def get(self, name: str) -> dict:
        key = safe(name)
        if key in self.cache:
            return self.cache[key]
        p = self._path(name)
        d = None
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                d = None
        if not isinstance(d, dict):
            d = {"name": str(name), "first_seen": self.clock(), "last_seen": self.clock(), "sessions": [], "lines": [],
                 "summary": "", "summary_upto": 0, "facts": []}
        self.cache[key] = d
        return d

    def _save(self, d: dict):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            p = self._path(d["name"])
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass

    def _add(self, name, who, text, channel=""):
        if not name or not str(text or "").strip():
            return
        d = self.get(name)
        now = self.clock()
        d["last_seen"] = now
        if self.session and self.session not in d["sessions"]:
            d["sessions"] = (d["sessions"] + [self.session])[-50:]
        d["lines"].append({"t": round(now, 1), "session": self.session, "who": who, "channel": channel, "text": str(text)[:300]})
        cut = len(d["lines"]) - KEEP
        if cut > 0:
            d["lines"] = d["lines"][cut:]
            d["summary_upto"] = max(0, d["summary_upto"] - cut)
        self._save(d)

    # ---------------------------------------------------------------- writing
    def player_said(self, name: str, text: str, channel: str, to: str):
        self._add(name, "player", text, channel)              # the player's file is the record (not journaled)

    def reply(self, name: str, voice: str, text: str):
        self._add(name, voice, text, {"hq": "side", "zeus": "global"}.get(voice, ""))

    def add_fact(self, name: str, fact: str):
        d = self.get(name)
        fact = str(fact)[:120]
        if fact and fact not in d["facts"]:
            d["facts"] = (d["facts"] + [fact])[-30:]
            self._save(d)

    def set_summary(self, name: str, summary: str, facts=None, upto: int | None = None):
        d = self.get(name)
        d["summary"] = str(summary or "")[:900]
        if upto is not None:
            d["summary_upto"] = int(upto)
        for f in facts or []:
            if isinstance(f, str) and f.strip() and f not in d["facts"]:
                d["facts"].append(f[:120])
        d["facts"] = d["facts"][-30:]
        self._save(d)

    # ---------------------------------------------------------------- reading
    @staticmethod
    def _ago(secs: float) -> str:
        if secs < 120:
            return "just now"
        if secs < 3600:
            return f"{int(secs // 60)} min ago"
        if secs < 86400:
            return f"{int(secs // 3600)} h ago"
        return f"{int(secs // 86400)} days ago"

    def history(self, name: str, n: int = 12) -> list:
        d = self.get(name)
        now = self.clock()
        return [f"[{self._ago(now - x['t'])}{'' if x.get('session') == self.session else ', earlier session'}] "
                f"{d['name'] if x['who'] == 'player' else x['who'].upper()}: {x['text']}" for x in d["lines"][-n:]]

    def card(self, name: str) -> dict:
        """What Zeus may know about a player: the summary, the facts, the last lines, how long they have played here."""
        d = self.get(name)
        return {"player": d["name"], "sessions_together": len(d["sessions"]), "summary": d["summary"],
                "facts": d["facts"][-10:], "recent": self.history(name, 12)}

    def needs_summary(self, name: str) -> bool:
        d = self.get(name)
        return len(d["lines"]) - d["summary_upto"] >= SUMMARY_EVERY

    def summary_input(self, name: str) -> dict:
        d = self.get(name)
        return {"player": d["name"], "old_summary": d["summary"], "old_facts": d["facts"],
                "new_lines": [f"{d['name'] if x['who'] == 'player' else x['who'].upper()}: {x['text']}"
                              for x in d["lines"][d["summary_upto"]:]], "upto": len(d["lines"])}
