"""V018 premise: a short operation idea the admin confirms before anything is built, or an operation file.

The premise is AUTHORED FICTION plus intent. It names the people the players will meet (characters), says which
landmark words are mandatory (the story depends on a real church) and lists objectives with prerequisites.
Physical details (which building, where the LZ is) are only fixed later by site binding.

Operation files (operations/*.json) use the same shape plus "approved": true to skip the confirmation.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PREMISE_SYS = """You design ONE short, fun Arma 3 co-op operation idea for a live game master. Output JSON only.
Keep it small and playable for the given players (solo is fine). Use ONLY towns from TOWNS (prefer close ones - the
first leg from HQ should be short). Use only factions from FACTIONS.
{"title": "...", "type": "rescue|raid|hvt|recon|sabotage|defend|convoy_ambush",
 "area": "<town from TOWNS>", "minutes": 25-45,
 "premise": "2 sentences of backstory (authored fiction - do not name people the players must meet here)",
 "player_goal": "1 sentence: what the players must achieve",
 "tone": "a few words",
 "mandatory": ["ONLY from: church, mosque, school, hospital, factory, warehouse, barn, hangar, lighthouse, fuel station, water tower, radio tower, castle, ruins - and only if the story cannot work without it; usually empty. A shop, bakery, cafe or hideout is an ordinary house dressed for it - never mandatory"],
 "characters": [{"name": "Greek first + last name", "role": "hostage|informant|witness|officer", "where_hint": "short"}],
 "objectives": [{"id": "O1", "intent": "...", "kind": "rescue|clear|reach|intel|extract|destroy", "prereq": [], "optional": false}],
 "insertion": "heli|ground|foot",
 "factions": {"enemy": "<from FACTIONS>", "friendly": "<from FACTIONS>"},
 "beats": [{"purpose": "information|choice|atmosphere|pressure", "idea": "one line, tied to the premise"}]}
Rules: 2-4 objectives; a clue (informant / intel) is a WAY to learn something, not a hard gate - give every critical
clue a fallback. At most 2 characters, unique names. No more than 2 beats. Never mention game mechanics."""

REVISE_SYS = PREMISE_SYS + "\nYou get the previous idea and the admin's change request: return the full revised JSON."
APPROVE_RX = re.compile(r"^\s*(yes|yep|yeah|ye|y|ok|okay|k|go|go ahead|do it|build it|approved?|confirm(ed)?|sounds good|lets go|let's go|"
                        r"perfect|send it|start it|launch|sure)\b[\s!.]*", re.I)
CANCEL_RX = re.compile(r"\b(cancel|abort|scrap|forget|stop|drop)\b.*\b(op|operation|mission|it|that)\b|^\s*(cancel|abort|no|nah|nope)\s*[!.]*$", re.I)
OP_REQUEST_RX = re.compile(r"\b(make|create|build|set up|setup|design|start|give|plan|run|generate|prepare|organi[sz]e|host|do|want|need|asks? for|asking for|request(s|ed|ing)?|can (u|you)"
                           r"( please)? (make|create|build|do|set up|give))\b[^.!?]{0,60}\b(op|ops|operation|mission|missions|scenario|campaign)\b", re.I)
CHANGE_RX = re.compile(r"\b(make it|instead|change|more|less|fewer|add|remove|without|at night|night|different|swap|replace|bigger|smaller|"
                       r"harder|easier|shorter|longer|rather|but (make|use|put|have)|use (a|an|the)|set it|move it|put it|i want|i'd like)\b", re.I)
STATUS_RX = re.compile(r"\b(status|where('s| is| are)|how('s| is)|what('s| is) (happening|going on|the (state|status))|is it (ready|done|built)|"
                       r"ready yet|done yet|still|stuck|progress|update on|check(ing)? on|any news|how long)\b", re.I)
RETRY_RX = re.compile(r"\b(retry|try (it )?again|again please|redo it|one more time|build it anyway)\b", re.I)
TYPES = {"rescue", "raid", "hvt", "recon", "sabotage", "defend", "convoy_ambush"}
KINDS = {"rescue", "clear", "reach", "intel", "extract", "destroy"}


def is_op_request(text: str) -> bool:
    """A NEW operation is asked for. A question about one ('status check on the requested operation') is not."""
    t = str(text or "")
    if STATUS_RX.search(t) and not re.search(r"\b(new|another|different) (op|operation|mission)\b", t, re.I):
        return False
    return bool(OP_REQUEST_RX.search(t))


def clean_premise(p: dict, towns: list[str]) -> tuple[dict, list[str]]:
    """Validate and normalise a premise. -> (premise, problems). Problems are fixable (defaults) unless no area."""
    probs = []
    if not isinstance(p, dict):
        return {}, ["premise is not an object"]
    out = dict(p)
    out["title"] = str(p.get("title") or "Operation").strip()[:60]
    out["type"] = p.get("type") if p.get("type") in TYPES else "raid"
    area = str(p.get("area") or "").strip()
    if towns:
        match = next((t for t in towns if t.lower() == area.lower()), None) or next((t for t in towns if area.lower() in t.lower()), None)
        if not match:
            probs.append(f"area {area!r} is not a known town - using {towns[0]}")
            match = towns[0]
        area = match
    if not area:
        probs.append("no area")
    out["area"] = area
    try:
        out["minutes"] = max(10, min(90, int(p.get("minutes") or 30)))
    except (TypeError, ValueError):
        out["minutes"] = 30
    out["premise"] = str(p.get("premise") or "").strip()[:400]
    out["player_goal"] = str(p.get("player_goal") or "").strip()[:200]
    from .binding import LANDMARKS  # noqa: PLC0415
    mand = [str(m).lower().strip() for m in (p.get("mandatory") or []) if str(m).strip()]
    # V019: only map landmarks can be mandatory ("bakery", "back room" are a story's dressing of an ordinary house -
    # the V018 test failed twice on them)
    out["mandatory"] = [m for m in mand if m in LANDMARKS or m.rstrip("s") in LANDMARKS][:3]
    soft = [m for m in mand if m not in out["mandatory"]]
    if soft:
        probs.append(f"not map landmarks, so they become a dressed ordinary building: {', '.join(soft)}")
        out["flexible_places"] = soft[:4]
    chars, seen = [], set()
    for c in (p.get("characters") or [])[:3]:
        if not isinstance(c, dict) or not str(c.get("name") or "").strip():
            continue
        nm = " ".join(str(c["name"]).split())[:40]
        if nm.lower() in seen:
            probs.append(f"duplicate character name {nm} dropped")
            continue
        seen.add(nm.lower())
        chars.append({"name": nm, "role": str(c.get("role") or "informant").lower(), "where_hint": str(c.get("where_hint") or "")[:80]})
    out["characters"] = chars
    objs = []
    for i, o in enumerate((p.get("objectives") or [])[:5]):
        if not isinstance(o, dict):
            continue
        oid = str(o.get("id") or f"O{i + 1}").upper()[:6]
        kind = o.get("kind") if o.get("kind") in KINDS else "reach"
        objs.append({"id": oid, "intent": str(o.get("intent") or kind)[:160], "kind": kind,
                     "prereq": [str(x).upper() for x in (o.get("prereq") or []) if str(x).strip()],
                     "optional": bool(o.get("optional"))})
    ids = {o["id"] for o in objs}
    for o in objs:
        bad = [x for x in o["prereq"] if x not in ids or x == o["id"]]
        if bad:
            probs.append(f"{o['id']}: unknown prerequisites {bad} removed")
            o["prereq"] = [x for x in o["prereq"] if x not in bad]
    if not objs:
        objs = [{"id": "O1", "intent": out["player_goal"] or "complete the operation", "kind": "reach", "prereq": [], "optional": False}]
        probs.append("no objectives - one default objective added")
    out["objectives"] = objs
    out["insertion"] = p.get("insertion") if p.get("insertion") in ("heli", "ground", "foot") else "ground"
    out["factions"] = p.get("factions") if isinstance(p.get("factions"), dict) else {}
    out["beats"] = [b for b in (p.get("beats") or []) if isinstance(b, dict)][:2]
    return out, probs


def summary(p: dict) -> str:
    chars = ", ".join(f"{c['name']} ({c['role']})" for c in p.get("characters") or [])
    objs = "; ".join(f"{o['id']} {o['intent']}" + (" (optional)" if o.get("optional") else "") for o in p.get("objectives") or [])
    return (f"{p.get('title')}: {p.get('type')} at {p.get('area')}, ~{p.get('minutes')} min. {p.get('premise')} "
            f"Goal: {p.get('player_goal')} Objectives: {objs}." + (f" People: {chars}." if chars else "")
            + f" Insertion: {p.get('insertion')}.")


def load_file(path) -> tuple[dict, bool, list[str]]:
    """operations/<name>.json -> (premise, approved, problems)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return {}, False, [f"cannot read {path}: {e}"]
    return data, bool(data.get("approved")), []


def list_files(folder) -> list[Path]:
    try:
        return sorted(Path(folder).glob("*.json"))
    except Exception:  # noqa: BLE001
        return []
