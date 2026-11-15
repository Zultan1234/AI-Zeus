"""Step 0.5 smoke test: one hand-run move order to an existing group (default E2), through V020's existing safe
path, the mission's AIZ3 action entry (AIZ3_fnc_runAction):
  * every order carries an action id; a finished id is never run again (the mission answers ALREADY_DONE);
  * the mission can be asked for an id's status (AIZ3_fnc_qActionStatus) after a lost reply.

Rules this tool keeps (roadmap hard safety rules):
  * the action record is on disk BEFORE the command leaves;
  * a timeout never means failure: with no evidence the action stays UNKNOWN, and no new id is ever issued for it;
  * a re-send uses the SAME id (and the same command text);
  * success is claimed only on evidence: the mission's end record, then the group seen moving toward the
    destination in two probes;
  * nothing is sent unless no other agent runs, the mission is the V020P prototype mission, its status is fresh,
    and every player is far from the group and from the destination.

The command body is fixed text in this file (not written by a model): find the group by callsign, give it a registry
key, call AIZ6_fnc_moveGroup, store the result in the action's outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import queue
import sys
import threading
import time
from pathlib import Path

from curator import config as cconfig
from curator.journal import Journal, new_controller_id
from curator.lock import ControllerLock, LockError, process_info, looks_like_python
from curator.sensing import AIZ_CHUNK, BRIDGE_RE, GAP_RE, HB_RE, MARK_RE, Sensing

SKILL = "handrun_move"
BODY = """params ["_in"];
private _cs = _in get "callsign";
private _dest = _in get "dest";
private _g = grpNull;
{ if ((groupId _x) isEqualTo _cs) exitWith { _g = _x } } forEach allGroups;
if (isNull _g) then { ["SMOKE", "GROUP_NOT_FOUND", "no group with callsign " + _cs, ""] call AIZ3_fnc_fail };
private _k = [_g, "P"] call AIZ5_fnc_key;
private _r = [_k, _dest, "move"] call AIZ6_fnc_moveGroup;
["group", _k] call AIZ3_fnc_out;
["move", _r] call AIZ3_fnc_out;
if !(_r getOrDefault ["ok", false]) then { ["SMOKE", "MOVE_REFUSED", str _r, ""] call AIZ3_fnc_fail };"""

DEFAULTS = {
    "callsign": "E2",
    "toward": [17827, 18129],          # Kalithea (village centre); the order moves the group part of the way
    "meters": 300,
    "min_player_dist_m": 800,          # every player at least this far from the group AND from the destination
    "wait_report_s": 20,               # wait for the mission's end/reject record
    "status_every_s": 5, "status_for_s": 60,     # after a lost reply: ask by id (never re-send under a new id)
    "probe_every_s": 5, "probe_for_s": 90, "moved_m": 25,
    "precheck_wait_s": 75,             # status (10 s), heartbeat (10 s) and a census (60 s) must arrive
}


def destination(frm, toward, meters):
    dx, dy = toward[0] - frm[0], toward[1] - frm[1]
    d = math.hypot(dx, dy) or 1.0
    k = min(1.0, meters / d)
    return [round(frm[0] + dx * k), round(frm[1] + dy * k)]


class Feeder:
    """Turns .rpt lines into Bridge calls (as V020's own dispatch does) and keeps what the pre-checks need."""

    def __init__(self):
        from zeus5.runtime import Assembler
        self.asm = Assembler()
        self.sensing = Sensing()
        self.bridge = None
        self.hb = None              # (seq, time)
        self.status = None          # (data, time)
        self.census = None          # (data, time)
        self.mission = None
        self.begins: dict = {}      # action id -> begin record (the mission accepted it)
        self.lock = threading.Lock()

    def feed(self, line: str):
        now = time.time()
        m = AIZ_CHUNK.match(line)
        if m:
            tag, key = m.group(1), m.group(2)
            data = self.asm.feed((tag, key), int(m.group(3)), int(m.group(4)), m.group(5))
            if data is None or self.bridge is None:
                return
            if tag == "AIZ5_RES":
                self.bridge.on_reply(key, data)
            elif tag == "AIZ3_ACT":
                if data.get("event") == "begin":
                    with self.lock:
                        self.begins[key] = data
                self.bridge.on_action(key, data)
            return
        m = MARK_RE.match(line)
        if m:
            if self.bridge is not None:
                self.bridge.on_marker(m.group(1), int(m.group(2)))
            return
        m = GAP_RE.match(line)
        if m:
            if self.bridge is not None:
                self.bridge.resend(int(m.group(1)))      # same command text, so the same action id: safe
            return
        m = HB_RE.match(line)
        if m:
            with self.lock:
                self.hb = (int(m.group(1)), now)
            if self.bridge is not None:
                mode = m.group(2) if m.group(2) not in (None, "none") else None
                self.bridge.resync(int(m.group(1)), mode)
            return
        m = BRIDGE_RE.match(line)
        if m:
            if self.bridge is not None:
                self.bridge.set_mode(m.group(1))
            return
        if line.startswith(("Error", "File ")):
            if self.bridge is not None:
                self.bridge.on_line(line)
        for obs in self.sensing.feed(line):
            with self.lock:
                if obs["type"] == "status":
                    self.status = (obs["data"], now)
                elif obs["type"] == "census":
                    self.census = (obs["data"], now)
                elif obs["type"] == "mission":
                    self.mission = obs.get("name")


class SmokeMove:
    """One run. Everything outside (bridge, journal, clock, sleep, confirmation, printing) is injected so the
    offline tests can drive it with a simulated mission."""

    def __init__(self, cfg: dict, journal, bridge, feeder, confirm, say=print, clock=time.time, sleep=time.sleep):
        self.cfg, self.j, self.bridge, self.feeder = cfg, journal, bridge, feeder
        self.confirm, self.say, self.clock, self.sleep = confirm, say, clock, sleep
        self.state = None
        self.aid = None

    # ------------------------------------------------------------------ records
    def _set(self, state, evidence, **data):
        self.state = state
        self.j.write("action_state", action=self.aid, state=state, evidence=evidence, **data)
        self.say(f"  action {self.aid}: {state.upper()}  ({evidence})")

    # ------------------------------------------------------------------ pre-checks (nothing is sent before these)
    def passive_check(self, need_group: bool = True) -> str | None:
        """Checks that need nothing sent (only the log). Returns the reason to refuse, or None."""
        c = self.cfg
        st = self.feeder.status
        if not st:
            return "no prototype status from the mission yet (is the V020P mission running?)"
        data, t = st
        if self.clock() - t > 20:
            return f"the mission's last status is {round(self.clock() - t)} s old"
        name = data.get("mission") or self.feeder.mission or ""
        if "v020p" not in name.lower():
            return f"the running mission is '{name}', not the V020P prototype mission"
        sw = data.get("switches") or {}
        if any(sw.get(k) is not False for k in ("digIn", "unitCheck", "autoCleanup")):
            return f"mission loop switches are not all off: {sw}"
        if not self.feeder.hb or self.clock() - self.feeder.hb[1] > 25:
            return "no fresh bridge heartbeat (AIZ5_HB) from the mission"
        if need_group:
            if not self.feeder.census:
                return "no census yet (the mission sends one every 60 s)"
            grp = next((g for g in self.feeder.census[0].get("groups") or [] if g.get("name") == c["callsign"]), None)
            if not grp or not grp.get("alive") or not grp.get("pos"):
                return f"no living group with callsign {c['callsign']} in the census"
        return None

    def precheck(self) -> dict | None:
        c = self.cfg
        why = self.passive_check()
        if why:
            return self._refuse(why)
        data = self.feeder.status[0]
        grp = next(g for g in self.feeder.census[0].get("groups") or [] if g.get("name") == c["callsign"])
        players = self._players()
        if players is None:
            return self._refuse("could not read player positions (read-only status query got no answer)")
        frm = grp["pos"]
        dest = destination(frm, c["toward"], c["meters"])
        near = [(p["name"], round(min(math.dist(p["pos"], frm), math.dist(p["pos"], dest)))) for p in players
                if min(math.dist(p["pos"], frm), math.dist(p["pos"], dest)) < c["min_player_dist_m"]]
        if near:
            return self._refuse(f"players too close to {c['callsign']} or its destination: {near} "
                                f"(need {c['min_player_dist_m']} m)")
        plan = {"callsign": c["callsign"], "group_id": grp.get("id"), "from": frm, "dest": dest,
                "alive": grp.get("alive"), "waypoints_before": grp.get("wps"), "players": players,
                "epoch": data.get("epoch")}
        self.j.write("precheck_ok", **plan)
        return plan

    def _refuse(self, why):
        self.j.write("precheck_refused", reason=why)
        self.say("NOT SENT - " + why)
        return None

    def _players(self):
        r = self.bridge.query("[[]] call AIZ6_fnc_status", timeout=10)
        if not isinstance(r, dict) or not r.get("ok"):
            self.j.write("query", what="players", result=r)
            return None
        return [p for p in r.get("players") or [] if isinstance(p, dict) and p.get("pos")]

    # ------------------------------------------------------------------ the order
    def command_text(self, aid, plan):
        from zeus5.dsl import action_command
        return action_command(aid, SKILL, 1, BODY, {"callsign": plan["callsign"], "dest": plan["dest"]})

    def run(self) -> str:
        plan = self.precheck()
        if plan is None:
            return "refused"
        self.say(f"PLAN: move {plan['callsign']} ({plan['alive']} alive) from {plan['from']} to {plan['dest']} "
                 f"({self.cfg['meters']} m toward {self.cfg['toward']}). Players: "
                 + ", ".join(f"{p['name']} at {p['pos']}" for p in plan["players"]))
        if not self.confirm("Type YES to send this ONE move order: "):
            self.j.write("cancelled_by_host")
            self.say("cancelled - nothing sent")
            return "cancelled"
        self.aid = f"HR-{self.j.controller_id}-1"
        text = self.command_text(self.aid, plan)
        # record BEFORE send (roadmap rule; handoff 6.1/6.2)
        self._set("recorded", "written to the journal before sending", verb="move_group", plan=plan,
                  command_sha1=hashlib.sha1(text.encode()).hexdigest(), command=text)
        n = self.bridge.send(text, f"handrun {self.aid}")
        self._set("sent", f"handed to the bridge as batch {n}", batch=n)
        return self.follow(plan, text)

    def follow(self, plan, text) -> str:
        rec = self.bridge.wait_action(self.aid, self.cfg["wait_report_s"])
        if rec is None:
            if self.aid in self.feeder.begins:
                self._set("accepted", "the mission's begin record for this id")
            self._set("unknown", f"no end record within {self.cfg['wait_report_s']} s - NOT a failure")
            rec = self._status_until_known()
            if rec is None:
                self.say("  The order may or may not have run. Do NOT send a new order to this group.\n"
                         f"  Later: smoke_move_e2.bat --status {self.aid}")
                self.j.write("result", outcome="unknown", action=self.aid)
                return "unknown"
        outcome = self._report(rec)
        if outcome != "reported":
            return outcome
        return self._probe(plan, rec)

    def _report(self, rec) -> str:
        ev = rec.get("event")
        if ev == "reject":
            code = rec.get("code", "")
            if code.startswith("ALREADY_"):
                self._set("reported", f"the mission says {code}: this id already ran (not run again)", record=rec)
                return "already"
            self._set("not_executed", f"the mission refused it: {code}", record=rec)
            self.j.write("result", outcome="not_executed", code=code)
            return "not_executed"
        status = rec.get("status")
        if status == "done":
            self._set("reported", "the mission's end record says done", record=rec)
            return "reported"
        if status in ("failed",):
            self._set("failed", f"the mission's end record says failed: {rec.get('error')}", record=rec)
            self.j.write("result", outcome="failed", error=rec.get("error"))
            return "failed"
        self._set("unknown", f"end record with unexpected status {status!r}", record=rec)
        return "unknown"

    def _status_until_known(self):
        end = self.clock() + self.cfg["status_for_s"]
        while self.clock() < end:
            r = self.bridge.query(f'["{self.aid}"] call AIZ3_fnc_qActionStatus', timeout=10)
            self.j.write("status_query", action=self.aid, result=r)
            if isinstance(r, dict) and r.get("ok"):
                if not r.get("exists"):
                    self.say("  status: the mission has no record of this id yet (still UNKNOWN)")
                elif r.get("status") in ("done", "failed"):
                    r = dict(r)
                    r["event"] = "end"
                    return r
                else:
                    self.say(f"  status: {r.get('status')} (still waiting)")
            else:
                self.say("  status query got no answer (still UNKNOWN)")
            self.sleep(self.cfg["status_every_s"])
        return None

    def _probe(self, plan, rec) -> str:
        outs = rec.get("outputs") or {}
        key = outs.get("group")
        if not key:
            self._set("reported", "done, but no group key in the outputs - cannot probe; NOT claimed committed")
            return "reported_unprobed"
        dest = plan["dest"]
        first = None
        moved = 0
        end = self.clock() + self.cfg["probe_for_s"]
        while self.clock() < end:
            r = self.bridge.query(f'[["{key}"]] call AIZ6_fnc_status', timeout=10)
            item = ((r or {}).get("items") or {}).get(key) if isinstance(r, dict) else None
            if item and item.get("exists") and item.get("pos"):
                d = math.dist(item["pos"], dest)
                self.j.write("probe", key=key, pos=item["pos"], dist_to_dest=round(d), speed=item.get("speed"),
                             alive=item.get("alive"))
                self.say(f"  probe: {plan['callsign']} at {item['pos']}, {round(d)} m from destination, speed {item.get('speed')}")
                if first is None:
                    first = d
                elif first - d >= self.cfg["moved_m"]:
                    moved += 1
                    if moved >= 2:
                        self._set("committed", f"{plan['callsign']} moved {round(first - d)} m toward the destination "
                                               f"(two probes)", key=key)
                        self.j.write("result", outcome="committed", key=key)
                        return "committed"
                if d < 30:
                    self._set("committed", "the group is at the destination", key=key)
                    self.j.write("result", outcome="committed", key=key)
                    return "committed"
            else:
                self.j.write("probe", key=key, result=r)
            self.sleep(self.cfg["probe_every_s"])
        self._set("reported", f"done, but no movement seen within {self.cfg['probe_for_s']} s - stalled, NOT failed", key=key)
        self.j.write("result", outcome="stalled", key=key)
        return "stalled"

    # ------------------------------------------------------------------ the same id again / status only
    def resend_same(self, aid: str, text: str) -> str:
        self.aid = aid
        before = self._attempts()
        self.j.write("resend_same_id", action=aid, attempts_before=before)
        n = self.bridge.send(text, f"handrun resend {aid}")
        self._set("sent", f"same id re-sent as batch {n} (dedup test)", batch=n)
        rec = self.bridge.wait_action(aid, self.cfg["wait_report_s"])
        after = self._attempts()
        self.j.write("resend_result", action=aid, record=rec, attempts_before=before, attempts_after=after)
        if rec and rec.get("event") == "reject" and str(rec.get("code", "")).startswith("ALREADY_"):
            ok = before is not None and after == before
            self.say(f"  DEDUP {'OK' if ok else 'CHECK'}: mission answered {rec.get('code')}; attempts {before} -> {after}")
            return "dedup_ok" if ok else "dedup_check"
        self.say(f"  DEDUP NOT CONFIRMED: record {rec}; attempts {before} -> {after}. Stop and report this.")
        return "dedup_not_confirmed"

    def _attempts(self):
        r = self.bridge.query(f'["{self.aid}"] call AIZ3_fnc_qActionStatus', timeout=10)
        return r.get("attempt") if isinstance(r, dict) and r.get("exists") else None

    def status_only(self, aid: str):
        self.aid = aid
        r = self.bridge.query(f'["{aid}"] call AIZ3_fnc_qActionStatus', timeout=10)
        self.j.write("status_query", action=aid, result=r)
        self.say(f"  status of {aid}: {r}")
        return r


# ====================================================================== command line
def _find_record(journal_dir: Path, aid: str):
    from curator.journal import read
    for f in sorted(journal_dir.glob("handrun_*.jsonl"), reverse=True):
        for r in read(f):
            if r.get("kind") == "action_state" and r.get("action") == aid and r.get("state") == "recorded":
                return r
    return None


OPEN_STATES = ("recorded", "sent", "accepted", "unknown")


def open_actions(journal_dir: Path, callsign: str) -> list:
    """Hand-run move actions for this callsign whose LAST state is not final. While one exists, no new id may be
    issued for the same purpose (roadmap hard rule 2): resolve it with --status first."""
    from curator.journal import read
    last, target = {}, {}
    for f in sorted(Path(journal_dir).glob("handrun_*.jsonl")):
        try:
            recs = read(f)
        except (OSError, ValueError):
            continue
        for r in recs:
            if r.get("kind") == "action_state" and r.get("action"):
                last[r["action"]] = r.get("state")
                if r.get("state") == "recorded":
                    target[r["action"]] = (r.get("plan") or {}).get("callsign")
            elif r.get("kind") == "status_query" and isinstance(r.get("result"), dict):
                res = r["result"]
                if res.get("exists") and res.get("status") in ("done", "failed"):
                    last[r.get("action")] = "reported"
    return [a for a, st in last.items() if st in OPEN_STATES and target.get(a) == callsign]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hand-run smoke test: ONE move order to an existing group (default E2)")
    ap.add_argument("--callsign", default=DEFAULTS["callsign"])
    ap.add_argument("--meters", type=int, default=DEFAULTS["meters"])
    ap.add_argument("--resend-same-id", metavar="ACTION_ID", help="send the recorded command again with the SAME id")
    ap.add_argument("--status", metavar="ACTION_ID", help="only ask the mission for this id's status")
    a = ap.parse_args(argv)
    ccfg = cconfig.load()
    cfg = dict(DEFAULTS, callsign=a.callsign, meters=a.meters)
    agent_dir = Path(__file__).resolve().parent.parent
    cid = new_controller_id()
    j = Journal(Path(ccfg["journal_dir"]), cid, prefix="handrun")
    jpath = j.path
    j.write("handrun_start", tool="smoke_move", args=vars(a), cfg=cfg)
    print(f"Hand-run smoke tool | id prefix {cid} | journal {jpath}")

    # 1. nothing else may control the mission; the watcher (which sends nothing) may run beside this tool
    hl = ControllerLock(Path(ccfg["lock_path"]).with_name("curator_handrun.lock"), ccfg["agents_root"], cid, agent_dir)
    try:
        hl.acquire()
    except LockError as e:
        for c in e.conflicts:
            print("NOT SENT - " + c["text"])
        j.write("lock_refused", conflicts=e.conflicts)
        return 2
    watcher = ControllerLock(ccfg["lock_path"], ccfg["agents_root"], cid, agent_dir)._read_lock()
    alive, exe = process_info(int(watcher.get("pid") or 0)) if watcher else (False, "")
    if watcher and alive and looks_like_python(exe):
        print(f"watcher running (controller {watcher.get('controller')}): it will log and flag this order - expected")
    else:
        print("note: the watcher (start_v020p.bat) is not running; start it first if you want it to record the order")
    j.write("watcher", running=bool(watcher and alive))

    # 2. read the log; wait for status, heartbeat and a census
    from zeus5.runtime import Bridge, RptTail
    lines: queue.Queue = queue.Queue()
    RptTail(ccfg["rpt_dir"], lines).start()
    feeder = Feeder()
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            try:
                feeder.feed(lines.get(timeout=0.2))
            except queue.Empty:
                pass
    threading.Thread(target=pump, daemon=True).start()
    print(f"waiting up to {cfg['precheck_wait_s']} s for the mission's status, heartbeat and census...")
    end = time.time() + cfg["precheck_wait_s"]
    while time.time() < end and not (feeder.status and feeder.hb and feeder.census):
        time.sleep(0.5)

    # 3. checks that need nothing sent; only after them construct V020's Bridge (its constructor writes to the
    #    mission's command folder and cleans the shared extension folder: safe, because nothing else controls it)
    try:
        run = SmokeMove(cfg, j, None, feeder, confirm=lambda p: input(p).strip() == "YES")
        why = run.passive_check(need_group=not (a.status or a.resend_same_id))
        if not why and not (a.status or a.resend_same_id):
            still = open_actions(Path(ccfg["journal_dir"]), cfg["callsign"])
            if still:
                why = (f"an earlier order to {cfg['callsign']} is still unresolved ({', '.join(still)}); a new order "
                       f"would be a second id for the same purpose. Run: smoke_move_e2.bat --status {still[-1]}")
        rec = _find_record(Path(ccfg["journal_dir"]), a.resend_same_id) if a.resend_same_id else None
        if not why and rec is not None:
            now_epoch = (feeder.status[0] if feeder.status else {}).get("epoch")
            was = (rec.get("plan") or {}).get("epoch")
            if was != now_epoch:
                # the mission keeps its action ledger in memory only: after a restart it has forgotten the id and
                # would RUN the order again. That is exactly what the P2 epoch check will refuse in the mission.
                why = (f"the mission was restarted since {a.resend_same_id} (epoch {was} -> {now_epoch}); it no "
                       f"longer knows this id, so a re-send would run the order again")
                j.write("precheck_refused", reason="epoch changed since the recorded action", recorded_epoch=was,
                        epoch=now_epoch)
        if why:
            run._refuse(why)
            j.write("handrun_end", outcome="refused")
            print(f"RESULT: refused   (journal {jpath})")
            return 0
        bridge = Bridge(ccfg["mission_dir"], 10.0)
        if feeder.hb:
            bridge.resync(feeder.hb[0])
            with bridge._lock:
                bridge._n = feeder.hb[0]           # number the next command exactly as the mission expects
        feeder.bridge = bridge
        j.write("bridge", mission_dir=ccfg["mission_dir"], next_batch=bridge._n, dll_dir=str(bridge.dll_dir))
        run.bridge = bridge
        if a.status:
            run.status_only(a.status)
            out = "status"
        elif a.resend_same_id:
            if rec is None:
                print("NOT SENT - no recorded command with that id in the hand-run journals")
                out = "no_record"
            elif input(f"Type YES to re-send {a.resend_same_id} with the SAME id: ").strip() != "YES":
                out = "cancelled"
            else:
                out = run.resend_same(a.resend_same_id, rec["command"])
        else:
            out = run.run()
        j.write("handrun_end", outcome=out)
        print(f"RESULT: {out}   (journal {jpath})")
        return 0
    finally:
        stop.set()
        hl.release()
        j.close()


if __name__ == "__main__":
    sys.exit(main())
