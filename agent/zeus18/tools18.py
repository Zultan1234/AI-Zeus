"""V018 tools: a THIN routing layer onto the V018 services (controller, outbox, claim guard, inspector).

The logic lives in explicit services (controller.py, comms.py, vision18.py); this mixin only connects the existing
tool names to them, so no new behaviour hides in override chains:
  design_operation -> OperationController.request (one durable queue; the controller plans, binds, builds, checks)
  request_operation / operation_status -> the controller
  radio / gm_say   -> ClaimGuard first ("marked on your map", "landed", "op ready" need evidence)
  transport        -> reuse the aircraft that just returned for the same passengers; say how far the pickup really is
  look / CAMERA CHECK -> Inspector (PASS / FAIL / UNKNOWN, framed on all targets, cached)
  plan_operation   -> the V014 designer call WITHOUT deploying (the controller deploys element by element)
"""
from __future__ import annotations

import math
import re
import time

from .comms import where_text
from .vision18 import check_line

LOG = [lambda *a: None]

T18 = {
    "request_operation": {"description": "Start an OPERATION / mission for the players (any size). It goes into the operation queue: an idea is "
                                         "drafted, an admin approves it, then it is built, checked and briefed automatically. Use this for "
                                         "every 'make us an op / mission' request.",
                          "input_schema": {"type": "object", "properties": {"request": {"type": "string", "description": "what they asked for, in their words"},
                                                                            "player": {"type": "string"}}, "required": ["request"]}},
    "operation_status": {"description": "The real state of the current operation (being planned / built / ready / running, objectives). "
                                        "Answer players' 'is the op ready?' from this.",
                         "input_schema": {"type": "object", "properties": {}}},
}


class Tools18:
    # ------------------------------------------------------------------ operations -> the controller
    def _ctl(self):
        return self.ctx.get("controller")

    def t_request_operation(self, a, who):
        ctl = self._ctl()
        if ctl is None:
            return "INVALID: the operation controller is off"
        player = a.get("player") or (str(who).split(":")[-1] if str(who).startswith("player") else "")
        rid, ack = ctl.request(a["request"], player or self._requester(who), "", f"tool:{who}")
        return f"OPERATION REQUEST {rid} RECORDED. The players were told: \"{ack}\". Promise nothing else; it reports back by itself."

    def t_operation_status(self, a, who):
        ctl = self._ctl()
        if ctl is None:
            return "no operation controller"
        return ctl.view("director" if not str(who).startswith("chat") else "hq") or ctl.last_line()

    def _requester(self, who):
        r = self.ctx.get("replying") or {}
        return r.get("who") or ("operator" if who == "director" and self.ctx.get("god_mode") else str(who))

    def t_design_operation(self, a, who):
        ctl = self._ctl()
        if ctl is None or who == "controller18":
            return super().t_design_operation(a, who)
        cur = ctl.current()
        if cur:
            return f"REFUSED: operation {cur['id']} ({cur['name']}) is already {cur['state']} - the controller owns it. {ctl.status_line()}"
        req = self._requester(who)
        rid, ack = ctl.request(f"{a.get('brief', '')} (area {a.get('area', '')})", req, "", "director", area=a.get("area", ""))
        return (f"OPERATION REQUEST {rid} RECORDED for {a.get('area')}. The controller drafts it, gets admin approval, builds, checks and "
                f"briefs it - don't build parts of it yourself. Players were told: \"{ack}\"")

    def plan_operation(self, a) -> tuple[dict | None, list]:
        """The designer call of V014's design_operation, without deploying anything."""
        from zeus14.creative import DESIGNER_V14, designer_payload_extra  # noqa: PLC0415
        from zeus14.ops14 import validate_plan14  # noqa: PLC0415
        from zeus14.tools14 import PROMPTS  # noqa: PLC0415
        area_pos = self._loc(a["area"])
        pls = self.state.players()
        diff = a.get("difficulty") or "normal"
        budget = {"easy": 16, "normal": 28, "hard": 44}.get(diff, 28) + 6 * max(0, len(pls) - 1)
        near = self.state.places_near(area_pos, 8)
        db = self.ctx.get("sites")
        site_lines = []
        if db is not None:
            try:
                for purpose in ("camp", "checkpoint", "outpost", "mortar", "staging", "hostage"):
                    site_lines += [db.describe(s) for s in db.query(area_pos, purpose, n=2, max_m=900)]
            except Exception as e:  # noqa: BLE001
                LOG[0]("warn", f"plan: sites unavailable ({e})")
        hist = self.ctx.get("ops_history")
        payload = {"area": a["area"], "area_pos": area_pos, "minutes": a.get("minutes") or 30, "brief": a["brief"], "difficulty": diff,
                   "players": [{"name": p.get("name"), "pos": p.get("pos")} for p in pls], "enemy_unit_budget": budget,
                   "nearby_places": [{"name": n, "type": ty, "distance_m": int(d), "bearing_from_area": int(b)} for d, n, ty, _, b in near],
                   "hq": self.state.base}
        if hist is not None:
            payload.update(designer_payload_extra(hist, site_lines))
        sysmsg = PROMPTS.get("designer", "") + (PROMPTS.get("designer_buildings", "") if self.feat("buildings") else "") + PROMPTS.get("designer_v12", "") + DESIGNER_V14
        t0 = time.time()
        try:
            plan, usage = self.ctx["client"].json_call("role:designer", sysmsg, payload, self.cfg.get("designer_max_tokens", 4000),
                                                       temperature=self.cfg.get("temperatures", {}).get("designer"))
        except Exception as e:  # noqa: BLE001
            try:
                plan, usage = self.ctx["client"].json_call("role:designer", sysmsg + "\nHARD LIMIT: 3 phases, 8 elements, short texts.", payload, 3000,
                                                           temperature=0.6)
            except Exception as e2:  # noqa: BLE001
                return None, [f"designer failed ({e}; retry: {e2})"]
        tr = self.ctx.get("trace")
        if tr is not None:
            tr.record("designer", "plan_operation", [], time.time() - t0, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                      usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
        try:
            start = self.state.resolve("players") or self.state.base
            plan, warns = validate_plan14(plan, self.state.resolve, budget, route_from=start if self.feat("encounters") else None, route_to=area_pos)
        except Exception as e:  # noqa: BLE001
            return None, [f"plan unusable ({e})"]
        plan["area_pos"] = list(area_pos[:2])
        plan.setdefault("name", f"Operation {a['area']}")
        if not plan.get("briefing"):
            plan["briefing"] = str(plan.get("story") or plan.get("concept") or a["brief"])[:380]
        plan["story"] = str(plan.get("story") or plan.get("concept") or a["brief"])
        return plan, warns

    # ------------------------------------------------------------------ speech: evidence first
    def _claims_ok(self, text, who):
        g = self.ctx.get("claimguard")
        return g.check(text, who) if g is not None else None

    def t_radio(self, a, who):
        bad = self._claims_ok(a.get("message", ""), who)
        if bad:
            return bad
        return super().t_radio(a, who)

    def t_gm_say(self, a, who):
        bad = self._claims_ok(a.get("message", ""), who)
        if bad:
            return bad
        return super().t_gm_say(a, who)

    # ------------------------------------------------------------------ transport: no duplicates, honest pickup
    def t_transport(self, a, who):
        a = dict(a)
        names = set(a.get("passengers") or [p.get("name") for p in self.state.players()])
        v = str(a.get("vehicle") or "")
        if v in ("spawn_helicopter", "nearest_helicopter", "spawn_car"):
            reuse = self._recent_vehicle(names, air=v != "spawn_car")
            if reuse:
                a["vehicle"] = reuse
                LOG[0]("game", f"transport: reusing {reuse} for {sorted(names)} (no second aircraft)")
        out = super().t_transport(a, who)
        m = re.match(r"transport (TR\d+)", str(out))
        if m:
            with self.state._lock:
                tr = dict(self.state.transports.get(m.group(1)) or {})
            pp = tr.get("pickup_pos")
            if pp:
                far = []
                for p in self.state.players():
                    if p.get("name") in names and p.get("pos") and math.dist(p["pos"][:2], pp[:2]) > float(self.cfg.get("operations", {}).get("walk_max_m", 150)):
                        far.append(where_text(pp, p["pos"], p["name"]))
                if far:
                    with self.state._lock:
                        if m.group(1) in self.state.transports:
                            self.state.transports[m.group(1)]["pickup_far"] = far
                    out += (f" PICKUP IS NOT WITH THEM: the LZ is {'; '.join(far)}. Tell the players exactly that (distance + direction) "
                            f"- it is not 'with you'. The aircraft waits longer while they walk to it.")
        return out

    def _recent_vehicle(self, names, air=True):
        st = self.state
        with st._lock:
            log = dict(getattr(st, "transport_log", {}) or {})
            log.update(dict(st.transports))
        now = time.time()
        for tid, tr in sorted(log.items(), key=lambda kv: -float(kv[1].get("t", 0))):
            if now - float(tr.get("t", 0)) > 1200 or bool(tr.get("air", True)) != air:
                continue
            if not (names & set(tr.get("passengers") or [])):
                continue
            if tr.get("stage") not in ("failed", "returned", "complete"):
                continue
            key = tr.get("vehicle")
            if not key:
                continue
            s = self._q(f'[["{key}"]] call AIZ6_fnc_status', timeout=5)
            it = ((s or {}).get("items") or {}).get(key, {}) if isinstance(s, dict) else {}
            if it.get("exists", True) and it.get("alive", True) and int(it.get("crew", 1) or 0) > 0:
                return key
        return None

    # ------------------------------------------------------------------ camera: PASS / FAIL / UNKNOWN
    def _camera_check(self, key, expect, a, tool) -> str:
        insp = self.ctx.get("inspector")
        if insp is None:
            return super()._camera_check(key, expect, a, tool)
        if str(a.get("verify") or "auto").lower() == "no":
            return ""
        info = self._key_info(key)
        if not info:
            return ""
        name = info.get("name") or info.get("cls") or key
        targets = [key]
        near = str(a.get("near") or a.get("target") or "").strip().upper()
        if re.fullmatch(r"V\d{1,5}", near) and near != key:
            targets.append(near)
        what = str(expect or "").strip() or {"inside": "inside the walled compound", "under": "under the shed / roof",
                                              "along": "parked along the wall", "exact": "on the spot that was asked",
                                              "near": "parked on clear ground near the place asked"}.get(a.get("mode"), "")
        q = (f"Is the {name} standing normally on its wheels / skids, clear of walls, houses and other vehicles"
             + (f" and {what}" if what else "") + (f" (the other vehicle {near} must be in the picture)" if len(targets) > 1 else "") + "?")
        purpose = "operator" if str(getattr(self, "_who", "") or "") == "operator" else "verify"
        res = insp.inspect(targets, q, purpose=purpose, subject=f"the {name} ({key})")
        if res.get("summary", "").startswith("camera not used"):
            return f"\n(camera check skipped - {res['summary'][len('camera not used: '):][:120]}; not seen, don't claim it was)"
        return "\n" + check_line(res)

    def t_look(self, a, who):
        out = super().t_look(a, who)
        if str(out).startswith("[AI camera] cannot_see"):
            out += " (UNKNOWN - the picture could not show it; this is NOT evidence that it is missing)"
        return out
