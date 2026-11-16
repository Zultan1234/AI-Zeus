"""Post-check (D6 §5; V020's ClaimGuard / TruthGate patterns as data). Every line is checked after rendering; a
line that fails is dropped and the verdict is journaled. HQ may not count men, claim absence, or promise support
that no action backs; Zeus banter may carry no operational claim at all."""
from __future__ import annotations

import re

from gm.speak.render import _NUM_MEN

ABSENCE = re.compile(r"\b(all clear|area (is )?clear|you'?re clear|no (enemy|enemies|hostiles|contacts?)( there| in| at)?|nothing there|"
                     r"empty|abandoned|no one there|nobody there)\b", re.I)
PROMISE = re.compile(r"\b(inbound|on (the|its|their) way|en ?route|sending (you|a|an|some)|support is coming|help is coming|"
                     r"reinforcements|air support|we'?ll send|will arrive)\b", re.I)
OPERATIONAL = re.compile(r"\b(enemy|enemies|hostile|hostiles|patrol|squad|contact|ambush|mines?|ied|convoy|garrison|"
                         r"\d+\s*m\b|north|south|east|west|grid)\b", re.I)
ENEMY_WHERE = re.compile(r"\b(enem(y|ies)|hostiles?|patrols?|squad|garrison|contacts?|russians?|opfor|csat)\b.{0,60}"
                         r"\b(\d+\s*m\b|\d+\s*metres|\d+\s*meters|north|south|east|west|grid|\d+\s*km)\b", re.I)
META = re.compile(r"\b(build|spawn(ed|ing)?|script|the ai|the model|operation (is )?ready|re-?planning|queue)\b", re.I)


def check(voice: str, text: str, kind: str = "", backed_promise: bool = False) -> tuple:
    """-> (ok, why)."""
    if not text or not text.strip():
        return False, "empty line"
    if len(text) > 400:
        return False, "longer than 400 characters"
    if _NUM_MEN.search(text):
        return False, "counts men"
    if voice == "hq":
        if ABSENCE.search(text) and kind != "unknown":
            return False, "claims absence"
        if PROMISE.search(text) and not backed_promise:
            return False, "promises support no action backs"
        if META.search(text):
            return False, "talks about mechanics in character"
    if voice == "zeus" and kind == "banter" and OPERATIONAL.search(text):
        return False, "banter carries an operational claim"
    if voice == "zeus" and kind == "word" and ENEMY_WHERE.search(text):
        return False, "Zeus's own words place the enemy"
    return True, ""
