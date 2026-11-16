"""Hands: the acting side of the agent, built once per run and stepped from the main loop (D1 §4 steps 2-3, 8-10).

It owns the link to the gate (Outbound, LinkHealth, the query book), the action store, executor, reconcile, probes,
runs, the self-test, acting levels, the voice (knowledge, renderer, outbox) and the population. The Desk decides;
Hands carries out what the current level allows and reports evidence back.
"""
from __future__ import annotations

import time as _time
from pathlib import Path

from gm.act.actions import ActionStore
from gm.act.executor import Executor
from gm.act.faults import Faults
from gm.act.probes import Probes
from gm.act.reconcile import QueryBook, Reconcile
from gm.act.runs import Runs
from gm.act.selftest import SelfTest
from gm.act.tasks import Tasks
from gm.act.verbs import VerbRegistry
from gm.build.population import Population
from gm.core.ids import ActionIds
from gm.desk import intents
from gm.desk.levels import Levels
from gm.link.health import LinkHealth
from gm.link.outbound import Outbound
from gm.packs.loader import Packs
from gm.speak.outbox import SpeechOutbox
from gm.speak.render import Renderer
from gm.speak.voice import Voice
from gm.world.knowledge import HQKnowledge

TERMINAL = ("committed", "not_executed", "failed", "void", "cancelled")


class Hands:
    def __init__(self, cfg: dict, world, clock, rec_act, rec_speak=None, rec_build=None, rec_desk=None, plane=None,
                 say=None, bridge_dir=None, journal_dir=None, ids=None):
        self.cfg, self.world, self.clock, self.plane = cfg, world, clock, plane
        self.say = say or (lambda role, text: None)
        self.rec, self.rec_desk = rec_act, rec_desk
        sec = cfg.get("sections") or cfg
        self.health = LinkHealth(sec, clock)
        self.ids = ids or ActionIds(journal_dir)
        self.out = Outbound(bridge_dir or cfg.get("bridge_dir") or ".", None)
        self.reg = VerbRegistry()
        self.levels = Levels(cfg)
        self.store = ActionStore(rec_act, clock)
        self.qb = QueryBook(self.out, self.ids, self.health, rec_act, clock)
        self.qb.allowed = lambda: self.levels.current() >= 1 or self.selftest.state == "running"
        self.tasks = Tasks(self.qb, clock)
        self.faults = Faults(rec_act)
        self.rc = None
        self.probes = Probes(self.reg, self.tasks, lambda: self.rc, clock)
        self.ex = Executor(self.store, self.reg, self.levels, self.out, self.health, self.ids, self.qb, rec_act, clock, sec)
        self.rc = Reconcile(self.store, self.out, self.qb, self.health, self.reg, self.probes, rec_act, clock, sec,
                            sweeper=self.ex.sweep)
        self.rc.faults = self.faults
        self.runs = Runs(self.reg, rec_act, clock)
        self.knowledge = HQKnowledge(rec_speak)
        standing = cfg.get("standing") or {}
        sdir = Path(standing.get("_dir") or Path(__file__).resolve().parent.parent.parent / "standing")
        self.renderer = Renderer(personas=standing.get("personas.json") or None, personas_file=sdir / "personas.json")
        from gm.world.players import PlayerMemory
        jd = Path(journal_dir) if journal_dir else Path(__file__).resolve().parent.parent.parent / "journal"
        self.memory = PlayerMemory(jd / "players", session=self.ids.nonce, rec=rec_speak, clock=clock)
        self.outbox = SpeechOutbox(self.ex, rec_speak, self.knowledge, clock, memory=self.memory)
        self.voice = Voice(sec, self.outbox, self.knowledge, self.renderer, rec_speak, clock)
        self.packs = Packs((sec.get("packs") or {}).get("enabled", ["base", "rhs"]))
        self.population = Population(cfg, self.ex, rec_build, clock)
        self.selftest = SelfTest({"executor": self.ex, "store": self.store, "out": self.out, "ids": self.ids,
                                  "health": self.health, "rc": self.rc, "tasks": self.tasks, "levels": self.levels,
                                  "world": world, "faults": self.faults, "rec": rec_act, "clock": clock,
                                  "outbox": self.outbox, "census_unattributed": self.unattributed_now},
                                 sec, standing_dir=sdir)
        self.selftest.say = self.say
        self.auto_selftest = bool((sec.get("selftest") or {}).get("auto_at_epoch", True))
        self.last_try = -1e9
        self.healthy_since = None
        self.epoch = None
        self.faction_done_epoch = None
        self.population_epoch = None
        self.tags: dict = {}              # ref -> tag (AIZG_TAGS)
        self.begun: set = set()           # our command files the mission started (AIZ5_BEGIN n)
        self.checked_upto = 0             # files below this number were checked for being skipped
        self.base = standing.get("base.json") or {"pos": [15193, 17347], "radius_m": 400}
        self.style = standing.get("style.json") or {}
        self.last_level = None
        self.rc.listeners.append(self._terminal)
        if plane is not None:
            plane.attribute = self.attribute

    # ---------------------------------------------------------------- observations from the main loop
    def own_batch(self, n: int) -> bool:
        return any(w[0] == n for w in self.out.written)

    def on_obs(self, obs: dict):
        ty = obs.get("type")
        if ty == "gate":
            k, key, d = obs["kind"], obs["key"], obs["data"]
            self.rc.on_gate(k, key, d)
            self.selftest.on_gate(k, key, d)
            if k == "TAGS":
                self.tags = {str(i.get("ref")): str(i.get("tag")) for i in d.get("items") or [] if isinstance(i, dict)}
                if self.rec is not None:
                    self.rec.write("action", id="", state="tags", evidence="AIZG_TAGS", verb="", count=len(self.tags))
            elif k == "PACKS":
                on = self.packs.on_mods(d.get("mods") or [])
                self.say("sys", f"mods: {', '.join(d.get('mods') or []) or 'none'} -> packs on: {', '.join(on)}")
            elif k == "ERR":
                self.say("warn", f"V021 mission file reported a problem: {d}")
        elif ty == "gate_unknown":
            if self.plane is not None:
                self.plane._alarm(f"unknown AIZG line: {obs.get('text')}")
        elif ty == "heartbeat":
            self._skipped(int(obs.get("seq") or 0))
            self.out.on_heartbeat(obs.get("seq"))
        elif ty == "own_batch" and obs.get("mark") == "BEGIN":
            self.begun.add(int(obs.get("n")))
        elif ty == "own_batch" and obs.get("mark") == "END":
            self.out.done(int(obs.get("n")))
        elif ty == "status":
            self.health.on_status(obs.get("data") or {})
        elif ty == "epoch_line":
            self.health.on_epoch_line(obs.get("epoch"), obs.get("time"))
        elif ty == "situation":
            self.health.on_mission_time((obs.get("data") or {}).get("time"))
        elif ty == "script_error":
            self.selftest.on_script_error(str(obs.get("text") or ""))
        elif ty == "chat" and obs.get("is_player"):
            pass

    def _skipped(self, seq: int):
        self.checked_upto = self.qb.resend_skipped(seq, self.begun, self.checked_upto)

    # ---------------------------------------------------------------- attribution of census changes (D1 §6.1)
    def _our_refs(self) -> set:
        refs = set(self.tags)
        for r in self.store.items.values():
            refs.update(str(p.get("ref")) for p in r.products if isinstance(p, dict))
        return refs

    def attribute(self, d: dict) -> str:
        v20 = getattr(self, "v20", None)
        if v20 is not None and (v20.busy or _time.time() - v20.last_used < 240):
            return "made by a V020 tool (owner 2026-11-16: V020's tools run inside V021)"
        refs = self._our_refs()
        gid = str(d.get("group") or d.get("vehicle") or "")
        if gid and gid in refs:
            return f"tagged by {self.tags.get(gid) or 'an action of this agent'}"
        if d.get("kind") in ("orders_changed", "units_added"):
            for r in self.store.items.values():
                if r.params.get("group") == gid and r.state not in ("recorded", "not_executed", "cancelled", "void"):
                    return f"ordered by {r.id} ({r.verb})"
        return ""

    def unattributed_now(self) -> list:
        return [] if self.plane is None else [u.get("text") for u in self.plane.unattributed[-5:]]

    # ---------------------------------------------------------------- terminal states
    def _terminal(self, r):
        self.outbox.on_terminal(r)
        if r.state == "committed":
            if self.reg.get(r.verb)["shape"] == "run":
                self.runs.start(r)

    # ---------------------------------------------------------------- the step (main thread)
    def step(self, lock_ok: bool, isolated: bool, not_isolated: bool = False):
        mode = self.health.step()
        ep = self.health.epoch
        if ep is not None and ep != self.epoch:
            if self.epoch is not None:
                self.rc.void_all(f"the epoch changed ({self.epoch} -> {ep}): the mission restarted")
                self.tasks.cancel("selftest")
                self.tasks.cancel("probe:")
                self.selftest.state = "idle"
                self.population.items = []
                self.ex.posts.clear()
                self.out.reset()
            self.epoch = ep
            self.levels.new_epoch(ep)
        self.levels.set_conditions(lock_ok, isolated, not_isolated)
        if self.plane is not None and self.plane.unattributed and not self.levels.dropped and self.levels.licensed() >= 2:
            self.levels.drop(f"unattributed change: {self.plane.unattributed[-1].get('text', '')[:80]}")
        if mode == "resync" and self.health.heard_recently():
            if not any(r.state in ("sent", "unknown") for r in self.store.open_actions()):
                self.health.resync_done()
        self.selftest.check_abort()
        self.tasks.step()
        self.rc.step()
        self.runs.step(self.world)
        self.ex.step()
        self._auto_selftest(isolated)
        lv = self.levels.current()
        if lv != self.last_level:
            if self.rec_desk is not None:
                self.rec_desk.write("level", level=lv, describe=self.levels.describe())
            if self.last_level is not None:
                self.say("ok" if lv >= (self.last_level or 0) else "warn", f"acting level: {self.levels.describe()}")
            self.last_level = lv
        if lv >= 3:
            self._faction()
            self._populate()
            self.population.step(self.world, self.store)

    def _auto_selftest(self, isolated: bool):
        h, now, st = self.health, self.clock(), self.selftest
        ok = (self.auto_selftest and self.levels.max_level >= 1 and h.gate_alive() and isolated and self.levels.lock_ok
              and h.mode == "normal")
        if not ok:
            self.healthy_since = None
            return
        self.healthy_since = self.healthy_since or now
        if now - self.healthy_since < 10 or st.state == "running":
            return
        if st.state == "done" and st.epoch == h.epoch:
            return
        if st.state in ("deferred", "interrupted") and now - st.ended_at < 60:
            return
        if any(t.name.startswith("cleanup:selftest") and not t.finished for t in self.tasks.items):
            return
        self.last_try = now
        self.say("sys", st.start())

    def _faction(self):
        if self.faction_done_epoch == self.epoch:
            return
        self.faction_done_epoch = self.epoch
        f = self.style.get("factions") or {}
        side = f.get("enemy_side", "east")
        name = self.packs.faction(side, f.get("enemy", ""))
        if name:
            r = self.ex.submit(intents.make("set_faction", f"faction:{self.epoch}:{side}", "prep", by="build", side=side, faction=name))
            self.say("sys", f"enemy faction: {side} -> {name}" + (f" (refused: {r.get('refused')})" if isinstance(r, dict) else ""))

    def _populate(self):
        if self.population_epoch == self.epoch or not self.population.enabled:
            return
        if not self.world.places or not self.world.alive_players():
            return
        f = self.style.get("factions") or {}
        side = f.get("enemy_side", "east")
        self.population.car_class = self.packs.class_for_words("car", side) or "O_MRAP_02_F"
        self.population_epoch = self.epoch
        items = self.population.plan(self.world, self.base, self.style.get("density", "medium"), self.epoch, side)
        self.say("sys", f"populating the home area ({self.style.get('density', 'medium')}): {len(items)} item(s)")

    # ---------------------------------------------------------------- what the Desk asks for
    def can(self, verb: str) -> bool:
        c = self.reg.verbs.get(verb)
        return bool(c and c["enabled"] and self.levels.allows(c["level"]))

    def status_text(self) -> str:
        h = self.health
        open_ = self.store.open_actions()
        lines = [f"ACTING: {self.levels.describe()}",
                 f"  link: mode {h.mode}, epoch {h.epoch}, claim {h.claim or '-'} (ours {self.ids.controller}), "
                 f"gate heartbeat {'alive' if h.gate_alive() else 'NOT seen'}, next file {self.out.expected_next()}",
                 f"  actions: {len(self.store.items)} total, {len(open_)} open"
                 + (": " + ", ".join(f"{r.id} {r.verb} {r.state}" for r in open_[:6]) if open_ else ""),
                 f"  self-test: {self.selftest.state}" + (f", sections {self.selftest.section_ok}" if self.selftest.section_ok else ""),
                 f"  packs: {', '.join(p['id'] for p in self.packs.active)} (mods {', '.join(self.packs.mods) or '-'})",
                 f"  {self.population.summary()}"]
        last = [r for r in self.store.items.values()][-5:]
        for r in last:
            lines.append(f"    {r.id} {r.verb:<16} {r.state:<12} {r.history[-1][2][:80] if r.history else ''}")
        return "\n".join(lines)
