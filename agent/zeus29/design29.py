"""V029 OPERATION DESIGN RULES (owner, 2026-11-29):

* Places are named only by what is real: the town, a direction, and the MEASURED building type ("the 3-storey house,
  north side of Kalithea"). Never a use the game doesn't have ("fish warehouse", "shed on the waterfront", "bakery").
  The premise text is scrubbed; the operation's task names are written by code from the measured sites.
* Map markers: one short marker per open task ("A: van", "B: contact", "Target", "HQ"), never the whole sentence; two
  markers closer than 300 m become one; a label that would sit on a town's name is moved off it. The controller's own
  objective markers are not drawn for V028/V029 plans (they were stacked on top of the lead markers).
* The hostage is held INSIDE the building that is cleared: the stronghold is built first and the hostage is put in the
  same building (V028 put him in a shed next to it, standing in the open).
* Diversions: at least one on every journey - a spot ahead that no player can see is searched at several distances,
  not just one.
"""
from __future__ import annotations

import math
import re

from zeus5.runtime import cprint

# ====================================================================== place words
USE_NOUNS = (r"warehouses?|sheds?|bakery|bakeries|docks?|piers?|harbou?r(?:side)?|quays?|wharf|waterfront|factory|factories|mills?|"
             r"barns?|hangars?|garages?|workshops?|stores?|shops?|markets?|church(?:es)?|chapels?|schools?|hospitals?|clinics?|"
             r"hotels?|bars?|caf[eé]s?|tavernas?|taverns?|restaurants?|pump ?houses?|water ?towers?|lighthouses?|farmhouses?|"
             r"villas?|mansions?|offices?|depots?|cannery|canneries|boathouses?|stables?|silos?|sawmill|police station|post office|"
             r"town hall|gas station|petrol station|fuel station|cinema|museum|bank|pharmacy|butcher'?s?|fish ?market")
PLACE_RX = re.compile(r"\b(?:(?:the|a|an|that|this|some)\s+)?(?:(?!(?:in|at|on|of|to|by|near|from)\b)[\w'-]+\s+){0,2}?(" + USE_NOUNS + r")\b", re.I)
STOP = {"house", "building", "houses", "buildings"}


def allowed_nouns(plan: dict, features=()) -> set:
    """Nouns that ARE real here: the measured building types of the plan's sites, and the map features of its towns."""
    ok = set()
    for v in (plan or {}).get("sites", {}).values():
        for w in re.findall(r"[a-z]+", str(v.get("words") or "").lower()):
            ok.add(w)
    for f in features or []:
        for w in re.findall(r"[a-z]+", str(f).lower()):
            ok.add(w)
    return ok


LOC_NOUNS = r"docks?|piers?|harbou?r(?:side)?|quays?|wharf|waterfront|marina|seafront|promenade"
LOC_RX = re.compile(r"\s*,?\s*\b(?:on|at|by|near|along|off|from|beside|of|in|into|to|towards?|around)\s+(?:the|a|an)\s+(?:[\w'-]+\s+){0,1}?(" + LOC_NOUNS + r")\b", re.I)


def _real(noun: str, allowed: set) -> bool:
    noun = noun.lower().replace(" ", "")
    base = re.sub(r"(es|s)$", "", noun)
    return noun in allowed or base in allowed or any(a.startswith(base) for a in allowed if len(base) >= 4)


def scrub(text: str, allowed: set) -> str:
    """'the fish warehouse' -> 'the building', 'on the waterfront' -> '' - unless such a place is real here."""
    text = LOC_RX.sub(lambda m: m.group(0) if _real(m.group(1), allowed) else "", str(text or ""))
    def rep(m):
        if _real(m.group(1), allowed):
            return m.group(0)
        lead = m.group(0)[:1]
        return ("A building" if lead.isupper() else "a building") if not m.group(0).lower().startswith(("the ", "that ", "this ")) \
            else ("The building" if lead.isupper() else "the building")
    s = PLACE_RX.sub(rep, str(text or ""))
    s = re.sub(r"\b(a|the) building building\b", r"\1 building", s)
    return re.sub(r"\ba building in the building\b", "a building", s)


def scrub_premise(prem: dict, allowed: set) -> int:
    n = 0

    def f(t):
        nonlocal n
        s = scrub(t, allowed)
        n += s != t
        return s
    for k in ("premise", "player_goal"):
        if isinstance(prem.get(k), str):
            prem[k] = f(prem[k])
    for o in prem.get("objectives") or []:
        if isinstance(o, dict):
            for k in ("intent", "clue"):
                if isinstance(o.get(k), str):
                    o[k] = f(o[k])
    for c in prem.get("characters") or []:
        if isinstance(c, dict) and isinstance(c.get("where_hint"), str):
            c["where_hint"] = f(c["where_hint"])
    if isinstance(prem.get("hq_knows"), list):
        prem["hq_knows"] = [f(x) for x in prem["hq_knows"]]
    return n


PREMISE_RULE = """
V029 PLACES (the owner's rule - it overrides the rules above): name places ONLY by town ("in Kalithea") or as "a house" /
"a building" in a town. NEVER give a building a use or a kind (warehouse, shed, docks, pier, harbour, bakery, factory,
church, shop, bar...) - the code measures the real buildings and names them. Never use a player's name for a character.
"""


# ====================================================================== task names from the measured sites
def task_names(prem: dict, plan: dict) -> dict:
    """objective id -> a short, true task name ('Search the van near Telos', 'Find Kostas in Anthrakia', 'Rescue Benny Marsh')."""
    from zeus28 import layout28  # noqa: PLC0415
    sites = (plan or {}).get("sites") or {}
    chars = [c for c in prem.get("characters") or [] if isinstance(c, dict)]
    hostage = next((c["name"] for c in chars if c.get("role") == "hostage"), "")
    informant = next((c["name"] for c in chars if c.get("role") in ("informant", "witness")), "")
    out = {}
    for o in prem.get("objectives") or []:
        s = sites.get(o["id"]) or {}
        town = s.get("town") or ""
        kind = o.get("kind")
        if kind == "extract":
            out[o["id"]] = f"Bring {hostage} back to HQ" if hostage else "Return to HQ"
        elif s.get("kind") == "fight":
            veh = layout28.vehicle_in(o.get("intent"))
            out[o["id"]] = (f"Search the {veh[1]} near {town}" if veh else f"Search {s.get('words') or 'the building'} in {town}")
        elif s.get("kind") == "talk":
            out[o["id"]] = f"Find {informant} in {town}" if informant else f"Ask the locals in {town}"
        elif kind == "rescue" and hostage:
            out[o["id"]] = f"Rescue {hostage}"
        elif kind in ("clear", "destroy", "capture") and town:
            out[o["id"]] = f"{kind.title()} {s.get('words') or 'the building'} in {town}"
    return out


def tag_for(o: dict, leads: list) -> str:
    """The short map label of a task."""
    info = o.get("info") or {}
    if info.get("tag"):
        return str(info["tag"])[:14]
    if info.get("lead") and o in leads and len(leads) > 1:
        return "AB"[leads.index(o)] if leads.index(o) < 2 else str(leads.index(o) + 1)
    kind = info.get("kind") or ""
    return {"extract": "HQ", "rescue": "Target", "clear": "Target", "destroy": "Target", "capture": "Target"}.get(kind, "Task")


def lead_tag(letter: str, site: dict, prem_obj: dict) -> str:
    from zeus28 import layout28  # noqa: PLC0415
    veh = layout28.vehicle_in(prem_obj.get("intent"))
    if site.get("kind") == "talk":
        word = "contact"
    elif veh:
        word = veh[1]
    else:
        word = "search"
    return f"{letter}: {word}"


# ====================================================================== markers
def marker_items(objs: list, town_label_pos, merge_m=300.0, label_off_m=110.0) -> list:
    """Marker specs for the open tasks: short tags, merged when close, labels kept off town names.
    objs: [{"id", "tag", "pos"}]; town_label_pos(pos) -> [x, y] of the nearest town name or None."""
    groups: list = []
    for o in objs:
        for g in groups:
            if math.dist(g["pos"], o["pos"]) < merge_m:
                g["tags"].append(o["tag"])
                break
        else:
            groups.append({"pos": list(o["pos"][:2]), "tags": [o["tag"]]})
    items = []
    for i, g in enumerate(groups):
        p = [round(g["pos"][0]), round(g["pos"][1])]
        text = " / ".join(dict.fromkeys(g["tags"]))
        tp = town_label_pos(p) if town_label_pos else None
        if tp is not None and math.dist(tp[:2], p) < 180:
            dx, dy = p[0] - tp[0], p[1] - tp[1]
            d = math.hypot(dx, dy)
            ux, uy = (dx / d, dy / d) if d > 1 else (0.0, -1.0)
            lp = [round(p[0] + ux * label_off_m), round(p[1] + uy * label_off_m)]
            items.append([f"aiz11_v24_cur_{i}", "ICON", "mil_objective", "ColorRed", p, [1, 1], "", 1, "Solid", 0])
            items.append([f"aiz11_v24_cur_{i}_l", "ICON", "Empty", "ColorRed", lp, [1, 1], text, 1, "Solid", 0])
        else:
            items.append([f"aiz11_v24_cur_{i}", "ICON", "mil_objective", "ColorRed", p, [1, 1], text, 1, "Solid", 0])
    return items


def install_markers(ctx, ctl, v29):
    from zeus24 import app24  # noqa: PLC0415
    prev = app24.progress_markers
    if getattr(prev, "_v029", False):
        return

    def town_label(pos):
        st = ctx.get("state")
        try:
            near = st.places_near(pos, 1)
            if near:
                d, _n, _ty, p, _b = near[0]
                return list(p[:2])
        except Exception:                                  # noqa: BLE001
            return None
        return None

    def progress_markers(start, done, cur, cur_name):
        op = ctl.store.current_op()
        if not op or not (op.get("plan") or {}).get("_v028"):
            return prev(start, done, cur, cur_name)
        objs = ctl.store.objectives(op["id"])
        act = [o for o in objs if o["status"] == "active" and not o["optional"] and (o.get("site") or {}).get("pos")]
        leads = [o for o in act if (o.get("info") or {}).get("lead")]
        rows = [{"id": o["id"], "tag": tag_for(o, leads), "pos": o["site"]["pos"]} for o in act[:4]]
        items = marker_items(rows, town_label)
        shell = v29.get("shell")
        if shell is not None:
            items += shell.marker_items(op)
        return items

    progress_markers._v029 = True
    app24.progress_markers = progress_markers
    orig_draw = ctl._draw_markers

    def draw_markers(op):
        if (op.get("plan") or {}).get("_v028"):
            return None                                    # the progress markers are the only task markers (no stacking)
        return orig_draw(op)

    ctl._draw_markers = draw_markers


# ====================================================================== the hostage inside the cleared building
def install_hostage_building(ctx, ctl):
    orig_build = ctl.build_element
    if getattr(orig_build, "_v029", False):
        return

    def build_element(op, el):
        if el["role"] == "hostage":
            sib = [e for e in ctl.store.elements(op["id"]) if e["role"] == "stronghold" and
                   (e["spec"].get("_for") == el["spec"].get("_for"))]
            todo = [e for e in sib if e["build"] in ("planned", "sent")]
            if todo:
                return orig_build(op, todo[0])             # the building is garrisoned first...
            bkey = next((k for e in sib if e["build"] == "built" for k in e["keys"] if re.fullmatch(r"B\d+", k)), "")
            if bkey and el["spec"].get("building") != bkey:
                spec = dict(el["spec"], building=bkey, building_type="house")
                ctl.store.update_element(op["id"], el["id"], spec=spec)
                el = dict(el, spec=spec)                   # ...and the hostage goes into THAT building
        return orig_build(op, el)

    build_element._v029 = True
    ctl.build_element = build_element
    runner = ctx.get("phases")
    if runner is None or getattr(runner, "_v029_bkey", False):
        return
    orig_deploy = runner.deploy

    def deploy(ph):
        for e in ph.get("elements") or []:
            if e.get("type") == "hostage" and re.fullmatch(r"B\d+", str(e.get("building") or "")):
                e["pos"] = e["building"]                   # the designer passes `pos` as the building: give it the key
        return orig_deploy(ph)

    runner.deploy, runner._v029_bkey = deploy, True


# ====================================================================== diversions find a spot
def install_diversions(cfg):
    from zeus26 import travel26  # noqa: PLC0415
    D = travel26.Diversions26
    if getattr(D._ahead_road, "_v029", False):
        return
    inner = D.__mro__[1]._ahead_road                       # V025/V013: one distance (and 1.4x)

    def _ahead_road(self, name, dist):
        lead = getattr(self, "lead", None) or name
        top = max(300.0, float(getattr(self, "max_ahead", 900.0)) * 1.5)
        for f in (1.0, 0.75, 1.3, 0.55, 1.6):
            d = min(float(dist) * f, top)
            if d < 200:
                continue
            r = inner(self, lead, d)
            if r:
                return r
        return None

    _ahead_road._v029 = True
    D._ahead_road = _ahead_road
