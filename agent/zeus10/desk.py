"""V010 ActionDesk: a player's *action* is ruled by code (zeus10/rules.py), not by the model's mood.

handle() returns True when the desk answered; False sends the action to the game master as before (talking,
searching, jokes, actions on civilians - things with no physical rule)."""
from __future__ import annotations

import itertools
import threading
import time

from .rules import Rulebook, Ruling

CLASSIFY_SYS = ("You sort an Arma 3 player's in-game ACTION into exactly one type. Types: {menu}. "
                "Pick 'other' for anything that is not a physical/technical task on an object, vehicle or person. "
                "Also name the object if one is mentioned (one or two words, as written). "
                'Answer {{"type": "<type>", "object": "<word or empty>"}}.')


def _q(v) -> str:
    return '"' + str(v).replace('"', '""') + '"'


class ActionDesk:
    def __init__(self, ctx, cfg, rulebook: Rulebook | None = None, log=print):
        self.ctx, self.cfg, self.log = ctx, cfg, log
        self.book = rulebook or Rulebook()
        self.pending: dict = {}           # id -> {who, ruling, t}
        self.refused: dict = {}           # V011: player -> (t, type, reply) - the Director must not bypass these
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    @property
    def tools(self):
        return self.ctx["tools"]

    def say(self, who, text):
        """Zeus line to the player. Not through gm_say: its 'same text within 60 s' guard would make a repeated
        refusal silent - and the same situation must always get the same answer."""
        self.tools.bridge.query(f'[{_q(text[:300])}, "global", {_q(who)}] call AIZ5_fnc_gm', timeout=4)
        self.log("gm", f"Zeus -> {who}: {text}")

    # ------------------------------------------------------------ classification
    def classify(self, text: str):
        ty, obj, src = self.book.classify(text)
        if ty is not None:
            return ty, obj, src
        client = self.ctx.get("client")
        if client is None:
            return None, obj, "none"
        try:
            out, _ = client.json_call("role:gm", CLASSIFY_SYS.format(menu=self.book.type_menu()), {"action": text}, 120,
                                      temperature=0.0)
        except Exception as e:  # noqa: BLE001 - the game master still answers
            self.log("warn", f"action classify failed: {e}")
            return None, obj, "none"
        ty = str((out or {}).get("type", "other")).strip()
        if ty not in self.book.types and ty != "other":
            ty = "other"
        if ty == "place_object" and not obj:
            obj = self.book.find_object(str((out or {}).get("object", "")))
        self.book.learn(text, ty, obj)
        return ty, obj, "model"

    # ------------------------------------------------------------ the desk
    def facts(self, who):
        r = self.tools.bridge.query(f"[{_q(who)}, 15] call AIZ10_fnc_actionCheck", timeout=6)
        return r if isinstance(r, dict) and r.get("ok") else None

    def handle(self, who: str, action_text: str) -> bool:
        ty, obj, src = self.classify(action_text)
        if ty is None or ty == "other":
            return False
        f = self.facts(who)
        if f is None:
            return False                              # mission not answering: the game master improvises as before
        ru = self.book.decide(ty, obj, f)
        self.log("gm", f"rule [{src}] {who}: '{action_text}' -> {ru.type} {ru.verdict} {ru.code or ''} {ru.seconds or ''}s"
                       + (f" {round(ru.chance * 100)}%" if ru.chance is not None else ""))
        mem = self.ctx.get("memory")
        if ru.verdict == "engine":
            if ru.effect == "detach":
                return self.detach(who, action_text, obj)
            return self.attach(who, action_text, obj)
        if ru.verdict == "other":
            return False
        if mem is not None:
            mem.beat("action", f"{who}: {action_text[:60]} -> {ru.type} {ru.verdict} {ru.code}")
        if ru.verdict == "refused":
            line = self.book.reply(ru, who)
            self.refused[who] = (time.time(), ru.type, line)
            self.say(who, line)
            return True
        args = self.book.sqf_args(ru)
        tk = (ru.target or {}).get("key", "")
        if ru.verdict == "done":
            r = self.tools.bridge.query(f"[{_q(ru.effect)}, {_q(who)}, {_q(tk)}, {self._sqf(args)}] call AIZ10_fnc_actionDo", timeout=6)
            ok = isinstance(r, dict) and r.get("ok")
            self.say(who, self.book.reply(ru, who) if ok else f"It doesn't work out ({(r or {}).get('code', 'no answer') if isinstance(r, dict) else 'no answer'}).")
            self.registry_note(who, ru, ok)
            return True
        aid = f"A{next(self._ids)}"
        with self._lock:
            self.pending[aid] = {"who": who, "ruling": ru, "t": time.time(), "text": action_text}
        chance = -1 if ru.chance is None else round(ru.chance, 3)
        r = self.tools.bridge.query(f"[{_q(aid)}, {_q(who)}, {ru.seconds}, {_q(ru.effect)}, {_q(tk)}, {self._sqf(args)}, {chance}] "
                                    f"call AIZ10_fnc_timedAction", timeout=6)
        if not (isinstance(r, dict) and r.get("ok")):
            with self._lock:
                self.pending.pop(aid, None)
            return False
        self.say(who, self.book.reply(ru, who))
        return True

    @staticmethod
    def _sqf(v) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        if isinstance(v, (list, tuple)):
            return "[" + ",".join(ActionDesk._sqf(x) for x in v) + "]"
        return _q(v)

    def attach(self, who, text, obj) -> bool:
        """V011: any object or vehicle, any orientation (upside down, on its side), on top / behind / under a heli.
        Mass vs people and equipment is code (zeus11/attach.py)."""
        tools = self.tools
        if hasattr(tools, "attach_any"):
            code, line = tools.attach_any(who, text, obj or "")
            if code == "FAILED":
                return False                          # mission not answering: the game master explains
            self.say(who, line)
            mem = self.ctx.get("memory")
            if mem is not None:
                mem.beat("action", f"{who}: attach '{text[:50]}' -> {code}")
            return True
        out = tools.run("attach_object", {"player": who, "object": obj or "", "vehicle": ""}, "gm")
        code = str(out).split(":", 1)[0].split()[0]
        line = {"ATTACHED": "Done - strapped down and good to go.",
                "TOO_HEAVY": "You strain, grunt, and give up. Far too heavy - get more hands or a vehicle with a crane.",
                "NO_OBJECT_NEARBY": "There's nothing here you could attach.",
                "NO_VEHICLE_NEARBY": "No vehicle close enough to put it on.",
                "OBJECT_TOO_FAR": "It's too far away - get closer first."}.get(code)
        if line is None:
            return False                              # unusual answer: let the game master explain it
        self.say(who, line)
        return True

    def detach(self, who, text, obj) -> bool:
        out = self.tools.run("detach_object", {"player": who}, "gm")          # what is attached to the vehicle next to him
        if str(out).startswith("DETACHED"):
            self.say(who, "Done - it's off and on the ground next to the vehicle.")
        elif "NOTHING_ATTACHED" in str(out):
            self.say(who, "There's nothing attached here to take off.")
        else:
            return False
        return True

    def registry_note(self, who, ru: Ruling, ok: bool):
        reg = self.ctx.get("registry")
        if reg is not None:
            try:
                reg.event("action", f"{who}: {ru.type} {'done' if ok else 'failed'}", (ru.target or {}).get("key", ""), "game")
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ result from the game
    def on_result(self, d: dict) -> str | None:
        with self._lock:
            p = self.pending.pop(str(d.get("id")), None)
        if p is None:
            return None
        who, ru = p["who"], p["ruling"]
        if d.get("abort"):
            line = f"Stopped - {d['abort']}. Try again when it's safe."
        elif d.get("ok"):
            line = {"place": "Done - it's set up.", "fortify": "Done - sandbag position built.", "repair": "Done - she runs again.",
                    "refuel": "Done - tank's full.", "rearm": "Done - rearmed.", "flip": "Done - back on its wheels.",
                    "push": "Done - it moves.", "heal": "Done - patched up.", "plant": "Charge set - 10 seconds, get clear!",
                    "defuse": "Defused. Breathe.", "hack": "You're in - the data is yours."}.get(ru.effect, "Done.")
            if d.get("rolled"):
                line = "The roll went your way. " + line
        else:
            line = "The roll went against you - it went off!" if ru.effect == "defuse" else \
                   ("The roll went against you - it didn't work." if d.get("rolled") else f"It didn't work ({d.get('text') or 'no reason'}).")
        self.say(who, line)
        self.registry_note(who, ru, bool(d.get("ok")))
        if ru.effect == "hack" and d.get("ok") and self.ctx.get("director") is not None:
            self.ctx["director"].push_internal(f"EVENT: {who} hacked {(ru.target or {}).get('name', 'a terminal')} - give them TRUE intel "
                                               f"(reveal_intel at a real enemy position) and an HQ line, or hold")
        return line
