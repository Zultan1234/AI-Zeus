"""V028 VOICE (playtest: lines were chopped mid-sentence - "...the old man by."; a player who repeated himself got two
answers; names were misheard; a NATO corporal spoke like a Greek fisherman).

* A spoken line is its OWN short line: radio / npc_say take `voice` (one complete sentence, <= ~12 words) and the bot
  plays exactly that, whole. Without it, the first complete sentence is spoken (a long one is cut at a clause - a comma
  or a dash - never mid-phrase); the chat keeps the full text.
* NPC lines are heard only by the players within `npc_voice_m` (10 m) of the NPC: the bot whispers to exactly them in
  TeamSpeak. Nobody near -> nothing is spoken. HQ is heard by everyone (radio). The general's briefing: everyone.
* A player repeating himself (same thing to the same listener within 30 s) is answered once.
* Names of the people, places and players in play are given to the bot (GET /api/voice/names) and misheard names are
  corrected before routing ("Costas" -> "Kostas").
* Local words ("Panagia mou") are for locals only.
"""
from __future__ import annotations

import difflib
import re
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus27 import voice27

STYLE_RULE = ("\nV028 VOICES: local words and interjections are ONLY for locals of this island. A soldier, a NATO person, a pilot, "
              "a foreign aid worker or courier speaks plain English with their own background - never local phrases.")
VOICE_RULE = ("\nV028 SPOKEN LINE: radio and npc_say take 'voice' = what is said OUT LOUD: one complete sentence, 12 words or "
              "fewer, key fact first. 'message' is the full text shown in chat. Never end 'voice' mid-phrase.")


def voice_line(text: str, words: int = 14) -> str:
    """The spoken version: whole sentences up to `words`; a longer first sentence is cut at a clause, never mid-phrase."""
    t = re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", str(text or ""))).strip()
    if not t:
        return ""
    sents = re.split(r"(?<=[.!?])\s+", t)
    out = []
    for s in sents:
        if out and len(" ".join(out + [s]).split()) > words:
            break
        out.append(s)
    v = " ".join(out)
    if len(v.split()) <= words:
        return v
    # one long sentence: the longest clause (", " / " - " / " — " / "; ") that fits, else the whole sentence
    parts = re.split(r"(?<=[,;:])\s+|\s+[—–-]\s+", v)
    acc = []
    for p in parts:
        if acc and len(" ".join(acc + [p]).split()) > words:
            break
        acc.append(p)
    c = " ".join(acc).rstrip(",;:—–- ")
    if 3 <= len(c.split()) <= words:
        return c + ("" if c.endswith((".", "!", "?")) else ".")
    return v if len(v.split()) <= int(words * 1.8) else " ".join(v.split()[: int(words * 1.8)]).rstrip(",;:") + "..."


def correct_names(text: str, names: list) -> str:
    """'Costas' -> 'Kostas' when a name in play sounds alike (capitalised words, or a very close match)."""
    parts = {}
    for n in names or []:
        for w in re.findall(r"[A-Za-zÀ-ÿ]{4,}", str(n)):
            parts.setdefault(w.lower(), w)
    if not parts:
        return text

    def fix(m):
        w = m.group(0)
        lw = w.lower()
        if lw in parts:
            return w
        best, score = None, 0.0
        for k, real in parts.items():
            r = difflib.SequenceMatcher(None, lw, k).ratio()
            if r > score:
                best, score = real, r
        if best and (score >= 0.8 or (w[0].isupper() and score >= 0.7)):
            return best
        return w

    return re.sub(r"[A-Za-zÀ-ÿ]{4,}", fix, str(text or ""))


class Voice28:
    def __init__(self, ctx, cfg, link):
        self.ctx, self.link = ctx, link
        c = cfg.get("v028") or {}
        self.npc_m = float(c.get("npc_voice_m", 10))
        self.general = str(c.get("general_name") or "General Harlan")
        self.recent: dict = {}                             # player -> [(t, text, route)]

    # ------------------------------------------------------------------ OUT
    def on_tool(self, name, args, out):
        s = str(out)
        if s.startswith(voice27.BAD):
            return
        link = self.link
        if name == "radio":
            msg = str(args.get("message") or "")
            spoken = str(args.get("voice") or "").strip() or msg
            gm = re.match(r"^\s*(General [A-Z][\w'-]+)\s*:\s*(.*)$", spoken, re.S) or re.match(r"^\s*(General [A-Z][\w'-]+)\s*:\s*(.*)$", msg, re.S)
            if gm:
                link.publish("npc", gm.group(1), gm.group(2), persona="an older male army general, calm, firm, few words", full=msg,
                             general=True)
                return
            spoken = re.sub(r"^\s*(Overlord|HQ)\s*:\s*", "", spoken)
            link.publish("command", str(args.get("callsign") or "Overlord"), spoken, mood="urgent" if args.get("urgent") else "calm", full=msg)
        elif name == "npc_say":
            m = voice27.SAID_RX.match(s)
            if m and int(m.group("n")) == 0:
                return
            key = m.group("key") if m else str(args.get("npc") or "")
            who = m.group("name") if m else "civilian"
            to = self.hearers(key)
            if to is not None and not to:
                cprint("hb", f"V028 voice: {who} not voiced - nobody within {int(self.npc_m)} m")
                return
            spoken = str(args.get("voice") or "").strip() or str(args.get("message") or "")
            link.publish("npc", who, spoken, npc=key, persona=link._persona(key) or who, player=str(args.get("player") or ""),
                         full=str(args.get("message") or ""), **({"to": to} if to else {}))

    def hearers(self, key):
        """Player names within npc_voice_m of the NPC (live from the game); None = unknown (then the bot speaks to all)."""
        tools = self.ctx.get("tools")
        if tools is None or not key:
            return None
        try:
            r = tools._q(f"[{sqv(key)}, {self.npc_m}] call AIZ28_fnc_hearers", timeout=4)
        except Exception:                                  # noqa: BLE001
            return None
        if not isinstance(r, list):
            return None
        back = {str(game).lower(): ts for ts, game in (self.link.names or {}).items()}   # in-game name -> TeamSpeak nickname
        return [back.get(str(x).lower(), str(x)) for x in r]

    # ------------------------------------------------------------------ IN
    def names(self) -> list:
        out = []
        reg = self.ctx.get("registry")
        try:
            with reg._lock:
                out += [r[0] for r in reg.con.execute("SELECT name FROM characters WHERE name!='' ORDER BY rowid DESC LIMIT 40")]
        except Exception:                                  # noqa: BLE001
            pass
        st = self.ctx.get("state")
        try:
            out += [p.get("name") for p in st.players() if p.get("name")]
        except Exception:                                  # noqa: BLE001
            pass
        ctl = self.ctx.get("controller")
        try:
            cur = ctl.store.current_op() if ctl is not None else None
            prem = ((cur or {}).get("contract") or {}).get("premise") or {}
            out += [c.get("name") for c in prem.get("characters") or []]
            out += [v.get("town") for v in ((cur or {}).get("plan") or {}).get("sites", {}).values()]
        except Exception:                                  # noqa: BLE001
            pass
        out += ["Overlord", self.general]
        seen, res = set(), []
        for n in out:
            if n and n.lower() not in seen:
                seen.add(n.lower())
                res.append(n)
        return res

    def is_repeat(self, player, text, route) -> bool:
        now = time.time()
        rec = [x for x in self.recent.get(player, []) if now - x[0] < 30]

        def core(t):
            return re.sub(r"\s+", " ", voice27.HQ_RX.sub("", str(t).lower())).strip(" ,.!?")
        rep = any(r == route and difflib.SequenceMatcher(None, core(text), core(t)).ratio() >= 0.65 for _, t, r in rec)
        rec.append((now, text, route))
        self.recent[player] = rec[-6:]
        return rep


def install(ctx, cfg, link):
    v = Voice28(ctx, cfg, link)
    ctx["voice28"] = v
    words = int((cfg.get("v027") or {}).get("voice_words", 14))
    voice27.voice_cut = lambda text, w=words: voice_line(text, w)
    link.on_tool = v.on_tool                                # the V027 tools.run wrapper calls link.on_tool
    orig_heard = link.heard

    def heard(ts_name, text, secs=0.0):
        t = correct_names(str(text or ""), v.names())
        player = link.player_name(ts_name)
        hq = bool(voice27.HQ_RX.search(t)) and not voice27.ZEUS_RX.match(t)
        route = "hq" if hq else ("npc" if not voice27.ZEUS_RX.match(t) else "zeus")
        if route in ("hq", "npc") and v.is_repeat(player, t, route):
            cprint("hb", f"V028 voice {player}: \"{t[:80]}\" - said again within 30 s, answered once")
            return {"route": "repeat", "player": player}
        return orig_heard(ts_name, t, secs)

    link.heard = heard
    import zeus_v020 as z  # noqa: PLC0415
    for tool in ("radio", "npc_say"):
        if tool in z.T:
            z.T[tool].setdefault("input_schema", {}).setdefault("properties", {})["voice"] = {
                "type": "string", "description": "what is said OUT LOUD: one complete sentence, 12 words or fewer (the message is the chat text)"}
    C = z.ChatAgent
    if not getattr(C, "_v028", False):
        orig = C.extra_rules

        def extra_rules(self, role):
            r = orig(self, role)
            if role in ("npc", "soldier", "chatter"):
                r += STYLE_RULE
            if role in ("npc", "soldier", "hq"):
                r += VOICE_RULE
            return r

        C.extra_rules, C._v028 = extra_rules, True
    return v
