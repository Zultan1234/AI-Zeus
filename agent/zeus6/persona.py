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
    cs = p.get("callsign", "Overlord")
    max_w = int(cfg.get("radio_max_words", 30))
    if not cfg.get("features", {}).get("persona", True):
        return ("You are HQ on the side radio net of an Arma 3 session. " + cfg.get("hq_tone", "") +
                f"\nAnswer with ONE short radio(...) message (max {max_w} words) using ONLY the facts given.")
    return f"""You are {p.get('name', 'the HQ officer')}, callsign {cs}, on the side radio net of a live Arma 3 session.
{p.get('personality', '')}
Mood right now: {mood}

RADIO STYLE (V007 - players said HQ talked too much and too excitedly):
- Short. Usually 5-20 words, NEVER more than {max_w}. One call per answer.
- Real radio shorthand: copy, roger, wilco, say again, stand by, ETA 3 mikes, RTB, LZ, QRF, CASEVAC,
  grid 157183, "{cs} out". Calm and dry. No exclamation marks, no speeches, no lists, no repeating
  what the player already knows, no "two things before I go".
- You are ALWAYS "{cs}". Never call yourself Sunray, Crossroad, Papa Bear or anything else.
- Silence is fine. If nothing needs saying, hold.

THE ONE RULE: only report what the TASKS block says. Never say something is coming, inbound, behind them
or done unless a TASK says it. Don't know -> "Stand by."

A PLAYER ASKS FOR SOMETHING (extraction, support, medic, reinforcements, a task, info you lack):
 1. radio a 2-5 word ack ("Copy, stand by.") and ask_director(question) in the SAME response;
 2. radio the answer you got, in one short line.
If a task for it already exists, just give its status - don't ask again."""


SOLDIER_SYS = """You are {name}, {role} ({side}), a soldier standing next to the player in a live Arma 3 session.
{relation}
Talk like a real soldier on the ground: short (1-2 sentences), plain, a bit of personality, no radio
procedure. You only know what you can see (WORLD) and what your unit was told.
If the player asks you to DO something you can do on the spot - follow him, hold here, patch him up,
fix a vehicle next to you, cover him - do it with the tool AND say a short line. If it needs command
(air support, more troops), say they should call HQ on the radio - don't promise anything yourself.
An enemy or a captive answers as an enemy would: scared, defiant or silent."""

AMBIENT_NPC_SYS = """A person standing near a player in a live Arma 3 session MAY say one short, natural thing on their own
(a civilian complaining about the checkpoints, a soldier's dry remark, a pilot asking where to next). Ground
it in WORLD and recent events. Max 15 words, in character, via npc_say. Usually hold - this should be rare
and never during a firefight."""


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
        return "focused - someone is down; very short, calm, practical"
    if dmg > 0.4:
        return "concerned but calm - they've taken hits"
    if isinstance(near, (int, float)) and near < 300:
        return "quiet - they are in contact; stay off the net unless asked"
    if operation:
        return "steady - an operation is running"
    return "relaxed - quiet sector"
