"""V011 map drawing: a tool of the decoration side, not an agent of its own.

An agent sends a DESCRIPTION ("LZ south of Kore, objective the house in the village, rally on the hill").
The drawer gets the known points (sites, objectives, places, HQ) and ONE small model call turns the description
into a few markers that point at those ids. CODE then makes it clean:
  - at most `max_markers` (6) per operation / task, at least 80 m apart (later ones that crowd are dropped)
  - fixed colours: blue friendly, red enemy area, green LZ / extraction, yellow objective
  - "suspected enemy" areas only after the players got intel (intel found, interrogation, recon): a broad
    area of 200+ m, offset from the truth by 150+ m, never a count
  - short labels without numbers (no "6 enemies")
Markers are named aiz11_<owner>_<n>. They are removed when their task ends, when the operation ends, when what
they follow moves away (> 300 m), or when a player asks to clear the map. Players' own markers are never touched.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time

KINDS = {
    # kind: (shape, type, colour, default text)
    "objective": ("ICON", "mil_objective", "ColorYellow", "Objective"),
    "lz": ("ICON", "mil_pickup", "ColorGreen", "LZ"),
    "extraction": ("ICON", "mil_end", "ColorGreen", "Extraction"),
    "rally": ("ICON", "mil_flag", "ColorBlue", "Rally point"),
    "friendly": ("ICON", "b_inf", "ColorBlue", "Friendly"),
    "start": ("ICON", "mil_start", "ColorBlue", "Start"),
    "route": ("ICON", "mil_dot", "ColorBlue", ""),
    "caution": ("ICON", "mil_warning", "ColorOrange", "Caution"),
    "suspected_enemy": ("ELLIPSE", "", "ColorRed", "Suspected enemy"),
    "search_area": ("ELLIPSE", "", "ColorYellow", "Search area"),
}
ENEMY_KINDS = {"suspected_enemy"}
MUST_KINDS = {"objective", "extraction", "lz"}          # V013: always drawn (only exact duplicates are dropped)
DRAW_SYS = """You draw a CLEAR, CONCISE briefing map for Arma 3 players from a short description.
Use ONLY the ids in POINTS (or a place name from PLACES). Draw only what the players need: usually 2-4 markers.
Kinds: objective, lz, extraction, rally, friendly, start, route, caution, search_area, suspected_enemy.
- suspected_enemy ONLY if INTEL_KNOWN is true, and only as a rough area - never numbers, never exact spots.
- Labels: 1-3 words, no numbers of enemies ("Objective", "LZ Kestrel", "Rally").
Return JSON only: {"markers":[{"kind":"<kind>","at":"<point id or place>","text":"<label>"}]}"""
NUM_WORDS = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|dozen)\b\s*(x\s*)?"
                       r"(enem\w*|hostil\w*|soldier\w*|men|guys|troops|tangos|insurgents|guards?)?", re.I)


def clean_text(t: str, default: str) -> str:
    t = NUM_WORDS.sub(lambda m: "" if m.group(3) or m.group(1).isdigit() and int(m.group(1)) < 50 else m.group(0), str(t or ""))
    t = re.sub(r"\s+", " ", t).strip(" -,:")
    words = t.split()
    return " ".join(words[:3]) if words else default


def fuzz(pos, seed: str, min_off=150, max_off=300):
    """Deterministic offset of an enemy position (same area -> same drawing)."""
    h = int(hashlib.sha1(seed.encode()).hexdigest()[:8], 16)
    ang = math.radians(h % 360)
    d = min_off + (h >> 9) % max(1, int(max_off - min_off))
    return [round(pos[0] + d * math.sin(ang)), round(pos[1] + d * math.cos(ang))]


def layout(items: list, intel_known: bool, owner: str, start_n: int = 1, max_markers=6, spacing=80.0,
           existing: list | None = None) -> tuple[list, list]:
    """Pure (tested): [{kind, pos, text, follow?}] -> (marker specs for AIZ11_fnc_mapDraw, notes)."""
    out, notes, placed = [], [], [list(p) for p in (existing or [])]
    n = start_n
    for it in items:
        kind = str(it.get("kind", "")).lower()
        if kind not in KINDS:
            notes.append(f"unknown kind {kind}")
            continue
        if kind in ENEMY_KINDS and not intel_known:
            notes.append("suspected_enemy skipped: the players have no intel yet")
            continue
        pos = it.get("pos")
        if not pos:
            notes.append(f"{kind}: no position")
            continue
        shape, mtype, colour, dtext = KINDS[kind]
        if kind in ENEMY_KINDS:
            pos = fuzz(pos, f"{owner}|{round(pos[0], -2)}|{round(pos[1], -2)}")
        must = kind in MUST_KINDS                      # V013: "mark everything" skipped objectives as "too close"
        if len(out) >= max_markers and not must:
            notes.append(f"{kind}: over {max_markers} markers - keep it simple")
            continue
        if any(math.dist(pos, q) < (25 if must else spacing) for q in placed):
            if not must:
                notes.append(f"{kind}: too close to another marker - skipped")
                continue
            # V018: a mandatory marker is never dropped (V016: the objective was skipped and HQ said "it's on your map")
            for step in range(1, 7):
                cand = [pos[0] + 30 * step * math.sin(math.radians(60 * step)), pos[1] + 30 * step * math.cos(math.radians(60 * step))]
                if all(math.dist(cand, q) >= 25 for q in placed):
                    notes.append(f"{kind}: moved {30 * step} m so it doesn't sit on another marker")
                    pos = cand
                    break
        size = [250, 250] if kind in ENEMY_KINDS else ([200, 200] if kind == "search_area" else [1, 1])
        text = clean_text(it.get("text"), dtext)
        name = f"aiz11_{owner}_{n}"
        n += 1
        out.append({"name": name, "spec": [name, shape, mtype or "mil_dot", colour, [round(pos[0]), round(pos[1])], size, text,
                                           0.45 if shape != "ICON" else 1, "FDiagonal" if kind in ENEMY_KINDS else "Border", 0],
                    "kind": kind, "pos": [round(pos[0]), round(pos[1])], "follow": it.get("follow")})
        placed.append(pos)
    return out, notes


class MapDrawer:
    def __init__(self, ctx, cfg, log=None):
        self.ctx, self.cfg = ctx, cfg
        self.log = log or (lambda *a: None)
        self.m = dict({"max_markers": 6, "spacing_m": 80, "follow_moved_m": 300}, **(cfg.get("map_draw") or {}))
        self.markers: dict = {}            # name -> {owner, kind, pos, follow, t}
        self._seq: dict = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def owner_of(agent: str) -> str:
        m = re.match(r"officer:(T\d+)", str(agent))
        return m.group(1).lower() if m else "op"

    def intel_known(self) -> bool:
        return time.time() - float(self.ctx.get("intel_known") or 0) < 3600

    def points(self, near=None) -> dict:
        """id -> (pos, label). Sites, objectives, HQ, players, known building anchors."""
        st = self.ctx["state"]
        pts = {}
        with st._lock:
            for k, v in list(st.sites.items())[-10:]:
                pts[f"site:{k}"] = (v["pos"][:2], f"{v.get('purpose')} {v.get('label', '')}"[:60])
        try:
            for o in st.objectives():
                pts[f"objective:{o.get('id')}"] = (o["pos"][:2], f"objective {o.get('name')}")
        except Exception:  # noqa: BLE001
            pass
        base = st.ensure_base() if hasattr(st, "ensure_base") else None
        if base:
            pts["HQ"] = (base[:2], "HQ / base")
        for p in st.players()[:6]:
            if p.get("pos"):
                pts[f"player:{p.get('name')}"] = (p["pos"][:2], "player")
        reg = self.ctx.get("registry")
        if reg is not None and near:
            try:
                for e in reg.near(near, 1500, kinds=("character", "objective", "site", "vehicle"), limit=8):
                    if e.get("x") is None or not e.get("key"):
                        continue
                    if e.get("kind") in ("character", "vehicle") and str(e.get("side") or "").lower() in ("east", "opfor", "enemy", "independent"):
                        continue                    # no exact enemy spots on the map
                    pts[e["key"]] = ([e["x"], e["y"]], f"{e.get('kind', '')} {e.get('name', '')}"[:50])
            except Exception:  # noqa: BLE001
                pass
        return pts

    # ------------------------------------------------------------------ the tool
    def draw(self, description: str, agent: str = "director", items: list | None = None) -> str:
        owner = self.owner_of(agent)
        st = self.ctx["state"]
        pls = [p for p in st.players() if p.get("pos")]
        center = pls[0]["pos"][:2] if pls else None
        pts = self.points(center)
        if items is None:
            payload = {"DESCRIPTION": description, "INTEL_KNOWN": self.intel_known(),
                       "POINTS": {k: v[1] for k, v in pts.items()},
                       "PLACES": [n for _, n, *_ in (st.places_near(center, 8) if center else [])]}
            plan = None
            try:
                t0 = time.time()
                plan, usage = self.ctx["client"].json_call("role:ambience", DRAW_SYS, payload, 300, temperature=0.2)
                tr = self.ctx.get("trace")
                if tr is not None:
                    tr.record("map_draw", "map_draw", [], time.time() - t0, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                              usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
            except Exception as e:  # noqa: BLE001
                return f"FAILED: map drawer call failed ({e})"
            items = (plan or {}).get("markers") or [] if isinstance(plan, dict) else []
        resolved = []
        for it in items[:10]:
            at = str(it.get("at", "")).strip()
            pos = pts.get(at, (None,))[0]
            if pos is None:
                p2 = st.resolve(at) if at else None
                pos = p2
            follow = at if re.fullmatch(r"[VPN]\d+", at) else None
            resolved.append({"kind": it.get("kind"), "pos": pos, "text": it.get("text"), "follow": follow})
        with self._lock:
            mine = [m for m in self.markers.values() if m["owner"] == owner]
            existing = [m["pos"] for m in self.markers.values()]
            start = self._seq.get(owner, 0) + 1
        room = int(self.m["max_markers"]) - len(mine)
        if room <= 0:
            return f"REFUSED: {len(mine)} markers already drawn for this - clear_map first if the plan changed"
        specs, notes = layout(resolved, self.intel_known(), owner, start, room, float(self.m["spacing_m"]), existing)
        if not specs:
            return "NOTHING DRAWN: " + "; ".join(notes[:4] or ["no usable points"])
        r = self.ctx["tools"].bridge.query(f"[{_sqf([s['spec'] for s in specs])}] call AIZ11_fnc_mapDraw", timeout=6)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {str(r)[:120]}"
        with self._lock:
            for s in specs:
                self.markers[s["name"]] = {"owner": owner, "kind": s["kind"], "pos": s["pos"], "follow": s["follow"], "t": time.time()}
            self._seq[owner] = start + len(specs) - 1
        self.log("game", f"map: drew {', '.join(s['kind'] + ' ' + s['spec'][6] for s in specs)} ({owner})")
        return (f"map: drew {len(specs)} marker(s): " + ", ".join(f"{s['kind']} '{s['spec'][6]}'" for s in specs)
                + (f". Skipped: {'; '.join(notes[:3])}" if notes else ""))

    def clear(self, owner: str | None = None, why: str = "") -> str:
        prefix = f"aiz11_{owner}_" if owner else "aiz11_"
        r = self.ctx["tools"].bridge.query(f'["{prefix}"] call AIZ11_fnc_mapClear', timeout=5)
        with self._lock:
            for k in [k for k, m in self.markers.items() if owner is None or m["owner"] == owner]:
                self.markers.pop(k, None)
        n = r.get("removed", 0) if isinstance(r, dict) else 0
        if n:
            self.log("game", f"map: cleared {n} marker(s){' (' + why + ')' if why else ''}")
        return f"map cleared ({n} markers)"

    def delete(self, name: str):
        self.ctx["tools"].bridge.query(f'[["{name}"]] call AIZ11_fnc_mapDelete', timeout=4)
        with self._lock:
            self.markers.pop(name, None)

    def tick(self):
        """Markers that follow something (a vehicle / group / person key) are removed once it moved away."""
        with self._lock:
            fol = {k: m for k, m in self.markers.items() if m.get("follow")}
        if not fol:
            return []
        keys = sorted({m["follow"] for m in fol.values()})
        st = self.ctx["tools"].bridge.query(f"[{json.dumps(keys)}] call AIZ6_fnc_status", timeout=5)
        items = (st or {}).get("items") or {} if isinstance(st, dict) else {}
        gone = []
        for k, m in fol.items():
            it = items.get(m["follow"]) or {}
            if not it or not it.get("exists") or (it.get("pos") and math.dist(it["pos"][:2], m["pos"]) > float(self.m["follow_moved_m"])):
                self.delete(k)
                gone.append(k)
        if gone:
            self.log("game", f"map: removed {', '.join(gone)} (what it marked moved)")
        return gone


def _sqf(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_sqf(x) for x in v) + "]"
    return '"' + str(v).replace('"', '""') + '"'
