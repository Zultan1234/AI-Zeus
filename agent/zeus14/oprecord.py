"""V014 OPERATION RECORD: one shared, persistent picture of the running operation for every role.

  purpose / background / factions and their motive / concept and why
  elements: what the plan creates, per phase - planned -> live (with its key) -> done, or FAILED (with the reason)
  objectives (and other ways to complete them), consequences (success / failure / delay)
  told:        what the players have been told (HQ, Zeus) - world truth and player knowledge are kept apart
  npc:         what each story person knows / believes (an NPC may be wrong; the record is not)
  commitments: promises made to the players (support, a ride, "my cousin has a pickup") - open / kept / broken

Uses:
  * PromiseGuard14: a claim is fine when the thing EXISTS or the plan has it as a PLANNED element (V013 refused the
    stage-2 hostage four times because it was not spawned yet). Talking about a FAILED element is refused.
  * No silent degradation: a failed element is a REDESIGN item for the Director, never quietly something smaller.
  * Compact views per role (Director: everything; HQ: what players may know + promises; NPC: his own beliefs).
Saved to op_record.json so a restarted agent keeps the story."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from zeus13.truth13 import CLAIMS, PromiseGuard, _sentences, affirmative

KEY = re.compile(r"\b([PVNCKOT]\d{1,5}|TR\d+|H\d+)\b")
PROMISE = re.compile(r"\b(i'?ll send|we'?ll send|sending|on (its|the) way|inbound|eta|will be there|i'?ll (bring|get|take|walk|show|meet)|"
                     r"we'?ll (bring|get|pick)|stand by for|coming to you|is waiting for you|will wait|has (an? |his |her )?(old )?(pick-?up|truck|car|van|boat))\b",
                     re.I)
ELEMENT_WORDS = {"hostage": "hostage captive prisoner", "intel": "intel laptop documents", "garrison": "garrison squad enemies",
                 "patrol": "patrol", "set": "set", "composition": "composition", "convoy": "convoy", "twist": "twist",
                 "radio": "", "contact": "informant contact", "transport": "transport ride helicopter", "mortar": "mortar",
                 "aa": "aa anti-air", "sniper": "sniper marksman", "qrf": "qrf reinforcements counter-attack"}


class OpRecord:
    def __init__(self, path: Path, log=None):
        self.path, self.log = Path(path), log or (lambda *a: None)
        self._lock = threading.RLock()
        self.r: dict = {}
        try:
            self.r = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            self.r = {}

    # ------------------------------------------------------------------ lifecycle
    @property
    def active(self) -> bool:
        return bool(self.r.get("name")) and not self.r.get("ended")

    def save(self):
        try:
            with self._lock:
                self.path.write_text(json.dumps(self.r, indent=1, default=str), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def start(self, plan: dict, area: str = "", area_pos=None):
        with self._lock:
            els = []
            for pi, ph in enumerate(plan.get("phases") or []):
                for ei, e in enumerate(ph.get("elements") or []):
                    t = str(e.get("type", ""))
                    desc = " ".join(str(e.get(k, "")) for k in ("what", "want", "description", "name", "card", "set", "composition", "message", "goal") if e.get(k))
                    els.append({"id": f"E{pi + 1}.{ei + 1}", "phase": ph.get("name") or f"phase {pi + 1}", "type": t,
                                "desc": desc[:160], "status": "planned", "key": "", "why": ""})
            self.r = {"name": plan.get("name") or "operation", "type": plan.get("type", ""), "area": area,
                      "area_pos": list(area_pos[:2]) if area_pos else None, "purpose": str(plan.get("story") or plan.get("briefing") or plan.get("concept") or "")[:300],
                      "concept": str(plan.get("concept") or ""), "why": str(plan.get("why") or ""), "factions": plan.get("factions") or {},
                      "consequences": plan.get("consequences") or {}, "objectives": [], "elements": els, "told": [], "npc": {},
                      "commitments": [], "facts": [], "started": time.time(), "ended": None}
        self.save()

    def end(self, outcome: str = ""):
        with self._lock:
            if self.r:
                self.r["ended"] = time.time()
                self.r["outcome"] = outcome
        self.save()

    # ------------------------------------------------------------------ updates
    def element_result(self, phase_name: str, element: dict, result: str):
        bad = str(result).startswith(("REFUSED", "INVALID", "FAILED", "NO_", "NOT", "tool error", "UNKNOWN"))
        t = str(element.get("type", ""))
        with self._lock:
            for e in self.r.get("elements", []):
                if e["phase"] == phase_name and e["type"] == t and e["status"] == "planned":
                    e["status"] = "failed" if bad else "live"
                    e["why"] = str(result)[:160] if bad else ""
                    m = KEY.search(str(result))
                    e["key"] = m.group(1) if (m and not bad) else ""
                    break
        self.save()

    def failed(self) -> list:
        return [e for e in self.r.get("elements", []) if e["status"] == "failed" and not e.get("redesigned")]

    def told(self, who: str, text: str):
        if not self.active:
            return
        with self._lock:
            self.r["told"] = (self.r.get("told", []) + [{"who": who, "text": str(text)[:200], "t": time.time()}])[-30:]
            if PROMISE.search(str(text)):
                self.commit(who, text)
        self.save()

    def commit(self, who: str, text: str, kind: str = "promise"):
        with self._lock:
            cs = self.r.setdefault("commitments", [])
            if any(c["text"] == str(text)[:160] for c in cs):
                return
            cs.append({"id": f"M{len(cs) + 1}", "by": who, "text": str(text)[:160], "kind": kind, "status": "open", "t": time.time()})
            self.r["commitments"] = cs[-20:]

    def close_commitment(self, cid: str, status: str = "kept"):
        with self._lock:
            for c in self.r.get("commitments", []):
                if c["id"] == cid:
                    c["status"] = status
        self.save()

    def npc_belief(self, key: str, name: str, belief: str):
        with self._lock:
            n = self.r.setdefault("npc", {}).setdefault(key, {"name": name, "beliefs": []})
            n["beliefs"] = (n["beliefs"] + [str(belief)[:160]])[-6:]
        self.save()

    def fact(self, text: str):
        with self._lock:
            self.r["facts"] = (self.r.get("facts", []) + [str(text)[:200]])[-20:]
        self.save()

    # ------------------------------------------------------------------ evidence for claims
    def planned_text(self) -> str:
        """Words of planned or live elements (for the promise check)."""
        out = []
        for e in self.r.get("elements", []) if self.active else []:
            if e["status"] in ("planned", "live", "done"):
                out.append((e["type"] + " " + ELEMENT_WORDS.get(e["type"], "") + " " + e["desc"]).lower())
        return " | ".join(out)

    def failed_text(self) -> str:
        return " | ".join((e["type"] + " " + e["desc"]).lower() for e in self.failed())

    # ------------------------------------------------------------------ views
    def view(self, role: str = "director") -> str:
        if not self.active:
            return ""
        r = self.r
        lines = [f"OPERATION {r['name']} ({r.get('type') or 'custom'}) at {r.get('area') or '?'}: {r.get('purpose', '')[:160]}"]
        if r.get("concept") and role == "director":
            lines.append(f"  concept: {r['concept'][:160]}" + (f" - why: {r['why'][:120]}" if r.get("why") else ""))
        if role == "director":
            els = r.get("elements", [])
            if els:
                lines.append("  elements: " + "; ".join(f"{e['id']} {e['type']} {e['status'].upper()}" + (f" {e['key']}" if e["key"] else "")
                                                        + (f" ({e['why'][:50]})" if e["status"] == "failed" else "") for e in els[:14]))
            if r.get("consequences"):
                lines.append("  consequences: " + "; ".join(f"{k}: {v}" for k, v in r["consequences"].items())[:220])
        else:
            live = [e for e in r.get("elements", []) if e["status"] in ("live", "done") and e["type"] not in ("radio", "twist")]
            if live:
                lines.append("  in the game now: " + "; ".join(f"{e['type']} {e['desc'][:40]}" for e in live[:8]))
            planned = [e for e in r.get("elements", []) if e["status"] == "planned" and e["type"] not in ("radio", "twist")]
            if planned:
                lines.append("  later in the plan (not there yet - say 'next', never 'there is'): " + "; ".join(f"{e['type']} {e['desc'][:30]}" for e in planned[:6]))
        open_c = [c for c in r.get("commitments", []) if c["status"] == "open"]
        if open_c:
            lines.append("  OPEN PROMISES to the players: " + "; ".join(f"{c['id']} {c['by']}: {c['text'][:70]}" for c in open_c[-5:]))
        if role == "director" and r.get("told"):
            lines.append("  players were told: " + " | ".join(t["text"][:60] for t in r["told"][-4:]))
        return "\n".join(lines)

    def npc_view(self, key: str) -> str:
        n = (self.r.get("npc") or {}).get(key)
        return ("What you believe (may be wrong): " + "; ".join(n["beliefs"])) if n else ""


class PromiseGuard14(PromiseGuard):
    """V013 check + the operation record: planned elements count; failed ones are refused with the reason."""

    def check(self, text: str) -> str | None:
        if not self.cfg.get("features", {}).get("promise_guard", True):
            return None
        rec = self.ctx.get("oprecord")
        planned = rec.planned_text() if rec is not None else ""
        failed = rec.failed_text() if rec is not None else ""
        for s in _sentences(text):
            if not affirmative(s):
                continue
            for rx, words, todo in CLAIMS:
                m = rx.search(s)
                if not m:
                    continue
                if any(w in failed for w in words) and not self.exists(words):
                    return (f"REFUSED by the promise check: '{m.group(0)}' FAILED to be created in this operation (see the record). Redesign it "
                            f"(create it another way or change the plan) - don't announce it.")
                if any(w in planned for w in words):
                    continue                              # the plan has it: fine (say "next" if it is not live yet)
                if not self.exists(words):
                    return (f"REFUSED by the promise check: you mention '{m.group(0)}' but nothing like that exists in the game or in the "
                            f"operation plan. The players will look for it. {todo[:1].upper() + todo[1:]}.")
        return None
