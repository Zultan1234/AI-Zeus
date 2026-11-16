"""Sensing (moved from V020P curator/sensing.py, unchanged in behaviour): .rpt lines -> observations.

Because WP0 sends nothing, ANY command traffic in the log (batch markers, replies, AIZ3 action records) was sent by
someone else and is reported as a foreign controller.
"""
from __future__ import annotations

import json

from gm.legacy_api.rpt import Assembler
from gm.link.lines import (AIZ3_HB, AIZ_CHUNK, AIZG_ANY, AIZG_CHUNK, AIZP_CHUNK, AIZP_EPOCH, BRIDGE_RE, CHAT_RE,
                           CHUNKED, GAP_RE, HB_RE, MARK_RE, SCRIPT_ERR)
from gm.sense.chat import chat_observation, is_callout  # noqa: F401  (is_callout re-exported)
from gm.sense.events import ACTOR_EVENTS, event_observation  # noqa: F401


class Sensing:
    def __init__(self, own_batches=None, legacy_ok=None):
        self.asm = Assembler()
        # owner 2026-11-16: with V020's tools inside V021, their reply/action lines are ours (callable line -> bool)
        self.legacy_ok = legacy_ok
        # V021 WP1: a callable n -> True when batch n is a command file this agent wrote. Its markers are our own
        # traffic, not a foreign controller. None (WP0, replays) keeps V020P's behaviour: every marker is foreign.
        self.own_batches = own_batches

    def feed(self, line: str) -> list:
        """One processed .rpt line (timestamp and outer quotes already removed, as RptTail delivers it) ->
        zero or more observations."""
        line = (line or "").strip()
        if not line:
            return []
        m = AIZG_CHUNK.match(line)
        if m:
            data = self.asm.feed(("AIZG_" + m.group(1), m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5))
            if data is None:
                return []
            return [{"type": "gate", "kind": m.group(1), "key": m.group(2), "data": data}]
        if AIZG_ANY.match(line):
            return [{"type": "gate_unknown", "text": line[:200]}]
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
            if tag in ("AIZ5_RES", "AIZ3_ACT") and self.legacy_ok is not None and self.legacy_ok(line):
                return []
            if tag in ("AIZ5_RES", "AIZ3_ACT"):
                return [{"type": "foreign_command", "what": f"{tag} {key}", "detail": json.dumps(data)[:200]}]
            if tag == "AIZ5_EVT":
                return [event_observation(data)]
            return []                                    # AIZ3_SNAP / AIZ3_EVT: telemetry, not used yet
        m = MARK_RE.match(line)
        if m and self.own_batches is not None and self.own_batches(int(m.group(2))):
            return [{"type": "own_batch", "mark": m.group(1), "n": int(m.group(2))}]
        if m:
            return [{"type": "foreign_command", "what": f"AIZ5_{m.group(1)} {m.group(2)}", "detail": "batch marker"}]
        m = GAP_RE.match(line)
        if m and self.own_batches is not None and self.own_batches(int(m.group(1))):
            return [{"type": "own_gap", "n": int(m.group(1))}]
        if m:
            return [{"type": "foreign_command", "what": f"AIZ5_GAP {m.group(1)}", "detail": "the mission skipped a batch"}]
        if line.startswith(("AIZ3_RX ", "AIZ3_DONE ", "AIZEUS_ACT ")) and self.legacy_ok is not None and self.legacy_ok(line):
            return []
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
            return [chat_observation(m)]
        if SCRIPT_ERR.match(line) and line.startswith(("Error in expression", "File ")):
            return [{"type": "script_error", "text": line[:240]}]
        return []

    @staticmethod
    def _event(data: dict) -> dict:
        return event_observation(data)

    @staticmethod
    def _chat(m) -> dict:
        return chat_observation(m)
