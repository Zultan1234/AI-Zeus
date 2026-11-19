"""V022: the operation file the owner edits (operation.json) and the plan made before play (operations/<x>.plan.json).

operation.json
  name, briefing (Zeus may update it during play: written back with the time and the reason), zeus_behavior,
  players, difficulty, twists, hq_intel_sources, plan_file.
<plan_file>
  {"version": 1, "made": "...", "from_briefing": "...",
   "premise": {...V018 premise...}, "design": {...V020 designer output or null...},
   "hq_knows": ["...", ...], "events": [{id, kind, when, what, telegraph, hq_learns, source, done}],
   "notes": "..."}
A Markdown copy (<x>.plan.md) is written next to it for reading; the JSON is the one that runs.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

DEFAULT_OP = {
    "_help": "Edit before the operation. briefing: a short briefing (what, where, why). zeus_behavior: how Zeus should "
             "behave. /plan makes the plan file from this; /op start runs it. Zeus may update the briefing during play.",
    "name": "Operation Night Ferry",
    "briefing": "A smuggling ring is moving weapons for the insurgents through a fishing town on the coast. Find where "
                "they store them, destroy the cache and get out before their reinforcements arrive.",
    "zeus_behavior": "Be a fair, immersive game master. Short radio lines, no lectures. Help when we are really stuck, "
                     "otherwise let us work it out. Surprise us, but never cheat: warn us before anything that can "
                     "kill us unseen.",
    "players": "",
    "difficulty": "normal",
    "twists": "normal",
    "hq_intel_sources": ["intercepted radio", "locals", "patrol reports", "drone"],
    "plan_file": "",
    "zeus_only": "",
    "briefing_changes": [],
}

EVENT_KINDS = ("pressure", "information", "choice", "atmosphere", "relief", "twist", "endgame", "diversion")
TRIGGERS = ("after_min", "objective_done", "players_near", "quiet_min", "after_contact", "players_at_base", "manual")


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return (s or "operation")[:40]


def _write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class OperationFile:
    def __init__(self, path):
        self.path = Path(path)
        self.data = dict(DEFAULT_OP)
        self.problems: list = []
        self.load()

    def load(self) -> dict:
        if not self.path.exists():
            self.save()                                   # a starting file the owner can edit
        try:
            d = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(d, dict):
                raise ValueError("not an object")
            self.data = dict(DEFAULT_OP, **d)
            self.problems = []
        except Exception as e:                            # noqa: BLE001
            self.problems = [f"operation.json could not be read: {e}"]
        return self.data

    def save(self):
        _write_atomic(self.path, json.dumps(self.data, indent=2, ensure_ascii=False) + "\n")

    @property
    def briefing(self) -> str:
        return str(self.data.get("briefing") or "").strip()

    @property
    def behavior(self) -> str:
        return str(self.data.get("zeus_behavior") or "").strip()

    def plan_path(self) -> Path:
        pf = str(self.data.get("plan_file") or "").strip()
        if not pf:
            pf = f"operations/{slug(self.data.get('name'))}.plan.json"
        p = Path(pf)
        return p if p.is_absolute() else self.path.parent / p

    def update_briefing(self, text: str, why: str) -> str:
        text = str(text or "").strip()
        if not text:
            return "INVALID: empty briefing"
        old = self.briefing
        self.data["briefing"] = text[:1500]
        ch = list(self.data.get("briefing_changes") or [])
        ch.append({"t": time.strftime("%Y-%m-%d %H:%M"), "why": str(why or "")[:200], "old": old[:600]})
        self.data["briefing_changes"] = ch[-10:]
        self.save()
        return "briefing updated (operation.json)"

    def prompt_block(self) -> str:
        d = self.data
        return (f"OPERATION FILE (the owner wrote this; it guides everything you do)\n"
                f"name: {d.get('name')}\nbriefing: {self.briefing or '(none)'}\n"
                f"players: {d.get('players') or '(see the world)'} | difficulty: {d.get('difficulty')} | "
                f"twists: {d.get('twists')}\n"
                f"HOW ZEUS MUST BEHAVE (from the players - follow it): {self.behavior or '(no special wishes)'}"
                + (f"\nZEUS ONLY (the owner's secret ideas for this op - HQ does NOT know these, never reveal them early): "
                   f"{self.zeus_only}" if self.zeus_only else ""))

    @property
    def zeus_only(self) -> str:
        z = self.data.get("zeus_only") or ""
        if isinstance(z, (list, dict)):
            import json as _j
            z = _j.dumps(z, ensure_ascii=False)
        return str(z).strip()


class Plan:
    def __init__(self, path):
        self.path = Path(path)
        self.data: dict = {}
        if self.path.exists():
            self.load()

    def exists(self) -> bool:
        return bool(self.data)

    def load(self):
        self.data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        for i, e in enumerate(self.data.get("events") or []):
            e.setdefault("id", f"E{i + 1}")
            e.setdefault("done", False)
        return self.data

    def save(self):
        _write_atomic(self.path, json.dumps(self.data, indent=2, ensure_ascii=False) + "\n")
        _write_atomic(self.path.with_suffix(".md"), self.markdown())

    def reset_run(self):
        """A new try: every event is due again (the plan itself is unchanged)."""
        for e in self.data.get("events") or []:
            e["done"] = False
            e.pop("fired_at", None)
            e.pop("result", None)

    @property
    def events(self) -> list:
        return self.data.get("events") or []

    @property
    def hq_knows(self) -> list:
        return [str(x) for x in self.data.get("hq_knows") or []]

    def markdown(self) -> str:
        d = self.data
        p = d.get("premise") or {}
        out = [f"# {p.get('title') or d.get('name') or 'Operation'}", "",
               f"Made {d.get('made', '?')} from the briefing:", "", f"> {d.get('from_briefing', '')}", "",
               f"**Area:** {p.get('area', '?')}  **Type:** {p.get('type', '?')}  **Minutes:** {p.get('minutes', '?')}  "
               f"**Insertion:** {p.get('insertion', '?')}", "", "## Story", "", str(p.get("premise") or ""), "",
               f"**Players' goal:** {p.get('player_goal', '')}", "", "## Objectives", ""]
        for o in p.get("objectives") or []:
            out.append(f"- **{o.get('id')}** ({o.get('kind')}{', optional' if o.get('optional') else ''}"
                       f"{', after ' + ', '.join(o.get('prereq')) if o.get('prereq') else ''}): {o.get('intent')}")
        if p.get("characters"):
            out += ["", "## People", ""] + [f"- {c.get('name')} ({c.get('role')}): {c.get('where_hint', '')}"
                                            for c in p["characters"]]
        out += ["", "## What HQ knows at the start", ""] + [f"- {k}" for k in self.hq_knows]
        out += ["", "## Events and twists", "", "| id | kind | when | what | telegraph | HQ learns |", "|---|---|---|---|---|---|"]
        for e in self.events:
            out.append(f"| {e.get('id')} | {e.get('kind')} | {when_words(e.get('when'))} | {e.get('what', '')} | "
                       f"{e.get('telegraph') or '-'} | {e.get('hq_learns') or '-'} |")
        if d.get("notes"):
            out += ["", "## Notes", "", str(d["notes"])]
        return "\n".join(out) + "\n"


def when_words(w) -> str:
    if not isinstance(w, dict):
        return str(w or "manual")
    parts = []
    for k, v in w.items():
        parts.append({"after_min": f"{v} min after the start", "objective_done": f"when {v} is done",
                      "players_near": f"players within {w.get('radius_m', 400)} m of {v}",
                      "quiet_min": f"after {v} quiet minutes", "after_contact": "after a fight ends",
                      "players_at_base": "players back at base", "manual": "only when Zeus decides"}.get(k, ""))
    return ", ".join(p for p in parts if p) or "manual"


def check_plan(d: dict) -> list:
    """Problems that make a plan unusable or dull. -> list of words (empty = fine)."""
    probs = []
    p = d.get("premise") or {}
    if not p.get("area"):
        probs.append("no area")
    if not p.get("objectives"):
        probs.append("no objectives")
    ev = d.get("events") or []
    if len(ev) < 4:
        probs.append(f"only {len(ev)} events (4-8 wanted)")
    kinds = {e.get("kind") for e in ev}
    for need in ("twist", "endgame"):
        if need not in kinds:
            probs.append(f"no {need} event")
    if not kinds & {"atmosphere"}:
        probs.append("no atmosphere/civilian event")
    if not kinds & {"relief"}:
        probs.append("no relief/help event")
    if sum(1 for e in ev if e.get("kind") == "diversion") < 2:
        probs.append("fewer than 2 diversions on the way (V024: operations have travel, and things happen on the road)")
    for e in ev:
        if not str(e.get("what") or "").strip():
            probs.append(f"{e.get('id')}: no 'what'")
        w = e.get("when")
        if not isinstance(w, dict) or not any(k in TRIGGERS for k in w):
            probs.append(f"{e.get('id')}: bad trigger {w}")
        if e.get("kind") in ("pressure", "twist") and re.search(r"\b(mines?|minefield|ieds?|snipers?|mortars?|explosives?|booby)\b", str(e.get("what")), re.I) \
                and not str(e.get("telegraph") or "").strip():
            probs.append(f"{e.get('id')}: a hidden killer without a telegraph")
    return probs
