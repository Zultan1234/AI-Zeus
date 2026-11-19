"""V024 wiring on top of V023: talk less, one task at a time with progress arrows, less clutter, secret people,
scenes off the road, attach v2 (zeus24/attach24.py), operations with travel (zeus24/ops24.py)."""
from __future__ import annotations

import math
import re
import threading
import time
import types

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus23 import tools23
from zeus23.app23 import Brain23
from zeus24 import attach24, ops24

V024_RULES = """

V024 - THE OWNER'S RULES AFTER THE V023 PLAYTEST (they override anything above):
- TALK LESS. Every line to a player is ONE short sentence, about 12 words, plain facts. No narration of what they can
  see, no jokes stacked on jokes, no explanations of how you did it. Add detail ONLY when a player asks for it. This
  will be spoken aloud later - nobody wants paragraphs. HQ lines are just as short.
- ONE TASK AT A TIME. The players see only the current objective (the map is handled for you: one marker plus small
  progress arrows). Do not put future objectives, twists or hidden people on the map. If a player asks whether there is
  another way, you may then offer one alternative task.
- FEW MARKERS: use mark only for a meeting point or a danger the players have learned about, or "unknown" (?) for a
  diversion when the plan says so. Remove markers when done. Never more than three of your own at once.
- FEW PROPS. A scene is a handful of objects that matter. No camo nets in open fields; at most one per scene. Never put
  props or scenes ON a road (roadblocks and checkpoints are the only exception) - beside it is fine.
- SECRET PEOPLE: people for later twists are created with hostage_situation secret=true (no task, no radio). When the
  players learn of them, call reveal_person. Never reveal a twist early.
- ATTACHING: attach_object(object, to, where/offset) - it seats the object and checks it with the camera close up from
  two angles itself. If a player says it sits wrong, nudge_object by what he says (e.g. up_cm=-100) and check=true.
- JOURNEYS: diversions happen on the way (a civilian who needs help, a broken car, a checkpoint, a bomber where the
  story has insurgents). They are not announced; at most a "?" when the plan says so.
"""

V024_TOOLS = ["nudge_object", "reveal_person"]

T24 = {
    "reveal_person": {"description": "The players have learned about a secret person (a hostage kept secret for a twist): now "
                                     "give them the task and the map marker. One short HQ line is up to you.",
                      "input_schema": {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}},
}
ACK_RX = tools23.ASKED_RX
OFFROAD = {"build_scene", "place_composition", "build_set", "scatter_props", "garrison_building"}
ROADY = re.compile(r"\b(road|checkpoint|roadblock|barricade|ied|ambush)\b", re.I)


class Brain24(Brain23):
    def system(self):
        return super().system() + V024_RULES

    def tools_for(self, trig: str) -> list:
        out = super().tools_for(trig)
        import zeus_v020 as z  # noqa: PLC0415
        for n in V024_TOOLS:
            if n in z.T and n not in out:
                out.append(n)
        return out

    def push_chat(self, role, msgs, context_text):
        """V024: 'Working on it' only for a real request that takes long (not for 'hey zeus')."""
        import queue as _q  # noqa: F401,PLC0415
        self._chat.put((role, list(msgs), context_text, time.time()))
        ack = float((self.cfg.get("v022") or {}).get("ack_after_s", 12))
        if ack > 0 and any(ACK_RX.search(t or "") for _w, t, _c in msgs):
            threading.Timer(ack, self._ack, args=(role, msgs, time.time())).start()


def setup(ctx, cfg):
    import zeus_v020 as z  # noqa: PLC0415
    v = ctx["v022"]
    z.T.update(T24)
    attach24.install(ctx, cfg, v)
    ops24.install(ctx, cfg, v)
    tools = ctx["tools"]

    def t_reveal_person(self, a, who):
        r = self._q(f"[{sqv(str(a['key']).upper())}] call AIZ24_fnc_reveal", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        return f"revealed: task '{r.get('task')}' is on the players' map" + (f" ({r.get('note')})" if r.get("note") else "")

    setattr(tools, "t_reveal_person", types.MethodType(t_reveal_person, tools))

    # hostage_situation: secret=true keeps the task, marker and HQ radio back until reveal_person
    if "hostage_situation" in z.T:
        z.T["hostage_situation"].setdefault("input_schema", {}).setdefault("properties", {})["secret"] = {"type": "boolean"}
        z.T["hostage_situation"]["description"] = (z.T["hostage_situation"].get("description", "") +
                                                   " V024: secret=true for a twist (no task, marker or HQ call until reveal_person).")
    inner = tools.run

    def run(name, args, agent_name="director"):
        args = dict(args or {})
        if name == "hostage_situation":
            turn = tools23._turn(ctx)
            secret = args.pop("secret", turn.get("kind") != "chat")
            if secret:
                chat = ctx.get("chat")
                orig_voice = getattr(chat, "push_voice", None)
                try:
                    tools._q("AIZ24_secret = true; true", timeout=4)
                    if orig_voice is not None:
                        chat.push_voice = lambda kind, payload: None if "Hostage confirmed" in str(payload) else orig_voice(kind, payload)
                    out = inner(name, args, agent_name)
                finally:
                    tools._q("AIZ24_secret = false; true", timeout=4)
                    if orig_voice is not None:
                        chat.push_voice = orig_voice
                return str(out) + " SECRET: no task, no marker, no HQ call - reveal_person <hostage key> when the players learn of him."
        if name in OFFROAD:
            blob = " ".join(str(x) for x in args.values())
            if not ROADY.search(blob):
                for k in ("location", "at", "near", "where"):
                    if args.get(k) and not str(args[k]).lower().startswith(("player:", "inside", "building")):
                        try:
                            p = list(tools._loc(args[k])[:2])
                            r = tools._q(f"[{sqv([round(p[0]), round(p[1])])}, 12] call AIZ24_fnc_offRoad", timeout=6)
                            if isinstance(r, dict) and r.get("ok") and r.get("moved"):
                                args[k] = f"[{r['pos'][0]}, {r['pos'][1]}]"
                                cprint("game", f"V024: {name} moved {r['moved']} m off the road")
                        except Exception:                  # noqa: BLE001
                            pass
                        break
        out = inner(name, args, agent_name)
        if name == "mark" and str(out).startswith("marker") and not args.get("remove"):
            _cap_markers(ctx, v)
        return out

    tools.run = run
    threading.Thread(target=_monitor, args=(ctx, cfg), daemon=True, name="v024-monitor").start()
    cprint("system", "V024: talk less | one task at a time + progress arrows | clutter caps | secret people | attach v2 with "
                     "camera fit | scenes off roads | operations with travel and diversions | heli stays down")


def _cap_markers(ctx, v, keep=3):
    mk = v.get("markers")
    if mk is None:
        return
    mine = sorted(((n, m) for n, m in mk.items.items() if m["purpose"] not in ("route",)), key=lambda x: x[1]["t"])
    while len(mine) > keep:
        n, m = mine.pop(0)
        try:
            ctx["tools"]._q(f"[[{sqv(n)}, {sqv(n + '_l')}]] call AIZ11_fnc_mapDelete", timeout=6)
        except Exception:                                  # noqa: BLE001
            pass
        mk.items.pop(n, None)
        cprint("game", f"V024: old marker '{m['label']}' removed (at most {keep} of Zeus's own)")


def _bearing(a, b) -> float:
    return (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360


def progress_markers(start, done, cur, cur_name) -> list:
    """Marker specs: the current objective and small arrows along the way so far (grey for done legs, blue for now)."""
    items = []
    pts = [start] + list(done) + ([cur] if cur else [])
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if math.dist(a, b) < 150:
            continue
        current = cur is not None and i == len(pts) - 2
        fracs = (0.35, 0.7) if current else (0.5,)
        for j, f in enumerate(fracs):
            p = [round(a[0] + (b[0] - a[0]) * f), round(a[1] + (b[1] - a[1]) * f)]
            items.append([f"aiz11_v24_arr_{i}_{j}", "ICON", "mil_arrow", "ColorBlue" if current else "ColorGrey", p, [0.6, 0.6], "",
                          0.9 if current else 0.6, "Solid", round(_bearing(a, b))])
    if cur:
        items.append(["aiz11_v24_cur", "ICON", "mil_objective", "ColorRed", [round(cur[0]), round(cur[1])], [1, 1], str(cur_name)[:28],
                      1, "Solid", 0])
    return items


def _monitor(ctx, cfg):
    v = ctx["v022"]
    ctl = ctx.get("controller")
    tools = ctx["tools"]
    shown = None
    drawn: list = []
    last_nets = 0.0
    while True:
        time.sleep(3)
        try:
            if not ctx["state"].ready():
                continue
            now = time.time()
            if now - last_nets > 60:
                last_nets = now
                r = tools._q("[2, 3000] call AIZ24_fnc_trimNets", timeout=10)
                if isinstance(r, dict) and r.get("removed"):
                    cprint("game", f"V024: {r['removed']} extra camo net(s) removed out of sight ({r['nets']} were near the players)")
            cur = ctl.store.current_op() if ctl is not None else None
            if not cur or cur.get("state") != "ACTIVE":
                if drawn:
                    tools._q(f"[{sqv(drawn)}] call AIZ11_fnc_mapDelete", timeout=6)
                    drawn, shown = [], None
                continue
            objs = ctl.store.objectives(cur["id"])
            active = [o for o in objs if o["status"] == "active" and not o.get("optional")] or [o for o in objs if o["status"] == "active"]
            done = [o for o in objs if o["status"] == "done"]
            cobj = active[0] if active else None
            sig = (cur["id"], cobj["id"] if cobj else None, tuple(o["id"] for o in done))
            if sig == shown:
                continue
            shown = sig
            try:
                hq = ctx["state"].resolve("HQ")
            except Exception:                              # noqa: BLE001
                hq = None
            start = list(hq[:2]) if hq else None
            cpos = list(((cobj or {}).get("site") or {}).get("pos") or [])[:2] or None
            dpos = [list((o.get("site") or {}).get("pos") or [])[:2] for o in done if (o.get("site") or {}).get("pos")]
            if start is None:
                start = dpos[0] if dpos else cpos
            items = progress_markers(start, dpos, cpos, (cobj or {}).get("name", "")) if start else []
            if drawn:
                tools._q(f"[{sqv(drawn)}] call AIZ11_fnc_mapDelete", timeout=6)
            if items:
                tools._q(f"[{sqv(items)}] call AIZ11_fnc_mapDraw", timeout=6)
            drawn = [i[0] for i in items]
            tools._q(f"[{sqv(cpos or [])}, 350] call AIZ24_fnc_objMarkers", timeout=6)
            cprint("op", f"V024 map: current objective {(cobj or {}).get('name', 'none')[:50]}, {len(done)} done, {len(items)} markers")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V024 monitor: {e}")
