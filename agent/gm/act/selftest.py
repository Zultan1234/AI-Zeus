"""The automatic in-game self-test (D9 §4): the agent tests its own link and gate in the game, far from the players,
and licenses acting levels from the result.

Sections: A link, B gate, C units and orders, D speech and markers, E creation. A section passes only if every step
passes. Every product is tagged with its action id and removed at the end of its section. Players are never touched
and see nothing: D1 uses host-only text, D2 a marker with zero opacity. If a player comes within 1,500 m of the test
site, the test stops, removes everything by tag and reports "interrupted".

Each section is a task (gm.act.tasks): it yields queries, sleeps and waits, and never blocks the main loop.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from gm.desk import intents
from gm.link.outbound import GateCommand, NotReady

SECTIONS = ("A", "B", "C", "D", "E")
TERMINAL = ("committed", "not_executed", "failed", "void", "cancelled")
TEST_OBJECT = "Land_Can_V3_F"


def _d(a, b):
    try:
        return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))
    except (TypeError, ValueError, IndexError):
        return 1e9


class SelfTest:
    def __init__(self, ctx: dict, cfg: dict, standing_dir: Path | None = None):
        self.x = ctx                       # executor, store, out, ids, health, rc, tasks, levels, world, faults, rec, clock
        s = cfg.get("selftest") or {}
        self.min_dist = float(s.get("min_distance_m", 3000))
        self.abort_dist = float(s.get("abort_distance_m", 1500))
        self.standing_dir = standing_dir
        self.rows: list = []               # (section, step, PASS/FAIL/SKIPPED, seconds, detail)
        self.lines: list = []              # (wall time, kind, key, data) of every gate line while running
        self.errors: list = []             # script errors seen while running
        self.state = "idle"                # idle | running | done | interrupted | deferred
        self.site = None
        self.tags: list = []
        self.section_ok: dict = {}
        self.epoch = None
        self.say = None
        self.ended_at = -1e9

    # ---------------------------------------------------------------- inputs from the app
    def on_gate(self, kind, key, data):
        if self.state == "running":
            self.lines.append((self.x["clock"](), kind, key, data))
            del self.lines[:-400]

    def on_script_error(self, text: str):
        if self.state == "running":
            self.errors.append(text)

    # ---------------------------------------------------------------- site
    def fallback_sites(self) -> list:
        if self.standing_dir is None:
            return []
        try:
            b = json.loads((self.standing_dir / "base.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [s for s in (b.get("selftest_sites") or []) if isinstance(s, list) and len(s) >= 2]

    def pick_site(self):
        w = self.x["world"]
        ps = [p["pos"] for p in w.alive_players()]
        if not ps:
            return None
        cands = [p["pos"] for p in w.places if p.get("pos")] + self.fallback_sites()
        best = None
        for c in cands:
            d = min(_d(c, p) for p in ps)
            if d >= self.min_dist and (best is None or d > best[0]):
                best = (d, c)
        return None if best is None else [float(best[1][0]), float(best[1][1])]

    def too_close(self) -> bool:
        if self.site is None:
            return False
        return any(_d(p["pos"], self.site) < self.abort_dist for p in self.x["world"].alive_players())

    def check_abort(self):
        """Called every main-loop step: a player within the abort distance stops the test at once; everything it made
        is removed by tag; the result is "interrupted" and it is tried again later."""
        if self.state != "running" or not self.too_close():
            return
        self.x["tasks"].cancel("selftest")
        self.state = "interrupted"
        self.ended_at = self.x["clock"]()
        self._rec("interrupted", why=f"a player came within {self.abort_dist:.0f} m of the test site")
        if self.say:
            self.say("warn", "self-test interrupted: a player came near the test site; it cleans up and tries again later")
        self.x["tasks"].start("cleanup:selftest", self._cleanup())

    # ---------------------------------------------------------------- start
    def start(self, sections=SECTIONS):
        if self.state == "running":
            return "the self-test is already running"
        self.site = self.pick_site()
        if self.site is None:
            self.state = "deferred"
            self.ended_at = self.x["clock"]()
            return (f"self-test deferred: no site at least {self.min_dist:.0f} m from every player (or no players/places "
                    f"seen yet); it will try again")
        self.rows, self.lines, self.errors, self.tags = [], [], [], []
        self.section_ok = {}
        self.state = "running"
        self.epoch = self.x["health"].epoch
        self._rec("start", sections=list(sections), site=self.site)
        self.x["tasks"].start("selftest", self._run(list(sections)), done=self._finished)
        return f"self-test started ({self.x["world"].describe(self.site)}; sections {' '.join(sections)})"

    def _rec(self, what, **data):
        rec = self.x.get("rec")
        if rec is not None:
            rec.write("selftest", what=what, **data)

    def _finished(self, result):
        if self.state == "running":
            self.state = "done"
        self._rec("end", state=self.state, sections=self.section_ok, rows=self.rows[-60:])
        if self.say:
            self.say("ok" if all(self.section_ok.get(s) for s in self.section_ok) else "warn", self.table())

    # ---------------------------------------------------------------- helpers for the steps
    def _row(self, sec, step, ok, t0, detail):
        res = "PASS" if ok is True else ("SKIPPED" if ok is None else "FAIL")
        self.rows.append((sec, step, res, round(self.x["clock"]() - t0, 1), str(detail)[:160]))
        self._rec("step", section=sec, step=step, result=res, detail=str(detail)[:200])
        return ok is True

    def _intent(self, verb, purpose, **params):
        return intents.make(verb, purpose, "selftest", by="selftest", **params)

    def _act(self, verb, purpose, timeout=60, **params):
        """Submit through the executor and wait for a terminal state. -> (record or None, detail)."""
        r = self.x["executor"].submit(self._intent(verb, purpose, **params))
        if isinstance(r, dict):
            return None, r.get("refused") or f"duplicate of {r.get('duplicate_of')}"
        if verb not in ("remove",):
            self.tags.append(r.id)
        ok = yield ("until", lambda: r.state in TERMINAL, timeout)
        return r, (r.history[-1][2] if r.history else "") if ok else f"still {r.state} after {timeout} s"

    def _raw(self, id_, verb, args, epoch=None, controller=None, not_after=None):
        h = self.x["health"]
        mnow = h.mission_now() or 0
        cmd = GateCommand(id_, epoch or h.epoch, controller or self.x["ids"].controller,
                          mnow + 20 if not_after is None else not_after, verb, args)
        try:
            self.x["out"].send_gate(cmd)
            return True
        except (NotReady, OSError):
            return False

    def _line(self, kind, id_, since):
        for (t, k, key, d) in self.lines:
            if t >= since and k == kind and (key == id_ or d.get("id") == id_):
                return d
        return None

    def _wait_line(self, kind, id_, since, timeout):
        found = yield ("until", lambda: self._line(kind, id_, since) is not None or self._line("REF", id_, since) is not None
                       or self._line("END", id_, since) is not None, timeout)
        if not found:
            return None
        return self._line(kind, id_, since) or self._line("REF", id_, since) or self._line("END", id_, since)

    def _q(self, query, args, timeout=10, tries=3):
        """A read-only query, asked again when no answer comes (2026-11-16 in game: the mission skipped one command
        file; queries are free to retry)."""
        for _ in range(tries):
            a = yield ("q", query, args, timeout)
            if a is not None:
                return a
        return None

    def _census(self, ids):
        a = yield from self._q("tag_census", [list(ids)])
        if a is None:
            return None
        return [i for i in a.get("items") or [] if i.get("alive")]

    def _guard_far(self):
        if self.too_close():
            self.state = "interrupted"
            return False
        return True

    # ---------------------------------------------------------------- the run
    def _run(self, sections):
        for sec in sections:
            if self.x["health"].epoch != self.epoch:
                self.state = "interrupted"
                break
            if not self._guard_far():
                break
            ok = yield from getattr(self, "_sec_" + sec)()
            if self.state == "interrupted":
                yield from self._cleanup()
                self._rec("interrupted", section=sec, why="a player came within the abort distance or the epoch changed")
                break
            self.section_ok[sec] = bool(ok)
            self.x["levels"].section_passed(sec, bool(ok))
            self._rec("section", section=sec, passed=bool(ok))
        return self.section_ok

    def _cleanup(self):
        for tag in list(dict.fromkeys(self.tags)):
            yield from self._act("remove", f"selftest:cleanup:{tag}", timeout=40, tag=tag, unseen_only=True)

    # ---------------------------------------------------------------- A: link
    def _sec_A(self):
        clock, h = self.x["clock"], self.x["health"]
        ok_all = True
        t0 = clock()
        rtts, epochs = [], []
        for _ in range(5):
            ts = clock()
            a = yield from self._q("ping", [])
            if a is None:
                break
            rtts.append(round(clock() - ts, 2))
            epochs.append(a.get("e"))
        ok_all &= self._row("A", "A1 ping x5", len(rtts) == 5, t0, f"round trips {rtts}")
        t0 = clock()
        ok_all &= self._row("A", "A2 epoch agrees", len(set(epochs)) == 1 and epochs and epochs[0] == h.epoch, t0,
                            f"ping {set(epochs)} / heartbeat {h.epoch}")
        t0 = clock()
        m0 = h.mission_now()
        n0 = h.hb_count
        yield ("sleep", 10)
        iv = h.hb_intervals[-(h.hb_count - n0):] if h.hb_count > n0 else []
        m1 = h.mission_now()
        good = bool(iv) and all(1.0 <= x <= 3.0 for x in iv) and m0 is not None and m1 is not None and m1 > m0
        ok_all &= self._row("A", "A3 heartbeat every 2 s", good, t0, f"intervals {iv}")
        t0 = clock()
        a = yield from self._q("visible", [self.site])
        good = a is not None and not a.get("los") and float(a.get("nearest_m") or 0) >= self.min_dist
        ok_all &= self._row("A", "A4 test site out of sight", good, t0, a)
        return ok_all

    # ---------------------------------------------------------------- B: gate
    def _sec_B(self):
        clock, ids = self.x["clock"], self.x["ids"]
        site = self.site
        ok_all = True
        err0 = len(self.errors)
        # B2 (and B1: the claim)
        t0 = clock()
        r2, why = yield from self._act("spawn_object", "selftest:B2", timeout=40, **{"class": TEST_OBJECT, "pos": site})
        ok2 = r2 is not None and r2.state == "committed"
        claim = self.x["rc"].claim
        ok_all &= self._row("B", "B1 claim names this controller", claim == ids.controller, t0, f"claim {claim!r}")
        ok_all &= self._row("B", "B2 spawn_object", ok2, t0, why)
        # B3: the same command again
        t0 = clock()
        if r2 is not None and r2.text:
            since = clock()
            self.x["out"].send_text(r2.text)
            d = yield from self._wait_line("END", r2.id, since, 15)
            items = yield from self._census([r2.id])
            good = d is not None and d.get("replay") is True and items is not None and len(items) == 1
            ok_all &= self._row("B", "B3 duplicate id replayed, not run", good, t0, f"replay={None if d is None else d.get('replay')}, census {None if items is None else len(items)}")
        else:
            ok_all &= self._row("B", "B3 duplicate id replayed, not run", False, t0, "B2 did not produce a command")
        # B4
        t0 = clock()
        a = yield from self._q("gate_status", [ids.action() + "-never"])
        ok_all &= self._row("B", "B4 status of an unknown id", a is not None and a.get("st") == "unknown", t0, a)
        args = [TEST_OBJECT, [round(site[0]), round(site[1])], 0.0, ["unseen", 300.0]]
        # B5: already expired
        t0 = clock()
        i5 = ids.action()
        since = clock()
        mnow = self.x["health"].mission_now() or 0
        self._raw(i5, "spawn_object", args, not_after=max(0.0, mnow - 5))
        d = yield from self._wait_line("REF", i5, since, 15)
        items = yield from self._census([i5])
        ok_all &= self._row("B", "B5 expired command refused", d is not None and d.get("why") == "EXPIRED" and items == [], t0, d)
        # B6, B7
        for step, kw, want in (("B6 wrong epoch refused", {"epoch": "E-wrong"}, "WRONG_EPOCH"),
                               ("B7 other controller refused", {"controller": "v021-other0"}, "WRONG_CONTROLLER")):
            t0 = clock()
            i = ids.action()
            since = clock()
            self._raw(i, "spawn_object", args, **kw)
            d = yield from self._wait_line("REF", i, since, 15)
            ok_all &= self._row("B", step, d is not None and d.get("why") == want, t0, d)
        # B8: tombstone, then the late command
        t0 = clock()
        tgt, cid = ids.action(), ids.action()
        since = clock()
        self._raw(cid, "cancel", [tgt])
        d1 = yield from self._wait_line("END", cid, since, 15)
        since = clock()
        self._raw(tgt, "spawn_object", args)
        d2 = yield from self._wait_line("REF", tgt, since, 15)
        items = yield from self._census([tgt])
        good = d1 is not None and d1.get("st") == "done" and d2 is not None and d2.get("why") == "CANCELLED" and items == []
        ok_all &= self._row("B", "B8 cancelled id refused", good, t0, f"{d1} / {d2}")
        # B9: a body that never returns
        t0 = clock()
        r9, why = yield from self._act("selftest_wait", "selftest:B9", timeout=20, max_s=8)
        aborted = r9 is not None and r9.state == "failed" and "aborted" in why
        released = yield ("until", lambda: self.x["health"].in_flight == "", 6)
        ok_all &= self._row("B", "B9 endless body aborted, lock released", aborted and released and clock() - t0 <= 16, t0, why)
        # B10: aimed at a player
        t0 = clock()
        ps = self.x["world"].alive_players()
        if ps:
            p = ps[0]["pos"]
            near = [round(p[0] + 30), round(p[1])]
            i10 = ids.action()
            since = clock()
            self._raw(i10, "spawn_object", [TEST_OBJECT, near, 0.0, ["unseen", 300.0]])
            d = yield from self._wait_line("REF", i10, since, 15)
            items = yield from self._census([i10])
            ok_all &= self._row("B", "B10 creation in view refused", d is not None and d.get("why") == "GUARD:unseen" and items == [], t0, d)
        else:
            ok_all &= self._row("B", "B10 creation in view refused", False, t0, "no player position")
        # B11: the reply is lost; gate_status recovers it
        t0 = clock()
        self.x["faults"].arm("drop_next_reply")
        r11, why = yield from self._act("spawn_object", "selftest:B11", timeout=60, **{"class": TEST_OBJECT, "pos": [site[0] + 15, site[1]]})
        items = None
        if r11 is not None:
            items = yield from self._census([r11.id])
        good = r11 is not None and r11.state == "committed" and any("gate_status" in h[2] for h in r11.history) and items is not None and len(items) == 1
        ok_all &= self._row("B", "B11 lost reply recovered by status", good, t0, why)
        # B12: remove by tag
        t0 = clock()
        good = True
        for r in (r2, r11):
            if r is None:
                continue
            rr, why = yield from self._act("remove", f"selftest:B12:{r.id}", timeout=40, tag=r.id, unseen_only=True)
            good &= rr is not None and rr.state == "committed"
        items = yield from self._census([x for x in self.tags])
        ok_all &= self._row("B", "B12 remove by tag", good and items == [], t0, f"census {items}")
        # B13
        t0 = clock()
        errs = [e for e in self.errors[err0:] if "aizeus21" in e or "AIZ21" in e]
        ok_all &= self._row("B", "B13 no script error from V021 files", not errs, t0, errs[:2])
        return ok_all

    # ---------------------------------------------------------------- C: units and orders
    def _sec_C(self):
        clock = self.x["clock"]
        site = self.site
        ok_all = True
        t0 = clock()
        r1, why = yield from self._act("spawn_group", "selftest:C1", timeout=60, side="east", size="pair", stance="hold",
                                       pos=site, radius=30, count=2)
        ok_all &= self._row("C", "C1 spawn_group", r1 is not None and r1.state == "committed", t0, why)
        gid = next((p["ref"] for p in (r1.products if r1 else []) if p.get("k") == "group"), None)
        if gid is None:
            for s in ("C2", "C3", "C4", "C5", "C6", "C7"):
                ok_all &= self._row("C", s, False, clock(), "no test group")
            yield from self._cleanup_section("C")
            return False
        t0 = clock()
        a = yield from self._q("group_state", [gid])
        ok_all &= self._row("C", "C2 group_state", a is not None and a.get("exists") and "beh" in a and "wps" in a, t0, a)
        t0 = clock()
        posture = {"behaviour": "safe", "combat_mode": "hold_fire", "speed": "limited", "formation": "column", "stance": "up"}
        r3, why = yield from self._act("set_posture", "selftest:C3", timeout=40, group=gid, posture=posture)
        ok_all &= self._row("C", "C3 set_posture read back", r3 is not None and r3.state == "committed", t0, why)
        t0 = clock()
        g0 = (a or {}).get("pos") or site
        dest = [g0[0] + 80, g0[1]]
        r4, why = yield from self._act("move_group", "selftest:C4", timeout=60, group=gid, pos=dest, mode="move")
        arrived = False
        if r4 is not None and r4.state == "committed":
            end = clock() + 120
            while clock() < end:
                b = yield from self._q("group_state", [gid])
                if b and _d(b.get("pos"), dest) <= 40:
                    arrived = True
                    break
                yield ("sleep", 5)
        ok_all &= self._row("C", "C4 move_group: moved and arrived", arrived, t0, why)
        t0 = clock()
        pts = [[g0[0] + 40, g0[1] + 40], [g0[0] - 40, g0[1] + 40], [g0[0], g0[1] - 40]]
        r5, why = yield from self._act("patrol_route", "selftest:C5", timeout=60, group=gid, points=pts, cycle=True)
        ok_all &= self._row("C", "C5 patrol_route read back", r5 is not None and r5.state == "committed", t0, why)
        t0 = clock()
        post = self.x["executor"].posts.get(gid) or {"pos": g0, "route": []}
        r6, why = yield from self._act("rest_group", "selftest:C6", timeout=60, group=gid, pos=post["pos"], route=post.get("route") or [])
        back = False
        if r6 is not None and r6.state == "committed":
            end = clock() + 120
            while clock() < end:
                b = yield from self._q("group_state", [gid])
                if b and _d(b.get("pos"), post["pos"]) <= 30:
                    back = True
                    break
                yield ("sleep", 5)
        ok_all &= self._row("C", "C6 rest_group: back at the post", back, t0, why)
        t0 = clock()
        items = yield from self._census([r1.id])
        cen = self.x.get("census_unattributed", lambda: [])()
        ok_all &= self._row("C", "C7 census: the test group is attributed", bool(items) and not cen, t0,
                            f"tagged {len(items or [])}, unattributed {cen}")
        ok = yield from self._cleanup_section("C")
        return ok_all and ok

    def _cleanup_section(self, sec):
        t0 = self.x["clock"]()
        good = True
        for tag in list(dict.fromkeys(self.tags)):
            rr, why = yield from self._act("remove", f"selftest:{sec}:remove:{tag}", timeout=40, tag=tag, unseen_only=True)
            good &= rr is not None and rr.state == "committed"
        items = yield from self._census(self.tags)
        self.tags = []
        return self._row(sec, f"{sec}8 remove" if sec == "C" else f"{sec}4 remove all", good and items == [], t0, f"census {items}")

    # ---------------------------------------------------------------- D: speech and markers
    def _sec_D(self):
        clock = self.x["clock"]
        ok_all = True
        t0 = clock()
        r1, why = yield from self._speak_admin()
        ok_all &= self._row("D", "D1 speak (admin, host only)", r1 is not None and r1.state == "committed", t0, why)
        t0 = clock()
        name = f"aiz21_selftest_{self.x['ids'].nonce}"
        label = "self-test"
        r2, why = yield from self._act("set_marker", "selftest:D2", timeout=30, name=name, pos=self.site, kind="info", label=label, alpha=0.0)
        r3, why3 = yield from self._act("clear_marker", "selftest:D2clear", timeout=30, name=name)
        good = r2 is not None and r2.state == "committed" and r3 is not None and r3.state == "committed"
        ok_all &= self._row("D", "D2 marker set, read back, cleared", good, t0, f"{why} / {why3}")
        self.tags = [t for t in self.tags if t not in ((r2.id if r2 else ""), (r3.id if r3 else ""))]
        return ok_all

    def _speak_admin(self):
        """The one speak the self-test makes; it goes through the outbox like every other line (ST-5)."""
        outbox = self.x.get("outbox")
        if outbox is None:
            return None, "no outbox"
        r = outbox.admin_line("AI Zeus self-test: speech check (only the host sees this).", purpose="selftest:D1")
        if isinstance(r, dict) or r is None:
            return None, str(r)
        ok = yield ("until", lambda: r.state in TERMINAL, 20)
        return r, (r.history[-1][2] if ok else f"still {r.state}")

    # ---------------------------------------------------------------- E: creation
    def _sec_E(self):
        clock = self.x["clock"]
        site = self.site
        ok_all = True
        t0 = clock()
        b = yield from self._q("buildings_near", [site, 800])
        bpos = None
        if b:
            for x in b.get("buildings") or []:
                if len(x) >= 3 and isinstance(x[2], list):
                    bpos = x[2]
                    break
        if bpos is None:
            ok_all &= self._row("E", "E1 garrison_building", False, t0, "no building with rooms near the site")
        else:
            r1, why = yield from self._act("garrison_building", "selftest:E1", timeout=60, side="east", size="pair",
                                           pos=bpos, radius=25, count=2)
            ok_all &= self._row("E", "E1 garrison_building", r1 is not None and r1.state == "committed", t0, why)
        t0 = clock()
        self._row("E", "E2 build_set", None, t0, "SKIPPED: build_set is disabled (its V020 tool is more than one mission call)")
        t0 = clock()
        r3, why = yield from self._act("spawn_vehicle", "selftest:E3", timeout=40, **{"class": "B_Quadbike_01_F",
                                       "pos": [site[0] + 30, site[1] + 30], "crewed": False, "side": "west"})
        ok_all &= self._row("E", "E3 spawn_vehicle (quad)", r3 is not None and r3.state == "committed", t0, why)
        ok = yield from self._cleanup_section("E")
        return ok_all and ok

    # ---------------------------------------------------------------- report
    def table(self) -> str:
        if not self.rows:
            return f"self-test: {self.state}"
        lines = [f"SELF-TEST ({self.state}), site {self.x['world'].describe(self.site) if self.site else '?'}",
                 f"{'step':44} {'result':8} {'s':>6}  detail"]
        for sec, step, res, secs, detail in self.rows:
            lines.append(f"{step:44} {res:8} {secs:6.1f}  {detail[:70]}")
        lines.append("sections: " + "  ".join(f"{s} {'PASS' if v else 'FAIL'}" for s, v in self.section_ok.items()))
        return "\n".join(lines)
