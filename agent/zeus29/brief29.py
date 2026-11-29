"""V029 THE COMMANDER IN THE BARRACKS (owner, 2026-11-29) - replaces "the general speaks the moment the op is ready".

* When the operation is READY, an officer (the general, `v028.general_name`) stands in a building with rooms at HQ
  (military buildings first). Zeus says in text where he is; a "Briefing" flag is on the map. NOTHING is spoken yet.
* He waits until every living player is within `room_m` (15 m) of him - or someone in the room says "we're here".
* He briefs in person: whispered (TeamSpeak) only to the players in the room, the same text on the map's Briefing page.
* Then he takes questions. Every line a player in the room says (voice, or direct / side chat) goes to him. He answers
  ONLY from what HQ knows (the premise, the goal, the leads, the choices) - never the final place, never enemy numbers.
  He takes the time ("we go at dusk") and the approach (loud / quiet / undercover) and sets them (op_approach).
* "Move out" ends it: only then does the operation go ACTIVE - the task markers, the op clock, the journey, HQ.
An admin's "go" while READY still launches at once (an override).
"""
from __future__ import annotations

import re
import threading
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

HERE_RX = re.compile(r"\b(we'?re (all )?here|all here|everyone'?s here|everybody'?s here|we are (all )?here|ready for (the )?brief(ing)?|"
                     r"start the brief(ing)?|brief us|go ahead,? sir|we'?re ready)\b", re.I)
MOVE_RX = re.compile(r"\b(move out|moving out|let'?s move|let'?s go|let'?s roll|we'?re (going|leaving|off|heading out)|heading out|"
                     r"oscar mike|mount up|we'?re moving|time to go)\b", re.I)
ZEUS_RX = re.compile(r"^\s*(hey\s+)?zeus\b", re.I)

ASK_SYS = """You are {name}, the commanding officer at HQ. You are briefing the players (soldiers) in person in the barracks
before an operation. You know ONLY what is under HQ KNOWS. You do NOT know where the target is held, how many enemies
there are, or anything not written there - say plainly you don't know when asked. Plain military English, calm, dry,
at most 2 short sentences. No local words. Never invent places or buildings.
If the player says when they want to go (now, dawn, morning, noon, dusk, night) put it in "time"; if they say how
(loud, stealth/quiet, undercover) put it in "approach". If they say they are leaving / moving out, "move_out": true.
Answer JSON: {{"say": "the full answer", "voice": "the spoken line, one sentence, at most 16 words", "time": "", "approach": "", "move_out": false}}"""


class Commander:
    def __init__(self, ctx, cfg, ctl, v29):
        self.ctx, self.cfg, self.ctl, self.v29 = ctx, cfg, ctl, v29
        c = (cfg.get("v029") or {}).get("commander") or {}
        self.enabled = bool(c.get("enabled", True))
        self.room_m = float(c.get("room_m", 15))
        self.name = str(c.get("name") or (cfg.get("v028") or {}).get("general_name") or "General Harlan")
        self.persona = str(c.get("persona") or "an older male army general, calm, firm, few words, dry humour")
        self.room: list = []                               # in-game names in the room (last check)
        self.here = False
        self.move_out = False
        self.busy = threading.Lock()

    # ------------------------------------------------------------------ state per operation (in the op contract)
    def _st(self, op) -> dict:
        return dict((op.get("contract") or {}).get("v029_brief") or {})

    def _save(self, op, st):
        c = dict(op.get("contract") or {})
        c["v029_brief"] = st
        self.ctl.store.update_op(op["id"], contract=c)
        op["contract"] = c

    def stage(self) -> str:
        cur = self.ctl.store.current_op()
        if not cur or cur.get("state") != "READY":
            return ""
        return str(self._st(cur).get("stage") or "")

    def key(self) -> str:
        return str(self.v29.get("commander_key") or "")

    # ------------------------------------------------------------------ the READY step
    def step_ready(self, op) -> bool:
        """True = handled here (the controller's own READY step - speak the briefing at once - does not run)."""
        if not self.enabled or not (op.get("plan") or {}).get("_v028"):
            return False
        st = self._st(op)
        stage = st.get("stage") or ""
        tools = self.ctx["tools"]
        if not stage:
            if not self._place(op, st):
                return False                               # no commander in the game: the V028 briefing over the radio
            self._save(op, st)
            return True
        if stage == "waiting":
            self._look()
            alive = self._all
            if self.room and (self.here or (alive and all(n.lower() in {r.lower() for r in self.room} for n in alive))):
                st["stage"], st["t_brief"] = "briefing", time.time()
                self._save(op, st)
                self._brief(op)
                st["stage"] = "questions"
                self._save(op, st)
            return True
        if stage == "questions":
            self._look()
            if self.move_out:
                self._say("Good luck. Overlord has you on the net from here.", "Good luck. Overlord has you from here.")
                st["stage"] = "done"
                self._save(op, st)
                try:
                    tools._q(f"[{sqv(['aiz11_v29_brief'])}] call AIZ11_fnc_mapDelete", timeout=6)
                except Exception:                          # noqa: BLE001
                    pass
                cprint("op", f"V029: the players moved out - {op['name']} is live")
                self.ctl._go_active(op, "commander (move out)")
            return True
        return True

    # ------------------------------------------------------------------ placing him
    def _place(self, op, st) -> bool:
        tools = self.ctx["tools"]
        hq = self.ctl._hq()
        if not hq:
            return False
        try:
            r = tools._q(f"[{sqv(list(hq[:2]))}, {sqv(self.name)}, 150] call AIZ29_fnc_commander", timeout=20)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 commander: {e}")
            return False
        if not (isinstance(r, dict) and r.get("ok") and r.get("key")):
            cprint("warn", f"V029 commander: not placed ({r}) - the general briefs over the radio instead")
            return False
        key = str(r["key"])
        self.v29["commander_key"] = key
        prem = (op.get("contract") or {}).get("premise") or {}
        know = self._knows(op)
        try:
            tools.run("brief_npc", {"npc": key, "name": self.name, "role": "commander", "persona": self.persona, "knowledge": know},
                      "controller18")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 commander brief: {e}")
        try:
            tools._q(f"[{sqv([['aiz11_v29_brief', 'ICON', 'mil_flag', 'ColorBlue', [round(r['pos'][0]), round(r['pos'][1])], [0.8, 0.8], 'Briefing', 1, 'Solid', 0]])}] "
                     f"call AIZ11_fnc_mapDraw", timeout=6)
        except Exception:                                  # noqa: BLE001
            pass
        where = f" ({r.get('building')})" if r.get("building") else ""
        self.ctl.out.say(f"{op['name'] or 'The operation'} is ready. {self.name} is waiting in the barracks at HQ{where} - the flag on your "
                         f"map. Get everyone in the room with him; he briefs you there. Say 'move out' when you leave.",
                         "zeus", "all", operation_id=op["id"])
        st.update(stage="waiting", key=key, pos=r.get("pos"), t=time.time())
        self.here = self.move_out = False
        cprint("op", f"V029: {self.name} ({key}) waits in the barracks at {r.get('pos')} for {_n(prem)}")
        return True

    def _look(self):
        key = self.key()
        if not key:
            return
        try:
            r = self.ctx["tools"]._q(f"[{sqv(key)}, {self.room_m}] call AIZ29_fnc_room", timeout=6)
        except Exception:                                  # noqa: BLE001
            return
        if isinstance(r, dict):
            self.room = [str(x) for x in r.get("near") or []]
            self._all = [str(x) for x in r.get("all") or []]

    _all: list = []

    # ------------------------------------------------------------------ the briefing
    def _knows(self, op) -> str:
        prem = (op.get("contract") or {}).get("premise") or {}
        plan = op.get("plan") or {}
        leads = "; ".join(f"lead {'AB'[i] if i < 2 else i + 1}: {ld.get('intent')} in {ld.get('where')}" for i, ld in enumerate(plan.get("leads") or []))
        hq = prem.get("hq_knows") if isinstance(prem.get("hq_knows"), list) else []
        appr = ((self.ctx.get("v028") or {}).get("approach") or {})
        return " | ".join(x for x in [f"Operation: {op.get('name')}", f"Situation: {prem.get('premise') or plan.get('story') or ''}",
                                      f"Goal: {prem.get('player_goal') or ''}", f"Leads: {leads}" if leads else "",
                                      ("HQ knows: " + "; ".join(map(str, hq))) if hq else "",
                                      f"Chosen so far: time {appr.get('time', 'now')}, approach {appr.get('approach', 'loud')}",
                                      "Choices: go now, at dawn, dusk or night; loud, quiet (stealth) or undercover (civilian clothes and car)"]
                         if x)

    def _brief(self, op):
        lines = []
        try:
            lines = list(self.ctl.briefing(op) or [])      # V028: writes the map's Briefing page, returns the spoken lines
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 briefing page: {e}")
        lines = [re.sub(r"^\s*General [A-Z][\w'-]+\s*:\s*", "", str(x)) for x in lines]
        lines.append("Questions? When you're ready, say move out.")
        for ln in lines:
            self._say(ln, ln)
        cprint("op", f"V029: {self.name} briefed {', '.join(self.room) or 'the room'} in the barracks ({len(lines)} lines)")

    def _say(self, message, voice):
        key = self.key()
        if not key:
            return
        try:
            self.ctx["tools"].run("npc_say", {"npc": key, "message": message, "voice": voice, "player": ""}, "controller18")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 commander says: {e}")

    # ------------------------------------------------------------------ the players talk in the room
    def in_room(self, player) -> bool:
        return bool(player) and str(player).lower() in {r.lower() for r in self.room}

    def handle(self, player, text, channel="direct") -> bool:
        """A line from a player. True = it was for the commander (consumed)."""
        stage = self.stage()
        if stage not in ("waiting", "briefing", "questions") or not self.in_room(player):
            return False
        t = str(text or "").strip()
        if not t or ZEUS_RX.match(t) or channel == "global":
            return False
        if stage == "waiting":
            if HERE_RX.search(t):
                self.here = True
                return True
            return False
        if MOVE_RX.search(t) and len(t.split()) <= 12:
            self.move_out = True
            return True
        threading.Thread(target=self._answer, args=(player, t), daemon=True, name="v029-commander").start()
        return True

    def _answer(self, player, text):
        with self.busy:
            cur = self.ctl.store.current_op()
            if not cur:
                return
            client = self.ctx.get("client")
            v = {}
            if client is not None:
                try:
                    v, _u = client.json_call("role:hq", ASK_SYS.format(name=self.name),
                                             {"HQ_KNOWS": self._knows(cur), "player": player, "said": text}, 400)
                except Exception as e:                     # noqa: BLE001
                    cprint("warn", f"V029 commander answer: {e}")
                    v = {}
            v = v if isinstance(v, dict) else {}
            ch = {k: str(v.get(k) or "").strip().lower() for k in ("time", "approach")}
            ch = {k: x for k, x in ch.items() if x and x not in ("none", "null", "-")}
            if ch:
                try:
                    r = self.ctx["tools"].run("op_approach", ch, "controller18")
                    cprint("op", f"V029: {player} chose {ch} -> {str(r)[:100]}")
                except Exception as e:                     # noqa: BLE001
                    cprint("warn", f"V029 approach: {e}")
            say = str(v.get("say") or "").strip() or "Say again?"
            self._say(say, str(v.get("voice") or "").strip() or say)
            if v.get("move_out") is True:
                self.move_out = True


def _n(prem) -> str:
    return str(prem.get("title") or "the operation")


def install(ctx, cfg, ctl, v29):
    cmd = Commander(ctx, cfg, ctl, v29)
    v29["commander"] = cmd
    orig_ready = ctl._step_ready

    def step_ready(op):
        try:
            if cmd.step_ready(op):
                return None
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 commander: {type(e).__name__}: {e}")
        return orig_ready(op)

    ctl._step_ready = step_ready
    # every line from a player in the room goes to him (typed direct / side chat)
    chat = ctx.get("chat")
    if chat is not None and not getattr(chat, "_v029_room", False):
        orig_push = chat.push

        def push(who, text, channel):
            if cmd.handle(who, text, channel):
                cprint("chat", f"V029 {who} -> {cmd.name} (in the room): {str(text)[:100]}")
                return None
            return orig_push(who, text, channel)

        chat.push, chat._v029_room = push, True
    # his voice: whispered to the room (15 m), not the 10 m of other NPCs
    v = ctx.get("voice28")
    if v is not None and not getattr(v, "_v029_cmd", False):
        orig_hear = v.hearers

        def hearers(key):
            if key and key == cmd.key():
                cmd._look()
                back = {str(g).lower(): ts for ts, g in ((v.link.names if v.link is not None else {}) or {}).items()}
                return [back.get(n.lower(), n) for n in cmd.room]
            return orig_hear(key)

        v.hearers, v._v029_cmd = hearers, True
    return cmd
