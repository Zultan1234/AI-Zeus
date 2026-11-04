"""V013 TRUTH: what may be said to the players.

1. TruthGate13 (V012 gate, fixed):
   * negated lines are not claims: "Nothing hostile is inbound on you" / "no enemies near you" (V012 refused them)
   * "X is down" is checked against PEOPLE / VEHICLES only - never against a composition, an objective or a site
     (V012 refused "the camp crew's down" four times because the camp OBJECT C14 counted as "alive")
2. PromiseGuard (new): HQ / Zeus / the Director may only describe things that EXIST. "Two captives are held at the
   camp" with no captive in the game is refused with what to do instead (create it first, or don't say it).
   V012: "two captives" (none), "flank team + mortar pit wake up" (refused / never made), "the captives are real".
   Negated or conditional sentences ("if there are captives...", "no sign of a mortar") are fine.
"""
from __future__ import annotations

import re

from zeus12.eyes import AIR_WORDS, BRUSH, DEAD_CLAIM, ENEMY_CLAIM, LANDED_CLAIM, TruthGate

NEG = re.compile(r"\b(no|not|nothing|none|nobody|no-one|no one|never|without|negative|clear of|isn'?t|aren'?t|wasn'?t|weren'?t|"
                 r"don'?t|doesn'?t|didn'?t|can'?t|zero)\b", re.I)
COND = re.compile(r"\b(if|in case|unless|whether|should there be|would be|could be|might be|when you find)\b", re.I)
SENT = re.compile(r"(?<=[.!?;])\s+|\s+-\s+|\n")
PEOPLE_KINDS = {"squad", "character", "vehicle", "hostage", "group", "unit", "convoy", "support", "transport"}
SKIP_WORDS = {"it", "he", "she", "they", "we", "you", "one", "who", "that", "this", "bird", "engine", "wheels", "skids", "put", "stand", "slow",
              "lie", "get", "keep", "head", "heads", "stay", "camp", "site", "objective", "position", "building", "house", "compound",
              "checkpoint", "roadblock", "net", "radio", "comms", "signal", "power", "sun", "rain", "weather", "wind", "fog", "light", "lights",
              "sandbag", "nest", "pit", "post", "bunker", "tower", "area", "zone", "town", "village", "road", "bridge", "wall", "gate", "door"}

# claim word -> words that must appear in a LIVE registry entry (name / description / role / persona / purpose), what to do instead
CLAIMS = [
    (re.compile(r"\b(captives?|hostages?|prisoners?|detainees?)\b", re.I), ("hostage", "captive", "prisoner", "detain"),
     "create the hostage first with hostage_situation (the only tool that makes a real captive), or don't mention captives"),
    (re.compile(r"\bmortars?\b(?!\s+(?:strike|fire|rounds?|shells?|impacts?))", re.I), ("mortar",),
     "build_set mortar_pit (it has a real mortar) or mortar_team first, or don't mention a mortar"),
    (re.compile(r"\b(aa\s+(?:site|team|position)|anti-?air|manpads|sam\s+site)\b", re.I), ("aa", "anti-air", "anti air", "igla", "titan", "manpad", "stinger"),
     "build_set aa_site first, or don't mention air defence"),
    (re.compile(r"\bconvoy\b", re.I), ("convoy",), "convoy first, or don't mention a convoy"),
    (re.compile(r"\b(informant|local contact|our contact|defector)\b", re.I), ("informant", "contact", "defector"),
     "place the person first (place_units civilians names=[...] + brief_npc), or don't mention him"),
    (re.compile(r"\bflank(?:ing)? (?:team|group|squad|element)\b", re.I), ("flank",),
     "place the flank team first (and it must exist), or don't mention it"),
]


def _sentences(text: str) -> list:
    return [s for s in SENT.split(str(text or "")) if s.strip()]


def affirmative(sentence: str) -> bool:
    return not NEG.search(sentence) and not COND.search(sentence)


class TruthGate13(TruthGate):
    def check(self, role: str, text: str, player: str = "") -> str | None:
        if not text or self._eyes() is None:
            return None
        if not self.cfg.get("features", {}).get("truth_gate", True):
            return None
        sits = self._eyes().get() or {}
        if not sits:
            return None
        targets = [sits.get(player)] if player and sits.get(player) else list(sits.values())
        claims = " ".join(s for s in _sentences(text) if affirmative(s))
        # 1. enemies close to a player (only affirmative sentences)
        if ENEMY_CLAIM.search(claims) or (role in ("ambient", "gm", "zeus") and BRUSH.search(claims)):
            near = [e for s in targets for e in (s.get("enemies") or []) if e.get("dist", 9999) <= 300]
            if not near:
                return ("REFUSED by the truth check: there is NO enemy within 300 m of "
                        + (player or "the players") + " right now (live sitrep). Don't invent threats - say something true or hold.")
        # 2. a helicopter "on the ground" while it is airborne
        if LANDED_CLAIM.search(claims) and AIR_WORDS.search(claims):
            air = self._transports_airborne()
            if air:
                return (f"REFUSED by the truth check: {', '.join(dict.fromkeys(a for a in air if a))} is NOT on the ground yet (it is hovering / "
                        f"still landing). Say it is setting down / coming in to land, not that it landed.")
        # 3. a named group / person / vehicle "down" while the registry has it alive (never compositions or places)
        reg = self.ctx.get("registry")
        if reg is not None:
            for m in DEAD_CLAIM.finditer(claims):
                name = m.group(1).strip()
                if len(name) < 3 or name.lower() in SKIP_WORDS:
                    continue
                try:
                    hits = reg.lookup(name)
                except Exception:  # noqa: BLE001
                    hits = []
                hits = [h for h in hits if h.get("_type") == "character" or str(h.get("kind", "")).lower() in PEOPLE_KINDS]
                for h in hits[:2]:
                    stt = str(h.get("state") or h.get("status") or "").lower()
                    alive = h.get("alive")
                    if stt in ("alive", "active", "captive") and (not isinstance(alive, (int, float)) or alive > 0):
                        return (f"REFUSED by the truth check: the registry has {h.get('name') or name} ({h.get('key', '')}) still ALIVE. "
                                f"Don't call it down until the game says so.")
        return None


class PromiseGuard:
    """check(text) -> None (fine) or a refusal naming the thing that does not exist."""

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg

    def exists(self, words) -> bool:
        reg = self.ctx.get("registry")
        if reg is None:
            return True                                   # nothing to check against: don't block
        try:
            with reg._lock:
                rows = reg.con.execute(
                    "SELECT lower(coalesce(name,'') || ' ' || coalesce(description,'') || ' ' || coalesce(purpose,'') || ' ' || coalesce(kind,'')) AS t "
                    "FROM entities WHERE state NOT IN ('dead','destroyed','deleted','gone')").fetchall()
                chars = reg.con.execute(
                    "SELECT lower(coalesce(c.name,'') || ' ' || coalesce(c.role,'') || ' ' || coalesce(c.persona,'')) AS t FROM characters c "
                    "LEFT JOIN entities e ON e.key=c.key WHERE coalesce(e.state,'alive') NOT IN ('dead','destroyed','deleted','gone')").fetchall()
        except Exception:  # noqa: BLE001
            return True
        texts = [r["t"] if hasattr(r, "keys") else r[0] for r in list(rows) + list(chars)]
        return any(w in t for t in texts for w in words)

    def check(self, text: str) -> str | None:
        if not self.cfg.get("features", {}).get("promise_guard", True):
            return None
        for s in _sentences(text):
            if not affirmative(s):
                continue
            for rx, words, todo in CLAIMS:
                m = rx.search(s)
                if m and not self.exists(words):
                    return (f"REFUSED by the promise check: you mention '{m.group(0)}' but nothing like that exists in the game "
                            f"(registry). The players will look for it. {todo[:1].upper() + todo[1:]}.")
        return None
