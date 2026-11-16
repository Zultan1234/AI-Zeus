"""Prepared moves (moved from V020P curator/desk.py, unchanged).

An intent with one trigger and an expiry, armed by a model answer. At most two; the same verb on the same group
replaces the older one [ARMA lesson]. When the trigger holds, the Desk re-checks every veto against the present and
grants or records why not. Never fires after expiry or during stand-down. Schemes (D2 §7.2) are added in WP7.
"""
from __future__ import annotations

from gm.desk import budgets
from gm.desk.decisions import done, record
from gm.desk.vetoes import PERCEIVABLE
from gm.world.places import dist


def prep_key(intent: dict):
    """Two prepared moves are 'the same' when they use the same verb on the same group (or are both intel)."""
    intent = intent if isinstance(intent, dict) else {}
    return (intent.get("verb"), intent.get("group"))


def trigger_true(desk, trig: dict, asmt: dict, w, now: float) -> bool:
    ty = trig.get("type")
    try:
        if ty == "quiet_for":
            return asmt["features"]["since_event_s"] >= float(trig.get("s") or 0)
        if ty == "phase_is":
            return asmt["phase"] == trig.get("phase")
        if ty in ("players_within", "players_left"):
            pos = w.resolve(trig.get("place"))
            if pos is None:
                return False
            inside = any(dist(p["pos"], pos) <= float(trig.get("m") or 500) for p in w.alive_players())
            return inside if ty == "players_within" else not inside
        if ty == "players_heading_toward":
            pos = w.resolve(trig.get("place"))
            if pos is None or len(desk.centres) < 2:
                return False
            old = next((c for t, c in desk.centres if now - t >= 45), None)
            return old is not None and dist(old, pos) - dist(desk.centres[-1][1], pos) >= 100
    except (TypeError, ValueError, KeyError):
        return False
    return False


def store(desk, rec: dict, prepared: list, now: float) -> list:
    """Arm the prepared moves of a model answer (inside desk.finish). Returns what was stored."""
    stored = []
    for p in prepared:
        same = [q for q in desk.prepared if prep_key(q["intent"]) == prep_key(p.get("intent") or {})]
        if len(desk.prepared) - len(same) >= desk.d["prepared_max"]:
            break
        try:
            exp = min(float(p.get("expiry_s") or 0) or desk.d["prepared_max_expiry_s"], desk.d["prepared_max_expiry_s"])
        except (TypeError, ValueError):
            exp = desk.d["prepared_max_expiry_s"]
        entry = {"intent": p["intent"], "trigger": p["trigger"], "expires": now + exp, "by": rec["id"],
                 "blocked_logged": False}
        same = [q for q in desk.prepared if prep_key(q["intent"]) == prep_key(p["intent"])]
        for q in same:                       # found in game: D3 and D7 armed the same E2 move twice
            desk.prepared.remove(q)
        if same:
            rec.setdefault("prepared_replaced", []).extend(q["by"] for q in same)
        desk.prepared.append(entry)
        stored.append({"intent": p["intent"], "trigger": p["trigger"], "expiry_s": exp})
    return stored


def tick(desk, asmt: dict, w, now: float) -> list:
    out = []
    for p in list(desk.prepared):
        if now >= p["expires"]:
            desk.prepared.remove(p)
            rec = record(desk, "prepared_expired", asmt, now)
            rec.update(outcome="HOLD", decided_by="policy", reason=f"prepared move from {p['by']} expired unused",
                       intent=p["intent"])
            out.append(done(desk, rec))
            continue
        if not trigger_true(desk, p["trigger"], asmt, w, now):
            continue
        if asmt.get("standdown"):
            if not p["blocked_logged"]:
                p["blocked_logged"] = True
                rec = record(desk, "prepared_blocked", asmt, now)
                rec.update(outcome="HOLD", decided_by="policy", intent=p["intent"],
                           reason=f"prepared move from {p['by']} not granted: stand-down")
                out.append(done(desk, rec))
            continue
        desk.prepared.remove(p)
        r = desk._resolve(p["intent"], w)
        r["vetoes"] = desk.check(r, asmt, w, now)
        rec = record(desk, "prepared_fired", asmt, now)
        if r["vetoes"]:
            rec.update(outcome="HOLD", decided_by=f"mind, prepared at {p['by']}; vetoed by desk", intents=[r],
                       reason="not granted: " + "; ".join(v["reason"] for v in r["vetoes"]))
        else:
            rec.update(outcome="ACT", decided_by=f"mind, prepared at {p['by']}", intents=[r],
                       reason=str(r.get("purpose") or r.get("verb")), expectation=[r.get("expect")],
                       result="shadow: not executed")
            if r.get("verb") in PERCEIVABLE:
                budgets.spend_change(desk, now)
        out.append(done(desk, rec))
    return out
