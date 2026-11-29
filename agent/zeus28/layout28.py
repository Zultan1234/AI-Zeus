"""V028 OPERATION LAYOUT - the plan is built by code from the premise, on measured sites, spread over the map.

Owner's direction (playtest 2026-11-27): one area held four objectives (and one was in the sea); a van and an informant
appeared twice; 35 enemies for one player. Now:

  * every story place is its own SITE in its own town (or at least `min_gap_m` from every other site);
  * the operation starts with LEADS the players choose between (e.g. "search the wrecked van" = a fight with its guards,
    or "ask around for the informant" = people work) - either one reveals the FINAL site;
  * the final site is a building to clear room by room (rescue / clear / destroy), built only once a lead is done;
  * every element stands on a measured spot (road for a vehicle, a real building for a stronghold or a hostage, a
    courtyard / street for people) - never an offset from a town centre;
  * one budget for the whole operation, from the number of players.

build(prem, env) -> (plan, notes). env is a small adapter (see Env) so the layout is testable without the game.
"""
from __future__ import annotations

import math
import re

VEHICLE_WORDS = [("van", "C_Van_01_box_F", "van"), ("truck", "C_Truck_02_transport_F", "truck"),
                 ("lorry", "C_Truck_02_transport_F", "truck"), ("pickup", "C_Offroad_01_F", "pickup"),
                 ("offroad", "C_Offroad_01_F", "pickup"), ("jeep", "C_Offroad_01_F", "pickup"), ("car", "C_Hatchback_01_F", "car"),
                 ("sedan", "C_Hatchback_01_F", "car"), ("ambulance", "C_Van_02_medevac_F", "ambulance"),
                 ("wreck", "C_Van_01_box_F", "van"), ("vehicle", "C_Van_01_box_F", "van"), ("convoy", "C_Truck_02_transport_F", "truck")]
SEARCH_RX = re.compile(r"\b(search|inspect|check|recover|retrieve|find|loot|examine|investigate|look (at|through|for))\b", re.I)
ITEM_RX = re.compile(r"\b(laptop|case|briefcase|drive|documents?|papers|notebook|phone|map|ledger|codes?|intel|files?|disk|usb)\b", re.I)
FINAL_KINDS = ("rescue", "clear", "destroy", "capture")


class Env:
    """What the layout needs from the world. Tests pass a fake; the live adapter is in ops28.LiveEnv."""
    hq: list = None
    players: int = 1
    towns: list = []

    def town_pos(self, name):                       # -> [x, y] or None
        return None

    def sites(self, pos, purpose, n=6, min_m=0, max_m=600) -> list:   # SiteDB rows: {"id","kind","pos","extra",...}
        return []

    def use(self, site_id, by):
        pass


def budget(players: int) -> dict:
    n = max(1, int(players or 1))
    return {"lead_guards": "sentries" if n <= 2 else "fireteam", "lead_guard_n": 2 if n <= 2 else 4,
            "final_count": min(10, 4 + 2 * n), "hostage_guards": 1 if n == 1 else 2,
            "final_patrol": n >= 3, "meet_watchers": n >= 3}


def vehicle_in(text: str):
    t = " " + str(text or "").lower() + " "
    for w, cls, word in VEHICLE_WORDS:
        if re.search(r"\b" + w + r"s?\b", t):
            return cls, word
    return None


def item_in(text: str) -> str:
    m = ITEM_RX.search(str(text or ""))
    return m.group(1).lower() if m else ""


def building_words(site) -> str:
    e = site.get("extra") if isinstance(site.get("extra"), list) else []
    storeys = e[2] if len(e) > 2 else None
    word = (e[5] if len(e) > 5 and e[5] else "house")
    word = {"shop": "shop", "house": "house", "shack": "shed", "industrial": "warehouse", "office": "office block"}.get(str(word), str(word))
    return (f"the {storeys}-storey {word}" if storeys and int(storeys) > 1 else f"the single-storey {word}") if storeys else f"the {word}"


def positions_of(site) -> int:
    e = site.get("extra") if isinstance(site.get("extra"), list) else []
    try:
        return int(e[3]) if len(e) > 3 else 0
    except (TypeError, ValueError):
        return 0


def bearing_word(a, b) -> str:
    ang = (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int((ang + 22.5) // 45) % 8]


# ---------------------------------------------------------------------- structure: leads -> final -> extract
def roles(prem: dict) -> dict:
    """Which premise objective is a lead, the final, a middle step or the extraction."""
    objs = [o for o in prem.get("objectives") or [] if isinstance(o, dict)]
    ext = [o for o in objs if o.get("kind") == "extract"]
    rest = [o for o in objs if o.get("kind") != "extract"]
    finals = [o for o in rest if o.get("kind") in FINAL_KINDS]
    final = finals[-1] if finals else (rest[-1] if len(rest) > 1 else None)
    leads = [o for o in rest if o is not final and not o.get("prereq")]
    if not leads and rest and final is not None and rest[0] is not final:
        leads = [rest[0]]
    middle = [o for o in rest if o is not final and o not in leads]
    return {"leads": leads, "final": final, "middle": middle, "extract": ext[0] if ext else None}


def lead_kind(o: dict, chars: list) -> str:
    """fight (a place with guards: a vehicle / a building to search) or talk (people to question)."""
    intent = str(o.get("intent") or "")
    if o.get("kind") == "meet" or any(c.get("name") and c["name"].split()[0].lower() in intent.lower() for c in chars
                                      if c.get("role") in ("informant", "witness")):
        return "talk"
    if re.search(r"\b(ask|question|talk|speak|interview|locals?|villagers?|rumou?rs?|witness)\b", intent, re.I):
        return "talk"
    return "fight"


# ---------------------------------------------------------------------- towns
def pick_towns(prem, env, r, min_gap: float) -> tuple[dict, list]:
    """objective id -> town name, every site in its own town and min_gap from the others. -> (map, notes)"""
    notes = []
    hq = env.hq
    final = r["final"]
    final_town = str(prem.get("area") or "")
    fpos = env.town_pos(final_town)
    out = {}
    taken: list = []
    if final is not None and fpos:
        out[final["id"]] = final_town
        taken.append((final_town, fpos))
    want = list(r["leads"]) + list(r["middle"])
    cands = []
    for t in env.towns:
        p = env.town_pos(t)
        if not p or t == final_town:
            continue
        if hq and math.dist(p[:2], hq[:2]) < 700:
            continue
        cands.append((t, p))

    def score(t, p):
        s = 0.0
        if hq and fpos:                                    # on the way from HQ to the final site is best (a short detour)
            s += math.dist(hq[:2], p[:2]) + math.dist(p[:2], fpos[:2]) - math.dist(hq[:2], fpos[:2])
        if fpos:
            d = math.dist(p[:2], fpos[:2])
            s += 0 if 900 <= d <= 3500 else 2000
        return s

    for o in want:
        hint = str(o.get("town") or "").strip()
        choice = None
        if hint:
            p = env.town_pos(hint)
            if p and all(math.dist(p[:2], q[:2]) >= min_gap for _, q in taken) and not (hq and math.dist(p[:2], hq[:2]) < 700):
                choice = (hint, p)
            else:
                notes.append(f"{o['id']}: {hint} is too close to another site - another town")
        if choice is None:
            ok = [(t, p) for t, p in cands if t not in [x for x, _ in taken] and all(math.dist(p[:2], q[:2]) >= min_gap for _, q in taken)]
            ok.sort(key=lambda x: score(*x))
            choice = ok[0] if ok else None
        if choice is None:
            out[o["id"]] = ""                              # no free town: a site out of town, see place_sites
            notes.append(f"{o['id']}: no town {int(min_gap)} m from the others - a site outside a town")
            continue
        out[o["id"]] = choice[0]
        taken.append(choice)
    return out, notes


# ---------------------------------------------------------------------- the plan
def build(prem: dict, env: Env, min_gap: float = 800.0) -> tuple[dict, list]:
    notes: list = []
    r = roles(prem)
    chars = [c for c in prem.get("characters") or [] if isinstance(c, dict)]
    b = budget(env.players)
    towns, n2 = pick_towns(prem, env, r, min_gap)
    notes += n2
    hq = env.hq
    sites: dict = {}                                       # oid -> {"town", "pos", "site", "words"}
    used_pos: list = []

    def free(p):
        return all(math.dist(p[:2], q[:2]) >= min_gap * 0.9 for q in used_pos)

    def spot(oid, town, purposes, prefer=None, around=None, min_m=0, max_m=450):
        base = around or env.town_pos(town) or hq
        if base is None:
            return None
        for purpose in purposes:
            rows = env.sites(base, purpose, n=8, min_m=min_m, max_m=max_m) or []
            rows = [s for s in rows if free(s["pos"])]
            if prefer:
                rows.sort(key=prefer)
            if rows:
                s = rows[0]
                env.use(s["id"], oid)
                return s
        return None

    final = r["final"]
    fsite = None
    if final is not None:
        town = towns.get(final["id"]) or str(prem.get("area") or "")
        fsite = spot(final["id"], town, ["building", "hostage"], prefer=lambda s: (-min(positions_of(s), 12),))
        if fsite is None:
            fpos = env.town_pos(town) or hq
            fsite = {"id": "", "kind": "building", "pos": list(fpos[:2]), "extra": []}
            notes.append(f"{final['id']}: no measured building in {town} - the nearest house to its centre")
        sites[final["id"]] = {"town": town, "pos": list(fsite["pos"][:2]), "site": fsite, "words": building_words(fsite)}
        used_pos.append(fsite["pos"])
    fpos = sites[final["id"]]["pos"] if final is not None else None
    fdesc = (f"{sites[final['id']]['words']} in {sites[final['id']]['town']}" if final is not None else "")

    for o in list(r["leads"]) + list(r["middle"]):
        town = towns.get(o["id"]) or ""
        kind = lead_kind(o, chars)
        veh = vehicle_in(o.get("intent")) if kind == "fight" else None
        purposes = ["roadblock", "ambush", "checkpoint"] if veh else (["market", "building"] if kind == "talk" else ["building"])
        if town:
            s = spot(o["id"], town, purposes)
        else:                                              # no free town: a measured spot well away from everything
            centre = fpos or hq
            s = spot(o["id"], "", purposes, around=centre, min_m=min_gap, max_m=min_gap + 1500)
        if s is None:
            p = env.town_pos(town) if town else None
            if p is None:
                notes.append(f"{o['id']}: no place found - left out")
                continue
            s = {"id": "", "kind": "open", "pos": list(p[:2]), "extra": []}
        sites[o["id"]] = {"town": town or "the countryside", "pos": list(s["pos"][:2]), "site": s, "kind": kind, "vehicle": veh,
                          "words": building_words(s) if s.get("kind") == "building" else ""}
        used_pos.append(s["pos"])

    # ------------------------------------------------------------------ elements
    phases = []
    lead_ids = [o["id"] for o in r["leads"] if o["id"] in sites]
    secrets = []
    if final is not None:
        who = next((c for c in chars if c.get("role") == "hostage"), None)
        secrets.append(f"{(who or {}).get('name') or 'They'} {'is held' if who else 'are'} in {fdesc}, "
                       f"{bearing_word(env.town_pos(sites[final['id']]['town']) or fpos, fpos)} side of the town.")
    item = item_in(" ".join(str(o.get("intent") or "") for o in prem.get("objectives") or []) + " " + str(prem.get("player_goal") or ""))

    def objective_el(o, pos, kind, radius):
        return {"type": "objective", "id": f"OBJ{o['id'].lstrip('O')}", "name": str(o.get("intent") or o["id"])[:60],
                "pos": [round(pos[0]), round(pos[1])], "radius": radius, "kind": kind, "location": "site", "_for": o["id"]}

    start_els, later = [], []
    for o in list(r["leads"]) + list(r["middle"]):
        if o["id"] not in sites:
            continue
        s = sites[o["id"]]
        p = s["pos"]
        els = [objective_el(o, p, "reach", 45 if s["kind"] == "fight" else 40)]
        clue = str(o.get("clue") or "").strip().rstrip(".")
        reveal = f"{clue + '. ' if clue else ''}The place: {fdesc}." if final is not None else (clue or "")
        if s["kind"] == "fight":
            if s["vehicle"]:
                cls, word = s["vehicle"]
                els.append({"type": "vehicle", "what": cls, "word": word, "pos": p, "site": f"site:{s['site']['id']}" if s["site"].get("id") else "",
                            "heading": s["site"].get("dir"), "description": f"the {word} of the story: {str(o.get('intent'))[:80]}",
                            "intel": {"item": "documents", "title": f"Papers in the {word}", "hidden_in": "in the glovebox",
                                      "text": reveal or str(o.get("intent")), "reveal_pos": fpos}, "_for": o["id"]})
            else:
                els.append({"type": "intel", "pos": p, "item": item or "documents", "title": f"{(item or 'documents').title()}",
                            "text": reveal or str(o.get("intent")), "reveal_pos": fpos, "_for": o["id"]})
            els.append({"type": "force", "side": "east", "composition": b["lead_guards"], "pos": p, "posture": "defend", "radius": 35,
                        "description": f"guards at {s['town']} ({str(o.get('intent'))[:40]})", "_for": o["id"]})
        else:
            inf = next((c for c in chars if c.get("role") in ("informant", "witness") and
                        (c["name"].split()[0].lower() in str(o.get("intent", "")).lower() or o.get("kind") == "meet")), None) \
                or next((c for c in chars if c.get("role") in ("informant", "witness")), None)
            nm = (inf or {}).get("name") or ""
            els.append({"type": "civilians", "pos": p, "count": 3, "informant_name": nm,
                        "informant_persona": ((inf or {}).get("where_hint") or "a local who saw things") +
                        ". Wary of armed strangers: talks only when treated decently (calm words, help, a reason to trust); "
                        "threats make him clam up.",
                        "informant_knowledge": reveal or "what the enemy did here", "_for": o["id"], "_stay": True})
            if b["meet_watchers"]:
                els.append({"type": "force", "side": "east", "composition": "sentries", "pos": p, "posture": "patrol", "radius": 120,
                            "description": f"enemy watchers in {s['town']}", "_for": o["id"]})
        target = start_els if o in r["leads"] else later
        if target is later:
            pre = [x for x in o.get("prereq") or [] if x in sites]
            phases.append({"name": f"{o['id']} - {s['town']}", "trigger": ("after_all:" + ",".join(pre)) if pre else "start",
                           "elements": els})
        else:
            start_els += els
    if start_els:
        phases.insert(0, {"name": "Leads", "trigger": "start", "elements": start_els})

    if final is not None:
        s = sites[final["id"]]
        p = s["pos"]
        hostage = next((c for c in chars if c.get("role") == "hostage"), None)
        els = [objective_el(final, p, "clear", 35),
               {"type": "stronghold", "side": "east", "pos": p, "building": "house", "what": "squad", "count": b["final_count"],
                "description": f"the enemy holding {s['words']} in {s['town']}", "cqb": True, "_for": final["id"]}]
        if hostage and final.get("kind") == "rescue":
            mil = re.search(r"\b(corporal|sergeant|private|lieutenant|captain|soldier|pilot|marine|nato|courier)\b",
                            " ".join([str(hostage.get("where_hint") or ""), str(prem.get("premise") or ""), str(final.get("intent") or "")]), re.I)
            els.append({"type": "hostage", "pos": p, "building": "house", "hostage": "soldier" if mil else "civilian",
                        "name": hostage["name"], "persona": str(hostage.get("where_hint") or "a tired captive"),
                        "knowledge": str(prem.get("premise") or "")[:200], "guards": b["hostage_guards"], "_for": final["id"]})
        if item and final.get("kind") in FINAL_KINDS:
            els.append({"type": "intel", "pos": p, "item": "laptop" if item in ("laptop", "case", "briefcase", "drive") else "documents",
                        "title": item.title(), "text": f"The {item} the operation is about.", "_for": final["id"]})
        if b["final_patrol"]:
            els.append({"type": "force", "side": "east", "composition": "sentries", "pos": p, "posture": "patrol", "radius": 150,
                        "description": f"patrol around {s['town']}", "_for": final["id"]})
        els.append({"type": "ambience", "pos": p, "intent": "occupied town", "level": 1, "_for": final["id"]})
        trig = ("after_any:" + ",".join(lead_ids)) if lead_ids else ("after_all:" + ",".join(final.get("prereq") or []) if final.get("prereq") else "start")
        phases.append({"name": f"Final - {s['town']}", "trigger": trig, "elements": els})
    ext = r["extract"]
    if ext is not None and hq:
        phases.append({"name": "Home", "trigger": f"after_all:{final['id']}" if final is not None else "start",
                       "elements": [objective_el(ext, hq, "reach", 60)]})

    area_pos = fpos or (sites[next(iter(sites))]["pos"] if sites else hq)
    lead_lines = []
    for o in r["leads"]:
        if o["id"] in sites:
            s = sites[o["id"]]
            lead_lines.append({"id": o["id"], "intent": o.get("intent"), "town": s["town"], "kind": s["kind"],
                               "pos": s["pos"], "where": f"{s['town']}" + (f", {bearing_word(hq, s['pos'])} of HQ" if hq else "")})
    plan = {"name": prem.get("title") or "Operation", "type": prem.get("type") or "raid",
            "story": str(prem.get("premise") or ""), "briefing": str(prem.get("premise") or ""), "secrets": secrets,
            "phases": phases, "area_pos": [round(area_pos[0]), round(area_pos[1])] if area_pos else None,
            "_v028": True, "leads": lead_lines,
            "sites": {k: {"town": v["town"], "pos": v["pos"], "words": v.get("words", ""), "kind": v.get("kind", "final")}
                      for k, v in sites.items()},
            "budget": b}
    for ph in phases:
        for e in ph["elements"]:
            if e.get("pos"):
                e["pos"] = [round(e["pos"][0]), round(e["pos"][1])]
    return plan, notes


def enemy_count(plan: dict) -> int:
    from_comp = {"sentries": 2, "fireteam": 4, "squad": 8}
    n = 0
    for ph in plan.get("phases") or []:
        for e in ph.get("elements") or []:
            if e.get("type") == "force":
                n += from_comp.get(e.get("composition"), 4)
            elif e.get("type") == "stronghold":
                n += int(e.get("count") or 0)
            elif e.get("type") == "hostage":
                n += int(e.get("guards") or 0)
    return n


def site_gaps(plan: dict) -> float:
    ps = [v["pos"] for v in (plan.get("sites") or {}).values()]
    return min((math.dist(a, b) for i, a in enumerate(ps) for b in ps[i + 1:]), default=1e9)
