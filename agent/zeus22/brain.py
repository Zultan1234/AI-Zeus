"""V022: one brain that takes every decision.

Brain extends V020's DirectorAgent (its world view, memory, orders, tool loop) and also answers the players: chat for
Zeus (global) and HQ (radio) is pushed here by ChatAgent22 instead of being answered by a second model. Everything is
one queue, handled in this order: players' chat > operator orders > planned events / game events > pacing checks.

Voices are tools (gm_say = Zeus, radio = HQ, npc_say = people); the speech guard in zeus22/guard.py makes sure Zeus
never says he is "asking command" and HQ never states what it cannot know.
"""
from __future__ import annotations

import json
import queue
import threading
import time

import zeus_v020 as z
from zeus5.runtime import cprint
from zeus18.bundles import BUILD, LIVE, OBSERVE, TALK

V022_TOOLS = ["update_briefing", "release_intel", "event_done", "fire_event", "op_plan", "remember_player"]
EXTRA = ["encounter"]

V022_RULES = """

V022 - YOU ARE THE ONE BRAIN OF THIS GAME.
- You are Zeus: the game master. Nobody is above you. You decide and you act; you never "ask command", "check with
  Zeus/HQ", "forward" or "wait for approval". If something takes a moment, say so in your own words ("Working on it,
  give me a moment.") and do it.
- You speak with tools: gm_say = you, Zeus, the game master (global chat; friendly, out of character is fine);
  radio = HQ, the players' command on the radio (in character, short, military); npc_say = a person in the world.
- HQ only knows what HQ could know (see HQ KNOWS). HQ may steer ("proceed to ..."), authorise ("weapons free in
  town"), acknowledge, ask for reports and give guidance when asked "what now?". HQ never states enemy positions,
  numbers or movement unless HQ KNOWS has it; release_intel(fact, source) first when a source would really report it.
- Facts first: say only what exists or what really happened. Never promise a person, vehicle or support that you have
  not created; create it first, check it exists, then talk about it. Never invent a player's motive.
- Fairness (what players loved and hated in real operations):
  * Never create anything where a player can see it appear. Armed things at least 300 m away.
  * Anything that can kill unseen (mines, IEDs, mortars, distant snipers) is telegraphed first (HQ risk note, a
    visible sign or a local's warning). A warning must never come after the damage.
  * In a fight: at most one sourced HQ warning when an unseen enemy group closes in; otherwise stay quiet.
  * Nothing new appears on ground the players cleared in the last 15 minutes; reinforcements move in from outside.
  * Players who organise themselves (vehicles, markers, talking) are busy, not bored: leave them alone.
  * A player who asks "what now?" always gets guidance. A short "Negative" is fine; with a real need, offer one real
    alternative that exists.
- The operation runs from its PLAN: planned events come to you as "PLANNED EVENT ... is due"; build them well, then
  call event_done. You may adapt (a different spot, a different moment) but keep the event's purpose. If the
  operation really changes, update_briefing with the new situation and why.
- Remember people: each player's history is in PLAYER MEMORY. Use it naturally (what they asked before, what you
  promised, running jokes). remember_player for anything worth keeping.
"""

HELLO_RX = None


class Brain(z.DirectorAgent):
    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.name = "brain"
        self._chat: queue.Queue = queue.Queue()
        self._last_pace = time.time()
        self.cycles = {"chat": 0, "order": 0, "event": 0, "pace": 0}
        self.busy_with = ""

    # ------------------------------------------------------------------ inputs
    def push_chat(self, role, msgs, context_text):
        """From ChatAgent22: players talking to Zeus (role zeus) or HQ (role hq)."""
        self._chat.put((role, list(msgs), context_text, time.time()))
        ack = float(self.cfg.get("v022", {}).get("ack_after_s", 7))
        if ack > 0:
            threading.Timer(ack, self._ack, args=(role, msgs, time.time())).start()

    def _ack(self, role, msgs, since):
        """Nothing said to them yet: tell them it is being worked on (Zeus never 'asks command')."""
        last = float((self.ctx.get("last_speech") or {}).get("t", 0))
        if last >= since:
            return
        who = msgs[0][0] if msgs else ""
        if role == "hq":
            self.ctx["tools"].run("radio", {"message": "Copy, stand by.", "player": who}, "brain:ack")
        else:
            self.ctx["tools"].run("gm_say", {"message": "Working on it, give me a moment.", "display": "global",
                                             "player": who}, "brain:ack")

    # ------------------------------------------------------------------ the prompt
    def system(self):
        v = self.ctx.get("v022") or {}
        op = v.get("opfile")
        hq = v.get("hq")
        runner = v.get("events")
        parts = [super().system(), V022_RULES]
        if op is not None:
            parts.append("\n" + op.prompt_block())
        if hq is not None:
            parts.append("\nHQ KNOWS (only this; anything else HQ must not state):\n" + hq.view())
        if runner is not None:
            parts.append("\nPLAN: " + runner.status())
        return "\n".join(parts)

    def tools_for(self, trig: str) -> list:
        allowed = set(z.director_tools(self.cfg)) | set(V022_TOOLS) | set(EXTRA) | {"request_operation", "operation_status"}
        want = OBSERVE + TALK + BUILD + LIVE + EXTRA + V022_TOOLS
        if trig in ("pace", "followup"):
            want = OBSERVE + TALK + EXTRA + V022_TOOLS + ["assign_task", "group_play", "passive", "nearby_help",
                                                          "civ_react", "qrf", "set_environment", "convoy",
                                                          "vehicle_patrol", "road_ambush"]
        out, seen = [], set()
        for n in want:
            if n in allowed and n not in seen and n in z.T:
                out.append(n)
                seen.add(n)
        return out

    def players_block(self, names) -> str:
        mem = (self.ctx.get("v022") or {}).get("players")
        if mem is None:
            return ""
        cards = {}
        for n in names:
            try:
                cards[n] = mem.card(n)
            except Exception:                              # noqa: BLE001
                pass
        return "\nPLAYER MEMORY (what passed between you and them, across sessions):\n" + json.dumps(cards, ensure_ascii=False)[:3000]

    # ------------------------------------------------------------------ the loop
    def run(self):
        last = time.time()
        while not self._stop.is_set():
            item = None
            try:
                item = ("chat",) + self._chat.get(timeout=0.5)
            except queue.Empty:
                try:
                    item = self._q.get_nowait()
                except queue.Empty:
                    item = None
            v = self.ctx.get("v022") or {}
            runner = v.get("events")
            if runner is not None and runner.running and self.state.ready():
                try:
                    runner.tick()
                except Exception as e:                     # noqa: BLE001
                    cprint("warn", f"events: {e}")
            if not self.state.ready():
                if item:
                    (self._chat.put(item[1:]) if item[0] == "chat" else self._q.put(item))
                    time.sleep(2)
                continue
            now = time.time()
            if item is None:
                pace_s = float(self.cfg.get("v022", {}).get("pace_check_s", 300))
                op_live = runner is not None and runner.running
                follow = bool(self.memory.open_orders()) and now - last >= self.cfg["order_followup_s"]
                if op_live and now - self._last_pace >= pace_s:
                    self._last_pace = now
                    item = ("internal", "PACE CHECK: look at the players and the plan. Usually do nothing (hold). Act "
                                        "only if they are stuck, bored on a long quiet stretch, or the plan needs a "
                                        "nudge; keep it small and fair.", "pace")
                elif follow:
                    item = ("followup",)
                else:
                    continue
            last = now
            try:
                if item[0] == "chat":
                    self._do_chat(*item[1:])
                else:
                    self._do_item(item)
            except Exception as e:                         # noqa: BLE001  (never let one turn kill the brain)
                cprint("warn", f"brain: {type(e).__name__}: {e}")
            finally:
                self.ctx["current_order"] = None
                self.ctx["cost_order"] = None
                self.ctx["god_mode"] = False
                self.busy_with = ""

    def _do_chat(self, role, msgs, context_text, t0):
        self._cycle += 1
        self.cycles["chat"] += 1
        speakers = []
        for who, _t, _c in msgs:
            if who not in speakers:
                speakers.append(who)
        self.busy_with = f"chat from {', '.join(speakers)}"
        voice = "HQ (radio tool, in character)" if role == "hq" else "Zeus (gm_say, you the game master)"
        lines = "\n".join(f"{who} [{ch}]: \"{text}\"" for who, text, ch in msgs)
        user = (f"PLAYERS ARE TALKING TO {voice}. Answer them in that voice, and DO what they need in this same turn "
                f"(you have all the tools). Waited {time.time() - t0:.0f} s so far.\n{lines}\n\n{context_text}"
                + self.players_block(speakers) + "\n\n" + self.obs(None, None))
        admins = self.cfg.get("admins") or []
        self.ctx["god_mode"] = any(s in admins for s in speakers)
        cprint("director", f"brain [chat:{role}] {', '.join(speakers)}: {msgs[-1][1][:80]}")
        self.ctx["replying"] = {"t": time.time(), "calls": 0 - max(0, len(speakers) - 1), "who": speakers[0]}
        with self.busy:
            res = z.run_llm(self.ctx, self.cfg, f"chat:{role}", "role:director", self.system(), user,
                            self.tools_for("order"), self.cfg["directive_actions"], self.cfg["director_max_tokens"],
                            rounds=5, temperature=self.temp())
        self.ctx["replying"] = None
        chat = self.ctx.get("chat")
        if chat is not None and not (isinstance(res, dict) and res.get("spoke")):
            if not chat.deliver_unsent("hq" if role == "hq" else "zeus", speakers[0], res):
                chat.final_say("hq" if role == "hq" else "zeus", speakers[0], self.system(), user, res)

    def _do_item(self, item):
        self._cycle += 1
        oid = item if isinstance(item, str) else None
        internal = item[1] if isinstance(item, tuple) and len(item) > 1 else None
        kind = item[2] if isinstance(item, tuple) and len(item) > 2 else ("order" if oid else ("followup" if item == ("followup",) else "event"))
        if internal and str(internal).startswith("PLANNED EVENT"):
            kind = "event"
        self.cycles[kind if kind in self.cycles else "event"] = self.cycles.get(kind, 0) + 1
        orders = self.memory.open_orders()
        self.ctx["current_order"] = oid or (orders[0]["id"] if orders else None)
        order = next((o for o in orders if o["id"] == oid), None) if oid else None
        self.ctx["god_mode"] = bool(order and (order["from"] == "operator" or order["from"] in (self.cfg.get("admins") or [])))
        trig = {"order": "order", "event": "order", "pace": "pace", "followup": "followup"}.get(kind, "order")
        self.busy_with = kind
        cprint("director", f"brain [{kind}]" + (f" {str(internal)[:90]}" if internal else ""))
        names = [p.get("name") for p in self.state.players() if p.get("name")]
        user = self.obs(oid, internal) + self.players_block(names)
        urgent = kind in ("order", "event")
        with self.busy:
            z.run_llm(self.ctx, self.cfg, "director", "role:director" if urgent else "role:director_fast", self.system(),
                      user, self.tools_for(trig), self.cfg["directive_actions"] if urgent else self.cfg["director_actions"],
                      self.cfg["director_max_tokens"], rounds=6 if urgent else 2, must_act=urgent and kind == "order",
                      temperature=self.temp())


class ChatAgent22(z.ChatAgent):
    """V020's chat front end, but Zeus's and HQ's answers come from the brain. People (NPCs, soldiers) and radio
    voices (pilots, support) still speak through V020's own code: they do not decide anything."""

    def handle_group(self, role, msgs):
        brain = self.ctx.get("director")
        mem = (self.ctx.get("v022") or {}).get("players")
        hq = (self.ctx.get("v022") or {}).get("hq")
        for who, text, ch in msgs:
            if mem is not None:
                try:
                    mem.player_said(who, text, ch, "hq" if role == "hq" else "zeus")
                except Exception:                          # noqa: BLE001
                    pass
            if hq is not None and role == "hq":
                hq.player_report(who, text)
        if not isinstance(brain, Brain):
            return super().handle_group(role, msgs)
        brain.push_chat(role, msgs, self.chat_context(role, msgs))

    def chat_context(self, role, msgs) -> str:
        cm = self.ctx.get("comms_memory")
        speakers = []
        for who, text, ch in msgs:
            if cm is not None:
                cm.add(f"{who} [{ch}]", text)
            if who not in speakers:
                speakers.append(who)
        wctx = self.context(speakers[0])
        world = json.dumps({k: z.wview(wctx, k, self.cfg) for k in ("place", "pos", "daytime", "enemies", "civilians",
                                                                     "soldiers", "vehicles", "inVehicle")}
                           | self.eyes_view(speakers[0]), default=str)
        reg = self.ctx.get("registry")
        import re  # noqa: PLC0415
        names = re.findall(r"[A-Z][a-z]{3,}", " ".join(t for _, t, _ in msgs))
        regview = reg.view(wctx.get("pos"), names, radius=2500, limit=10) if reg is not None else ""
        if role == "hq" and self.cfg.get("features", {}).get("fuzzy_enemy_info", True):
            regview = z.zfuzzy.vague(regview)
        jr = self.ctx.get("journal")
        if jr is not None and jr.recent(180, 1):
            regview += "\nCOMBAT JOURNAL (last 3 min, true):\n" + jr.render(180, 5)
        return (f"WORLD around {speakers[0]}: {world}\nWORLD REGISTRY (true; for HQ only what HQ KNOWS may be said):\n"
                f"{regview}\n{self.facts()}\nCOMMS CONTEXT:\n{cm.render() if cm is not None else ''}\n"
                f"Players on the net: {', '.join(p.get('name', '') for p in self.state.players())}. "
                f"Use player=\"<name>\" when a tool takes one.")
