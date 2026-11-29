"""V030 QRF STAGE AND THE WAVE HOME (owner: "usually an operation would have a QRF stage").

* QRF: when the fight at the final site starts (a player within 150 m of it, or its objective contested), HQ warns once
  with a source ("Intercepted radio: they're sending trucks from the north - a few minutes") and `qrf_delay_s` later
  the QRF leaves: budget["qrf"] men in trucks of up to 8, from a hidden road 1.2 km out on the FAR side of the site
  (away from the players), drops 350 m short and assaults. It never starts on ground the players hold.
* Wave home: once the final task is done and the players are 700 m or more on their way back, HQ warns of a checkpoint
  on their road; a checkpoint with budget["wave_home"] men stands on the road ahead, out of sight - fight or go round.
Both once per operation; state in the op contract (survives a restart).
"""
from __future__ import annotations

import math
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

FINAL_KINDS = ("rescue", "clear", "destroy", "capture")
BAD = ("REFUSED", "FAILED", "INVALID", "NO_", "NOT", "tool error")


def compass(a, b) -> str:
    ang = (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int((ang + 22.5) // 45) % 8]


class Qrf:
    def __init__(self, ctx, cfg, v30):
        self.ctx, self.v30 = ctx, v30
        c = cfg.get("v030") or {}
        self.on = bool(c.get("qrf", True))
        self.home = bool(c.get("wave_home", True))
        self.delay = float(c.get("qrf_delay_s", 45))

    def _players(self):
        st = self.ctx.get("state")
        return [p for p in (st.players() if st is not None else []) if p.get("pos") and p.get("alive", True)]

    def _save(self, ctl, op, q):
        c = dict(op.get("contract") or {})
        c["v030_qrf"] = q
        ctl.store.update_op(op["id"], contract=c)
        op["contract"] = c

    def _final(self, ctl, op):
        for o in ctl.store.objectives(op["id"]):
            if (o.get("info") or {}).get("kind") in FINAL_KINDS and not o.get("optional"):
                return o
        return None

    def _contested(self, o) -> bool:
        st = self.ctx.get("state")
        po = str((o.get("site") or {}).get("plan_objective") or "").upper()
        try:
            for x in (st.objectives() if st is not None else []):
                if str(x.get("id", "")).upper() == po and x.get("state") in ("contested", "captured"):
                    return True
        except Exception:                                  # noqa: BLE001
            pass
        return False

    # ------------------------------------------------------------------ the tick (from the controller's ACTIVE step)
    def tick(self, ctl, op) -> bool:
        b = (op.get("plan") or {}).get("budget") or {}
        q = dict((op.get("contract") or {}).get("v030_qrf") or {})
        o = self._final(ctl, op)
        if o is None:
            return False
        site = (o.get("site") or {}).get("pos")
        info = o.get("info") or {}
        if not site or (info.get("shell") and not info.get("shell_real")):
            return False                                   # the hunt hasn't decided (and built) where the site is yet
        pls = self._players()
        changed = False
        n = int(b.get("qrf") or 0)
        if self.on and n > 0 and o["status"] == "active" and not q.get("stage"):
            near = any(math.dist(p["pos"][:2], site[:2]) <= 150 for p in pls)
            if near or self._contested(o):
                frm = self._start(site, pls)
                town = ((op.get("plan") or {}).get("sites") or {}).get(o["id"], {}).get("town") or "the town"
                ctl.out.say(f"Intercepted radio: they're calling for help in {town} - trucks coming from the {compass(site, frm)}. "
                            f"A few minutes out.", "hq", "all", operation_id=op["id"])
                q.update(stage="warned", t=time.time(), frm=frm, tries=0)
                cprint("op", f"V030 QRF: warned - {n} men from the {compass(site, frm)} in {int(self.delay)} s")
                changed = True
        elif q.get("stage") == "warned" and time.time() - float(q.get("t") or 0) >= self.delay:
            sent = self._send(site, q, n, pls)
            q["tries"] = int(q.get("tries") or 0) + 1
            if sent or q["tries"] >= 4:
                q["stage"] = "sent" if sent else "failed"
                q["groups"] = sent
            changed = True
        if self.home and o["status"] == "done" and not q.get("home"):
            changed = self._home(ctl, op, site, pls, q, int(b.get("wave_home") or 4)) or changed
        if changed:
            self._save(ctl, op, q)
        return changed

    def _start(self, site, pls, rot=0.0):
        """1.2 km out on the far side of the site from the players."""
        if pls:
            cx = sum(p["pos"][0] for p in pls) / len(pls)
            cy = sum(p["pos"][1] for p in pls) / len(pls)
            ang = math.atan2(site[0] - cx, site[1] - cy)
        else:
            ang = 0.0
        ang += math.radians(rot)
        return [round(site[0] + 1200 * math.sin(ang)), round(site[1] + 1200 * math.cos(ang))]

    def _send(self, site, q, n, pls) -> list:
        tools = self.ctx["tools"]
        sent = []
        k = max(1, -(-max(3, n) // 8))                    # trucks of up to 8, shared evenly (10 -> 5 + 5)
        sizes = [max(3, n // k + (1 if i < n % k else 0)) for i in range(k)]
        for i, s in enumerate(sizes):
            for rot in (0, 35, -35, 70, -70):
                frm = self._start(site, pls, rot + (i * 15))
                if any(math.dist(p["pos"][:2], frm) < 700 for p in pls):
                    continue
                out = str(tools.run("qrf", {"from": frm, "to": list(site[:2]), "side": "east", "size": s,
                                            "reason": "V030 QRF: the fight at the final site started"}, "controller18"))
                if not out.startswith(BAD):
                    sent.append(out[:120])
                    cprint("op", f"V030 QRF: {out[:140]}")
                    break
                cprint("hb", f"V030 QRF from {frm}: {out[:100]}")
        return sent

    def _home(self, ctl, op, site, pls, q, men) -> bool:
        if not pls:
            return False
        hq = ctl._hq()
        if not hq:
            return False
        lead = min(pls, key=lambda p: math.dist(p["pos"][:2], hq[:2]))
        if math.dist(lead["pos"][:2], site[:2]) < 700 or math.dist(lead["pos"][:2], hq[:2]) < 900:
            return False
        div = self.ctx.get("diversions")
        if div is None:
            return False
        try:
            div.lead = lead.get("name")
            a = div._ahead_road(lead.get("name"), 800)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 wave home: {e}")
            a = None
        if not a:
            return False
        tools = self.ctx["tools"]
        out = str(tools.run("build_set", {"set": "checkpoint", "at": list(a["pos"][:2]), "side": "east",
                                           "description": "enemy checkpoint on the players' road home (V030 wave home)"}, "controller18"))
        if out.startswith(BAD):
            cprint("hb", f"V030 wave home: no checkpoint ({out[:80]})")
            return False
        if men > 2:
            r = tools._q(f'[{sqv(list(a["pos"][:2]))}, {float(a.get("dir") or 0)}, 40] call AIZ13_fnc_roadside', timeout=8)
            spot = ((r or {}).get("left") or (r or {}).get("right")) if isinstance(r, dict) else None
            tools.run("place_units", {"side": "east", "composition": "fireteam" if men >= 4 else "sentries",
                                      "location": list((spot or a["pos"])[:2]), "posture": "hold",
                                      "description": "men at the checkpoint on the road home (V030 wave home)",
                                      "reason": "V030 wave home"}, "controller18")
        ctl.out.say("Patrol reports a checkpoint on your road home, about a click ahead. Your call: around it or through it.",
                    "hq", "all", operation_id=op["id"])
        q["home"] = {"pos": a["pos"], "t": time.time()}
        cprint("op", f"V030 wave home: checkpoint with {men} men on the road ahead at {a['pos']}")
        return True


def install(ctx, cfg, ctl, v30):
    qrf = Qrf(ctx, cfg, v30)
    v30["qrf"] = qrf
    orig = ctl._step_active

    def step_active(op):
        try:
            if qrf.tick(ctl, op):
                op = ctl.store.op(op["id"]) or op
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 QRF: {type(e).__name__}: {e}")
        return orig(op)

    ctl._step_active = step_active
    return qrf
