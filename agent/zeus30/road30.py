"""V030 ROADS: more diversions, about half of them fights, all on the road ahead (that is where travel happens).

* Fights on the road: an enemy checkpoint across the road (go round or fight), an ambush team beside the road (HQ warns
  about half the time: "patrol reports movement by the road ahead"), a stranded car that is bait more often (45 %).
  On foot: a patrol crossing.
* Calm ones: a stranded driver, a herd, a burnt-out wreck.
* Mines, conservatively: at most `mines_per_op` (1) IED per operation, never the first diversion, always signposted
  (a warning sign beside it) AND announced by HQ ("locals report something buried by the road ahead").
* `fight_share` (0.5) decides how many are fights; plan events ("diversion" in the plan) still come first.
"""
from __future__ import annotations

import random

from zeus5.runtime import cprint

FIGHTS_CAR = ["checkpoint_ahead", "ambush_ahead", "stranded_bait"]
CALM_CAR = ["stranded_civilian", "livestock", "wreck_ahead"]
FIGHTS_FOOT = ["patrol_crossing"]
CALM_FOOT = ["stranded_civilian", "livestock"]


def pick(driving: bool, used: list, rng, fight_share=0.5, mines_left=0, n_played=0) -> str:
    fights = FIGHTS_CAR if driving else FIGHTS_FOOT
    calm = CALM_CAR if driving else CALM_FOOT
    if driving and mines_left > 0 and n_played >= 1 and rng() < 0.2:
        return "ied"
    pool = fights if rng() < fight_share else calm
    fresh = [c for c in pool if c not in used[-3:]] or pool
    return random.choice(fresh)


def install(ctx, cfg, v30):
    from zeus25 import travel25  # noqa: PLC0415
    from zeus26 import travel26  # noqa: PLC0415
    c = cfg.get("v030") or {}
    share = float(c.get("fight_share", 0.5))
    mines = int(c.get("mines_per_op", 1))
    for card in ("ambush_ahead", "ied"):                   # V028 took them out; V030 plays them fairly
        if card not in travel25.CAR_CARDS:
            travel25.CAR_CARDS.append(card)
    D = travel26.Diversions26
    if getattr(D.next_card, "_v030", False):
        return
    orig_next = D.next_card

    def next_card(self, v):
        done_ids = {p.get("eid") for p in self.played}
        if any(e.get("id") not in done_ids and not e.get("done") for e in self._plan_diversions()):
            return orig_next(self, v)                      # the plan's own diversions first
        op_mines = sum(1 for p in self.played if p.get("card") == "ied")
        card = pick(bool(v.get("driving")), [p["card"] for p in self.played], self.rng, share, mines - op_mines, len(self.played))
        return card, None

    next_card._v030 = True
    D.next_card = next_card
    orig_play = D.play

    def play(self, card, v):
        if card == "ied":
            s = random.choice(v["driving"] or v["sits"])
            a = self._ahead_road(s.get("player"), 700)
            if not a:
                return False, "no road ahead out of sight", ""
            out = self._run("ied", {"location": list(a["pos"][:2]), "side": "east", "marked": True,
                                    "reason": "V030: one signposted IED on the road ahead"})
            if str(out).startswith(("REFUSED", "FAILED", "INVALID", "NO_")):
                return False, f"no IED ({out[:80]})", ""
            return True, f"a signposted IED on the road ahead at {a['pos']}", \
                "Overlord: locals report something buried by the road ahead. Watch the shoulders."
        if card == "stranded_bait":
            saved = self.rng
            self.rng = lambda: 0.0                         # the stranded car IS bait this time
            try:
                return orig_play(self, "stranded_civilian", v)
            finally:
                self.rng = saved
        ok, text, line = orig_play(self, card, v)
        if ok and card == "ambush_ahead" and not line and self.rng() < 0.5:
            line = "Overlord: patrol reports movement by the road ahead of you. Eyes open."
        if ok and card == "checkpoint_ahead" and not line:
            line = "Overlord: drone shows a checkpoint on your road, about a click ahead. Your call."
        return ok, text, line

    D.play = play
    cprint("system", f"V030 roads: about {int(share * 100)}% of diversions are fights; at most {mines} signposted IED per op")
