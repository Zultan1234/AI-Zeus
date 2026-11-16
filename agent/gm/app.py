"""V021 runner (WP0 moved V020P curator/app.py here; WP1-WP8 added the acting side, gm.act.hands): watch the mission, prove
what is running, read the situation, record what Zeus WOULD do. It sends nothing to the game.

Built here, and nothing else: the controller lock, the journal, the World, the .rpt reader (V020's RptTail through
gm.legacy_api, read-only), Sensing, the ControlPlane, the Assessor, the Desk, the console and, when the key is set,
the Mind. No Bridge, no command files, no database.

What is new against V020P: every journal record and every World change goes through World.apply() and its emit map;
the settings come from zeus21.json and standing/; the lock is zeus21.lock and refuses while V020P runs.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from gm import STAGE, VERSION
from gm import config as cconfig
from gm.assess.assessor import Assessor
from gm.console import commands
from gm.console.commands import MARKERS  # noqa: F401  (V020P name)
from gm.console.console import HELP, say, stdin_reader  # noqa: F401
from gm.core.ids import new_controller_id
from gm.core.journal import Journal
from gm.core.lock import ControllerLock, LockError
from gm.act.hands import Hands
from gm.desk.desk import Desk
from gm.desk.grant import Granter
from gm.link.inbound import clean_line, newest_rpt, start_tail
from gm.mind.brief import build_brief
from gm.mind.queries import Queries
from gm.mind.slots import Slots
from gm.sense.sensing import Sensing
from gm.world.control import ControlPlane
from gm.world.state import World

AGENT_DIR = Path(__file__).resolve().parent.parent


def vt_cfg(cfg: dict) -> dict:
    return (cfg.get("sections") or cfg).get("v020_tools") or {}


class Session:
    """Everything one run holds. Built by run() / replay(); tests build it directly."""

    def __init__(self, cfg: dict, journal: Journal, clock=time.time, say=None, mind=None, inline=False):
        self.cfg, self.journal, self.clock = cfg, journal, clock
        self.say = say or (lambda role, text: None)
        self.world = World(journal)
        self.rec_app = self.world.recorder("app")
        self.rec_desk = self.world.recorder("desk")
        self.rec_assess = self.world.recorder("assess")
        self.rec_mind = self.world.recorder("mind")
        self.plane = ControlPlane(cfg, self.world.recorder("control"), clock=clock)
        # V021 WP1-WP8: the acting side. Passive until the level allows: at L0 it sends nothing, not even a query.
        self.hands = Hands(cfg, self.world, clock, self.world.recorder("act"), rec_speak=self.world.recorder("speak"),
                           rec_build=self.world.recorder("build"), rec_desk=self.world.recorder("desk"), plane=self.plane,
                           say=self.say, bridge_dir=cfg.get("bridge_dir") or None,
                           journal_dir=str(Path(journal.path).parent) if getattr(journal, "path", None) else cfg.get("journal_dir"))
        # owner 2026-11-16: V020's own tools inside V021 (gm/v020tools); off unless zeus21.json turns them on
        self.v20 = None
        vt = (cfg.get("sections") or cfg).get("v020_tools") or {}
        if vt.get("enabled"):
            try:
                from gm.v020tools import V020Tools
                self.v20 = V020Tools(AGENT_DIR, cfg, self.hands.out, say=self.say,
                                     mission_dir=vt.get("mission_dir") or cfg.get("mission_dir") or "",
                                     state_dir=vt.get("state_dir") or None)
                self.plane.v020_tools = True
                self.hands.v20 = self.v20
                self.say("sys", self.v20.status())
            except Exception as e:                     # noqa: BLE001  (V021 still runs on its own verbs)
                self.v20 = None
                self.say("warn", f"V020 tools did not load: {type(e).__name__}: {e}")
        self.sensing = Sensing(own_batches=self.hands.own_batch,
                               legacy_ok=(lambda line: True) if self.v20 is not None else None)
        self.chat: list = []
        now = clock()
        self.assessor = Assessor(cfg, now)
        self.mind = mind                       # gm.mind.calls.Mind or None
        if mind is not None and getattr(mind, "journal", None) is journal and journal is not None:
            mind.journal = self.rec_mind       # its records go through the emit map too
        self.inline = inline                   # tests: run the model synchronously
        self.desk = Desk(cfg, now, mind=mind, control=self.plane)
        self.asmt = None
        self._last_logged_phase = None
        self.results: "queue.Queue" = queue.Queue()
        self.slots = Slots(self.results)
        self.pending: dict = {}
        self.stats = {"calls": 0, "cost_usd": 0.0, "latencies": []}
        self.standing = load_standing(cfg)
        self.granter = Granter(self.hands, self.world, cfg.get("standing") or {}, say=self.say,
                               rec=self.world.recorder("desk"))
        self.hands.rc.listeners.append(self.granter.on_terminal)
        self.word_waiting: dict = {}            # Word calls in flight: ctx id -> callback(text)
        self.recalling: set = set()             # players whose memory summary is being updated
        if mind is not None and hasattr(mind, "word"):
            self.granter.word = self._ask_word
        self.granter.v20 = self.v20_order if self.v20 is not None else None

    # ------------------------------------------------------------------ the model, in the background
    def _run(self, kind: str, fn, *args):
        if self.inline:
            self.slots.run_inline(kind, fn, *args)
            self.poll(self.clock())
            return
        self.slots.run(kind, fn, *args)

    def _ask_mind(self, rec: dict, now: float):
        self.pending[rec["id"]] = rec
        self.rec_desk.write("decision_pending", id=rec["id"], trigger=rec["trigger"], t=now, phase=rec["phase"])
        self.say("game", f"ZEUS{' (shadow)' if self.hands.levels.current() < 2 else ''} {rec['id']} [{rec['trigger']}] thinking...")
        w = self.world.frozen_copy()                    # the model works on a frozen copy of the situation
        if self.asmt is None:
            self.asmt = self.assessor.assess(self.world, now)
        brief = build_brief(w, self.asmt, self.desk, self.standing, now)
        lv = self.hands.levels.current()
        if lv >= 2:                                        # V021 WP7: only when acting is licensed (WP0 briefs unchanged)
            brief["acting_level"] = lv
            brief["can_create"] = lv >= 3
            if self.v20 is not None and lv >= 3:
                brief["v020_tools"] = ", ".join(self.v20.names)
            brief["players_known"] = {p.get("name"): (self.hands.memory.get(p.get("name")).get("summary") or "")[:300]
                                      for p in self.world.alive_players()}
        if rec.get("trigger") in ("request_vehicle_field", "request_other"):
            brief["answering_request"] = dict(rec.get("line") or {})
        answer = Queries(w, self.desk, self.asmt, now).answer
        self._run("deliberate", self.mind.deliberate, rec["id"], brief, answer)

    def v20_order(self, order: str, who: str, d: dict, god: bool = False) -> str:
        """Hand one order to V020's tool loop (a worker thread); the result comes back through poll() as "v20"."""
        if self.v20 is None:
            return "not granted: the V020 tools are off"
        if self.v20.busy:
            return "not granted: the V020 tools are busy with another order"
        card = self.hands.memory.card(who) if who else {}
        context = json.dumps({"player": who, "what_they_said": (d.get("line") or {}).get("text") or "",
                              "history_with_player": card}, ensure_ascii=False)[:2500]
        self.say("game", f"ZEUS -> V020 tools: {order[:160]}")
        info = {"d": {k: d.get(k) for k in ("id", "line", "reason", "trigger")}, "who": who, "order": order}
        if self.inline:
            self.results.put(("v20", (info,), self.v20.order(order, who or "operator", god=god, context=context)))
            self.poll(self.clock())
        else:
            threading.Thread(target=lambda: self.results.put(
                ("v20", (info,), self.v20.order(order, who or "operator", god=god, context=context))),
                daemon=True, name="v020-order").start()
        return "sent to the V020 tools"

    def _v20_done(self, info: dict, res: dict):
        d, who = info["d"], info["who"]
        used = [u for u in res.get("used") or []]
        outs = res.get("outs") or []
        summary = "; ".join(f"{n}: {str(o)[:140]}" for n, o in outs)[:900]
        self.say("game", f"V020 tools {'did' if res.get('ok') else 'could not do'}: {', '.join(used) or 'nothing'}"
                         + (f" ({res.get('error')})" if res.get("error") else ""))
        self.rec_desk.write("intent", decision=d.get("id") or "v20", level=self.hands.levels.current(),
                            results=[{"verb": "v020_order", "result": (f"{'done' if res.get('ok') else 'not done'}: "
                                                                       f"{', '.join(used) or 'nothing'}")[:300]}])
        if who:
            self.hands.memory.reply(who, "zeus", f"[did with V020 tools: {', '.join(used) or 'nothing'}] "
                                                 f"{str(res.get('text') or '')[:200]}".strip())
        spoke = any(n in ("radio", "gm_say", "npc_say") for n, o in outs
                    if not str(o).startswith(("REFUSED", "INVALID", "FAILED", "tool error", "skipped")))
        if who and not spoke:
            purpose = ("tell the player in one line what was just done for them (what_happened lists the tool results); "
                       "if nothing worked, say so honestly")
            asmt = self.asmt or {}
            dd = dict(d, id=d.get("id") or "v20")
            if self.granter.word is not None:
                ctx = self.granter.word_context(dd, purpose, "word")
                ctx["what_happened"] = [summary or "nothing was done"]
                self.granter.word(ctx, lambda text, dd=dd, asmt=asmt: self.granter._said_word(text, dd, f"{dd['id']}:v20", "word", asmt))

    def _ask_word(self, ctx: dict, on_text):
        """The fast model writes one Zeus line (gm.mind.calls.Mind.word); the answer comes back through poll()."""
        key = f"w{len(self.word_waiting)}-{ctx.get('_id')}-{self.clock():.1f}"
        ctx = dict(ctx, _id=key)
        self.word_waiting[key] = on_text
        self._run("word", self.mind.word, ctx)

    def poll(self, now: float):
        """Apply finished model answers (main thread). Vetoes are checked against the present, not the brief."""
        while True:
            try:
                kind, args, res = self.results.get_nowait()
            except queue.Empty:
                return
            self._count(res)
            if kind == "deliberate":
                rec = self.pending.pop(args[0], None)
                if rec is None:
                    continue
                a = self.asmt or self.assessor.assess(self.world, now)
                fin = self.desk.finish(rec, res, a, self.world, now)
                if rec.get("trigger") in ("request_other", "request_vehicle_field") and fin.get("outcome") not in ("ACT", "SPEAK") \
                        and self.hands.levels.current() >= 2:
                    if self.v20 is not None and vt_cfg(self.cfg).get("fallback_for_requests", True) \
                            and (rec.get("line") or {}).get("text"):
                        # owner 2026-11-16: what V021's own verbs cannot do, V020's tools try
                        self.v20_order(f"{(rec.get('line') or {}).get('who')} asked: {(rec.get('line') or {}).get('text')}",
                                       str((rec.get("line") or {}).get("who") or ""), fin)
                    else:
                        self.granter.reply_unmet(fin, a)          # a player asked: never leave him without an answer
                sd = fin.get("standdown_declared")
                if sd:
                    self.assessor.mind_standdown(now, sd.get("for_s"), sd.get("why"))
                self._log_decision(fin)
            elif kind == "v20":
                self._v20_done(args[0], res if isinstance(res, dict) else {})
            elif kind == "recall":
                self.recalling.discard(str(args[0].get("player")))
                if isinstance(res, dict) and not res.get("error"):
                    self.hands.memory.set_summary(args[0].get("player"), res.get("summary"), res.get("facts"), res.get("upto"))
            elif kind == "word":
                cb = self.word_waiting.pop(args[0].get("_id"), None)
                if cb is not None:
                    cb((res or {}).get("text") if isinstance(res, dict) else None)
            elif kind == "interpret":
                line = args[0]
                self.rec_mind.write("interpretation", t=now, line={k: line.get(k) for k in ("who", "text", "channel")},
                                    result=res)
                a = self.asmt or self.assessor.assess(self.world, now)
                if (not res.get("error") and res.get("addressee") == "teammates" and line.get("channel") == "global"
                        and len(self.world.alive_players()) <= 1):
                    res = dict(res, addressee="zeus", note="alone on the server: global chat is for Zeus")   # V021
                if not res.get("error") and res.get("addressee") in ("zeus", "hq"):           # V021: the player's history
                    who = str(line.get("who"))
                    self.hands.memory.player_said(who, str(line.get("text")), str(line.get("channel")), res["addressee"])
                    if self.mind is not None and hasattr(self.mind, "recall") and self.hands.memory.needs_summary(who) \
                            and who not in self.recalling:
                        self.recalling.add(who)
                        self._run("recall", self.mind.recall, self.hands.memory.summary_input(who))
                if res.get("act") == "report" and not res.get("error"):
                    self.hands.voice.player_report(str(line.get("who")), str(line.get("text")), str(line.get("channel")),
                                                   str(res.get("about") or ""))
                rec = self.desk.on_interpretation(line, res, a, self.world, now)
                if rec and rec.get("outcome") == "PENDING":
                    self._ask_mind(rec, now)
                elif rec:
                    self._log_decision(rec)

    def _count(self, res: dict):
        if not isinstance(res, dict):
            return
        n = len(res.get("calls") or []) if "calls" in res else (1 if "latency_s" in res else 0)
        self.stats["calls"] += n
        self.stats["cost_usd"] += float(res.get("cost_usd") or 0)
        if res.get("latency_s") is not None:
            self.stats["latencies"].append(float(res["latency_s"]))

    def _log_decision(self, d: dict):
        if d.get("outcome") in ("ACT", "SPEAK") and self.hands.levels.current() >= 2:
            g = self.granter.grant(d, self.asmt or {}, self.clock())
            if g:
                d = dict(d, granted=g, result="; ".join(f"{x['verb']}: {x['result']}" for x in g))
        self.rec_desk.write("decision", **d)
        extra = ""
        if d.get("intents"):
            extra = " | " + "; ".join(f"{i.get('verb')} {i.get('group') or i.get('voice') or ''} -> "
                                      f"{i.get('destination') or i.get('purpose') or ''}"
                                      + (f" [VETO {','.join(str(v['veto']) for v in i.get('vetoes') or [])}]"
                                         if i.get("vetoes") else "") for i in d["intents"])
        live = bool(d.get("granted"))
        self.say("game", f"ZEUS{'' if live else ' (shadow)'} {d['id']} [{d['trigger']}] {'WOULD ' if d['outcome'] in ('ACT', 'SPEAK') and not live else ''}"
                         f"{d['outcome']}: {d.get('reason', '')}{extra}")
        if d.get("read"):
            self.say("sys", f"   read: {d['read']}")
        for x in d.get("granted") or []:
            self.say("sys", f"   {x['verb']}: {x['result']}")

    # ------------------------------------------------------------------ read the situation, decide (shadow)
    def think(self, now: float, journal_it: bool):
        a = self.assessor.assess(self.world, now)
        self.asmt = a
        changed = a["phase"] != self._last_logged_phase
        if journal_it or changed:
            self.rec_assess.write("assessment", t=now, phase=a["phase"], belief=a["belief"], features=a["features"],
                                  standdown=a["standdown"], drought=a["drought"], evidence=a["contact_evidence"],
                                  data_age_s=a["data_age_s"])
        if changed:
            if self._last_logged_phase is not None:
                self.say("sys", f"phase: {self._last_logged_phase} -> {a['phase']}")
            self._last_logged_phase = a["phase"]
        for d in self.desk.tick(a, self.world, now):
            if d["outcome"] == "PENDING":
                self._ask_mind(d, now)
            else:
                self._log_decision(d)
        self.poll(now)
        return a

    def marker(self, kind: str, text: str):
        now = self.clock()
        self.world.mark(now, kind, text, phase=self.asmt["phase"] if self.asmt else None, by="desk")
        self.assessor.host_marker(kind, now)
        return f"marked {kind}" + (f": {text}" if text else "")

    def phase_text(self) -> str:
        return commands.phase_text(self)

    def feed(self, line: str) -> list:
        out = []
        if self.v20 is not None:
            try:
                self.v20.feed(line)
            except Exception as e:                     # noqa: BLE001
                self.say("warn", f"V020 tools: a line was not understood: {type(e).__name__}: {e}")
        for obs in self.sensing.feed(line):
            self.plane.observe(obs)
            self.hands.on_obs(obs)
            if obs["type"] in ("situation", "event", "chat", "tension", "places"):
                self.world.observe(obs, self.clock(), by="sense")        # journals chat / event / ... first
                if obs["type"] == "chat" and self.mind is not None and obs.get("is_player"):
                    last = [c["text"] for _, c in list(self.world.chat)[:-1] if c.get("who") == obs.get("who")][-3:]
                    self._run("interpret", self.mind.interpret, obs, last)
                if obs["type"] == "situation":
                    self.think(self.clock(), journal_it=True)
            if obs["type"] == "chat":
                self.chat = (self.chat + [obs])[-30:]
            elif obs["type"] == "chat_ignored":
                self.world.apply_record("chat_ignored", "sense", who=obs["who"], reason=obs["reason"], text=obs["text"])
            out.append(obs)
        return out

    def act_step(self, now: float | None = None):
        """The acting side's step (main thread): link mode, reconcile, executor, self-test, population."""
        now = self.clock() if now is None else now
        if now - getattr(self, "_last_act", -1e9) < 0.25:
            return
        self._last_act = now
        v = self.plane.verdict(now)[0]
        self.hands.step(lock_ok=self.plane.lock_held, isolated=v.startswith("ISOLATED"), not_isolated=v.startswith("NOT"))

    def census_text(self) -> str:
        return commands.census_text(self)

    def command(self, text: str) -> str | None:
        """Console command -> text to print, or None for /quit."""
        return commands.handle(self, text)


def load_standing(cfg: dict) -> str:
    """HQ's standing knowledge (standing/hq_brief.json; empty by default in V021)."""
    p = Path(cfg.get("mind", {}).get("standing_brief_file") or (AGENT_DIR / "standing" / "hq_brief.json"))
    if not p.is_absolute():
        p = AGENT_DIR / p
    try:
        return str(json.loads(p.read_text(encoding="utf-8")).get("text") or "")
    except (OSError, ValueError):
        return ""


def check(cfg: dict) -> int:
    """--check (check_v021.bat): what V021 would use, without taking the lock or reading the game. Sends nothing."""
    say("sys", f"AI Zeus {VERSION} {STAGE} - configuration check (takes no lock, reads no game log, sends nothing)")
    say("ok", "configuration: zeus21.json and standing/*.json are valid")
    rpt = newest_rpt(cfg["rpt_dir"])
    say("sys", f"rpt folder: {cfg['rpt_dir']} ({'exists' if Path(cfg['rpt_dir']).exists() else 'MISSING'}); newest .rpt: {rpt or 'none'}")
    md = Path(cfg["mission_dir"]) if cfg["mission_dir"] else None
    say("sys", f"mission folder: {md} ({'exists' if md and md.exists() else 'MISSING'})")
    if md and md.exists():
        need = ["aizeus20p.sqf", "aizeus20p_init.sqf", "aizeus21_init.sqf", "aizeus21_gate.sqf", "aizeus21_verbs.sqf",
                "aizeus21_query.sqf", "aizeus21_sense.sqf", "aizeus21_packs.sqf"]
        miss = [n for n in need if not (md / n).exists()]
        say("ok" if not miss else "warn", "control-plane mission files: " + ("present" if not miss else "MISSING " + ", ".join(miss)))
        init = (md / "init.sqf").read_text(encoding="utf-8", errors="replace") if (md / "init.sqf").exists() else ""
        say("ok" if 'execVM "aizeus21_init.sqf"' in init else "warn",
            "init.sqf loads the V021 gate: " + ("yes" if 'execVM "aizeus21_init.sqf"' in init else "NO"))
    say("sys", f"journal folder: {cfg['journal_dir']}")
    say("sys", f"command folder (the game's extension reads it): {cfg.get('bridge_dir') or '?'}; acting level cap: "
               f"{cfg['max_level']} (0 watch, 1 link, 2 speak and direct, 3 create)")
    lock = ControllerLock(cfg["lock_path"], cfg["agents_root"], "check-only", AGENT_DIR)
    found = lock.conflicts()
    if found:
        for c in found:
            say("warn", "another controller: " + c["text"])
    else:
        say("ok", f"no other controller found (checked {cfg['agents_root']}\\*\\zeus.pid and the lock files beside "
                  f"{cfg['lock_path']})")
    return 1 if found else 0


def replay(cfg: dict, path: str) -> int:
    """--replay <file.rpt>: run an existing log through Sensing and the ControlPlane (no lock: touches no game)."""
    cid = new_controller_id()
    j = Journal(Path(cfg["journal_dir"]), cid)
    s = Session(cfg, j)
    s.rec_app.write("session_start", mode="replay", source=str(path), version=VERSION, stage=STAGE)
    n = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = clean_line(raw)
            if line:
                s.feed(line)
                n += 1
    for a in s.plane.take_alarms()[:40]:
        say("warn", a)
    say("sys", f"replayed {n} lines from {path}; journal {j.path}")
    say("sys", "note: in a replay the status age is measured from now, so 'status report' shows UNKNOWN")
    print(s.plane.render())
    s.rec_app.write("session_end", mode="replay")
    j.close()
    return 0


def run(cfg: dict) -> int:
    cid = new_controller_id()
    journal = Journal(Path(cfg["journal_dir"]), cid)
    boot = World(journal)                        # records written before the Session exists go through apply too
    boot.apply_record("session_start", "app", mode="live", controller=cid, version=VERSION, stage=STAGE,
                      pid=os.getpid(), python=sys.version.split()[0], rpt_dir=cfg["rpt_dir"],
                      mission_dir=cfg["mission_dir"], lock_path=cfg["lock_path"],
                      expected_switches=cfg["expected_switches"])
    lock = ControllerLock(cfg["lock_path"], cfg["agents_root"], cid, AGENT_DIR)
    try:
        lock.acquire()
    except LockError as e:
        for c in e.conflicts:
            say("warn", "REFUSING TO START - " + c["text"])
        boot.apply_record("lock_refused", "app", conflicts=e.conflicts)
        journal.close()
        return 2
    mind = None
    from gm.mind.client import have_key
    if cfg["mind"].get("enabled") and have_key():
        from gm.mind import client as mclient
        from gm.mind.calls import Mind
        mind = Mind(cfg, mclient.ModelClient(cfg["mind"]["model"]), journal=journal)
    session = Session(cfg, journal, say=say, mind=mind)
    plane = session.plane
    plane.set_conflicts([], True)
    say("ok", f"AI Zeus {VERSION} {STAGE} | controller {cid} | lock {cfg['lock_path']}")
    say("sys", f"acting levels: max {cfg['max_level']} (0 watch, 1 link, 2 speak and direct, 3 create). The self-test runs by "
               "itself once the mission is ISOLATED and licenses each level; until then decisions are shown as WOULD")
    say("sys", f"journal: {journal.path}")
    rpt = newest_rpt(cfg["rpt_dir"])
    if not rpt:
        say("warn", f"no .rpt in {cfg['rpt_dir']} yet - start Arma; the reader picks up the newest log within 5 s")
    lines: queue.Queue = queue.Queue()
    start_tail(cfg["rpt_dir"], lines)
    plane.register("rpt_reader", "zeus5.runtime.RptTail (read-only)")
    plane.register("sensing", "gm.sense.sensing.Sensing")
    plane.register("journal", str(journal.path))
    plane.register("lock", cfg["lock_path"])
    console: queue.Queue = queue.Queue()
    if sys.stdin is not None:
        threading.Thread(target=stdin_reader, args=(console,), daemon=True, name="console").start()
    plane.register("console", "stdin")
    plane.register("assessor", "gm.assess.assessor.Assessor (rules, no model)")
    plane.register("desk", "gm.desk.desk.Desk (decides; gm.desk.grant turns allowed intents into actions)")
    plane.register("hands", "gm.act (gate link, executor, reconcile, self-test, voice, population)")
    if mind is not None:
        plane.register("mind", f"gm.mind.calls.Mind ({cfg['mind']['model']}; returns data only)")
        say("ok", f"model ON: {cfg['mind']['model']} (decisions thinking on, chat reading off). /mind for cost and times")
    else:
        say("warn", "model OFF: no DEEPSEEK_API_KEY (start_v021.bat) - check-ins are recorded as HOLD no_model_yet")
    say("sys", "type /status for the control report, /help for commands")
    last_scan = last_report = last_think = time.time()
    last_verdict = None
    try:
        while True:
            try:
                while True:
                    session.feed(lines.get_nowait())
            except queue.Empty:
                pass
            for a in plane.take_alarms():
                say("warn", a)
            now = time.time()
            session.act_step(now)
            if now - last_think >= 1.0:                     # scheduled check-ins fire between situation reports
                last_think = now
                session.think(now, journal_it=False)
            else:
                session.poll(now)                           # model answers arrive in between
            if now - last_scan >= float(cfg["rescan_controllers_s"]):
                last_scan = now
                plane.set_conflicts(lock.conflicts(), lock.still_ours())
            v = plane.verdict(now)[0]
            if v != last_verdict or now - last_report >= float(cfg["report_every_s"]):
                if v != last_verdict:
                    say("ok" if v.startswith("ISOLATED") else "warn", f"verdict: {v}  (/status for details)")
                    session.rec_app.write("verdict", verdict=v)
                last_verdict, last_report = v, now
            try:
                while True:
                    text = console.get_nowait()
                    if not text:
                        continue
                    out = session.command(text)
                    if out is None:
                        raise KeyboardInterrupt
                    print(out, flush=True)
            except queue.Empty:
                pass
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        session.rec_app.write("final_report", verdict=plane.verdict()[0], rows=plane.rows())
        session.rec_app.write("session_end", mode="live")
        lock.release()
        journal.close()
        say("sys", "stopped; lock released")
    return 0


CHECK_BRIEF = {"phase": "movement", "features": {"quiet_for_s": 330, "drought": True, "players": 1, "mean_speed_kmh": 45},
               "players": [{"name": "mahdi", "in": "B_MRAP_01_F", "speed_kmh": 45, "where": "900 m E of Telos"}],
               "enemy_groups": [{"handle": "E2", "kind": "infantry", "strength": "3-5", "from_players": "1100 m NE",
                                 "where": "600 m W of Kalithea", "state": "safe / patrolling",
                                 "it_knows_about_players": 0, "players_have_seen_it": False},
                                {"handle": "E4", "kind": "infantry", "strength": "6-9", "from_players": "2300 m E",
                                 "where": "900 m SE of Kalithea", "state": "safe / holding",
                                 "it_knows_about_players": 0, "players_have_seen_it": False}],
               "hq_knows": "Russian infantry holds Kalithea; strength unknown.", "vetoes_now": [], "recent_decisions": []}


def model_check(cfg: dict) -> int:
    """--model-check (model_check_v021.bat): two small model calls (one chat reading, one decision on a made-up
    brief). Touches nothing in the game and takes no lock. Prints response times, cost and the answers."""
    from gm.mind import client as mclient
    from gm.mind.calls import Mind
    if not mclient.have_key():
        say("warn", "model OFF: no DEEPSEEK_API_KEY - run this through start_v021.bat (model_check_v021.bat does)")
        return 1
    j = Journal(Path(cfg["journal_dir"]), new_controller_id(), prefix="modelcheck")
    mind = Mind(cfg, mclient.ModelClient(cfg["mind"]["model"]), journal=World(j).recorder("mind"))
    say("sys", f"model check: {cfg['mind']['model']} - 1) reading a chat line (thinking off, limit "
               f"{cfg['mind']['interpret_deadline_s']} s)")
    r = mind.interpret({"who": "mahdi", "text": "Overlord, anything behind us?", "channel": "side"}, [])
    if r.get("error"):
        say("warn", f"chat reading FAILED: {r['error']}")
    else:
        say("ok", f"chat reading: {r['latency_s']} s, ${r['cost_usd']} -> addressee {r['addressee']}, act {r['act']}, "
                  f"topic {r['topic']}, confidence {r['confidence']}")
    say("sys", f"2) a decision on a made-up quiet drive (thinking {'on' if cfg['mind']['reason_thinking'] else 'off'}, limit {cfg['mind']['deliberate_deadline_s']} s, "
               "no queries allowed)")
    old = dict(cfg["mind"])
    cfg["mind"]["max_rounds"] = 0
    try:
        d = mind.deliberate("CHECK", CHECK_BRIEF, lambda q: {"error": "no queries in the check"})
    finally:
        cfg["mind"].update(old)
    if d.get("decided_by") == "mind":
        f = d["final"]
        say("ok", f"decision: {d['latency_s']} s, ${d['cost_usd']} -> {f['decision']} | read: {f['read']}")
        for i in f["intents"]:
            say("game", f"   intent: {json.dumps(i)[:200]}")
        if f["decision"] == "HOLD":
            say("game", f"   hold: {json.dumps(f['hold'])[:200]}")
    else:
        say("warn", f"decision FAILED: {d.get('reason')} (after {d.get('latency_s')} s)")
    say("sys", f"journal: {j.path}")
    j.close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AI Zeus V021 (WP0-WP8): watches, decides and acts at the licensed level")
    ap.add_argument("--check", action="store_true", help="check configuration and other controllers, then exit")
    ap.add_argument("--replay", metavar="RPT", help="run an existing .rpt file through the sensors and print the report")
    ap.add_argument("--config", metavar="JSON", help="another zeus21.json")
    ap.add_argument("--model-check", action="store_true", help="two small model calls; touches nothing in the game")
    a = ap.parse_args(argv)
    try:
        cfg = cconfig.load(Path(a.config) if a.config else None)
    except cconfig.ConfigError as e:
        say("warn", f"REFUSING TO START - configuration problem: {e}")
        return 3
    if a.check:
        return check(cfg)
    if a.model_check:
        return model_check(cfg)
    if a.replay:
        return replay(cfg, a.replay)
    return run(cfg)

