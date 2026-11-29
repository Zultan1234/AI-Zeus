"""V030 THE STORY CHANGES FROM RUN TO RUN (owner: "avoid having any op specific details built into the agent").

Why every operation was the same courier-van story: operation.json's secret notes (zeus_only: "a coastal fishing town
with docks ... the van off the coast road ... Kostas, a nervous fisherman") and its player line ("mahdi, solo rifleman")
were fed into EVERY new operation, and the V028 prompts carried a worked example from one operation.

* An operation asked for in chat / the dashboard starts from a CLEAN story: the old zeus_only notes are not reused
  (operation.json is backed up once to operation_owner_backup.json), the players line says how many it is for, and the
  difficulty comes from the request. `/op plan` from the console still uses operation.json as you wrote it.
* The premise model gets the last `recent_ops` operations (title, type, town, people) and must do something different:
  another type of job, another town where possible, new people. A character name used before is replaced.
* Prompt examples are schematic, not taken from any operation.
* Small guards: Zeus doesn't put more arsenal boxes next to the ACE Arsenal at HQ; nobody makes a second commander.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from zeus5.runtime import cprint

VARIETY_RULE = """
V030 VARIETY (the owner's rule): RECENT_OPERATIONS lists what was played lately. Make this one DIFFERENT: another type of
job (rescue, capture a wanted man, destroy a cache or a vehicle, recover intel, sabotage, ambush a convoy), another town if
the TOWNS allow, a new situation and NEW people (never reuse a name from RECENT_OPERATIONS). The request and the story
notes, when given, decide; everything else is yours to invent - fresh each time.
Characters may include ONE "false_guide": a local who works for the enemy and offers to show the way - only if it fits the
story."""
EXAMPLE_OLD = ('Example objective: {"id": "O1", "intent": "Search the wrecked courier van", "kind": "intel", "town": "Telos", "lead": true,\n'
               ' "clue": "the driver\'s notes name the militia\'s house", "prereq": []}')
EXAMPLE_NEW = ('Example objective (schematic - invent your own): {"id": "O1", "intent": "<what the players do>", "kind": "intel", '
               '"town": "<a town from TOWNS>", "lead": true,\n "clue": "<one sentence it reveals>", "prereq": []}')


def _row(prem) -> dict:
    return {"title": prem.get("title"), "type": prem.get("type"), "area": prem.get("area"),
            "people": [c.get("name") for c in prem.get("characters") or [] if isinstance(c, dict)],
            "goal": str(prem.get("player_goal") or "")[:120]}


def recent_ops(ctl, n=6, root=None) -> list:
    """The last operations: this version's store, then the plan files of every agent version (newest first)."""
    out, seen = [], set()
    try:
        for op in ctl.store.ops(n + 2):
            prem = ((op.get("contract") or {}).get("premise") or {})
            if prem.get("title") and prem["title"] not in seen:
                seen.add(prem["title"])
                out.append(_row(prem))
    except Exception:                                      # noqa: BLE001
        pass
    base = Path(root or Path(__file__).resolve().parents[2])
    try:
        files = sorted(base.glob("Agent_V*/operations/*.plan.json"), key=lambda f: f.stat().st_mtime, reverse=True)[: n * 2]
    except Exception:                                      # noqa: BLE001
        files = []
    for f in files:
        if len(out) >= n:
            break
        try:
            prem = (json.loads(f.read_text(encoding="utf-8")).get("premise") or {})
        except Exception:                                  # noqa: BLE001
            continue
        if prem.get("title") and prem["title"] not in seen:
            seen.add(prem["title"])
            out.append(_row(prem))
    return out[:n]


def install(ctx, cfg, ctl, v30):
    from zeus18 import premise as P  # noqa: PLC0415
    from zeus22 import planner  # noqa: PLC0415
    from zeus29 import fixes29  # noqa: PLC0415
    from zeus30 import budget30  # noqa: PLC0415
    c = cfg.get("v030") or {}
    nrec = int(c.get("recent_ops", 6))
    # ---- prompts: no example taken from an operation; variety
    P.PREMISE_SYS = re.sub(r"Example objective: \{.*?\"prereq\": \[\]\}", lambda m: EXAMPLE_NEW, P.PREMISE_SYS, flags=re.S)
    _ = EXAMPLE_OLD
    P.PREMISE_SYS = re.sub(r"\"role\": \"hostage\|informant\|witness\|officer\"", '"role": "hostage|informant|witness|officer|false_guide"', P.PREMISE_SYS)
    if VARIETY_RULE not in P.PREMISE_SYS:
        P.PREMISE_SYS += VARIETY_RULE
    P.REVISE_SYS = P.PREMISE_SYS + "\nYou get the previous idea and the admin's change request: return the full revised JSON."
    _neutral_examples(P)
    planner.EVENTS_SYS = planner.EVENTS_SYS.replace("(one van, one informant, one case)", "(the story's vehicle, informant and item - once each)")
    # ---- the premise call sees what was played lately
    if not getattr(ctl._premise_call, "_v030", False):
        orig_call = ctl._premise_call

        def premise_call(sysmsg, payload):
            p = dict(payload or {})
            rec = recent_ops(ctl, nrec)
            if rec:
                p["RECENT_OPERATIONS"] = rec
            if VARIETY_RULE not in sysmsg:
                sysmsg = sysmsg + VARIETY_RULE
            return orig_call(sysmsg, p)

        premise_call._v030 = True
        ctl._premise_call = premise_call
    # ---- names used before are not reused
    orig_clean = P.clean_premise
    if not getattr(orig_clean, "_v030", False):
        def clean_premise(p, towns):
            out, probs = orig_clean(p, towns)
            try:
                used = [n for r in recent_ops(ctl, nrec) for n in r.get("people") or [] if n]
                if used:
                    ch = fixes29.rename_in_premise(out, used + fixes29.player_names(ctx, cfg))
                    for old, new in ch:
                        cprint("op", f"V030: '{old}' was in a recent operation - this story's character is '{new}'")
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V030 names: {e}")
            return out, probs

        clean_premise._v030 = True
        P.clean_premise = clean_premise
    # ---- a requested operation starts from a clean story
    if c.get("fresh_story", True) and not getattr(ctl.request, "_v030", False):
        orig_req = ctl.request

        def request(text, who, channel="", source="chat", area="", premise=None, approved=False):
            if premise is None and source in ("chat", "consult"):
                try:
                    fresh_opfile(ctx, cfg, text, who)
                except Exception as e:                     # noqa: BLE001
                    cprint("warn", f"V030 fresh story: {e}")
            return orig_req(text, who, channel, source, area, premise, approved)

        request._v030 = True
        ctl.request = request
    _guards(ctx, cfg, ctl, v30)
    _ = budget30


def _neutral_examples(P):
    """Examples in the V029 rules named a real town of one operation: use placeholders instead."""
    from zeus29 import app29, design29, fixes29  # noqa: PLC0415

    def neutral(t):
        return re.sub(r"\bKalithea\b", "<town>", re.sub(r"\bKostas Vlachos\b", "<a local>", t))
    app29.V029_RULES = neutral(app29.V029_RULES)
    old_rule = design29.PREMISE_RULE
    design29.PREMISE_RULE = neutral(old_rule)
    for k in ("PREMISE_SYS", "REVISE_SYS"):
        setattr(P, k, getattr(P, k).replace(old_rule, design29.PREMISE_RULE))
    if "Kostas" in fixes29.FIRST:
        fixes29.FIRST.remove("Kostas")


def fresh_opfile(ctx, cfg, text, who):
    from zeus30 import budget30  # noqa: PLC0415
    v = ctx.get("v022") or {}
    op = v.get("opfile")
    if op is None:
        return
    path = Path(op.path)
    bak = path.with_name("operation_owner_backup.json")
    if not bak.exists() and path.exists():
        shutil.copyfile(path, bak)
    c = cfg.get("v030") or {}
    st = ctx.get("state")
    live = [p.get("name") for p in (st.players() if st is not None else []) if p.get("name")]
    n = budget30.requested_players(text) or max(len(live), int(c.get("players_default", 4)))
    op.data["zeus_only"] = ""
    op.data["players"] = f"{n} players ({', '.join(live) or 'joining'}) - plan the operation for a group of {n}"
    op.data["difficulty"] = budget30.requested_difficulty(text, str(c.get("difficulty", "normal")))
    op.save()
    cprint("op", f"V030: a fresh story for this request ({n} players, {op.data['difficulty']}); the old story notes are kept in {bak.name}")


ARSENAL_RX = re.compile(r"\b(arsenal|supply ?crate|ammo ?box|kit box)\b", re.I)
COMMANDER_RX = re.compile(r"\b(commander|briefing|brief|officer|staff|general|major|colonel)\b", re.I)


def _guards(ctx, cfg, ctl, v30):
    tools = ctx["tools"]
    if getattr(tools, "_v030_guards", False):
        return
    inner = tools.run

    def run(name, args, agent_name="director"):
        a = args if isinstance(args, dict) else {}
        v29 = ctx.get("v029") or {}
        ace = v29.get("ace") or {}
        if ace.get("arsenal") and (name == "arsenal_box" or (name == "spawn_vehicle" and ARSENAL_RX.search(
                f"{a.get('what', '')} {a.get('description', '')}"))) and agent_name not in ("controller18", "operator", "console"):
            return (f"REFUSED: an ACE Arsenal box already stands at HQ {ace['arsenal']} ('Arsenal' on the map) - point the player to it "
                    f"instead of making another.")
        cmd = v29.get("commander")
        if cmd is not None and cmd.enabled and name in ("garrison_building", "place_units", "spawn_units") and agent_name not in ("controller18",) \
                and str(a.get("side") or "").lower() in ("west", "blufor", "friendly") and COMMANDER_RX.search(
                    f"{a.get('what', '')} {a.get('description', '')} {a.get('reason', '')}"):
            return ("REFUSED: the commander who briefs the players is placed by code when the operation is ready "
                    f"({cmd.name}, in the barracks at HQ) - don't make another one.")
        return inner(name, args, agent_name)

    tools.run, tools._v030_guards = run, True


_ = (json, time)
