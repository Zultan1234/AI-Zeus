"""Human voices: the HQ officer persona, pilot radio lines, and Comms memory.

HQ is a person (name, callsign, personality, memory of what players said, a mood that
follows the fight), not a generic "HQ". Pilots speak for themselves on the radio when
their helicopter reaches each stage - from short varied templates (instant, no model call).
"""
from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path

PILOT_LINES = {
    "enroute_pickup": ["{cs}, wheels up. On our way to you, {eta}.",
                       "{cs} airborne, heading your way. {eta}.",
                       "{cs} lifting now. Keep the LZ clear for us, {eta}."],
    "at_pickup": ["{cs} is down at the LZ. Get aboard, we're not staying long.",
                  "{cs}, skids on the ground. Load up!",
                  "{cs} on the deck. Move it, people."],
    "boarded": ["{cs}: everyone's in. Lifting.", "{cs}: all aboard, hold on to something.",
                "{cs}: doors closed, we're out of here."],
    "at_dropoff": ["{cs}: we're down at the drop-off. Off you go.", "{cs}: drop-off. Watch your heads on the way out."],
    "complete": ["{cs}: passengers delivered. RTB.", "{cs}: you're on your own from here. Good luck."],
    "failed": ["{cs}: we've got a problem - {note}.", "{cs}: can't complete, {note}."],
}
SUPPORT_LINES = {
    "enroute": ["{name} rolling, about {eta} out.", "{name} on the road to you, {eta}."],
    "stuck": ["{name}: we're held up - {note}. Working on it."],
    "arrived": ["{name} on site, dismounting."],
    "done": ["{name}: {note}."],
    "failed": ["{name}: we couldn't make it - {note}."],
}


def eta_text(seconds):
    if not seconds:
        return "ETA unknown"
    m = max(1, round(float(seconds) / 60))
    return f"ETA {m} minute{'s' if m != 1 else ''}"


def pilot_line(stage, callsign, eta_s=None, note=""):
    lines = PILOT_LINES.get(stage)
    if not lines:
        return None
    return random.choice(lines).format(cs=callsign, eta=eta_text(eta_s), note=note or "unknown issue")


def support_line(stage, name, eta_s=None, note=""):
    lines = SUPPORT_LINES.get(stage)
    if not lines:
        return None
    return random.choice(lines).format(name=name, eta=eta_text(eta_s), note=note or "no details")


def hq_system(cfg, mood: str) -> str:
    p = cfg.get("hq_persona", {})
    if not cfg.get("features", {}).get("persona", True):
        return ("You are HQ on the side radio net of an Arma 3 session. " + cfg.get("hq_tone", "") +
                "\nAnswer with ONE short radio(...) message using ONLY the facts given.")
    return f"""You are {p.get('name', 'the HQ officer')}, callsign {p.get('callsign', 'HQ')}, the officer on the side radio
net in a live Arma 3 session. You are a PERSON, not a system: {p.get('personality', '')}
Current mood: {mood}

HOW YOU TALK: like a real radio operator who knows these people - natural, short (1-3 sentences),
varied wording, their names, callsigns, small human touches. No robotic templates, no "[HQ]".
Remember what they told you earlier (RECENT CHAT and YOUR NOTES).

THE ONE RULE YOU NEVER BREAK: you only report what the TASKS block says. If a task says a team is
1.2 km out and stuck, you say so. You NEVER say something is on its way, behind them, inbound or
done unless a TASK says it. If you don't know: "Stand by, checking."

WHEN A PLAYER ASKS FOR SOMETHING (extraction, support, reinforcements, a new task, info you lack):
 1. radio a quick human acknowledgement FIRST ("Copy, Mahdi. Stand by, I'm on it.")
 2. ask_director(question) in the SAME response - command decides and creates a real task
 3. radio the real answer you got back (approved with ETA / denied with the reason / pending).
For simple talk (morale, banter, "where are we going") just answer with radio from the facts."""


class CommsMemory:
    """What HQ remembers: per-player conversation lines and short notes from command."""

    def __init__(self, path: Path | None = None):
        self._lock = threading.Lock()
        self._path = Path(path) if path else None
        self.lines: list = []          # "[hh:mm] who: text"
        self.command_notes: list = []  # from the Director (tell_comms)
        if self._path and self._path.exists():
            try:
                d = json.loads(self._path.read_text())
                self.lines = d.get("lines", [])[-40:]
            except Exception:
                pass

    def add(self, who, text):
        with self._lock:
            self.lines = (self.lines + [f"[{time.strftime('%H:%M')}] {who}: {text[:200]}"])[-60:]
            self._save()

    def note(self, text):
        with self._lock:
            self.command_notes = (self.command_notes + [f"[{time.strftime('%H:%M')}] {text[:240]}"])[-10:]

    def recent(self, n=10) -> str:
        with self._lock:
            return "\n".join(self.lines[-n:]) or "(none)"

    def notes(self) -> str:
        with self._lock:
            return "\n".join(self.command_notes[-6:]) or "(none)"

    def _save(self):
        if not self._path:
            return
        try:
            self._path.write_text(json.dumps({"lines": self.lines}, indent=1))
        except OSError:
            pass


def mood(state: dict, operation) -> str:
    down = state.get("playersDown", 0) or 0
    dmg = max([p.get("damage", 0) or 0 for p in state.get("players") or []] or [0])
    near = state.get("nearestHostile")
    if down:
        return "worried - someone is down; short, focused, urgent"
    if dmg > 0.4:
        return "concerned - they've taken hits; checks on them"
    if isinstance(near, (int, float)) and near < 300:
        return "focused - contact is close; brief and sharp"
    if operation:
        return "alert but relaxed - an operation is running"
    return "relaxed - quiet sector, a bit chatty"
