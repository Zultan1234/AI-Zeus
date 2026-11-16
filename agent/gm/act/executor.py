"""Executor (D4 §6.2): the single-flight dispatcher.

`submit(intent)`: level check (ST-12) -> purpose slot (an open action for the same purpose is returned as
`duplicate_of`) -> the verb's contract (exists, enabled, lane) -> concrete arguments -> ActionStore.create (journaled
before anything is sent).

`step()`: picks the next `recorded` action by lane priority; at most one `lock: world` action between send and
terminal-or-unknown; `lock: none` actions go at once. Just before sending: the mode must be normal, the epoch known;
a group about to receive its first order gets its `post` recorded first (group_state); `not_after` is the mission
clock now + the verb's expiry. Then the command file is written and the state becomes `sent`.
"""
from __future__ import annotations

from gm.act import resolve as R
from gm.link.outbound import GateCommand, NotReady

PRIORITY = {"reflex": 0, "reply": 1, "admin": 2, "deliberate": 3, "prep": 4, "selftest": 5}
GROUP_ORDERS = ("move_group", "rest_group", "patrol_route", "set_posture")


class Executor:
    def __init__(self, store, registry, levels, outbound, health, ids, qbook, rec, clock, cfg):
        self.store, self.reg, self.levels, self.out, self.health = store, registry, levels, outbound, health
        self.ids, self.qb, self.rec, self.clock = ids, qbook, rec, clock
        a = cfg.get("act") or {}
        self.order_spacing = float(a.get("order_spacing_s", 25))
        self.expiry_default = float(a.get("expiry_s_default", 20))
        self.posts: dict = {}             # group id -> {"pos", "posture", "route"} recorded before the first order
        self.post_pending: set = set()
        self.last_order: dict = {}        # group id -> wall time of the last order sent (T4.6)
        self.refusals: list = []

    # ---------------------------------------------------------------- submit
    def submit(self, intent):
        c = self.reg.verbs.get(intent.verb)
        if c is None:
            return self._refuse(intent, f"no contract for verb {intent.verb!r}")
        if not c["enabled"]:
            return self._refuse(intent, f"{intent.verb} is disabled: {'; '.join(c['confirm'])[:160]}")
        if intent.lane not in c["lanes"] and not (intent.lane == "selftest" and c.get("selftest_lane")):
            return self._refuse(intent, f"{intent.verb} is not available in the {intent.lane} lane")
        if not self.levels.allows(c["level"], intent.lane):
            return self._refuse(intent, f"level {self.levels.current()} is below {intent.verb}'s level {c['level']}")
        dup = self.store.open_for_purpose(intent.purpose)
        if dup is not None:
            return {"duplicate_of": dup.id, "state": dup.state}
        if self.health.epoch is None:
            return self._refuse(intent, "no epoch seen yet (the gate has not reported)")
        try:
            args = R.build_args(intent.verb, intent.params)
        except (R.ResolveError, KeyError) as e:
            return self._refuse(intent, f"arguments: {e}")
        return self.store.create(self.ids.action(), intent, args, self.health.epoch)

    def _refuse(self, intent, why: str):
        self.refusals = (self.refusals + [(intent.verb, intent.purpose, why)])[-50:]
        if self.rec is not None:
            self.rec.write("action", id="", state="refused", evidence=why, verb=intent.verb, purpose=intent.purpose,
                           lane=intent.lane)
        return {"refused": why}

    # ---------------------------------------------------------------- step
    def world_busy(self) -> bool:
        for r in self.store.open_actions():
            if r.state in ("sent", "accepted") and self.reg.get(r.verb)["lock"] == "world":
                return True
        return False

    def step(self):
        if self.health.mode not in ("normal",) or self.out.expected_next() is None:
            return
        now = self.clock()
        mnow = self.health.mission_now()
        if mnow is None:
            return
        waiting = sorted((r for r in self.store.open_actions() if r.state == "recorded"),
                         key=lambda r: (PRIORITY.get(r.lane, 9), r.created))
        busy = self.world_busy()
        for r in waiting:
            c = self.reg.get(r.verb)
            if r.epoch != self.health.epoch:
                self.store.move(r.id, "void", f"the epoch changed before sending ({r.epoch} -> {self.health.epoch})")
                continue
            if not self.levels.allows(c["level"], r.lane):
                continue                                           # waits; the level may come back
            if c["lock"] == "world" and busy:
                continue
            g = r.params.get("group")
            if r.verb in GROUP_ORDERS and g:
                if g not in self.posts:
                    self._ask_post(g)
                    continue
                last = self.last_order.get(g)
                if last is not None and now - last < self.order_spacing and r.lane not in ("reflex", "selftest", "admin"):
                    continue
            r.not_after = round(mnow + float(c["mission"].get("expiry_s") or self.expiry_default), 2)
            cmd = GateCommand(r.id, r.epoch, self.ids.controller, r.not_after, r.verb, r.args)
            try:
                n = self.out.send_gate(cmd)
            except (NotReady, OSError) as e:
                if self.rec is not None:
                    self.rec.write("action", id=r.id, state="recorded", evidence=f"not sent yet: {e}", verb=r.verb)
                return
            r.text = self.out.written[-1][1]
            r.sent_wall = now
            self.store.move(r.id, "sent", f"command file number {n} written", not_after=r.not_after)
            if g and r.verb in GROUP_ORDERS:
                self.last_order[g] = now
            if c["lock"] == "world":
                busy = True

    def _ask_post(self, gid: str):
        if gid in self.post_pending:
            return
        self.post_pending.add(gid)

        def got(a, gid=gid):
            self.post_pending.discard(gid)
            if a and a.get("exists"):
                route = [w[:2] for w in a.get("wps") or [] if len(w) > 2 and w[2] == "MOVE"]
                self.posts[gid] = {"pos": a.get("pos"), "route": route if len(route) >= 2 else [],
                                   "posture": {"behaviour": str(a.get("beh") or "").lower(),
                                               "combat_mode": {"BLUE": "hold_fire", "GREEN": "return_fire",
                                                               "YELLOW": "fire_at_will", "RED": "fire_at_will"}.get(a.get("cm"), ""),
                                               "speed": str(a.get("spd") or "").lower()}}
                if self.rec is not None:
                    self.rec.write("run", what="post recorded before the first order", group=gid, post=self.posts[gid])
        self.qb.ask("group_state", [gid], 10, got)

    # ---------------------------------------------------------------- sweep (D4 §6.5)
    def sweep(self, r):
        """A failed creating action: remove its products that no player can see (reflex lane)."""
        from gm.desk import intents
        if r.verb in ("remove", "speak", "set_posture", "move_group", "rest_group", "patrol_route", "clear_marker"):
            return
        it = intents.make("remove", f"sweep:{r.id}", "reflex", decision=r.decision, by="act", tag=r.id, unseen_only=True)
        self.submit(it)
