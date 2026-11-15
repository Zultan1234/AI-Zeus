"""Sensing (handoff 4): turns lines from the game's .rpt log into observations. It interprets nothing.

Chat keeps its channel and goes through V020's callout filter (RD14): Arma's automatic radio callouts never become
player speech. The regular expressions below are copies of zeus_v020.py's; a test checks they stay identical.

Because the prototype sends nothing in stage P0, ANY command traffic in the log (batch markers, replies, AIZ3 action
records) was sent by someone else and is reported as a foreign controller.
"""
from __future__ import annotations

import json
import re

from zeus5.runtime import Assembler

# ---- copied verbatim from zeus_v020.py (checked by tests/test_curator_p0.py) --------------------------------------
CHUNKED = re.compile(r"^(AIZEUS_(?:WORLD|STATE|TERRAIN|ASSETS|TENSION))\s+(\d+)\s+(\d+)\s(.*)$")
AIZ_CHUNK = re.compile(r"^(AIZ5_(?:RES|EVT)|AIZ3_(?:ACT|SNAP|EVT))\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
MARK_RE = re.compile(r"^AIZ5_(BEGIN|END|DONE)\s+(\d+)")
HB_RE = re.compile(r"^AIZ5_(?:HB|READY)\s+(\d+)(?:\s+(dll|root|inbox|file|files|none))?")
BRIDGE_RE = re.compile(r"^AIZ5_BRIDGE\s+(dll|root|inbox|file|files)\s*(.*)$")
GAP_RE = re.compile(r"^AIZ5_GAP\s+(\d+)")
CHAT_RE = re.compile(r"^AIZEUS_CHAT\s+(.*?)\|(.*?)(?:\|(-?\d+))?(?:\|(\d+))?(?:\|(\d+))?(?:\|(\d+))?$")
CALLOUT_RE = re.compile(
    r"^\s*(\d+\s*-\s*\w[\w ]*"                                   # "2 - Regroup", "1 - Cease fire"
    r"|contact\s*[-,].*|injured\.?|i'?m hit\.?|man down\.?|reloading\.?|out of ammo\.?|ready( to fire)?\.?|covering\.?"
    r"|moving\.?|target down\.?|enemy (man|infantry|vehicle|armor|soldier).*|report (position|status)\.?|grid:? ?\d+.*"
    r"|.*\b\d+\s*m\s*-\s*(front|back|left|right|bearing \d+)\b.*|(engage|fire|cease fire|hold fire|fall back|regroup|stop|go)( .{0,20})?!?"
    r"|(roger|copy|affirmative|negative)\.?)\s*$", re.I)
SCRIPT_ERR = re.compile(r"^(Error in expression|Error position|Error (?!:)|File .*line \d+)")
CHANNELS = {"0": "global", "1": "side", "2": "command", "3": "group", "4": "vehicle", "5": "direct"}
# ---- prototype lines (aizeus20p*.sqf) -----------------------------------------------------------------------------
AIZP_CHUNK = re.compile(r"^(AIZP_(?:STATUS|CENSUS|SITUATION))\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
AIZP_EPOCH = re.compile(r"^AIZP_EPOCH\s+(\S+)(?:\s+(-?\d+))?")
AIZ3_HB = re.compile(r"^AIZ3_HB\s+(\d+)\s+(-?\d+)\s+(\S+)")

# mission events that mean an always-running mission system acted on its own (not because a command asked)
ACTOR_EVENTS = {"unit_fixed": "unit check loop (AIZ15_fnc_checkLoop)", "life": "town life loop (aizeus13_life)"}


def is_callout(text: str) -> bool:
    return bool(CALLOUT_RE.match(text or ""))


class Sensing:
    def __init__(self):
        self.asm = Assembler()

    def feed(self, line: str) -> list:
        """One processed .rpt line (timestamp and outer quotes already removed, as RptTail delivers it) ->
        zero or more observations."""
        line = (line or "").strip()
        if not line:
            return []
        m = AIZP_CHUNK.match(line)
        if m:
            data = self.asm.feed((m.group(1), m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5))
            if data is None:
                return []
            kind = {"AIZP_STATUS": "status", "AIZP_CENSUS": "census", "AIZP_SITUATION": "situation"}[m.group(1)]
            return [{"type": kind, "data": data}]
        m = AIZP_EPOCH.match(line)
        if m:
            return [{"type": "epoch_line", "epoch": m.group(1), "time": int(m.group(2) or 0)}]
        if line.startswith("AIZP_SWITCHES "):
            vals = dict(kv.split("=", 1) for kv in line[14:].split() if "=" in kv)
            return [{"type": "switches_line", "values": vals}]
        m = CHUNKED.match(line)
        if m:
            data = self.asm.feed(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4))
            if data is None:
                return []
            if m.group(1) == "AIZEUS_TENSION":
                return [{"type": "tension", "data": data}]
            if m.group(1) == "AIZEUS_WORLD":
                places = [p for p in (data.get("places") or []) if isinstance(p, list) and len(p) >= 3]
                return [{"type": "places", "places": [{"name": p[0], "type": p[1], "pos": p[2]} for p in places]}]
            if m.group(1) != "AIZEUS_STATE":
                return []
            players = [str(p.get("name", "")) for p in (data.get("players") or []) if isinstance(p, dict)]
            return [{"type": "snapshot", "players": players, "playerCount": data.get("playerCount")}]
        m = AIZ_CHUNK.match(line)
        if m:
            tag, key = m.group(1), m.group(2)
            data = self.asm.feed((tag, key), int(m.group(3)), int(m.group(4)), m.group(5))
            if data is None:
                return []
            if tag in ("AIZ5_RES", "AIZ3_ACT"):
                return [{"type": "foreign_command", "what": f"{tag} {key}", "detail": json.dumps(data)[:200]}]
            if tag == "AIZ5_EVT":
                return [self._event(data)]
            return []                                    # AIZ3_SNAP / AIZ3_EVT: telemetry, not used in P0
        m = MARK_RE.match(line)
        if m:
            return [{"type": "foreign_command", "what": f"AIZ5_{m.group(1)} {m.group(2)}", "detail": "batch marker"}]
        m = GAP_RE.match(line)
        if m:
            return [{"type": "foreign_command", "what": f"AIZ5_GAP {m.group(1)}", "detail": "the mission skipped a batch"}]
        if line.startswith(("AIZ3_RX ", "AIZ3_DONE ", "AIZEUS_ACT ")):
            return [{"type": "foreign_command", "what": line[:60], "detail": "command activity"}]
        m = HB_RE.match(line)
        if m:
            return [{"type": "heartbeat", "seq": int(m.group(1)), "mode": m.group(2)}]
        m = AIZ3_HB.match(line)
        if m:
            return [{"type": "aiz3_heartbeat", "seq": int(m.group(1)), "time": int(m.group(2)), "busy": m.group(3)}]
        m = BRIDGE_RE.match(line)
        if m:
            return [{"type": "bridge_mode", "mode": m.group(1)}]
        if line.startswith("AIZ12_MISSION "):
            parts = line[14:].strip().split()
            return [{"type": "mission", "name": parts[0] if parts else "", "world": parts[-1] if len(parts) > 1 else ""}]
        if line.startswith("AIZ5_DIAG "):
            return [{"type": "diag", "text": line[10:][:240]}]
        m = CHAT_RE.match(line)
        if m:
            return [self._chat(m)]
        if SCRIPT_ERR.match(line) and line.startswith(("Error in expression", "File ")):
            return [{"type": "script_error", "text": line[:240]}]
        return []

    @staticmethod
    def _event(data: dict) -> dict:
        ty = str(data.get("type", ""))
        d = data.get("data") if isinstance(data.get("data"), dict) else {}
        obs = {"type": "event", "event": ty, "data": d}
        if ty == "play" and d.get("play") == "dig_in":
            obs["actor"] = "dig-in loop (AIZ13_fnc_digInTick)"
        elif ty == "play":
            obs["actor"] = "play tick (AIZ12_fnc_playTick)"
        elif ty in ACTOR_EVENTS:
            obs["actor"] = ACTOR_EVENTS[ty]
        elif ty in ("transport", "support", "action_result", "mortar_warning", "wave_warning", "defend_result"):
            obs["actor"] = f"command-driven '{ty}' (something sent a command)"
        return obs

    @staticmethod
    def _chat(m) -> dict:
        who, what, ch = m.group(1), m.group(2), m.group(3)
        if ch is None:
            return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "server copy without channel"}
        channel = CHANNELS.get(ch, "unknown")
        if not who.strip():
            return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "system message (no sender)",
                    "channel": channel}
        if is_callout(what):
            return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "engine callout", "channel": channel}
        return {"type": "chat", "who": who, "text": what, "channel": channel, "channel_id": ch,
                "is_player": m.group(5) == "1", "in_vehicle": m.group(6) == "1", "sentence_type": m.group(4)}
