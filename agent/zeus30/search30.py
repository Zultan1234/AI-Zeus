"""V030 FIND IT YOURSELVES (owner: "you directly pointed to each objective").

* Leads are shown as a SEARCH CIRCLE (`search_circle_m`, the site somewhere inside it, not at its centre) with the short
  tag - never the exact spot.
* The final site is NOT marked: the leads' clues DESCRIBE it from what is measured and real - the building type and
  storeys, the side of town, a real landmark within 150 m ("a 2-storey house on the north side of Kalithea, near the
  church"). "Target" is marked only once a player is at it (60 m) or the fight there has started.
* The hunt: the possible buildings are described in the clues, the map shows one search circle over the town - no "?"
  on each house. More buildings are considered (40, down to 110 m apart), so small towns work too.
* Papers no longer drop an exact marker on the map (place_intel `reveals`).
* NPCs (locals, the informant) describe places; they don't mark the secret site on the map, give turn-by-turn
  directions to its door, or walk the players all the way there - at most to 300 m short of it.
"""
from __future__ import annotations

import hashlib
import math

from zeus5.runtime import cprint

NPC_AGENTS = ("chat:npc", "chat:soldier", "npc")


def _h(s, mod) -> int:
    return int(hashlib.md5(str(s).encode()).hexdigest()[:8], 16) % mod


def circle_centre(oid, pos, r):
    """A circle that contains the site, centred off it (deterministic per task: it doesn't jump on a redraw)."""
    ang = math.radians(_h(oid, 360))
    off = r * (0.25 + 0.45 * _h(str(oid) + "d", 100) / 100)
    return [round(pos[0] + off * math.sin(ang)), round(pos[1] + off * math.cos(ang))]


def side_of_town(town_pos, pos) -> str:
    if not town_pos or math.dist(town_pos[:2], pos[:2]) < 90:
        return "in the middle of"
    ang = (math.degrees(math.atan2(pos[0] - town_pos[0], pos[1] - town_pos[1])) + 360) % 360
    return ["on the north side of", "on the north-east side of", "on the east side of", "on the south-east side of",
            "on the south side of", "on the south-west side of", "on the west side of", "on the north-west side of"][int((ang + 22.5) // 45) % 8]


def describe(words, pos, town, town_pos, features=None) -> str:
    """'a 2-storey house on the north side of Kalithea, near the church' - only measured / real things."""
    w = str(words or "a building").strip()
    w = ("a " + w[4:]) if w.lower().startswith("the ") else w
    s = f"{w} {side_of_town(town_pos, pos)} {town}"
    best = None
    for kind, p in (features or {}).items():
        if p and math.dist(p[:2], pos[:2]) <= 150 and (best is None or math.dist(p[:2], pos[:2]) < best[1]):
            best = (kind, math.dist(p[:2], pos[:2]))
    if best:
        s += f", near the {best[0]}"
    return s


def town_features(ctx, town) -> dict:
    mf = (ctx.get("v022") or {}).get("features")
    out = {}
    if mf is None or not town:
        return out
    try:
        for k in mf.has(town):
            p = mf.where(k, town)
            if p:
                out[k] = p
    except Exception:                                      # noqa: BLE001
        pass
    return out


# ====================================================================== planning
def plan_clues(ctx, plan: dict, prem: dict, env):
    """The leads describe the final place (or the hunt's houses) instead of revealing it; no exact map reveal."""
    from zeus28 import layout28  # noqa: PLC0415
    r = layout28.roles(prem)
    final = r["final"]
    if final is None or final["id"] not in (plan.get("sites") or {}):
        return
    fs = plan["sites"][final["id"]]
    town = fs.get("town") or ""
    tpos = env.town_pos(town) if env is not None else None
    feats = town_features(ctx, town)
    sh = plan.get("shell")
    if sh:
        descs = [describe(c.get("words"), c["pos"], town, tpos, feats) for c in sh["cands"]]
        order = sorted(range(len(descs)), key=lambda i: _h(str(sh["cands"][i]["pos"]), 1000))
        who = sh.get("who") or "him"
        line = f"They keep moving {who} between {len(descs)} houses in {town}: " + "; ".join(descs[i] for i in order) + "."
        for c, d in zip(sh["cands"], descs):
            c["desc"] = d
    else:
        line = f"The place: {describe(fs.get('words'), fs['pos'], town, tpos, feats)}."
    fs["desc"] = describe(fs.get("words"), fs["pos"], town, tpos, feats)
    for ph in plan.get("phases") or []:
        for e in ph.get("elements") or []:
            for k in ("text", "informant_knowledge"):
                if isinstance(e.get(k), str) and ("The place:" in e[k] or "They keep moving" in e[k]):
                    head = e[k].split("The place:")[0].split("They keep moving")[0].strip()
                    e[k] = (head + " " + line).strip()
            it = e.get("intel")
            if isinstance(it, dict):
                if isinstance(it.get("text"), str) and ("The place:" in it["text"] or "They keep moving" in it["text"]):
                    head = it["text"].split("The place:")[0].split("They keep moving")[0].strip()
                    it["text"] = (head + " " + line).strip()
                it.pop("reveal_pos", None)
            e.pop("reveal_pos", None)
    plan["clue_line"] = line


def better_hunt(shell29, cfg):
    """V029's hunt looked at the 16 nearest buildings with 300 m between them - in a small town it found none."""
    orig = shell29.plan_shell
    if getattr(orig, "_v030", False):
        return

    def plan_shell(plan, prem, env, c29):
        class Wide:
            def __init__(self, e):
                self.e = e

            def __getattr__(self, k):
                return getattr(self.e, k)

            def sites(self, pos, purpose, n=6, min_m=0, max_m=600):
                return self.e.sites(pos, purpose, n=max(n, 40), min_m=min_m, max_m=max(max_m, 900))

        notes = orig(plan, prem, Wide(env), dict(c29, shell_gap_m=float(c29.get("shell_gap_m", 180))))
        if not plan.get("shell"):
            notes = orig(plan, prem, Wide(env), dict(c29, shell_gap_m=110.0, shell_radius_m=1000))
        return notes

    plan_shell._v030 = True
    shell29.plan_shell = plan_shell


# ====================================================================== the map
def install_markers(ctx, ctl, v29, cfg):
    from zeus24 import app24  # noqa: PLC0415
    from zeus29 import design29  # noqa: PLC0415
    r = float((cfg.get("v030") or {}).get("search_circle_m", 350))
    prev = app24.progress_markers
    if getattr(prev, "_v030", False):
        return

    def progress_markers(start, done, cur, cur_name):
        op = ctl.store.current_op()
        if not op or not (op.get("plan") or {}).get("_v028"):
            return prev(start, done, cur, cur_name)
        objs = ctl.store.objectives(op["id"])
        act = [o for o in objs if o["status"] == "active" and not o["optional"] and (o.get("site") or {}).get("pos")]
        leads = [o for o in act if (o.get("info") or {}).get("lead")]
        items = []
        for i, o in enumerate(act[:4]):
            info = o.get("info") or {}
            tag = design29.tag_for(o, leads)
            p = o["site"]["pos"]
            if info.get("kind") == "extract":
                items.append([f"aiz11_v24_cur_{i}", "ICON", "mil_end", "ColorBlue", [round(p[0]), round(p[1])], [1, 1], tag, 1, "Solid", 0])
            elif info.get("lead") or info.get("kind") in ("reach", "intel"):
                c = circle_centre(o["id"], p, r)
                items.append([f"aiz11_v24_cur_{i}", "ELLIPSE", "", "ColorRed", c, [r, r], "", 0.35, "Border", 0])
                items.append([f"aiz11_v24_cur_{i}_l", "ICON", "mil_unknown", "ColorRed", c, [0.7, 0.7], tag, 1, "Solid", 0])
            # the final site: never here - see the hunt / found markers
        return items

    progress_markers._v030 = True
    app24.progress_markers = progress_markers


def install_found(ctx, ctl, v29, v30):
    """'Target' on the map only when a player is at the final site, or the fight there started; the hunt shows a search
    circle over its town instead of a '?' on each house."""
    from zeus5.dsl import sqf_value as sqv  # noqa: PLC0415
    sh = v29.get("shell")
    if sh is not None and not getattr(sh, "_v030", False):
        def items(st, shp):
            out = []
            if st.get("built") and st.get("found"):
                real = next(x for x in st["cands"] if x["id"] == st["real"])
                out.append(["aiz11_v29_hunt_target", "ICON", "mil_objective", "ColorRed", real["pos"], [1, 1], "Target", 1, "Solid", 0])
                return out
            ps = [c["pos"] for c in st["cands"]]
            cx, cy = sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)
            rad = max(math.dist([cx, cy], p) for p in ps) + 120
            out.append(["aiz11_v29_hunt_area", "ELLIPSE", "", "ColorOrange", [round(cx), round(cy)], [round(rad), round(rad)], "", 0.3, "Border", 0])
            out.append(["aiz11_v29_hunt_label", "ICON", "mil_unknown", "ColorOrange", [round(cx), round(cy)], [0.7, 0.7], "Search", 1, "Solid", 0])
            return out

        sh._items = items
        orig_tick = sh.tick

        def tick(ctl_, op):
            ch = orig_tick(ctl_, op)
            st = (ctl_.store.op(op["id"]) or op).get("contract", {}).get("v029_shell")
            if st and st.get("built") and not st.get("found"):
                real = next(x for x in st["cands"] if x["id"] == st["real"])
                if any(math.dist(p["pos"][:2], real["pos"]) <= 60 for p in sh._players()):
                    st["found"] = True
                    o2 = ctl_.store.op(op["id"])
                    sh._save(ctl_, o2, st)
                    sh._draw(st, (o2.get("plan") or {}).get("shell"))
                    cprint("op", f"V030 hunt: {real['id']} found by the players - 'Target' on the map")
                    return True
            return ch

        sh.tick, sh._v030 = tick, True
    # a fixed final site (no hunt): mark it once found
    orig = ctl._step_active

    def step_active(op):
        try:
            _found_fixed(ctx, ctl, op, v30, sqv)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 found: {e}")
        return orig(op)

    ctl._step_active = step_active


def _found_fixed(ctx, ctl, op, v30, sqv):
    plan = op.get("plan") or {}
    if plan.get("shell") or not plan.get("_v028"):
        return
    done = v30.setdefault("found", {})
    if done.get(op["id"]):
        return
    st = ctx.get("state")
    for o in ctl.store.objectives(op["id"]):
        info = o.get("info") or {}
        p = (o.get("site") or {}).get("pos")
        if info.get("kind") in ("rescue", "clear", "destroy", "capture") and o["status"] == "active" and p:
            if any(math.dist(x["pos"][:2], p[:2]) <= 60 for x in (st.players() if st is not None else []) if x.get("pos")):
                ctx["tools"]._q(f"[{sqv([['aiz11_v30_target', 'ICON', 'mil_objective', 'ColorRed', [round(p[0]), round(p[1])], [1, 1], 'Target', 1, 'Solid', 0]])}] "
                                f"call AIZ11_fnc_mapDraw", timeout=6)
                done[op["id"]] = True
                cprint("op", f"V030: the final site was found - 'Target' on the map")


# ====================================================================== NPCs describe, they don't point
def secret_spots(ctl) -> list:
    cur = ctl.store.current_op()
    if not cur or cur.get("state") not in ("ACTIVE", "READY"):
        return []
    plan = cur.get("plan") or {}
    out = []
    sh = plan.get("shell")
    if sh:
        out += [c["pos"] for c in sh.get("cands") or []]
    else:
        for o in ctl.store.objectives(cur["id"]):
            info = o.get("info") or {}
            p = (o.get("site") or {}).get("pos")
            if info.get("kind") in ("rescue", "clear", "destroy", "capture") and p and o["status"] != "done":
                out.append(p)
    return out


def install_npc_guard(ctx, ctl, v30):
    tools = ctx["tools"]
    if getattr(tools, "_v030_search", False):
        return
    inner = tools.run

    def run(name, args, agent_name="director"):
        if str(agent_name).startswith(NPC_AGENTS) and name in ("directions", "puppet", "mark") and isinstance(args, dict):
            spots = secret_spots(ctl)
            trap = (v30.get("trap") or {})
            if spots and not (trap.get("key") and str(args.get("npc") or args.get("from") or "") == trap.get("key")):
                a = dict(args)
                key = "to" if name in ("directions", "puppet") else "at"
                try:
                    p = list(tools._loc(a.get(key))[:2]) if a.get(key) else None
                except Exception:                          # noqa: BLE001
                    p = None
                d = min((math.dist(p, s[:2]) for s in spots), default=1e9) if p else 1e9
                if name == "puppet" and a.get("state") in ("lead", "goto") and d < 300:
                    return ("REFUSED: you only walk them PART of the way - lead them to a spot 300 m or more short of it "
                            "(the edge of town, a junction), then describe the rest. You never take them to the door.")
                if name in ("directions", "mark") and d < 200:
                    return ("REFUSED: you don't know the exact spot well enough to mark it or give turn-by-turn directions. "
                            "DESCRIBE it in your own words (which side of town, what kind of building, a landmark).")
                if name == "directions" and d < 450:
                    a["mark"] = False
                args = a
        return inner(name, args, agent_name)

    tools.run, tools._v030_search = run, True
