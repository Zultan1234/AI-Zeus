"""Acting levels (D1 §6.4).

The level is the minimum of `max_level` (config), the last `/level n` typed by an admin, and what the self-test has
licensed in the current epoch. L1 needs the lock and the verdict ISOLATED. L2 needs self-test sections A, B, C, D;
L3 needs E as well. L4 (operations) and L5 (plays, transport) are not built in this release: the highest level
reachable is L3.

A verdict that falls to NOT ISOLATED, or an unattributed group in the census, drops the level to L1 until an admin
types /level again. A new epoch clears every licence.
"""
from __future__ import annotations

BUILT_MAX = 3
NEEDS = {2: ("A", "B", "C", "D"), 3: ("A", "B", "C", "D", "E")}
NAMES = {0: "L0 watch", 1: "L1 link", 2: "L2 speak and direct", 3: "L3 create", 4: "L4 operate", 5: "L5 extended"}


class Levels:
    def __init__(self, cfg: dict):
        self.max_level = int(cfg.get("max_level", 0))
        # 2026-11-16 owner: the self-test no longer gates acting; it is a report run on demand (/selftest)
        sec = cfg.get("sections") or cfg              # the loaded config keeps the file's sections under "sections"
        self.selftest_required = bool((sec.get("selftest") or {}).get("required", True))
        self.admin = None                 # /level n
        self.passed: set = set()          # self-test sections passed this epoch
        self.epoch = None
        self.dropped = ""                 # why the level was dropped to L1 ("" = not dropped)
        self.lock_ok = False
        self.isolated = False

    def new_epoch(self, epoch: str):
        if epoch != self.epoch:
            self.epoch = epoch
            self.passed = set()

    def set_conditions(self, lock_ok: bool, isolated: bool, not_isolated: bool = False):
        """`isolated`: the verdict is ISOLATED. `not_isolated`: it is NOT ISOLATED (evidence of another actor) - that
        drops the level to L1 until /level. UNKNOWN (e.g. a stale report) only suspends the licences while it lasts."""
        was = self.licensed()
        self.lock_ok, self.isolated = bool(lock_ok), bool(isolated)
        if not_isolated and self.lock_ok and not self.dropped and was >= 2:
            self.dropped = "the isolation verdict fell to NOT ISOLATED"

    def section_passed(self, sec: str, ok: bool):
        if ok:
            self.passed.add(sec)
        else:
            self.passed.discard(sec)

    def drop(self, why: str):
        self.dropped = why

    def set_admin(self, n: int):
        self.admin = max(0, min(5, int(n)))
        self.dropped = ""

    def licensed(self) -> int:
        if not self.lock_ok:
            return 0
        if not self.isolated:
            return 1 if (self.passed or not self.selftest_required) else 0           # NOT ISOLATED after a licence: drop to L1 (queries only)
        if not self.selftest_required:
            return BUILT_MAX
        lv = 1
        for n in (2, 3):
            if all(s in self.passed for s in NEEDS[n]):
                lv = n
        return lv

    def current(self) -> int:
        lv = min(self.max_level, self.licensed(), BUILT_MAX)
        if self.admin is not None:
            lv = min(lv, self.admin)
        if self.dropped:
            lv = min(lv, 1)
        return max(0, lv)

    def allows(self, verb_level: int, lane: str = "") -> bool:
        cur = self.current()
        if lane == "selftest":
            return cur >= 1 and self.max_level >= 1
        return cur >= int(verb_level)

    def describe(self) -> str:
        cur = self.current()
        why = []
        if not self.lock_ok:
            why.append("lock not held")
        if not self.isolated:
            why.append("verdict not ISOLATED")
        if self.max_level < 3:
            why.append(f"max_level {self.max_level}")
        if self.admin is not None:
            why.append(f"/level {self.admin}")
        if self.dropped:
            why.append(f"dropped: {self.dropped}")
        missing = [s for s in NEEDS[3] if s not in self.passed]
        if missing:
            why.append("self-test sections not passed: " + ", ".join(missing))
        return f"{NAMES[cur]}" + (f" ({'; '.join(why)})" if why else "")
