"""V027 VOICE LINK between the agent and Voice Agent V003 (the TeamSpeak bot). The game is unchanged.

OUT (the agent speaks):  every HQ/Overlord radio line and every NPC line that a player hears is ALSO put in a voice
    outbox. The bot takes it (GET /api/voice/next), speaks it in TeamSpeak (NPCs: ElevenLabs, a voice each; HQ: DeepSeek
    + radio) and the in-game text stays as it is. Voiced lines are cut to a few words (`voice_words`); the chat text can
    be longer. Zeus (gm_say) is NEVER voiced - talking with Zeus is text only.

IN (the players speak): the bot transcribes a player only while his TeamSpeak mic is open, and posts the text
    (POST /api/voice/heard). Then, cheapest first:
      * addressed to HQ ("Overlord", "HQ", "Command", "Base") -> the HQ chat, as if he had typed it on side chat;
      * a character/civilian within `npc_range_m` of him        -> that NPC, as direct chat;
      * "Zeus ..."                                              -> ignored (Zeus is text only);
      * everything else (team chatter)                          -> collected; when a player has said enough, ONE small
        call extracts at most 2 facts worth remembering about him (remember_player) - his portfolio, so Zeus can
        surprise him later. Nothing goes to Zeus directly.
"""
from __future__ import annotations

import collections
import json
import math
import re
import threading
import time

from zeus5.runtime import cprint

HQ_RX = re.compile(r"\b(overlord|hq|h\.q\.|command|headquarters|base|papa bear)\b", re.I)
ZEUS_RX = re.compile(r"^\s*(hey\s+)?zeus\b", re.I)
SAID_RX = re.compile(r"^(?P<name>.+?) \((?P<key>[A-Z]+\d+)\) said it; heard by (?P<n>\d+) player")
BAD = ("REFUSED", "FAILED", "INVALID", "NO_", "NOT", "skipped", "tool error")

FILTER_SYS = ("You read a transcript of one player's voice chatter during an Arma 3 game. Extract AT MOST 2 short facts "
              "worth remembering about THIS player for a game master who likes to surprise players: preferences, fears, "
              "habits, running jokes, plans, opinions about NPCs. Ignore callouts, tactics noise, swearing, small talk. "
              'Answer JSON only: {"facts": ["...", "..."]} - an empty list if nothing is worth keeping.')


def voice_cut(text: str, words: int) -> str:
    """The spoken version of a line: whole sentences up to `words` words (the chat keeps the full text)."""
    t = re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", str(text or ""))).strip()
    sents = re.split(r"(?<=[.!?])\s+", t)
    out = []
    for s in sents:
        if out and len((" ".join(out + [s])).split()) > words:
            break
        out.append(s)
    v = " ".join(out)
    w = v.split()
    return v if len(w) <= words else " ".join(w[:words]).rstrip(",;:") + "."


class VoiceLink:
    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg
        c = cfg.get("v027") or {}
        self.words = int(c.get("voice_words", 14))
        self.npc_range = float(c.get("npc_range_m", 7))
        self.chatter_words = int(c.get("chatter_words", 45))
        self.chatter_s = float(c.get("chatter_s", 150))
        self.names = {str(k).lower(): v for k, v in (c.get("ts_names") or {}).items()}
        self.out = collections.deque(maxlen=50)
        self.cv = threading.Condition()
        self.seq = 0
        self.status: dict = {}
        self.status_t = 0.0
        self.heard_log = collections.deque(maxlen=40)
        self.chatter: dict = {}            # player -> [first_t, [texts]]
        self.stats = {"spoken": 0, "heard": 0, "to_hq": 0, "to_npc": 0, "chatter": 0, "filtered": 0, "facts": 0, "zeus_ignored": 0}

    # ------------------------------------------------------------------ OUT
    def publish(self, kind, speaker, text, **extra):
        line = voice_cut(text, self.words)
        if not line:
            return
        with self.cv:
            self.seq += 1
            full = str(extra.pop("full", "") or text)
            self.out.append(dict(extra, id=self.seq, t=time.time(), kind=kind, speaker=speaker, text=line, full=full))
            self.stats["spoken"] += 1
            self.cv.notify_all()

    def next(self, after: int, wait: float = 20.0) -> list:
        end = time.time() + wait
        with self.cv:
            while True:
                items = [x for x in self.out if x["id"] > after and time.time() - x["t"] < 60]
                if items or time.time() >= end:
                    return items
                self.cv.wait(max(0.1, end - time.time()))

    def on_tool(self, name, args, out):
        s = str(out)
        if s.startswith(BAD):
            return
        if name == "radio":
            self.publish("command", str(args.get("callsign") or "Overlord"), args.get("message") or "",
                         mood="urgent" if args.get("urgent") else "calm")
        elif name == "npc_say":
            m = SAID_RX.match(s)
            if m and int(m.group("n")) == 0:
                return                                     # nobody can hear him
            key = m.group("key") if m else str(args.get("npc") or "")
            name_ = m.group("name") if m else "civilian"
            persona = self._persona(key)
            self.publish("npc", name_, args.get("message") or "", npc=key, persona=persona or name_,
                         player=str(args.get("player") or ""))

    def _persona(self, key) -> str:
        reg = self.ctx.get("registry")
        if reg is None or not key:
            return ""
        try:
            with reg._lock:
                r = reg.con.execute("SELECT name, role, persona FROM characters WHERE key=? ORDER BY rowid DESC LIMIT 1",
                                    (key,)).fetchone()
            if r:
                return ", ".join(x for x in r if x)[:300]
            e = reg.entity(key) or {}
            return ", ".join(x for x in (e.get("name"), e.get("description")) if x)[:200]
        except Exception:                                  # noqa: BLE001
            return ""

    # ------------------------------------------------------------------ IN
    def player_name(self, ts_name: str) -> str:
        n = str(ts_name or "").strip()
        if n.lower() in self.names:
            return self.names[n.lower()]
        st = self.ctx.get("state")
        pls = [str(p.get("name") or "") for p in (st.players() if st is not None else [])]
        for p in pls:
            if p.lower() == n.lower():
                return p
        for p in pls:
            if p and (p.lower() in n.lower() or n.lower() in p.lower()):
                return p
        return n

    def _near_npc(self, player) -> str:
        """The nearest living non-player person within range of him - asked from the game (live), else the registry."""
        tools = self.ctx.get("tools")
        if tools is not None:
            from zeus5.dsl import sqf_value as sqv  # noqa: PLC0415
            expr = (f"private _p = [{sqv(player)}] call AIZ5_fnc_player; if (isNull _p) exitWith {{\"\"}}; "
                    f"private _l = (_p nearEntities [\"CAManBase\", {self.npc_range}]) select {{alive _x && !isPlayer _x && _x != _p}}; "
                    "if (_l isEqualTo []) exitWith {\"\"}; _l = [_l, [], {_x distance _p}, \"ASCEND\"] call BIS_fnc_sortBy; "
                    "[_l select 0, \"N\"] call AIZ5_fnc_key")
            try:
                r = tools._q(expr, timeout=5)
                if isinstance(r, str):
                    return r
            except Exception:                              # noqa: BLE001
                pass
        st, reg = self.ctx.get("state"), self.ctx.get("registry")
        me = next((p for p in (st.players() if st is not None else []) if p.get("name") == player and p.get("pos")), None)
        if me is None or reg is None:
            return ""
        try:
            near = reg.near(me["pos"][:2], self.npc_range, ["character", "civilian", "civilians", "npc"])
        except Exception:                                  # noqa: BLE001
            near = []
        for e in near or []:
            if str(e.get("state") or "") not in ("dead", "destroyed", "deleted", "gone"):
                return str(e.get("key") or "")
        return ""

    def heard(self, ts_name: str, text: str, secs: float = 0.0) -> dict:
        text = str(text or "").strip()
        player = self.player_name(ts_name)
        if not text:
            return {"route": "empty"}
        self.stats["heard"] += 1
        chat = self.ctx.get("chat")
        route = "chatter"
        if ZEUS_RX.match(text):
            route = "zeus_ignored"
            self.stats["zeus_ignored"] += 1
        elif HQ_RX.search(text) and chat is not None:
            chat.push(player, text, "side")
            route = "hq"
            self.stats["to_hq"] += 1
        else:
            npc = self._near_npc(player)
            if npc and chat is not None:
                chat.push(player, text, "direct")
                route = f"npc {npc}"
                self.stats["to_npc"] += 1
            else:
                self._chatter(player, text)
                self.stats["chatter"] += 1
        self.heard_log.append({"t": time.time(), "player": player, "text": text[:300], "route": route, "secs": round(secs, 1)})
        cprint("chat" if route != "chatter" else "hb", f"V027 voice {player}: \"{text[:120]}\" -> {route}")
        return {"route": route, "player": player}

    def _chatter(self, player, text):
        b = self.chatter.setdefault(player, [time.time(), []])
        b[1].append(text)
        words = sum(len(x.split()) for x in b[1])
        if words >= self.chatter_words or (time.time() - b[0] > self.chatter_s and words >= 12):
            self.chatter.pop(player, None)
            threading.Thread(target=self._filter, args=(player, " / ".join(b[1])[-1500:]), daemon=True).start()

    def _filter(self, player, transcript):
        client = self.ctx.get("client")
        if client is None:
            return
        try:
            v, _u = client.json_call("role:voicefilter", FILTER_SYS, {"player": player, "transcript": transcript}, 120)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V027 voice filter: {e}")
            return
        self.stats["filtered"] += 1
        facts = [str(f)[:160] for f in ((v or {}).get("facts") or []) if str(f).strip()][:2]
        for f in facts:
            out = self.ctx["tools"].run("remember_player", {"player": player, "fact": f"(from his voice chat) {f}"}, "voicefilter")
            self.stats["facts"] += 1
            cprint("hb", f"V027 portfolio {player}: {f} -> {str(out)[:60]}")

    # ------------------------------------------------------------------ the bot's status
    def set_status(self, d: dict):
        self.status, self.status_t = dict(d or {}), time.time()

    def snapshot(self) -> dict:
        up = bool(self.status) and time.time() - self.status_t < 20
        return {"up": up, "age_s": round(time.time() - self.status_t, 1) if self.status_t else None, "bot": self.status,
                "link": dict(self.stats), "queue": len(self.out), "heard": list(self.heard_log)[-12:],
                "spoken": [{k: x[k] for k in ("id", "kind", "speaker", "text")} for x in list(self.out)[-10:]]}


def install(ctx, cfg) -> VoiceLink:
    link = VoiceLink(ctx, cfg)
    ctx["voice_link"] = link
    tools = ctx["tools"]
    inner = tools.run

    def run(name, args, agent_name="director"):
        out = inner(name, args, agent_name)
        if name in ("radio", "npc_say"):
            try:
                link.on_tool(name, dict(args or {}), out)
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V027 voice outbox: {e}")
        return out

    tools.run = run
    return link


def dist(a, b):
    return math.dist(a[:2], b[:2])


_ = json
