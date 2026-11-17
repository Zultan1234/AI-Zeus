"""V022: what HQ knows (V021's knowledge boundary, made practical).

HQ's knowledge = the plan's hq_knows + intel released with a source + what players reported on the radio + HQ's own
orders and the operation's verified facts (objectives, characters that exist). A `radio` line (HQ's voice) that states
enemy positions, numbers, directions or movement is refused unless it matches an item of that knowledge; the brain is
told what HQ knows and may release intel with a plausible source instead (budgeted per hour).

The check is deliberately simple (word overlap with knowledge items), and it errs toward letting HQ say less.
"""
from __future__ import annotations

import re
import time

ENEMY = re.compile(r"\b(enem(y|ies)|hostiles?|tangos?|insurgents?|militia|opfor|squad|patrol|fire ?team|sniper|"
                   r"mortar|technical|bmp|btr|tank|apc|ifv|helo|helicopter|hind|convoy|qrf|reinforcements?|ambush|ied|"
                   r"mines?|minefield|gunmen|fighters|guards?|garrison|armou?r|truck|vehicle)\b", re.I)
SPECIFIC = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|dozen|north|south|east|west|"
                      r"north-?east|north-?west|south-?east|south-?west|[nsew]{1,3}|klicks?|meters?|metres?|hundred|"
                      r"moving|closing|approaching|heading|inbound|located|positioned|holed up|dug in|at the|in the|"
                      r"near|behind|inside|on the)\b", re.I)
NEGATED = re.compile(r"\b(no|nothing|not|negative|unknown|unconfirmed|can't confirm|cannot confirm|no reports?)\b", re.I)
STOP = set("the a an and or of to in on at by for with from is are was were be been it its this that there their they "
           "we you your our hq zeus over out copy roger be advised possible reports report reported".split())


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) > 2 and w not in STOP}


class HQKnowledge:
    def __init__(self, clock=time.time, intel_per_hour: int = 4, sources=None):
        self.clock = clock
        self.items: list = []                 # [{t, text, source}]
        self.released: list = []              # times of release_intel
        self.intel_per_hour = int(intel_per_hour)
        self.sources = [str(s) for s in (sources or ["intercepted radio", "locals", "patrol reports", "drone"])]

    def reset(self, start_items=()):
        self.items = []
        for t in start_items:
            self.add(t, "briefing")

    def add(self, text: str, source: str):
        text = str(text or "").strip()
        if text and not any(i["text"] == text for i in self.items):
            self.items.append({"t": self.clock(), "text": text[:300], "source": str(source)[:40]})
            self.items = self.items[-80:]

    def player_report(self, who: str, text: str):
        """A player's radio line to HQ is something HQ now knows (it is their report)."""
        if ENEMY.search(text or ""):
            self.add(f"{who} reported: {text}", "player report")

    def release(self, fact: str, source: str) -> str:
        now = self.clock()
        self.released = [t for t in self.released if now - t < 3600]
        if len(self.released) >= self.intel_per_hour:
            return f"REFUSED: intel budget used ({self.intel_per_hour} an hour). Let the players find it."
        src = str(source or "").strip().lower()
        if not any(src in s.lower() or s.lower() in src for s in self.sources):
            return f"REFUSED: source '{source}' is not allowed in this operation. Allowed: {', '.join(self.sources)}"
        self.released.append(now)
        self.add(fact, source)
        return f"released: HQ now knows '{fact[:120]}' (source: {source}). Say it on the radio in HQ's voice, naming the source."

    def check(self, line: str) -> str:
        """'' if HQ may say it, else the reason (shown to the brain)."""
        line = str(line or "")
        if not ENEMY.search(line) or not SPECIFIC.search(line):
            return ""
        if NEGATED.search(line) and not re.search(r"\d", line):
            return ""
        lw = _words(line)
        for i in self.items:
            iw = _words(i["text"])
            if len(lw & iw) >= max(2, min(4, len(iw) // 3)):
                return ""
        known = "; ".join(f"{i['text'][:90]} [{i['source']}]" for i in self.items[-8:]) or "nothing about the enemy"
        return ("REFUSED: HQ cannot know that (it is not in HQ's knowledge). HQ knows: " + known +
                ". Either say less (HQ can steer, authorise, ask, acknowledge), or call release_intel with a plausible "
                "source first if someone would really have reported it.")

    def view(self) -> str:
        return "\n".join(f"- {i['text'][:160]} [{i['source']}]" for i in self.items[-15:]) or "- nothing yet"
