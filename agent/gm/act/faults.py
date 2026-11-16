"""Fault switches (D9 WP2): one-shot faults on the agent's side, for tests and the self-test (B11).
The simulator has its own switches for faults on the mission's side (gm.sim.mission_sim.MissionSim.faults)."""
from __future__ import annotations


class Faults:
    NAMES = ("drop_next_reply",)

    def __init__(self, rec=None):
        self.armed: dict = {}
        self.rec = rec

    def arm(self, name: str):
        if name not in self.NAMES:
            raise ValueError(f"unknown fault {name!r}")
        self.armed[name] = True
        if self.rec is not None:
            self.rec.write("fault", what=f"armed {name}")

    def take(self, name: str) -> bool:
        return bool(self.armed.pop(name, False))
