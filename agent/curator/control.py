"""The control report: which controllers and mission loops are running, from evidence only.

Every row is one of:
  OK              the evidence matches what the prototype needs
  NOT AS EXPECTED the evidence shows something running (or set) that should not be
  UNKNOWN         no evidence yet, or the evidence is too old. Never shown as OK.
  UNOBSERVABLE    nothing in the game reports it; stated so the reader does not assume it

The overall verdict is ISOLATED only when every observable row is OK.
"""
from __future__ import annotations

import gc
import sys
import threading
import time

OK, BAD, UNKNOWN, UNOBS = "OK", "NOT AS EXPECTED", "UNKNOWN", "UNOBSERVABLE"

# V020 deciders the prototype must never construct (handoff 2.2). Matched by class name on live threads/objects.
LEGACY_CLASSES = {
    "DirectorAgent", "ChatAgent", "OperationController", "Outbox", "Commander", "Commander13", "TwistDeck",
    "TwistDeck13", "TwistDeck14", "TownLife", "TaskOfficers", "Verifier", "TacticsOfficer", "LiveSync", "Shortcut",
    "Shortcut13", "Vision", "Vision15", "Vision16", "Inspector", "Eyes", "DecorationOfficer13", "SkillSmith",
}
# modules whose import alone means a legacy decider or a V020 store is within reach
LEGACY_MODULES = (
    "zeus_v020", "zeus18.controller", "zeus18.store", "zeus18.comms", "zeus12.commander", "zeus13.commander13",
    "zeus12.twists", "zeus13.twists13", "zeus14.twists14", "zeus13.life", "zeus6.verifier", "zeus6.officer",
    "zeus10.tactics", "zeus10.delivery", "zeus8.livesync", "zeus8.registry", "zeus8.models", "zeus14.vision",
    "zeus15.vision15", "zeus16.camera16", "zeus13.quick", "zeus10.shortcut", "sqlite3",
)


def legacy_threads() -> list:
    return sorted({type(t).__name__ for t in threading.enumerate() if type(t).__name__ in LEGACY_CLASSES})


def legacy_modules() -> list:
    return sorted(m for m in LEGACY_MODULES if m in sys.modules)


def bridge_instances() -> int:
    rt = sys.modules.get("zeus5.runtime")
    cls = getattr(rt, "Bridge", None)
    if cls is None:
        return 0
    return sum(1 for o in gc.get_objects() if isinstance(o, cls))


PROBES = {"threads": legacy_threads, "modules": legacy_modules, "bridges": bridge_instances}


class ControlPlane:
    def __init__(self, cfg: dict, journal=None, clock=time.time, probes: dict | None = None):
        self.cfg, self.journal, self.clock = cfg, journal, clock
        self.probes = {**PROBES, **(probes or {})}      # live checks of this Python process (tests may stub them)
        self.components: dict = {}            # what the start script constructed in this process
        self.mission = None
        self.mission_t = 0.0
        self.epoch = None
        self.epochs: list = []                # every epoch seen, in order
        self.status = None
        self.status_t = 0.0
        self.switches_line = None
        self.hb_t = 0.0
        self.hb_mode = None
        self.aiz3_hb = None
        self.census_prev = None
        self.census_last = None
        self.census_count = 0
        self.unattributed: list = []
        self.foreign: list = []
        self.actors: list = []
        self.script_errors = 0               # every script error line in the .rpt (V020 has known ones)
        self.own_errors: list = []            # errors in the prototype's own mission files, this mission run
        self._pending_err = None
        self.conflicts: list = []
        self.lock_held = False
        self.alarms: list = []                # new alarm texts since the last take_alarms()
        self._last_rows_bad = None

    # ------------------------------------------------------------------ inputs
    def register(self, name: str, what: str):
        self.components[name] = what
        self._log("component", name=name, what=what)

    def _log(self, kind, **data):
        if self.journal is not None:
            self.journal.write(kind, **data)

    def _alarm(self, text: str, **data):
        self.alarms.append(text)
        self._log("alarm", text=text, **data)

    def take_alarms(self) -> list:
        out, self.alarms = self.alarms, []
        return out

    def set_conflicts(self, conflicts: list, lock_held: bool):
        new = [c for c in conflicts if c["text"] not in {x["text"] for x in self.conflicts}]
        self.conflicts, self.lock_held = conflicts, lock_held
        for c in new:
            self._alarm("ANOTHER CONTROLLER: " + c["text"], source=c.get("source"), pid=c.get("pid"))

    def observe(self, obs: dict):
        now = self.clock()
        ty = obs.get("type")
        if ty == "mission":
            self.mission, self.mission_t = obs, now
            self._log("mission", name=obs.get("name"), world=obs.get("world"))
            if self.cfg.get("mission_tag", "V020P").lower() not in str(obs.get("name", "")).lower():
                self._alarm(f"the running mission is {obs.get('name')} - NOT the prototype mission; its loops are not "
                            f"switched off by the prototype")
        elif ty in ("epoch_line", "status", "census"):
            ep = obs.get("epoch") if ty == "epoch_line" else (obs.get("data") or {}).get("epoch")
            if ep:
                self._see_epoch(ep)
            if ty == "status":
                self.status, self.status_t = obs["data"], now
                self._check_status(obs["data"])
            elif ty == "census":
                self._census(obs["data"])
        elif ty == "switches_line":
            self.switches_line = obs.get("values")
            self._log("switches_line", values=obs.get("values"))
        elif ty == "heartbeat":
            self.hb_t, self.hb_mode = now, obs.get("mode")
        elif ty == "aiz3_heartbeat":
            self.aiz3_hb = obs
        elif ty == "foreign_command":
            self.foreign.append({"t": now, **obs})
            self.foreign = self.foreign[-50:]
            self._alarm(f"command traffic the prototype did not send: {obs.get('what')} ({obs.get('detail')}) - "
                        f"another controller is talking to this mission")
        elif ty == "event" and obs.get("actor"):
            self.actors.append({"t": now, "actor": obs["actor"], "event": obs.get("event"), "data": obs.get("data")})
            self.actors = self.actors[-50:]
            self._alarm(f"a mission system acted: {obs['actor']} ({obs.get('event')})", data=obs.get("data"))
        elif ty == "script_error":
            text = str(obs.get("text", ""))
            self._log("script_error", text=text)
            if text.startswith("Error in expression"):
                self.script_errors += 1
                self._pending_err = text
            elif text.startswith("File ") and "aizeus20p" in text.lower():
                self.own_errors.append({"t": now, "file": text[5:200], "error": self._pending_err or ""})
                self.own_errors = self.own_errors[-20:]
                if len(self.own_errors) == 1:
                    self._alarm(f"SCRIPT ERROR in the prototype's mission file: {text[5:160]} :: "
                                f"{(self._pending_err or '')[:120]} - its reports cannot be trusted until fixed")

    def _see_epoch(self, ep: str):
        if ep == self.epoch:
            return
        old = self.epoch
        self.epoch = ep
        self.epochs.append(ep)
        self.census_prev = self.census_last = None          # a new mission run: new baseline
        self.census_count = 0
        self.own_errors = []
        self._log("epoch", epoch=ep, previous=old)
        if old is not None:
            self._alarm(f"MISSION RESTARTED: epoch {old} -> {ep}. Everything learned about the old run is void.")

    def _check_status(self, s: dict):
        prev = self._last_rows_bad
        rows = [r for r in self._mission_rows(self.clock()) if r["state"] == BAD]
        now_bad = {r["name"] for r in rows}
        if prev is None or now_bad != prev:
            for r in rows:
                if prev is None or r["name"] not in prev:
                    self._alarm(f"{r['name']}: {r['actual']} (expected {r['expected']})")
        self._last_rows_bad = now_bad
        self._log("status", seq=s.get("seq"), epoch=s.get("epoch"), time=s.get("time"), switches=s.get("switches"),
                  lists=s.get("lists"), units=s.get("units"), groups=s.get("groups"), players=s.get("players"))

    def _census(self, c: dict):
        self.census_count += 1
        self.census_prev, self.census_last = self.census_last, c
        self._log("census", seq=c.get("seq"), epoch=c.get("epoch"), groups=len(c.get("groups") or []),
                  vehicles=len(c.get("vehicles") or []))
        if self.census_prev is None:
            return
        for d in diff_census(self.census_prev, self.census_last):
            if d["kind"] in ("group_appeared", "units_added", "vehicle_appeared", "orders_changed"):
                self.unattributed.append(d)
                self._alarm(f"UNATTRIBUTED change (the prototype ordered nothing): {d['text']}", diff=d)
            else:
                self._log("census_note", diff=d)

    # ------------------------------------------------------------------ the report
    def _age(self, t: float, now: float):
        return None if not t else round(now - t, 1)

    def _shown(self, value, fresh: bool):
        if self.status is None:
            return "no report yet"
        return value if fresh else f"{value} (stale)"

    def _mission_rows(self, now: float) -> list:
        rows = []
        stale_s = float(self.cfg.get("status_stale_s", 20))
        age = self._age(self.status_t, now)
        fresh = age is not None and age <= stale_s
        name = (self.mission or {}).get("name") or (self.status or {}).get("mission")
        tag = self.cfg.get("mission_tag", "V020P")
        if not name:
            rows.append(dict(name="mission", expected=f"*{tag}*", actual="not reported yet", state=UNKNOWN))
        else:
            rows.append(dict(name="mission", expected=f"*{tag}*", actual=name,
                             state=OK if tag.lower() in name.lower() else BAD))
        rows.append(dict(name="status report", expected=f"every 10 s (stale after {stale_s:.0f} s)",
                         actual="never received" if age is None else f"{age} s ago", state=OK if fresh else UNKNOWN))
        rows.append(dict(name="epoch", expected="reported", actual=self.epoch or "none yet",
                         state=OK if self.epoch else UNKNOWN,
                         detail=f"{len(self.epochs) - 1} restart(s) seen" if len(self.epochs) > 1 else ""))
        sw = (self.status or {}).get("switches") or {}
        for k, want in self.cfg.get("expected_switches", {}).items():
            have = sw.get(k, "not reported")
            if not fresh or have in ("missing", "not reported"):
                st = UNKNOWN
            else:
                st = OK if have == want else BAD
            rows.append(dict(name=f"switch {k}", expected=want, actual=self._shown(have, fresh), state=st))
        ls = (self.status or {}).get("lists") or {}
        for k, want in self.cfg.get("expected_lists", {}).items():
            have = ls.get(k, "not reported")
            if not fresh or not isinstance(have, (int, float)) or isinstance(have, bool):
                st = UNKNOWN
            else:
                st = OK if have <= want else BAD
            rows.append(dict(name=f"loop list {k}", expected=f"<= {want}", actual=self._shown(have, fresh), state=st))
        busy = ls.get("aiz3Busy", "not reported")
        shown = "free" if busy == "" else busy
        rows.append(dict(name="AIZ3 action lock", expected="free", actual=self._shown(shown, fresh),
                         state=UNKNOWN if not fresh or busy in ("missing", "not reported") else (OK if busy == "" else BAD)))
        return rows

    def rows(self, now: float | None = None) -> list:
        now = self.clock() if now is None else now
        rows = []
        lt, lm, nb = self.probes["threads"](), self.probes["modules"](), self.probes["bridges"]()
        rows.append(dict(side="python", name="legacy deciders running", expected="none", actual=", ".join(lt) or "none",
                         state=OK if not lt else BAD))
        rows.append(dict(side="python", name="legacy modules loaded", expected="none", actual=", ".join(lm) or "none",
                         state=OK if not lm else BAD))
        rows.append(dict(side="python", name="senders (V020 Bridge objects)", expected="0 in stage P0", actual=nb,
                         state=OK if nb == 0 else BAD))
        rows.append(dict(side="python", name="components built", expected="rpt reader, sensing, journal, lock, console, assessor, desk",
                         actual=", ".join(sorted(self.components)) or "none", state=OK))
        rows.append(dict(side="python", name="controller lock", expected="held", actual="held" if self.lock_held else "NOT held",
                         state=OK if self.lock_held else BAD))
        rows.append(dict(side="python", name="other controllers", expected="none",
                         actual="; ".join(c["text"][:90] for c in self.conflicts) or "none seen", state=OK if not self.conflicts else BAD))
        for r in self._mission_rows(now):
            rows.append(dict(side="mission", **r))
        rows.append(dict(side="mission", name="prototype mission script errors", expected="none this run",
                         actual=f"{len(self.own_errors)}" + (f", last: {self.own_errors[-1]['file'][-60:]}" if self.own_errors else ""),
                         state=OK if not self.own_errors else BAD))
        rows.append(dict(side="mission", name="other script errors in the .rpt (info)", expected="V020 has known ones",
                         actual=max(0, self.script_errors - len(self.own_errors)), state=OK))
        rows.append(dict(side="mission", name="command traffic not sent by us", expected="none",
                         actual=f"{len(self.foreign)} seen" + (f", last: {self.foreign[-1]['what']}" if self.foreign else ""),
                         state=OK if not self.foreign else BAD))
        rows.append(dict(side="mission", name="mission systems that acted", expected="none",
                         actual=", ".join(sorted({a['actor'] for a in self.actors})) or "none seen",
                         state=OK if not self.actors else BAD))
        if self.census_count < 2:
            cst, cact = UNKNOWN, f"{self.census_count} census(es) this run - need 2 to compare"
        else:
            cst = OK if not self.unattributed else BAD
            cact = f"{len(self.unattributed)} unattributed change(s) over {self.census_count} censuses"
        rows.append(dict(side="mission", name="unattributed units/groups/vehicles", expected="none", actual=cact, state=cst))
        rows.append(dict(side="mission", name="aizeus_tactics.sqf per-group loops", expected="none",
                         actual="no counter exists; they start only from commands (none sent in P0)", state=UNOBS))
        rows.append(dict(side="mission", name="vanilla AI / LAMBS (baseline AI)", expected="outside the gate by design",
                         actual="not reported by anything", state=UNOBS))
        hb = self._age(self.hb_t, now)
        rows.append(dict(side="mission", name="bridge heartbeat (AIZ5_HB, info)", expected="mission importer alive",
                         actual="never" if hb is None else f"{hb} s ago ({self.hb_mode or '?'})",
                         state=OK if hb is not None and hb <= float(self.cfg.get("heartbeat_stale_s", 25)) else UNKNOWN))
        return rows

    def verdict(self, now: float | None = None) -> tuple[str, list]:
        rows = self.rows(now)
        bad = [r for r in rows if r["state"] == BAD]
        unk = [r for r in rows if r["state"] == UNKNOWN]
        if bad:
            return "NOT ISOLATED", bad
        if unk:
            return "UNKNOWN - not yet proven", unk
        return "ISOLATED (every observable item; see UNOBSERVABLE rows)", []

    def render(self, now: float | None = None) -> str:
        now = self.clock() if now is None else now
        v, why = self.verdict(now)
        out = [f"CONTROL REPORT  {time.strftime('%H:%M:%S')}  verdict: {v}"]
        for r in self.rows(now):
            mark = {"OK": "ok ", BAD: "!! ", UNKNOWN: "?? ", UNOBS: "-- "}[r["state"]]
            line = f"  {mark}{r['side']:<7} {r['name']:<36} {str(r['actual'])[:70]:<40} (expected {r['expected']})"
            if r.get("detail"):
                line += f"  [{r['detail']}]"
            out.append(line)
        if why:
            out.append("  why: " + "; ".join(f"{r['name']} = {r['actual']}" for r in why[:6]))
        return "\n".join(out)


def diff_census(a: dict, b: dict) -> list:
    """Compare two censuses of the same epoch. Deaths and units leaving are notes; anything appearing is reported."""
    out = []
    ga = {g.get("id"): g for g in (a.get("groups") or []) if isinstance(g, dict)}
    gb = {g.get("id"): g for g in (b.get("groups") or []) if isinstance(g, dict)}
    for gid, g in gb.items():
        if gid not in ga:
            out.append({"kind": "group_appeared", "group": gid,
                        "text": f"new group {gid} '{g.get('name', '')}' ({g.get('side')}, {g.get('alive')} alive, key {g.get('key') or '-'})"})
            continue
        ua, ub = set(ga[gid].get("units") or []), set(g.get("units") or [])
        if ub - ua:
            out.append({"kind": "units_added", "group": gid, "units": sorted(ub - ua),
                        "text": f"group {gid} '{g.get('name', '')}' gained unit(s) {', '.join(sorted(ub - ua))} (added or replaced)"})
        if ua - ub:
            out.append({"kind": "units_gone", "group": gid, "units": sorted(ua - ub),
                        "text": f"group {gid} lost unit(s) {', '.join(sorted(ua - ub))} (dead or deleted)"})
        if int(g.get("wps") or 0) != int(ga[gid].get("wps") or 0) or g.get("play") != ga[gid].get("play"):
            out.append({"kind": "orders_changed", "group": gid,
                        "text": f"group {gid} '{g.get('name', '')}' waypoints {ga[gid].get('wps')} -> {g.get('wps')}, play '{ga[gid].get('play')}' -> '{g.get('play')}'"})
    for gid in ga:
        if gid not in gb:
            out.append({"kind": "group_gone", "group": gid, "text": f"group {gid} gone (all dead or deleted)"})
    va = {v[0] for v in (a.get("vehicles") or []) if isinstance(v, list) and v}
    for v in (b.get("vehicles") or []):
        if isinstance(v, list) and v and v[0] not in va:
            out.append({"kind": "vehicle_appeared", "vehicle": v[0],
                        "text": f"new vehicle {v[0]} ({v[1] if len(v) > 1 else '?'})"})
    return out
