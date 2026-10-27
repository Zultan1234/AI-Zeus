"""Pacing governor: hard limits in code so Zeus cannot overdo it.

- At most N tasks running at once (new ones are refused with the reason).
- At most N "force" actions (spawning/moving forces, artillery...) per rolling window from the
  Director's own initiative. Work that belongs to an accepted task or to the approved mission
  plan is not counted twice - it was admitted when the task / plan was accepted.
- Hints (top-right box) at most one per player every hint_min_gap_s, except game-master
  answers to a player's own action.
- AI unit ceiling (the mission also enforces its own budget).
"""
from __future__ import annotations

import threading
import time

FORCE_TOOLS = {"place_units", "zeus_action", "transport", "send_support", "use_skill", "tactical_action", "encounter",
               "garrison_building", "hostage_situation",
               "spawn_units", "spawn_vehicle",
               # V010 skills that add forces
               "convoy", "road_ambush", "ied", "minefield", "mortar_team", "sniper_team", "qrf", "vehicle_patrol", "hvt",
               "downed_aircraft", "defend_position"}
FRIENDLY_SIDES = ("west", "independent")


def is_friendly_spawn(tool, args):
    """V007: new friendly forces (the V006 playtest kept adding friendlies after one QRF)."""
    return tool == "send_support" or (tool in ("place_units", "spawn_units", "garrison_building") and args.get("side") in FRIENDLY_SIDES)


class Governor:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._force: list = []
        self._hints: dict = {}
        self._friendly: list = []
        self._encounters: list = []

    @property
    def g(self):
        return self.cfg.get("governor", {})

    def enabled(self):
        return self.cfg.get("features", {}).get("governor", True)

    def check(self, tool: str, args: dict, agent: str, board=None, world=None) -> str | None:
        if not self.enabled():
            return None
        now = time.time()
        exempt = agent.startswith(("officer:", "designer"))
        with self._lock:
            if tool == "assign_task" and board is not None:
                n = board.active_count()
                if n >= int(self.g.get("max_active_tasks", 3)):
                    return (f"REFUSED by governor: {n} tasks already running (max {self.g.get('max_active_tasks', 3)}). "
                            f"Finish or cancel one first, or tell the players to stand by.")
            if is_friendly_spawn(tool, args) and not agent.startswith(("designer", "shortcut")):     # V010: per-player limits
                win = float(self.g.get("friendly_window_s", 600))
                self._friendly = [t for t in self._friendly if now - t < win]
                if len(self._friendly) >= int(self.g.get("friendly_per_window", 2)):
                    return (f"REFUSED by governor: {len(self._friendly)} friendly elements already sent in the last "
                            f"{int(win / 60)} min. Use what is already there (nearby_help / move_group) - less is more.")
            if tool == "encounter" and not agent.startswith("designer"):
                gap = float(self.g.get("encounter_min_gap_s", 480))
                last = self._encounters[-1] if self._encounters else 0
                if now - last < gap:
                    return f"REFUSED by governor: an encounter was placed {int(now - last)} s ago (min gap {int(gap)} s)."
            if tool in FORCE_TOOLS and not exempt and (agent == "director" or agent.startswith("consult")):
                win = float(self.g.get("window_s", 300))
                self._force = [t for t in self._force if now - t < win]
                if len(self._force) >= int(self.g.get("force_actions_per_window", 5)):
                    return (f"REFUSED by governor: {len(self._force)} force actions in the last {int(win / 60)} min. "
                            f"Let the players play - wait for them to act or for an event.")
            if tool in FORCE_TOOLS and world is not None:
                st = getattr(world, "state", {}) or {}
                owned = st.get("hostilesAlive", 0)
                if owned and owned >= int(self.g.get("max_ai_units", 70)):
                    return f"REFUSED by governor: {owned} hostile AI alive (ceiling {self.g.get('max_ai_units', 70)})."
            if tool == "gm_say" and (args.get("display") or "hint") == "hint" and agent in ("director", "chat:ambient"):
                who = args.get("player") or "*"
                gap = float(self.g.get("hint_min_gap_s", 40))
                if now - self._hints.get(who, 0) < gap:
                    return f"REFUSED by governor: a hint was shown {int(now - self._hints[who])} s ago - don't spam the hint box."
        return None

    def record(self, tool: str, args: dict, agent: str):
        now = time.time()
        with self._lock:
            if tool in FORCE_TOOLS and (agent == "director" or agent.startswith("consult")):
                self._force.append(now)
            if is_friendly_spawn(tool, args) and not agent.startswith(("designer", "shortcut")):
                self._friendly.append(now)
            if tool == "encounter":
                self._encounters.append(now)
            if tool == "gm_say" and (args.get("display") or "hint") == "hint":
                self._hints[args.get("player") or "*"] = now
