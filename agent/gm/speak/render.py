"""Rendering (D6 §5): HQ's operational lines come only from hand-written phrasings (standing/personas.json) filled
from one knowledge item. Enemy numbers are always blurred, so no template can say how many men there are."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "eleven": 11, "twelve": 12, "a dozen": 12, "twenty": 20}
_NUM_MEN = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|a dozen)\s+"
                      r"(?:x\s+)?(men|man|guys|soldiers|troops|enemies|enemy|hostiles|infantry|tangos|contacts|of them)\b", re.I)


def blur_count(n: int) -> str:
    if n <= 0:
        return "some movement"
    if n <= 3:
        return "a small group"
    if n <= 8:
        return "a squad-sized group"
    return "a large group"


def blur(text: str) -> str:
    """Any 'N men' in a knowledge item's text becomes a vague size."""
    def sub(m):
        w = m.group(1).lower()
        n = int(w) if w.isdigit() else WORD_NUM.get(w, 5)
        return blur_count(n)
    return _NUM_MEN.sub(sub, text)


def age_words(secs: float) -> str:
    m = int(max(0, secs) // 60)
    if m < 2:
        return "just now"
    if m < 60:
        return f"{m} minutes ago"
    return "over an hour ago"


class Renderer:
    def __init__(self, personas_file: Path | None = None, personas: dict | None = None, seed=None):
        if personas is None:
            try:
                personas = json.loads(Path(personas_file).read_text(encoding="utf-8")) if personas_file else {}
            except (OSError, ValueError):
                personas = {}
        self.p = personas
        self.rng = random.Random(seed)

    def pick(self, voice: str, kind: str) -> str:
        opts = (self.p.get(voice) or {}).get(kind) or []
        return self.rng.choice(opts) if opts else ""

    def hq_answer(self, result: dict, about: str, now: float) -> str:
        kind = result["kind"]
        it = result.get("item")
        t = self.pick("hq", kind) or ("No eyes on {about}. Can't confirm." if kind == "unknown" else "{what} {where}, {age}.")
        fill = {"about": about or "that", "what": "", "where": "", "age": "", "source": ""}
        if it:
            fill.update(what=blur(it["content"]) or "activity", where=(f"near {it['place']}" if it["place"] else ""),
                        age=age_words(now - it["t"]), source=it["source"] or "a report")
        return " ".join(t.format(**fill).split())

    def zeus(self, kind: str, **fill) -> str:
        t = self.pick("zeus", kind)
        if not t:
            return ""
        try:
            out = " ".join(t.format(**fill).split())
        except (KeyError, IndexError):
            return ""
        return out[:1].upper() + out[1:]
