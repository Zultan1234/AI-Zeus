"""V024 operations: travel, the right place, one task at a time, objectives apart, a two-line briefing.

* Area choice (replaces V023's): the story's MAIN place wins (docks > airfield > castle > military > ... > industry;
  "warehouse" alone never outvotes docks), and the area must be min_area_m..max_area_m from HQ so there is a journey.
  When the area moves, the old town's name in the story text is replaced (V023 told a Kalithea story in Gravia).
* Objectives are chained: each non-optional objective needs the one before it. The players see one at a time.
* Objectives sit at least min_obj_gap_m apart (moved onto free dry ground by the mission if needed).
* The briefing is two short lines; everything else is said only when asked.
* The controller's own objective markers are off: zeus24/app24.py draws the current objective and the progress arrows.
"""
from __future__ import annotations

import math

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus23 import ops23
from zeus23.world23 import needed_features

PRIORITY = {"docks": 10, "airfield": 8, "castle": 7, "military": 6, "lighthouse": 6, "stadium": 5, "quarry": 5, "power": 5,
            "hospital": 4, "church": 4, "fuel": 3, "market": 2, "industry": 1}


def install(ctx, cfg, v):
    ctl = ctx.get("controller")
    if ctl is None:
        return
    c24 = cfg.get("v024") or {}
    ops23.fix_area = lambda c, vv, prem, towns: fix_area(c, vv, prem, towns, c24)

    # chain the objectives (one task at a time)
    orig_prem = ctl._premise_call

    def premise_call(sys_prompt, payload, *a, **k):
        prem = orig_prem(sys_prompt, payload, *a, **k)
        if isinstance(prem, dict):
            chain(prem)
        return prem

    ctl._premise_call = premise_call

    # objectives apart: right after V023's feature snapping (it is called inside V023's _store_graph wrapper)
    orig_snap = ops23.snap_to_features

    def snap_then_spread(c, vv, plan, area):
        notes = orig_snap(c, vv, plan, area)
        try:
            notes = list(notes or []) + spread_objectives(ctx, plan, float(c24.get("min_obj_gap_m", 180)))
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V024 spacing: {e}")
        return notes

    ops23.snap_to_features = snap_then_spread
    ctl._draw_markers = lambda op: None                    # app24 draws one current objective + arrows

    def briefing(op):
        prem = (op["contract"] or {}).get("premise") or {}
        first = next((o for o in ctl.store.objectives(op["id"]) if not o["prereq"]), None)
        story = str(prem.get("premise") or "").split(". ")[0][:150]
        lines = [f"{op['name']}: {story}."]
        if first:
            lines.append(f"First: {first['name'][:70]}. Marked on your map.")
        return lines

    ctl.briefing = briefing


def chain(prem: dict):
    prev = None
    for o in prem.get("objectives") or []:
        if o.get("optional"):
            continue
        if prev and not o.get("prereq"):
            o["prereq"] = [prev]
        prev = o.get("id")


def fix_area(ctx, v, prem, towns, c24) -> str:
    mf = v.get("features")
    lo, hi = float(c24.get("min_area_m", 2500)), float(c24.get("max_area_m", 6000))
    try:
        hq = ctx["state"].resolve("HQ")
    except Exception:                                      # noqa: BLE001
        hq = None
    text = " ".join([str(prem.get(k) or "") for k in ("title", "premise", "player_goal")] +
                    [str(o.get("intent") or "") for o in prem.get("objectives") or []] +
                    [str(c.get("where_hint") or "") for c in prem.get("characters") or []])
    need = needed_features(text)
    if "docks" in need and "industry" in need:
        need.remove("industry")                            # a fish warehouse belongs to the docks
    main = max(need, key=lambda k: PRIORITY.get(k, 0)) if need else ""

    def dist(name):
        p = (mf.get(name) or {}).get("pos") if mf is not None else None
        if p is None:
            try:
                p = ctx["state"].resolve(name, 0, 0)
            except Exception:                              # noqa: BLE001
                p = None
        return math.dist(hq[:2], p[:2]) if hq and p else None

    def ok(name):
        d = dist(name)
        has = set(mf.has(name)) if (mf is not None and mf.ready) else set()
        return (not main or main in has) and (d is None or lo <= d <= hi)

    area = prem.get("area")
    if area and ok(area):
        if mf is not None and mf.ready:
            prem["_features"] = {k: mf.where(k, area) for k in need}
        return ""
    cands = []
    for t in towns or ([p["name"] for p in mf.places] if mf is not None else []):
        if not ok(t):
            continue
        has = set(mf.has(t)) if (mf is not None and mf.ready) else set()
        score = sum(PRIORITY.get(k, 1) for k in need if k in has)
        d = dist(t) or 0
        cands.append((score, -abs(d - (lo + 1000)), t))
    if not cands and mf is not None and mf.ready and main:          # nothing in range: the nearest with the main place
        cands = [(1, -(dist(p["name"]) or 0), p["name"]) for p in mf.places if main in mf.has(p["name"]) and (dist(p["name"]) or 0) >= 800]
    if not cands:
        return f"kept {area}: no town {int(lo)}-{int(hi)} m from HQ has {main or 'what the story needs'}"
    cands.sort(reverse=True)
    old, new = area, cands[0][2]
    prem["area"] = new
    for k in ("title", "premise", "player_goal"):
        if isinstance(prem.get(k), str) and old:
            prem[k] = prem[k].replace(old, new)
    for o in prem.get("objectives") or []:
        if isinstance(o.get("intent"), str) and old:
            o["intent"] = o["intent"].replace(old, new)
    if mf is not None and mf.ready:
        prem["_features"] = {k: mf.where(k, new) for k in need}
    d = dist(new)
    return (f"the story needs {main or 'a journey'}; {old} " + ("does not have it" if main and mf is not None and main not in mf.has(old or "") else "is too close/far")
            + f" - the operation moves to {new}" + (f" ({int(d)} m from HQ)" if d else ""))


def spread_objectives(ctx, plan, gap) -> list:
    objs = [e for ph in plan.get("phases") or [] for e in ph.get("elements") or [] if e.get("type") == "objective" and e.get("pos")]
    notes, placed = [], []
    tools = ctx["tools"]
    for e in objs:
        p = list(e["pos"][:2])
        near = next((q for q in placed if math.dist(q, p) < gap), None)
        if near is not None:
            ang = math.atan2(p[0] - near[0], p[1] - near[1]) if math.dist(p, near) > 1 else math.radians(len(placed) * 97)
            tgt = [near[0] + gap * 1.15 * math.sin(ang), near[1] + gap * 1.15 * math.cos(ang)]
            try:
                r = tools._q(f"[{sqv([round(tgt[0]), round(tgt[1])])}, 15] call AIZ24_fnc_offRoad", timeout=6)
                if isinstance(r, dict) and r.get("pos"):
                    tgt = r["pos"]
            except Exception:                              # noqa: BLE001
                pass
            e["pos"] = [round(tgt[0]), round(tgt[1])]
            notes.append(f"objective '{str(e.get('name'))[:30]}' moved {int(math.dist(p, e['pos']))} m (was on top of another)")
            p = e["pos"]
        placed.append(p)
    return notes
