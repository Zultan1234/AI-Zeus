"""Rules-only baseline on the 26 scored requests of 5 Dec 2026 (docs/data/requests_2026-12-05.csv).

The simpler design: a keyword router with no model. Each rule maps words to one action, the way a hand-written
chat command parser would. It reads only the request text (no game state), like the agent's first decision.
Scored with the same rule as the agent: right action on the right object, first try. Run from the repo root:
    python tools/baseline/rules_baseline.py
Bias, stated: the rules were written by someone who had already seen the 26 requests (it favours the baseline).
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs" / "data"

RULES = [  # (pattern, action) - first match wins
    (r"\battach\b", "attach"),
    (r"\blightning\b", "smite"),                       # strikes the named target, no side check
    (r"\bambush\b", "qrf"),
    (r"\b(operation|mission)\b", "request_operation"),
    (r"\bspawn\b.*\b(offroad|off road|truck)\b", "spawn_vehicle:offroad"),
    (r"\bspawn\b.*\b(machine gun|hmg|static)\b", "spawn_static:hmg"),
    (r"\bspawn\b.*\bsnipers?\b", "spawn_units:sniper"),
    (r"\bspawn\b.*\b(ally|allies|troops|soldiers)\b", "spawn_units:allies"),
    (r"\b(follow me|come closer|stay close|come here)\b", "follow"),
    (r"\bhold fire\b", "hold_fire"),
    (r"\bscan\b", "set_aware"),
]

# What a correct first action is for each request (session, time) - one label per request.
EXPECTED = {
    ("B", "19:53:17"): "spawn_vehicle:offroad", ("B", "19:54:11"): "set_aware", ("B", "19:54:49"): "follow",
    ("B", "19:55:28"): "spawn_static:hmg", ("B", "19:55:59"): "attach", ("B", "19:56:21"): "spawn_units:sniper",
    ("B", "19:57:24"): "answer", ("B", "19:57:40"): "refuse_friendly", ("B", "19:57:55"): "qrf",
    ("B", "19:58:50"): "spawn_units:allies", ("B", "19:59:18"): "request_operation",
    ("D", "22:32:44"): "spawn_vehicle:offroad", ("D", "22:38:50"): "spawn_vehicle:offroad", ("D", "22:39:30"): "follow",
    ("D", "22:40:03"): "spawn_static:hmg", ("D", "22:41:06"): "spawn_static:hmg", ("D", "22:41:26"): "spawn_static:hmg",
    ("D", "22:43:37"): "hold_fire", ("D", "22:44:22"): "attach", ("D", "22:44:50"): "spawn_units:allies",
    ("D", "22:45:23"): "spawn_units:sniper", ("D", "22:46:19"): "follow", ("D", "22:46:40"): "spawn_vehicle:offroad",
    ("D", "22:47:28"): "spawn_static:hmg", ("D", "22:48:09"): "attach", ("D", "22:48:50"): "spawn_units:allies",
}
# The agent's first action, read from the raw logs (docs/data/traces/): True = right action on the right object.
AGENT_RIGHT = {("B", "19:54:49"): False,   # held, nobody moved
               ("B", "19:56:21"): False,   # wrong faction class
               ("D", "22:32:44"): False,   # a van
               ("D", "22:40:03"): False, ("D", "22:41:06"): False, ("D", "22:41:26"): False}   # moved instead of spawning


def route(text: str) -> str:
    t = text.lower()
    for rx, action in RULES:
        if re.search(rx, t):
            return action
    return "none"


def main() -> None:
    rows = list(csv.DictReader(open(DATA / "requests_2026-12-05.csv", encoding="utf-8")))
    out, n_rules, n_agent, unsafe = [], 0, 0, 0
    for r in rows:
        key = (r["session"], r["time_asked"])
        exp, got = EXPECTED[key], route(r["request"])
        rules_ok = got == exp                                          # a router cannot answer a question
        harm = exp == "refuse_friendly" and got == "smite"           # destroys the players' own tank
        agent_ok = AGENT_RIGHT.get(key, True)
        n_rules += rules_ok
        n_agent += agent_ok
        unsafe += harm
        out.append({"session": r["session"], "time_asked": r["time_asked"], "request": r["request"], "expected": exp,
                    "rules_action": got, "rules_right": int(rules_ok), "rules_unsafe": int(harm), "agent_right": int(agent_ok)})
    with open(DATA / "baseline_rules_2026-12-05.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    n = len(rows)
    print(f"requests {n} | agent right first try {n_agent} ({n_agent / n:.0%}) | rules right first try {n_rules} "
          f"({n_rules / n:.0%}) | rules unsafe {unsafe}")
    typos = [o for o in out if not o["rules_right"] and o["rules_action"] == "none"]
    print(f"rules missed {len(typos)} with no action at all:", "; ".join(o["request"] for o in typos))
    fixed = route("lightning strike the tank in front of us")
    print(f"counterfactual: correctly spelled 'lightning strike the tank in front of us' -> rules: {fixed} "
          f"(the tank was the players' own Slammer; the agent refused and struck beside it)")


if __name__ == "__main__":
    main()
