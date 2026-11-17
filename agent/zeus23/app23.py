"""V023 wiring on top of V022 (zeus22): the brain's turn (who asked for what), the V023 rules in its prompt, the map
survey, HQ knowing the live operation, and a check that every person an objective needs really exists."""
from __future__ import annotations

import threading
import time

from zeus5.runtime import ROOT, cprint
from zeus22.brain import Brain
from zeus23 import ops23, tools23
from zeus23.world23 import Attachments, MapFeatures

V023_RULES = """

V023 - LESSONS FROM THE LAST PLAYTEST (follow them):
- ATTACHING: attach_object with KEYS (object V20, vehicle V8) and where=bed for a pickup or truck bed. Say it is
  attached ONLY when the result says ATTACHED (verified). attachments shows the truth when anyone asks.
- NOTHING APPEARS OUT OF THIN AIR. Story things (a contact's truck, documents, a guard post) are created BEFORE the
  players get there or where they cannot see; never at a player's feet unless he asked for it right there. Never
  replace, move away or delete something you gave a player unless he asks. If a story person mentions a vehicle or an
  object, it must already exist (create it first, out of sight), or he must not mention it.
- INTEL IN A VEHICLE: place_intel location=<vehicle key> hidden_in="taped under the dash" - players search the vehicle.
- PLACES MAKE SENSE: docks are on real piers by the sea, a factory scene at a real factory, a church scene at a church.
  map_features tells you where those really are (feature:docks@Kavala); use those handles as locations.
- NOBODY GETS LOST: every objective, meeting point and extraction has ONE clear marker (mark), moved when it moves and
  removed when done; no clutter (at most about six). Before anyone explains the way (HQ, Zeus or an NPC guide), call
  directions and use its real distance, compass direction and places on the way; with mark=true the route is drawn.
  A guide NPC leads TO the destination (puppet lead, to = the place), never to the player.
- CHECK WITH YOUR EYES when it matters: after attaching, placing something for the players or building a key scene, a
  look (question about that thing) is allowed even if nobody asked - rarely, and never in a fight.
- Passive (hold-fire) enemies now react by themselves the moment one of them is hit, killed or shot at nearby.
- Operations: meet = a named person the players must talk to (he must exist); capture = a named person to detain (he
  must exist). If an objective needs someone who does not exist, create him now (out of sight) or change the objective.
"""


V023_TOOLS = ["attach_object", "detach_object", "attachments", "map_features", "directions", "mark", "look"]


class Brain23(Brain):
    def tools_for(self, trig: str) -> list:
        out = super().tools_for(trig)
        import zeus_v020 as z  # noqa: PLC0415
        for n in V023_TOOLS:
            if n in z.T and n not in out:
                out.append(n)
        return out

    def system(self):
        v = self.ctx.get("v022") or {}
        s = super().system() + V023_RULES
        att, mk = v.get("attachments"), v.get("markers")
        if att is not None:
            s += "\nATTACHED NOW (agent's copy of the game's truth):\n" + att.view()
        if mk is not None:
            s += "\nYOUR MAP MARKERS:\n" + mk.view()
        return s

    def _do_chat(self, role, msgs, context_text, t0):
        who = msgs[0][0] if msgs else ""
        tools23.set_turn(self.ctx, {"kind": "chat", "who": who, "text": " ".join(t for _w, t, _c in msgs)})
        try:
            return super()._do_chat(role, msgs, context_text, t0)
        finally:
            tools23.set_turn(self.ctx, None)

    def _do_item(self, item):
        kind = "order" if isinstance(item, str) else (item[2] if isinstance(item, tuple) and len(item) > 2 else "event")
        tools23.set_turn(self.ctx, {"kind": kind})
        try:
            return super()._do_item(item)
        finally:
            tools23.set_turn(self.ctx, None)


def setup(ctx, cfg):
    import zeus_v020 as z  # noqa: PLC0415
    for n in ("directions", "mark"):                       # NPC guides give real directions and draw the route
        if n not in z.ROLE_TOOLS["npc"]:
            z.ROLE_TOOLS["npc"].append(n)
    if "V023 GUIDE" not in z.v8.NPC_GROUNDING:
        z.v8.NPC_GROUNDING += (
            "\nV023 GUIDE: when a player asks you the way or to take him somewhere, first call directions(from=your npc key, "
            "to=the real place: a key, grid:xxxyyy or feature:docks@Town, mark=true) and say ONLY what it gives (distance, "
            "compass direction, places on the way) - never invent left/right turns, blue doors or roads. To walk him there "
            "call puppet(state=lead, to=<that place>), never to the player. If you do not know where something is, say so.")
    v = ctx["v022"]
    world = "altis"
    v["attachments"] = Attachments()
    v["features"] = MapFeatures(ROOT / "sites" / f"map_features_{world}.json")
    tools23.install(ctx, cfg, v)
    ops23.install(ctx, cfg, v)
    threading.Thread(target=_monitor, args=(ctx, cfg), daemon=True, name="v023-monitor").start()
    cprint("system", f"V023: attach by key + ledger | map features {'cached (' + str(len(v['features'].places)) + ' places)' if v['features'].ready else 'survey when the mission is up'}"
                     " | no pop-in | intel in vehicles | directions + markers | honest objectives")


def _monitor(ctx, cfg):
    v = ctx["v022"]
    ctl = ctx.get("controller")
    tools = ctx["tools"]
    seen_ops: set = set()
    tried_survey = 0.0
    while True:
        time.sleep(3)
        try:
            st = ctx["state"]
            if not st.ready():
                continue
            mf = v["features"]
            if not mf.ready and time.time() - tried_survey > 300:
                tried_survey = time.time()
                cprint("system", "V023: surveying the map's places (docks, industry, ...) - once per map, about a minute")
                r = tools._q("call AIZ23_fnc_mapFeatures", spawn=True, timeout=240)
                if isinstance(r, dict) and r.get("ok"):
                    mf.store(r.get("places") or [], r.get("world") or "")
                    n = sum(1 for p in mf.places if "docks" in mf.has(p["name"]))
                    cprint("system", f"V023: map survey done - {len(mf.places)} places, {n} with real docks")
                else:
                    cprint("warn", f"V023: map survey failed ({str(r)[:120]}) - will try again in 5 minutes")
            cur = ctl.store.current_op() if ctl is not None else None
            if cur and cur.get("state") == "ACTIVE" and cur["id"] not in seen_ops:
                seen_ops.add(cur["id"])
                time.sleep(4)                              # V022's monitor resets HQ's knowledge first
                for f in ops23.hq_facts(ctx, ctl):
                    v["hq"].add(f, "operation")
                missing = []
                for c in ops23._premise_chars(ctl):
                    if not ops23._char_key(ctx, c):
                        missing.append(c)
                if missing:
                    ctx["director"].push_internal(
                        "OPERATION CHECK: these people are part of the operation but do not exist in the game: "
                        + ", ".join(missing) + ". Create each of them now where the story puts them, out of the players' "
                        "sight (brief_npc / spawn_units with their name and role), or change the objective and say so.")
                ctx["director"].push_internal(
                    "OPERATION LIVE: make sure the players cannot get lost - one marker per objective / meeting point / "
                    "extraction (mark), and give HQ's first steer with real directions (directions from the player to the "
                    "first objective).")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V023 monitor: {e}")
