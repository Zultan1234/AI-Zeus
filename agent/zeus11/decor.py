"""V011 decoration v3.

1. The AMBIENCE call (Director / designer asks for dressing) now chooses PRESET compositions with their item lists:
   keep the preset as it is (preferred), remove optional items, or add up to 3 props from the catalogue.
   Code builds the exact list (presets.compose) - like a preset command, but a whole composition.
2. Every site an agent CREATES (hostage situation, garrisoned building, defended position, objective) is dressed
   by code with a fitting preset, and a few of its units get slot animations (guards watch, others sit). No model
   call ($0). In the V010 playtest decoration never ran because only design_operation triggered it.
"""
from __future__ import annotations

import math
import re
import threading
import time

from zeus9 import ambience as amb9
from zeus9.ambience import AmbienceOfficer

from . import presets as P

# make the new presets known to the V009 validation (anchor kinds, settings)
for _k, _p in P.presets().items():
    if _k not in amb9.TEMPLATES:
        amb9.TEMPLATES[_k] = (tuple(_p["anchors"]), tuple(_p["settings"]), _p["desc"])

SYS3 = """You are the DECORATION OFFICER of an Arma 3 game master. Command tells you WHAT feeling an area needs; you
choose PRESET compositions and WHERE they go, using ONLY the anchors in SURVEY (building keys B.., road ids R.., open ids O..).
A human mission maker places a few telling details, not clutter.
PRESETS lists each preset's core items (always placed) and optional items. Keep a preset AS IT IS whenever it fits (best).
Only if something clearly does not fit: "remove" optional item labels, or "add" up to 3 labels from PROPS.
Rules:
- Bases, command posts, supply dumps, medical points go next to/inside BUILDINGS (never an open field).
- Checkpoints, barricades, burning tyres, markets, trash go on ROADS; burning tyres/markets/trash only in towns (road in_town).
- Animations make existing groups look alive (guards watch, off-duty sit, officers brief). Only groups in GROUPS HERE.
- Sounds: radio_chatter at a base/command post; alarm ONLY if the intent says alert/attack. prayer_call only if
  CULTURE is muslim, church_bells only if CULTURE is christian - scheduled at real times, never spammed.
- Stay within the LIMITS. Fewer is better. Don't repeat what is ALREADY HERE.
Return JSON only:
{"items":[{"template":"<preset>","at":"<anchor id>","inside":false,"remove":[],"add":[],"why":"short"}],
 "anims":[{"target":"<group key>","style":"guard|idle|sit|briefing|kneel|repair|civ_idle|civ_sit"}],
 "sounds":[{"kind":"radio_chatter|generator|alarm|prayer_call|church_bells","at":"<anchor id>"}],
 "summary":"one line: what the place looks like now (other agents repeat only this)"}"""

KEY_RE = re.compile(r"\b([PB]\d+)\b")
POS_RE = re.compile(r"\[(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)\]")
SITE_TOOLS = {"hostage_situation", "garrison_building", "place_units", "set_objective"}


class DecorationOfficer(AmbienceOfficer):
    SYS = SYS3

    def __init__(self, ctx, cfg, log=None):
        super().__init__(ctx, cfg, log)
        self.auto_times: list = []

    def menu(self, names) -> dict:
        out = P.menu(names)
        out["PROPS"] = sorted(P.props())
        return out

    def items_for(self, it, tpl):
        if tpl not in P.presets():
            return None
        items, notes = P.compose(tpl, it.get("remove") or [], it.get("add") or [])
        if notes:
            self.log("game", f"  decor {tpl}: {'; '.join(notes)[:160]}")
        return items or None

    # ------------------------------------------------------------------ code-only dressing of created sites
    def site_args(self, tool, args, out):
        """-> (preset, anchor 'B12' or [x,y], group key) or None."""
        kind = args.get("posture") if tool == "place_units" else (args.get("kind") or args.get("name") or "")
        if tool == "place_units" and (args.get("composition") == "civilians" or kind not in ("defend", "garrison")):
            return None
        preset = P.site_preset(tool, kind)
        if not preset:
            return None
        txt = str(out)
        keys = KEY_RE.findall(txt)
        bkey = next((k for k in keys if k.startswith("B")), None)
        gkey = next((k for k in keys if k.startswith("P")), None)
        m = POS_RE.search(txt)
        pos = [float(m.group(1)), float(m.group(2))] if m else None
        if pos is None:
            try:
                pos = self.ctx["tools"]._loc(args.get("location") or args.get("building"))
            except Exception:  # noqa: BLE001
                return None
        anchor = bkey if (bkey and "building" in P.presets()[preset]["anchors"]) else pos
        return preset, anchor, gkey, pos

    def on_site(self, tool, args, out, agent=""):
        """Called by Tools.run after a site tool succeeded. Background thread: the agent never waits."""
        if tool not in SITE_TOOLS or not self.cfg.get("features", {}).get("auto_decorate", True):
            return False
        got = self.site_args(tool, args, out)
        if not got:
            return False
        preset, anchor, gkey, pos = got
        now = time.time()
        a = self.a
        with self._lock:
            self.auto_times = [t for t in self.auto_times if now - t < 1800]
            if len(self.auto_times) >= int(a.get("auto_per_30min", 6)):
                return False
            if any(math.dist(p["pos"], pos[:2]) < float(a.get("auto_spacing_m", 120)) for p in self.placed):
                return False
            if sum(p.get("objects", 0) for p in self.placed) >= int(a.get("max_objects", 160)):
                return False
            self.auto_times.append(now)
        threading.Thread(target=self._dress, args=(preset, anchor, gkey, pos, tool, args), daemon=True, name="auto-site").start()
        return True

    def _dress(self, preset, anchor, gkey, pos, tool, args):
        tools = self.ctx["tools"]
        items, _ = P.compose(preset)
        side = args.get("side") or ("east" if tool in ("hostage_situation", "garrison_building") else "")
        at = anchor if isinstance(anchor, str) else f"[{int(anchor[0])},{int(anchor[1])}]"
        try:
            r = tools.place_composition_raw(preset, at, side, inside=False, god=False, description=f"{preset.replace('_', ' ')} ({tool})",
                                            area=at, items=items)
        except Exception as e:  # noqa: BLE001
            self.log("warn", f"auto-decorate {preset}: {e}")
            return
        if not (isinstance(r, dict) and r.get("ok")):
            self.log("game", f"auto-decorate {preset} at {at}: {(r or {}).get('code') if isinstance(r, dict) else r}")
            return
        with self._lock:
            self.placed.append({"template": preset, "pos": r["pos"], "key": r["key"], "area": at, "objects": r.get("objects", 0),
                                "anchor": at if isinstance(anchor, str) else None, "t": time.time(), "auto": True})
        anims = ""
        styles = P.anims_for(preset)[: (1 if tool == "garrison_building" else 2)]
        if gkey and styles:
            a2 = tools.bridge.query(f'["{gkey}", "{r["key"]}", {_list(styles)}] call AIZ11_fnc_slotAnims', timeout=5)
            if isinstance(a2, dict) and a2.get("ok") and a2.get("units"):
                anims = f", {a2['units']} unit(s) {'/'.join(styles)}"
        self.log("game", f"auto-decorate: {preset} {r['key']} at {r['pos']} for {tool}{anims}")
        reg = self.ctx.get("registry")
        if reg is not None:
            try:
                reg.event("ambience", f"{preset.replace('_', ' ')} set up at {r['pos']} ({tool})", r["key"], "ambience")
            except Exception:  # noqa: BLE001
                pass


def _list(v) -> str:
    return "[" + ",".join('"' + str(x) + '"' for x in v) + "]"
