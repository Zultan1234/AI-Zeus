"""V030 ENEMY NUMBERS FOR THE GROUP (owner, 2026-11-29: "a regular group can clear this easily").

The budget comes from the number of players the operation is FOR: "for 4 people" in the request wins; otherwise the
players in the game, at least `v030.players_default` (4). Difficulty normal | hard ("hard"/"harder" in the request, or
`v030.difficulty`; hard is about 1.4x). For 4 players, normal:
    each lead     a fireteam (4) + at the action lead 2 more on patrol
    the building  13 over its floors + a fireteam patrol outside, 2 hostage guards
    the hunt      the first decoy has a fireteam
    QRF           10 (two trucks) when the fight at the building starts
    on the way    a checkpoint with 4 men on the road home
About 40-45 over the operation, never more than about 20 alive at once (the QRF comes after the building's fight starts).
"""
from __future__ import annotations

import re

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "solo": 1, "a couple of": 2, "pair of": 2}
PLAYERS_RX = re.compile(r"\b(?:for|with|we are|we're|there are|there'll be|group of|squad of|team of)?\s*(\d{1,2}|one|two|three|four|five|six|"
                        r"seven|eight|nine|ten)\s*(?:people|peoeple|ppl|players?|guys|men|of us|pax|man team|player)\b", re.I)
HARD_RX = re.compile(r"\b(hard|harder|tough|tougher|difficult|more enemies|lots of enemies|heavy)\b", re.I)
EASY_RX = re.compile(r"\b(easy|easier|light|fewer enemies|less enemies|chill)\b", re.I)


def requested_players(text: str) -> int:
    m = PLAYERS_RX.search(str(text or ""))
    if not m:
        return 0
    w = m.group(1).lower()
    n = int(w) if w.isdigit() else WORDS.get(w, 0)
    return n if 1 <= n <= 16 else 0


def requested_difficulty(text: str, default="normal") -> str:
    t = str(text or "")
    if HARD_RX.search(t):
        return "hard"
    if EASY_RX.search(t):
        return "easy"
    return default


def budget30(players: int, difficulty: str = "normal") -> dict:
    n = max(1, int(players or 1))
    k = {"easy": 0.7, "hard": 1.4}.get(str(difficulty), 1.0)
    final = int(round(min(18, 5 + 2 * n) * k))
    return {"lead_guards": "sentries" if n * k < 2 else "fireteam", "lead_guard_n": 2 if n * k < 2 else 4,
            "lead_extra": n * k >= 3, "final_count": max(4, final), "hostage_guards": 1 if n == 1 else 2,
            "final_patrol": n * k >= 2, "patrol_comp": "fireteam" if n * k >= 4 else "sentries", "meet_watchers": n * k >= 3,
            "decoy_comp": "fireteam" if n * k >= 3 else "sentries",
            "qrf": int(round(min(16, 2 + 2 * n) * k)), "wave_home": int(round(min(8, 2 + n) * k)),
            "players": n, "difficulty": difficulty}


def apply_budget(plan: dict, b: dict):
    """After the V028 layout: a patrol at the action lead, a bigger patrol at the final site (the layout only knows
    'sentries' for those)."""
    for ph in plan.get("phases") or []:
        extra = []
        for e in ph.get("elements") or []:
            if e.get("type") != "force":
                continue
            desc = str(e.get("description") or "")
            if desc.startswith("patrol around") and b.get("patrol_comp"):
                e["composition"] = b["patrol_comp"]
            if desc.startswith("guards at") and b.get("lead_extra") and not e.get("_v030"):
                extra.append({"type": "force", "side": "east", "composition": "sentries", "pos": list(e["pos"][:2]), "posture": "patrol",
                              "radius": 120, "description": f"a patrol around {desc[10:]}", "_for": e.get("_for"), "_v030": True})
        ph["elements"] = (ph.get("elements") or []) + extra
    plan["budget"] = dict(plan.get("budget") or {}, **b)


def install(ctx, cfg, ctl, v30):
    """The layout's budget and the players it plans for come from the request."""
    from zeus28 import layout28, ops28  # noqa: PLC0415
    c = cfg.get("v030") or {}
    if getattr(layout28.budget, "_v030", False):
        return
    Base = ops28.LiveEnv
    if not isinstance(Base, type) or getattr(Base, "_v030", False):
        Base = None

    class LiveEnv30(Base or object):
        _v030 = True

        def __init__(self, ctx_, ctl_, prem, c28):
            super().__init__(ctx_, ctl_, prem, c28)
            text = request_text(ctx_, ctl_, prem)
            n = requested_players(text)
            self.players = max(self.players, n or int(c.get("players_default", 4)))
            self.difficulty = requested_difficulty(text, str(c.get("difficulty", "normal")))
            v30["plan_for"] = {"players": self.players, "difficulty": self.difficulty, "asked": n}

    if Base is not None:
        ops28.LiveEnv = LiveEnv30
    orig_budget = layout28.budget

    def budget(players):
        d = (v30.get("plan_for") or {}).get("difficulty") or str(c.get("difficulty", "normal"))
        return budget30(players, d)

    budget._orig, budget._v030 = orig_budget, True
    layout28.budget = budget


def request_text(ctx, ctl, prem) -> str:
    out = [str((prem or {}).get("_request") or "")]
    try:
        cur = ctl.store.current_op()
        out.append(str(((cur or {}).get("contract") or {}).get("request") or ""))
    except Exception:                                      # noqa: BLE001
        pass
    op = (ctx.get("v022") or {}).get("opfile")
    if op is not None:
        out += [str(op.data.get("briefing") or ""), str(op.data.get("players") or "")]
    return " | ".join(x for x in out if x)
