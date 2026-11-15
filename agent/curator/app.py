"""Stage P0 runner: watch the mission, prove what is running, send nothing.

Built here, and nothing else: the controller lock, the journal, the .rpt reader (V020's RptTail, read-only), Sensing,
the ControlPlane and a small console. No Bridge, no model client, no API key, no database.
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from curator import STAGE, VERSION
from curator import config as cconfig
from curator.assess import Assessor
from curator.brief import Queries, build_brief
from curator.control import ControlPlane
from curator.desk import Desk
from curator.world import World
from curator.journal import Journal, new_controller_id
from curator.lock import ControllerLock, LockError
from curator.sensing import Sensing

MARKERS = ("fun", "funend", "boring", "good", "bad")

HELP = """
  Curator prototype V020P, stage P3b (shadow): it WATCHES ONLY. It sends nothing to the game. The model (when the
  key is set in start_v020p.bat) only returns decisions; they are shown as what Zeus WOULD do.
  Host markers (type them the moment something happens; text after them is optional):
    /fun      players started having fun (stunts, racing...)      /funend   the fun stopped
    /boring   it is boring right now     /good   Zeus did/said something good     /bad   ...something bad
  /phase    what Zeus thinks is happening now (phase, quiet time, stand-down)
  /decisions   Zeus's last decisions          /why <Dn>   the full record of one decision
  /mind     the model: on or off, calls, cost, response times
  /status   full control report (what runs, what is switched off, what is unknown)
  /census   the last census of non-player groups and vehicles, and what changed
  /chat     the last chat lines it heard (with channel; engine callouts are dropped)
  /note <text>   write a note into the session journal (e.g. "driving past E2 now")
  /journal  where the journal file is
  /help  /quit
"""

ROLE_COL = {"warn": "\033[91m", "ok": "\033[92m", "sys": "\033[90m", "game": "\033[35m", "RESET": "\033[0m"}
if os.name == "nt":
    os.system("")


def say(role: str, text: str):
    ts = time.strftime("%H:%M:%S")
    col, rst = ROLE_COL.get(role, ""), ROLE_COL["RESET"]
    try:
        print(f"{col}{ts} [{role.upper():<4}]{rst} {text}", flush=True)
    except UnicodeEncodeError:
        print(f"{ts} [{role.upper():<4}] {text.encode('ascii', 'replace').decode()}", flush=True)


def newest_rpt(rpt_dir: str):
    fs = glob.glob(os.path.join(rpt_dir or "", "*.rpt"))
    return max(fs, key=os.path.getmtime) if fs else None


class Session:
    """Everything one run of the prototype holds. Built by run() / replay(); tests build it directly."""

    def __init__(self, cfg: dict, journal: Journal, clock=time.time, say=None, mind=None, inline=False):
        self.cfg, self.journal, self.clock = cfg, journal, clock
        self.say = say or (lambda role, text: None)
        self.sensing = Sensing()
        self.plane = ControlPlane(cfg, journal, clock=clock)
        self.chat: list = []
        now = clock()
        self.world = World()
        self.assessor = Assessor(cfg, now)
        self.mind = mind                       # curator.mind.Mind or None (P3a behaviour)
        self.inline = inline                   # tests: run the model synchronously
        self.desk = Desk(cfg, now, mind=mind, control=self.plane)
        self.asmt = None
        self._last_logged_phase = None
        self.results: "queue.Queue" = queue.Queue()
        self.pending: dict = {}
        self.stats = {"calls": 0, "cost_usd": 0.0, "latencies": []}
        self.standing = load_standing(cfg)

    # ------------------------------------------------------------------ the model, in the background
    def _run(self, kind: str, fn, *args):
        if self.inline:
            self.results.put((kind, args, fn(*args)))
            self.poll(self.clock())
            return
        def job():
            try:
                res = fn(*args)
            except Exception as e:                      # never kill the watcher
                res = {"decided_by": "policy", "reason": f"mind_unavailable: {type(e).__name__}: {e}"[:200]} \
                    if kind == "deliberate" else {"error": f"{type(e).__name__}: {e}"[:200]}
            self.results.put((kind, args, res))
        threading.Thread(target=job, daemon=True, name=f"mind-{kind}").start()

    def _ask_mind(self, rec: dict, now: float):
        self.pending[rec["id"]] = rec
        self.journal.write("decision_pending", id=rec["id"], trigger=rec["trigger"], t=now, phase=rec["phase"])
        self.say("game", f"ZEUS (shadow) {rec['id']} [{rec['trigger']}] thinking...")
        w = copy.deepcopy(self.world)                   # the model works on a frozen copy of the situation
        if self.asmt is None:
            self.asmt = self.assessor.assess(self.world, now)
        brief = build_brief(w, self.asmt, self.desk, self.standing, now)
        if rec.get("trigger") == "request_vehicle_field":
            brief["answering_request"] = dict(rec.get("line") or {})
        answer = Queries(w, self.desk, self.asmt, now).answer
        self._run("deliberate", self.mind.deliberate, rec["id"], brief, answer)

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
                sd = fin.get("standdown_declared")
                if sd:
                    self.assessor.mind_standdown(now, sd.get("for_s"), sd.get("why"))
                self._log_decision(fin)
            elif kind == "interpret":
                line = args[0]
                self.journal.write("interpretation", t=now, line={k: line.get(k) for k in ("who", "text", "channel")},
                                   result=res)
                a = self.asmt or self.assessor.assess(self.world, now)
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
        self.journal.write("decision", **d)
        extra = ""
        if d.get("intents"):
            extra = " | " + "; ".join(f"{i.get('verb')} {i.get('group') or i.get('voice') or ''} -> "
                                      f"{i.get('destination') or i.get('purpose') or ''}"
                                      + (f" [VETO {','.join(str(v['veto']) for v in i.get('vetoes') or [])}]"
                                         if i.get("vetoes") else "") for i in d["intents"])
        self.say("game", f"ZEUS (shadow) {d['id']} [{d['trigger']}] {'WOULD ' if d['outcome'] in ('ACT', 'SPEAK') else ''}"
                         f"{d['outcome']}: {d.get('reason', '')}{extra}")
        if d.get("read"):
            self.say("sys", f"   read: {d['read']}")

    # ------------------------------------------------------------------ P3: read the situation, decide (shadow)
    def think(self, now: float, journal_it: bool):
        a = self.assessor.assess(self.world, now)
        self.asmt = a
        changed = a["phase"] != self._last_logged_phase
        if journal_it or changed:
            self.journal.write("assessment", t=now, phase=a["phase"], belief=a["belief"], features=a["features"],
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
        self.world.mark(now, kind, text)
        self.assessor.host_marker(kind, now)
        self.journal.write("host_marker", t=now, marker=kind, text=text,
                           phase=self.asmt["phase"] if self.asmt else None)
        return f"marked {kind}" + (f": {text}" if text else "")

    def phase_text(self) -> str:
        a = self.asmt
        if not a:
            return "no assessment yet (waiting for the mission's situation report, every 10 s)"
        f = a["features"]
        sd = a["standdown"]
        return (f"phase {a['phase']} {a['belief']} | quiet for {f['since_event_s']} s | speed {f['mean_speed_kmh']} km/h"
                f" | in vehicle {f['in_vehicle']}/{f['players']} | nearest enemy {f['nearest_enemy']}"
                f" | aware {f['aware_groups']} | stand-down {sd['source'] + ' (' + str(sd['evidence']) + ')' if sd else 'no'}"
                f" | drought {a['drought']} | data {a['data_age_s']} s old")

    def feed(self, line: str) -> list:
        out = []
        for obs in self.sensing.feed(line):
            self.plane.observe(obs)
            if obs["type"] in ("situation", "event", "chat", "tension", "places"):
                self.world.observe(obs, self.clock())
                if obs["type"] == "chat" and self.mind is not None and obs.get("is_player"):
                    last = [c["text"] for _, c in list(self.world.chat)[:-1] if c.get("who") == obs.get("who")][-3:]
                    self._run("interpret", self.mind.interpret, obs, last)
                if obs["type"] == "situation":
                    self.think(self.clock(), journal_it=True)
            if obs["type"] == "chat":
                self.chat = (self.chat + [obs])[-30:]
                self.journal.write("chat", who=obs["who"], text=obs["text"], channel=obs["channel"],
                                   is_player=obs["is_player"])
            elif obs["type"] == "chat_ignored":
                self.journal.write("chat_ignored", who=obs["who"], reason=obs["reason"], text=obs["text"])
            elif obs["type"] == "event":
                self.journal.write("event", event=obs["event"], actor=obs.get("actor"), data=obs.get("data"))
            out.append(obs)
        return out

    def census_text(self) -> str:
        c = self.plane.census_last
        if not c:
            return "no census yet (the mission sends one at start and every 60 s)"
        lines = [f"census #{c.get('seq')} epoch {c.get('epoch')} at mission time {c.get('time')}: "
                 f"{len(c.get('groups') or [])} non-player groups, {len(c.get('vehicles') or [])} vehicles"]
        for g in (c.get("groups") or [])[:25]:
            lines.append(f"  {str(g.get('name', ''))[:14]:<14} {g.get('id'):<8} {g.get('side'):<5} alive {g.get('alive'):<3} wps {g.get('wps')} "
                         f"key {g.get('key') or '-':<6} play {g.get('play') or '-'} at {g.get('pos')}")
        if self.plane.unattributed:
            lines.append("unattributed changes this run:")
            lines += [f"  {d['text']}" for d in self.plane.unattributed[-10:]]
        return "\n".join(lines)

    def command(self, text: str) -> str | None:
        """Console command -> text to print, or None for /quit."""
        parts = text.strip().split(None, 1)
        cmd = parts[0].lstrip("/").lower() if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        if cmd in ("quit", "exit"):
            return None
        if cmd in ("status", "s"):
            return self.plane.render()
        if cmd == "census":
            return self.census_text()
        if cmd == "chat":
            return "\n".join(f"  [{c['channel']}] {c['who']}: {c['text']}" for c in self.chat[-12:]) or "no chat yet"
        if cmd == "note":
            self.journal.write("host_note", text=arg)
            return f"noted: {arg}"
        if cmd == "fun" and arg.strip().lower() in ("end", "stop", "over", "off", "done"):
            cmd, arg = "funend", ""                 # typed '/fun end' in game 2026-11-15
        if cmd in MARKERS:
            return self.marker(cmd, arg)
        if cmd == "phase":
            return self.phase_text()
        if cmd == "mind":
            lat = sorted(self.stats["latencies"])
            p90 = lat[int(0.9 * (len(lat) - 1))] if lat else None
            return (f"model {'ON (' + self.cfg['mind']['model'] + ')' if self.mind else 'OFF (no key in start_v020p.bat)'}"
                    f" | calls {self.stats['calls']} | cost ${self.stats['cost_usd']:.4f} | decision time p90 {p90} s"
                    f" | in flight {self.desk.in_flight or '-'} | prepared moves {len(self.desk.prepared)}")
        if cmd == "why":
            d = next((x for x in self.desk.decisions if x["id"].lower() == arg.strip().lower()), None)
            return json.dumps(d, indent=1, default=str)[:3000] if d else f"no decision {arg!r}"
        if cmd == "decisions":
            ds = self.desk.decisions[-8:]
            return "\n".join(f"  {d['id']} {time.strftime('%H:%M:%S', time.localtime(d['t']))} [{d['trigger']}] "
                             f"{d['outcome']} ({d['decided_by']}): {d.get('reason', '')}" for d in ds) or "no decisions yet"
        if cmd == "journal":
            return str(self.journal.path)
        if not text.startswith("/"):
            return "stage P0 takes no orders - it only watches. /help"
        return HELP


def load_standing(cfg: dict) -> str:
    """HQ's standing brief (owner-written; option B, 2026-11-15). The GM knows what HQ was told."""
    p = Path(cfg.get("mind", {}).get("standing_brief_file") or "standing_brief.json")
    if not p.is_absolute():
        p = Path(__file__).resolve().parent.parent / p
    try:
        return str(json.loads(p.read_text(encoding="utf-8")).get("text") or "")
    except (OSError, ValueError):
        return ""


def _stdin_reader(q: queue.Queue):
    try:
        for ln in sys.stdin:
            q.put(ln.strip())
    except Exception:
        pass


def check(cfg: dict) -> int:
    """--check: what the prototype would use, without taking the lock or reading the game."""
    say("sys", f"Curator {VERSION} stage {STAGE} - configuration check (takes no lock, reads no game log)")
    rpt = newest_rpt(cfg["rpt_dir"])
    say("sys", f"rpt folder: {cfg['rpt_dir']} ({'exists' if Path(cfg['rpt_dir']).exists() else 'MISSING'}); newest .rpt: {rpt or 'none'}")
    md = Path(cfg["mission_dir"]) if cfg["mission_dir"] else None
    say("sys", f"mission folder: {md} ({'exists' if md and md.exists() else 'MISSING'})")
    if md and md.exists():
        need = ["aizeus20p.sqf", "aizeus20p_init.sqf"]
        miss = [n for n in need if not (md / n).exists()]
        say("ok" if not miss else "warn", "prototype mission files: " + ("present" if not miss else "MISSING " + ", ".join(miss)))
    say("sys", f"journal folder: {cfg['journal_dir']}")
    lock = ControllerLock(cfg["lock_path"], cfg["agents_root"], "check-only", Path(__file__).resolve().parent.parent)
    found = lock.conflicts()
    if found:
        for c in found:
            say("warn", "another controller: " + c["text"])
    else:
        say("ok", f"no other controller found (checked {cfg['agents_root']}\\*\\zeus.pid and {cfg['lock_path']})")
    return 1 if found else 0


def replay(cfg: dict, path: str) -> int:
    """--replay <file.rpt>: run an existing log through Sensing and the ControlPlane (no lock: touches no game)."""
    from zeus5.runtime import STRIP_TS
    cid = new_controller_id()
    j = Journal(Path(cfg["journal_dir"]), cid)
    j.write("session_start", mode="replay", source=str(path), version=VERSION, stage=STAGE)
    s = Session(cfg, j)
    n = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = STRIP_TS.sub("", raw.rstrip("\r\n")).strip()
            if len(line) >= 2 and line[0] == '"' and line[-1] == '"':
                line = line[1:-1].replace('""', '"')
            if line.startswith(("AIZ", "Error", "File ")):
                s.feed(line)
                n += 1
    for a in s.plane.take_alarms()[:40]:
        say("warn", a)
    say("sys", f"replayed {n} lines from {path}; journal {j.path}")
    say("sys", "note: in a replay the status age is measured from now, so 'status report' shows UNKNOWN")
    print(s.plane.render())
    j.write("session_end", mode="replay")
    j.close()
    return 0


def run(cfg: dict) -> int:
    from zeus5.runtime import RptTail          # read-only: tails the newest .rpt; constructs nothing that sends
    cid = new_controller_id()
    journal = Journal(Path(cfg["journal_dir"]), cid)
    journal.write("session_start", mode="live", controller=cid, version=VERSION, stage=STAGE, pid=os.getpid(),
                  python=sys.version.split()[0], rpt_dir=cfg["rpt_dir"], mission_dir=cfg["mission_dir"],
                  lock_path=cfg["lock_path"], expected_switches=cfg["expected_switches"])
    agent_dir = Path(__file__).resolve().parent.parent
    lock = ControllerLock(cfg["lock_path"], cfg["agents_root"], cid, agent_dir)
    try:
        lock.acquire()
    except LockError as e:
        for c in e.conflicts:
            say("warn", "REFUSING TO START - " + c["text"])
        journal.write("lock_refused", conflicts=e.conflicts)
        journal.close()
        return 2
    mind = None
    from curator.mind_client import have_key
    if cfg["mind"].get("enabled") and have_key():
        from curator.mind import Mind
        from curator.mind_client import ModelClient
        mind = Mind(cfg, ModelClient(cfg["mind"]["model"]), journal=journal)
    session = Session(cfg, journal, say=say, mind=mind)
    plane = session.plane
    plane.set_conflicts([], True)
    say("ok", f"Curator {VERSION} stage {STAGE} | controller {cid} | lock {cfg['lock_path']}")
    say("sys", "stage P3b (shadow): WATCHES ONLY - nothing is sent to the game;"
               " Zeus's decisions are shown as what it WOULD do")
    say("sys", f"journal: {journal.path}")
    rpt = newest_rpt(cfg["rpt_dir"])
    if not rpt:
        say("warn", f"no .rpt in {cfg['rpt_dir']} yet - start Arma; the reader picks up the newest log within 5 s")
    lines: queue.Queue = queue.Queue()
    RptTail(cfg["rpt_dir"], lines).start()
    plane.register("rpt_reader", "zeus5.runtime.RptTail (read-only)")
    plane.register("sensing", "curator.sensing.Sensing")
    plane.register("journal", str(journal.path))
    plane.register("lock", cfg["lock_path"])
    console: queue.Queue = queue.Queue()
    if sys.stdin is not None:
        threading.Thread(target=_stdin_reader, args=(console,), daemon=True, name="console").start()
    plane.register("console", "stdin")
    plane.register("assessor", "curator.assess.Assessor (rules, no model)")
    plane.register("desk", "curator.desk.Desk (shadow: decides, cannot send)")
    if mind is not None:
        plane.register("mind", f"curator.mind.Mind ({cfg['mind']['model']}; returns data only)")
        say("ok", f"model ON: {cfg['mind']['model']} (decisions thinking on, chat reading off). /mind for cost and times")
    else:
        say("warn", "model OFF: no DEEPSEEK_API_KEY (start_v020p.bat) - check-ins are recorded as HOLD no_model_yet")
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
                    journal.write("verdict", verdict=v)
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
        journal.write("final_report", verdict=plane.verdict()[0], rows=plane.rows())
        journal.write("session_end", mode="live")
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
    """--model-check: two small model calls (one chat reading, one decision on a made-up brief). Touches nothing in
    the game and takes no lock. Prints response times, cost and the answers; journals them as model_check."""
    from curator.mind import Mind
    from curator.mind_client import ModelClient, have_key
    if not have_key():
        say("warn", "model OFF: no DEEPSEEK_API_KEY - run this through start_v020p.bat (model_check_v020p.bat does)")
        return 1
    j = Journal(Path(cfg["journal_dir"]), new_controller_id(), prefix="modelcheck")
    mind = Mind(cfg, ModelClient(cfg["mind"]["model"]), journal=j)
    say("sys", f"model check: {cfg['mind']['model']} - 1) reading a chat line (thinking off, limit "
               f"{cfg['mind']['interpret_deadline_s']} s)")
    r = mind.interpret({"who": "mahdi", "text": "Overlord, anything behind us?", "channel": "side"}, [])
    if r.get("error"):
        say("warn", f"chat reading FAILED: {r['error']}")
    else:
        say("ok", f"chat reading: {r['latency_s']} s, ${r['cost_usd']} -> addressee {r['addressee']}, act {r['act']}, "
                  f"topic {r['topic']}, confidence {r['confidence']}")
    say("sys", f"2) a decision on a made-up quiet drive (thinking on, limit {cfg['mind']['deliberate_deadline_s']} s, "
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
    ap = argparse.ArgumentParser(description="AI Zeus Curator prototype V020P - stage P0 (watch only)")
    ap.add_argument("--check", action="store_true", help="check configuration and other controllers, then exit")
    ap.add_argument("--replay", metavar="RPT", help="run an existing .rpt file through the sensors and print the report")
    ap.add_argument("--config", metavar="JSON", help="another curator.json")
    ap.add_argument("--model-check", action="store_true", help="two small model calls; touches nothing in the game")
    a = ap.parse_args(argv)
    cfg = cconfig.load(Path(a.config) if a.config else None)
    if a.check:
        return check(cfg)
    if a.model_check:
        return model_check(cfg)
    if a.replay:
        return replay(cfg, a.replay)
    return run(cfg)
