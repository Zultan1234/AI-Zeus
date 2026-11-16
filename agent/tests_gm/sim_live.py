"""A whole V021 session against the mission simulator (gm.sim.mission_sim): the real Session, Sensing, ControlPlane,
Assessor, Desk, Hands and Granter, with a clock driven by the test. Command files go through a temporary bridge
folder that the simulator reads, exactly as the game's extension would. Offline only [SIM]."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gm import config as cconfig  # noqa: E402
from gm.app import Session  # noqa: E402
from gm.core.journal import Journal  # noqa: E402
from gm.sim.mission_sim import MissionSim  # noqa: E402


class Live:
    def __init__(self, max_level=3, players=None, census_s=5.0, mind=None, auto_selftest=True, population=True,
                 mods=("cba",), tmp: Path | None = None, sections=None):
        self.tmp = Path(tmp or tempfile.mkdtemp(prefix="v021_live_"))
        cfg = cconfig.load(Path("/nonexistent/zeus21.json"))
        cfg["max_level"] = max_level
        cfg["journal_dir"] = str(self.tmp / "journal")
        cfg["bridge_dir"] = str(self.tmp / "bridge")
        cfg["sections"]["selftest"]["auto_at_epoch"] = auto_selftest
        cfg["sections"]["build"]["population"] = population
        self.cfg = cfg
        self.clock = [1000.0]
        self.sim = MissionSim(self.tmp / "bridge", players=players)
        self.sim.census_s = census_s
        self.sim.mods = list(mods)
        self.journal = Journal(Path(cfg["journal_dir"]), "C1-live000")
        self.said = []
        self.s = Session(cfg, self.journal, clock=lambda: self.clock[0], mind=mind, inline=True,
                         say=lambda role, text: self.said.append((role, text)))
        self.s.plane.probes = {"threads": list, "modules": list, "bridges": lambda: 0}
        self.s.plane.set_conflicts([], True)
        self.h = self.s.hands
        self._think = 0.0

    def run(self, seconds: float, dt: float = 0.25, until=None):
        end = self.clock[0] + seconds
        while self.clock[0] < end:
            self.clock[0] += dt
            self.sim.advance(dt)
            for ln in self.sim.take_lines():
                self.s.feed(ln)
            self.s.act_step(self.clock[0])
            if self.clock[0] - self._think >= 1.0:
                self._think = self.clock[0]
                self.s.think(self.clock[0], journal_it=False)
            if until is not None and until():
                return True
        return False

    def close(self):
        self.journal.close()


class ScriptClient:
    """A scripted model for live runs: interpret reads the channel and a few words; deliberate answers from a list."""

    def __init__(self, decisions=None):
        import json as _j
        self._j = _j
        self.decisions = list(decisions or [])
        self.calls = []

    def json_call(self, system, messages, max_tokens, deadline_s, thinking):
        first = self._j.loads(messages[0]["content"])
        if "new_lines" in first:                                    # Recall: the player's running summary
            self.calls.append(("recall", first))
            obj = {"summary": f"{first['player']} talked to Zeus {len(first['new_lines'])} times; likes hatchbacks.",
                   "facts": ["prefers hatchbacks"]}
            return {"obj": obj, "text": self._j.dumps(obj), "usage": {}, "latency_s": 0.3, "cost_usd": 0.0}
        if "player_line" in first:                                  # Word: Zeus's own line
            self.calls.append(("word", first))
            line = str(first.get("player_line") or "").lower()
            text = ("Not built yet, sorry - but I can " + first["can_do_now"][0] + ".") if "operation" in line else \
                   ("Hey! Here whenever you need me." if line.startswith(("hi", "hello")) else
                    "I can: " + "; ".join(first.get("can_do_now") or []))
            obj = {"text": text}
            return {"obj": obj, "text": "```json\n" + self._j.dumps(obj) + "\n```", "usage": {"prompt_tokens": 300,
                    "completion_tokens": 40}, "latency_s": 0.4, "cost_usd": 0.00005, "finish": "stop"}
        if "brief" in first:
            self.calls.append(("deliberate", first["brief"]))
            obj = self.decisions.pop(0) if self.decisions else {"final": {"read": "quiet", "decision": "HOLD",
                                                                          "hold": {"reason": "nothing to do"}}}
        else:
            ch, text = first.get("channel"), str(first.get("line") or "").lower()
            self.calls.append(("interpret", text))
            who = "hq" if ch in ("side", "command", "group") else "zeus" if ch == "global" else "teammates"
            req = any(w in text for w in ("quad", "car", "vehicle", "ride", "hatchback", "closer", "operation"))
            report = text.startswith("contact") or "we see" in text
            about = next((p for p in ("telos", "kalithea", "athira") if p in text), "")
            if who == "zeus" and "dude" in text:
                who = "teammates"                                    # the 2026-11-16 misreading, for the solo rule
            req = req or "heal" in text
            veh = req and "operation" not in text and "heal" not in text
            obj = {"addressee": who, "act": "request" if req else ("report" if report else "question"),
                   "topic": "other" if req else "enemy_presence", "about": about.title(), "mood": "neutral",
                   "request_kind": "vehicle" if veh else ("other" if req else "none"), "confidence": 0.95}
        text = "```json\n" + self._j.dumps(obj) + "\n```"
        return {"obj": obj, "text": text, "usage": {"prompt_tokens": 500, "completion_tokens": 80},
                "latency_s": 0.5, "cost_usd": 0.0001, "finish": "stop"}


def chat_line(who: str, text: str, channel: str) -> str:
    ch = {"global": "0", "side": "1", "command": "2", "group": "3"}[channel]
    return f"AIZEUS_CHAT {who}|{text}|{ch}|0|1|0"


def licensed(level: int = 3, **kw) -> Live:
    """A Live session whose self-test sections are marked passed (for gate and verb tests that are not about the
    self-test). Waits until the verdict is ISOLATED and the level is reached."""
    L = Live(auto_selftest=False, **kw)
    secs = {1: (), 2: ("A", "B", "C", "D"), 3: ("A", "B", "C", "D", "E")}[level]
    L.run(30, until=lambda: L.h.epoch is not None)            # licences belong to an epoch: set them after it is seen
    for s_ in secs:
        L.h.levels.section_passed(s_, True)
    ok = L.run(120, until=lambda: L.h.levels.current() >= level and L.h.health.mode == "normal"
               and L.h.out.expected_next() is not None)
    assert ok, L.h.levels.describe()
    return L


def act(L: Live, verb: str, purpose: str, lane: str = "admin", timeout: float = 120, **params):
    from gm.desk import intents
    r = L.h.ex.submit(intents.make(verb, purpose, lane, **params))
    if isinstance(r, dict):
        return r
    L.run(timeout, until=lambda: r.state in ("committed", "not_executed", "failed", "void", "cancelled"))
    return r
