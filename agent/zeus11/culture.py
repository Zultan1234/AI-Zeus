"""V011: the locals fit the map. Altis, Stratis, Malden are Greek / Mediterranean (Orthodox Christian); Takistan-type
maps are Muslim. The V010 playtest had Altis villagers shouting "Ya Allah". The prompt says who the locals are, and
a code guard rewrites phrases that don't belong on this map (same input -> same output, no model call)."""
from __future__ import annotations

import re

NOTES = {
    "christian": ("LOCAL CULTURE: the locals here are GREEK (Mediterranean island, Greek Orthodox Christian). Greek names "
                  "(Yannis, Nikos, Eleni, Maria, Dimitris, Kostas, Sofia), now and then a Greek word: 'Panagia mou!', 'Theé mou', "
                  "'ela', 'endaxi', 'efcharistó', 'parakaló'. NEVER Arabic or Islamic phrases (no Allah, Inshallah, Wallah, Habibi)."),
    "muslim": ("LOCAL CULTURE: the locals here are Muslim (Central Asian / Middle Eastern). Local names, and now and then "
               "'Inshallah', 'Alhamdulillah', 'Ya Allah', 'salaam'."),
    "none": "",
}

# phrase -> Greek replacement (word boundaries, any case)
TO_GREEK = [
    (r"\bya\s+allah\b", "Panagia mou"), (r"\boh?\s+allah\b", "Theé mou"), (r"\ballahu\s+akbar\b", "Theé mou"),
    (r"\bin\s?sh?a'?\s?a?llah\b", "if God wills"), (r"\balhamdulillah\b", "thank God"), (r"\bwallah?i?\b", "I swear"),
    (r"\bhabibi\b", "filé mou"), (r"\bsalaam(?:\s+alaikum)?\b", "yassou"), (r"\bas-?salamu\s+alaykum\b", "yassou"),
    (r"\ballah\b", "God"), (r"\bmashallah\b", "bravo"), (r"\bbismillah\b", "with God's help"),
]


def culture_of(cfg: dict, world: str) -> str:
    cmap = {k.lower(): v for k, v in (cfg.get("map_culture") or {}).items()}
    return cmap.get(str(world or "").lower(), cmap.get("default", "none"))


def note(cfg: dict, world: str) -> str:
    return NOTES.get(culture_of(cfg, world), "")


def fix_line(text: str, culture: str) -> str:
    """Rewrites phrases that do not belong to this map's culture."""
    if culture != "christian" or not text:
        return text
    out = str(text)
    for rx, rep in TO_GREEK:
        out = re.sub(rx, rep, out, flags=re.I)
    return out
