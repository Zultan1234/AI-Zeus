"""V018 site binding: physical claims follow the ground, not the other way round.

V016: the plan said "the old church mid-town", the objective went onto houses at 161172, the real church was 250 m away;
"a nervous baker" and "Marek" were in the brief and never existed. Here:
  * landmark words in the plan (church, mosque, school, factory, water tower...) are looked up in the REAL map around
    the element (AIZ18_fnc_landmarks). Found -> the element is moved onto it (bound to its id + position).
    Not found -> mandatory requirement: the plan is rejected with the reason; flexible: the word is dropped and the
    briefing describes what is really there.
  * named people: a person the players are told to meet / find / free / ask must resolve to a planned or live
    character. Unbound -> an informant element is added for them, or the line is removed from the briefing.
Pure functions here; the controller calls them and asks the mission.
"""
from __future__ import annotations

import math
import re

LANDMARKS = {
    "church": ("church", "chapel"), "chapel": ("church", "chapel"), "cathedral": ("church",), "monastery": ("church",),
    "mosque": ("mosque",), "minaret": ("mosque",),
    "school": ("school",), "hospital": ("hospital",), "clinic": ("hospital",),
    "factory": ("factory", "warehouse"), "warehouse": ("warehouse", "factory"), "mill": ("factory",),
    "barn": ("barn",), "hangar": ("hangar",), "lighthouse": ("lighthouse",),
    "gas station": ("fuel",), "fuel station": ("fuel",), "petrol station": ("fuel",),
    "water tower": ("watertower",), "radio tower": ("transmitter",), "antenna": ("transmitter",), "transmitter": ("transmitter",),
    "castle": ("castle",), "fortress": ("castle",), "ruins": ("ruin",), "stadium": ("stadium",), "bunker": ("bunker",),
}
LANDMARK_RX = re.compile(r"\b(" + "|".join(sorted((re.escape(k) for k in LANDMARKS), key=len, reverse=True)) + r")s?\b", re.I)
KIND_WORD = {"church": "church", "chapel": "chapel", "mosque": "mosque", "school": "school", "hospital": "hospital",
             "factory": "factory", "warehouse": "warehouse", "barn": "barn", "hangar": "hangar", "lighthouse": "lighthouse",
             "fuel": "fuel station", "watertower": "water tower", "transmitter": "radio mast", "castle": "castle", "ruin": "ruins",
             "stadium": "stadium", "bunker": "bunker", "house": "house"}
MEET_RX = re.compile(r"\b(meet|find|talk to|speak (to|with)|ask|contact|locate|rescue|free|extract|escort|interrogate|question|"
                     r"pick up|protect|bring)\b", re.I)
NAME_RX = re.compile(r"\b([A-Z][a-z]{2,}(?:\s[A-Z][a-z]{2,})?)\b")
NOT_NAMES = {"The", "This", "That", "They", "There", "Their", "Then", "When", "While", "After", "Before", "Once", "Your", "You", "His", "Her",
             "Operation", "Objective", "Phase", "Zero", "Actual", "Overlord", "Command", "Hawk", "Kestrel", "North", "South", "East",
             "West", "CSAT", "NATO", "AAF", "FIA", "RHS", "Russian", "Russians", "American", "Americans", "Greek", "Greeks", "Altis",
             "Stratis", "Malden", "Tanoa", "Livonia", "Takistan", "Chernarus", "Get", "Take", "Move", "Clear", "Find", "Free", "Meet",
             "Rescue", "Extract", "Bring", "Talk", "Ask", "Watch", "Expect", "Intel", "Mission", "Team", "Squad", "Captain", "General",
             "Colonel", "Major", "Sergeant", "Lieutenant", "Doctor", "Father", "Mister", "Mrs", "Miss", "Day", "Night", "Monday",
             "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "God", "Lord", "Panagia", "Old", "New", "Big", "Little",
             "Black", "White", "Red", "Blue", "Green", "Use", "Stay", "Keep", "Hold", "Head", "Drive", "Fly", "Land", "Kill", "Destroy",
             "Recover", "Search", "Secure", "Defend", "Protect", "Escort", "Locate", "Investigate", "Interrogate", "Question", "Contact",
             "Pick", "Help", "Save", "Grab", "Collect", "Deliver", "Reach", "Infil", "Exfil", "Insert", "Extraction", "Briefing", "Good",
             "Luck", "Out", "And", "But", "Our", "Its", "With", "From", "Into", "Near", "Behind", "Inside", "Outside", "Along", "Across"}


def landmark_words(text: str) -> list[str]:
    out = []
    for m in LANDMARK_RX.finditer(str(text or "")):
        w = m.group(1).lower()
        if w not in out:
            out.append(w)
    return out


def kinds_for(word: str) -> tuple:
    return LANDMARKS.get(str(word).lower().rstrip("s"), LANDMARKS.get(str(word).lower(), ()))


def nearest_landmark(found: list, kinds: tuple, pos, max_m: float = 900):
    """found: [[kind, [x,y], class, size, id]] from AIZ18_fnc_landmarks -> the closest of those kinds, or None."""
    best = None
    for f in found or []:
        if not f or f[0] not in kinds:
            continue
        d = math.dist(pos[:2], f[1][:2])
        if d <= max_m and (best is None or d < best[0]):
            best = (d, f)
    return best[1] if best else None


def element_text(e: dict) -> str:
    return " ".join(str(e.get(k) or "") for k in ("name", "description", "building", "building_type", "want", "intent", "what", "text", "at"))


def strip_landmark(text: str, word: str, replacement: str) -> str:
    """'the old church' -> 'a two-storey house' (keeps the sentence readable)."""
    rx = re.compile(r"\b(the |an? )?((old|small|big|white|abandoned|ruined|local|village|main)\s)?" + re.escape(word) + r"s?\b", re.I)
    return rx.sub(replacement, str(text))


def story_people(text: str, known_names: set, place_names: set) -> list[tuple[str, bool]]:
    """Proper names in a briefing -> [(name, meetable)]. A name next to meet / find / free... is something the players
    will look for; other names are background fiction."""
    out = []
    s = str(text or "")
    low_known = {n.lower() for n in known_names}
    low_places = {p.lower() for p in place_names}
    for m in NAME_RX.finditer(s):
        name = m.group(1)
        first = name.split()[0]
        if first in NOT_NAMES or name in NOT_NAMES or name.lower() in low_places or first.lower() in low_places:
            continue
        # sentence starts are capitalised anyway: only count them when the word appears capitalised elsewhere too
        start = m.start() == 0 or s[max(0, m.start() - 2):m.start()].strip() in (".", "!", "?", ":")
        if start and len(re.findall(r"\b" + re.escape(first) + r"\b", s)) < 2:
            continue
        if any(n == name for n, _ in out):
            continue
        window = s[max(0, m.start() - 60): m.end() + 60]
        meet = bool(MEET_RX.search(window))
        out.append((name, meet and name.lower() not in low_known and first.lower() not in low_known))
    return out


def unbound_meetable(text: str, known_names: set, place_names: set) -> list[str]:
    return [n for n, meet in story_people(text, known_names, place_names) if meet]


def drop_sentences_with(text: str, names: list[str]) -> str:
    if not names:
        return text
    parts = re.split(r"(?<=[.!?])\s+", str(text))
    keep = [p for p in parts if not any(re.search(r"\b" + re.escape(n) + r"\b", p) for n in names)]
    return " ".join(keep).strip()


def describe_found(f) -> str:
    if not f:
        return "the target building"
    return f"the {KIND_WORD.get(f[0], f[0])}"
