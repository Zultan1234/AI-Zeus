"""V013 commander: cover first.

V012: "nothing coordinated about that defence, they literally just stood out in the open" - P6 got "bound" and walked
onto an open road; amsid killed all 8 in 30 s. Now:
  * a group in contact at range that doesn't get the clever play TAKES COVER (behind trees / rocks / walls facing the
    threat) and suppresses from there, instead of standing in a plain fight
  * "bound" moves from cover to cover (the mission picks a cover point for each man); it needs 4+ men
  * a group that already took cover may later flank / bound when it is still in contact
  * defenders dig in by themselves before the players arrive (aizeus13.sqf, no model, no commander)
"""
from __future__ import annotations

import random

from zeus12 import commander as c12
from zeus12.commander import Commander, choose

c12.ATTACK_PLAYS = c12.ATTACK_PLAYS | {"bound"}


def choose13(g: dict, sits: dict, rnd=random.random, difficulty=0.6, attacking=0, max_attacking=2, recovering=False) -> tuple:
    play = g.get("play") or ""
    g2 = dict(g, play="hold") if play == "take_cover" else g
    p, target, why = choose(g2, sits, rnd=rnd, difficulty=difficulty, attacking=attacking, max_attacking=max_attacking, recovering=recovering)
    alive = int(g.get("alive") or 0)
    if p == "bound" and alive < 4:
        p, why = "take_cover", "too few to bound - into cover"
    if p is None and play != "take_cover" and not g.get("inVehicle") and not g.get("static") and not g.get("garrison") and alive >= 1:
        knows, ago, dist = bool(g.get("knows")), g.get("seenAgo"), int(g.get("dist") or 9999)
        if knows and ago is not None and int(ago) <= 30 and dist <= 700 and why in ("plain fight", "enough groups attacking", "in contact at range",
                                                                                    "players recovering"):
            return "take_cover", "", "in contact - into cover, suppress from there"
    if p is None and play == "take_cover":
        return None, None, "in cover"
    return p, target, why


class Commander13(Commander):
    def step(self):
        orig = c12.choose
        c12.choose = choose13
        try:
            return super().step()
        finally:
            c12.choose = orig
