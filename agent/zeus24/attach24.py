"""V024 attach: any two objects, an exact spot relative to the carrier, seated on the real surface, then checked with the
camera close up from two angles and nudged until it sits right (the owner's note from the V023 playtest).

attach_object(object, to, where, offset, rotate, orient, check)
    where   bed | roof | back | front | side | under | inside | offset
    offset  [right, forward, up] metres relative to the carrier (with where=offset this IS the spot; otherwise it is
            added to the computed spot)
    The mission drops a ray onto the carrier's own geometry under that spot (bed floor, roof) and sets the object on it.
    check   (default true) two camera pictures sized to the object - steep from above, and from the carrier's side about
            20-30 degrees up - go to the vision model, which says ok, or how many cm to move it up/down, forward/back,
            right/left. Up to 3 corrections. Then the result says exactly what was verified and how.
nudge_object(object, right_cm, forward_cm, up_cm, rotate)   a manual correction (e.g. the player says "a meter too high")
Player actions such as "*I load the crate into the back of the offroad*" go to the brain (it resolves the right vehicle
by key) instead of V010's rule engine, which took the nearest vehicle - a helicopter.
"""
from __future__ import annotations

import json
import math
import threading
import time
import types

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

WHERE = ["bed", "roof", "back", "front", "side", "under", "inside", "offset"]

T24_ATTACH = {
    "attach_object": {"description": "Attach ANY object to ANY other (a crate into a pickup's bed, a flag on a roof, a box under "
                                     "a helicopter) BY KEY. where: bed | roof | back | front | side | under | inside | offset. "
                                     "offset = [right, forward, up] metres relative to the carrier (where=offset: exactly there). "
                                     "It is set on the carrier's real surface, then checked with the camera close up from two angles "
                                     "and corrected (check=true, default). Say it is done only as the result says.",
                      "input_schema": {"type": "object", "properties": {
                          "object": {"type": "string"}, "to": {"type": "string"},
                          "where": {"type": "string", "enum": WHERE},
                          "offset": {"type": "array", "items": {"type": "number"}},
                          "rotate": {"type": "number"},
                          "orient": {"type": "string", "enum": ["normal", "upside_down", "sideways"]},
                          "check": {"type": "boolean"}, "player": {"type": "string"}},
                          "required": ["object", "to"]}},
    "nudge_object": {"description": "Move an ATTACHED object a little relative to its carrier (cm): up (+) / down (-), forward "
                                    "(+) / back (-), right (+) / left (-), and rotate (deg). Use when a player says it sits wrong.",
                     "input_schema": {"type": "object", "properties": {
                         "object": {"type": "string"}, "up_cm": {"type": "number"}, "forward_cm": {"type": "number"},
                         "right_cm": {"type": "number"}, "rotate": {"type": "number"}, "check": {"type": "boolean"}},
                         "required": ["object"]}},
}

FIT_SYS = """You check whether an object is attached correctly to a carrier in Arma 3, from two pictures of the same moment.
Picture 1: steep view from above. Picture 2: from the carrier's RIGHT side, 20-30 degrees above the ground - in it the
carrier's FRONT is to the RIGHT of the picture and UP is up.
Correct = the object rests ON the surface it is meant to sit on (no gap under it, not sunk into it), inside the area
asked for (e.g. within the load bed), not clipping through walls or the cab, not floating.
Reply with ONE JSON object:
{"verdict": "ok" | "adjust" | "cannot_see", "move_cm": {"up": 0, "forward": 0, "right": 0},
 "why": "one short sentence on what you see"}
move_cm = how far to MOVE THE OBJECT (carrier's axes): up + / down -, forward + / back -, right + / left -.
Estimate from the carrier's size (a pickup bed is about 150 cm long and 50 cm deep). "ok" when it is within ~5 cm and
looks natural. "cannot_see" if the object is not clearly visible in either picture."""


def install(ctx, cfg, v):
    import zeus_v020 as z  # noqa: PLC0415
    tools = ctx["tools"]
    z.T.update(T24_ATTACH)
    z.META |= {"nudge_object"}

    def add(name, fn):
        setattr(tools, "t_" + name, types.MethodType(fn, tools))

    def keyof(self, s):
        from zeus23.tools23 import KEY  # noqa: PLC0415
        s = str(s or "").strip()
        if KEY.match(s.upper()):
            return s.upper()
        reg = self.ctx.get("registry")
        if reg is not None:
            hits = [h for h in reg.lookup(s, 4) if h.get("key")]
            if hits:
                return hits[0]["key"]
        return ""

    def t_attach_object(self, a, who):
        ok_, vk = keyof(self, a.get("object")), keyof(self, a.get("to") or a.get("vehicle"))
        if not ok_ or not vk:
            return ("WHICH: attach needs KEYS for both (lookup / attachments / the spawn result). Could not find "
                    f"'{a.get('object') if not ok_ else (a.get('to') or a.get('vehicle'))}'.")
        where = a.get("where") or ("offset" if a.get("offset") and not a.get("where") else "")
        add_ = [float(x) for x in (list(a.get("offset") or []) + [0, 0, 0])[:3]]
        r = self._q(f"[{sqv(ok_)}, {sqv(vk)}, {sqv(where)}, {sqv(add_)}, {float(a.get('rotate') or 0)}, "
                    f"{sqv(a.get('orient') or 'normal')}] call AIZ24_fnc_attach", timeout=10)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        att = v.get("attachments")
        if att is not None and r.get("verified"):
            att.set(r["okey"], r["vkey"], r["object"], r["vehicle"], r["where"])
        if not r.get("verified"):
            return f"NOT_VERIFIED: the game does not report {r['okey']} attached to {r['vkey']} - do not say it is"
        head = (f"ATTACHED (game says attachedTo = {r['vkey']}): {r['object']} ({r['okey']}) -> {r['vehicle']} ({r['vkey']}), "
                f"{r['where']} at offset {r['offset']} m ({'set on the surface found by a ray' if r.get('surface') == 'ray' else 'estimated height'}).")
        if a.get("check", True) is False:
            return head + " Not checked with the camera (check=false)."
        return head + " " + fit(ctx, v, r["okey"], r["object"], r["vehicle"], r["where"])

    def t_nudge_object(self, a, who):
        k = keyof(self, a.get("object"))
        if not k:
            return f"WHICH: no key for '{a.get('object')}'"
        d = [float(a.get("right_cm") or 0) / 100, float(a.get("forward_cm") or 0) / 100, float(a.get("up_cm") or 0) / 100]
        r = self._q(f"[{sqv(k)}, {sqv(d)}, {float(a.get('rotate') or 0)}] call AIZ24_fnc_nudge", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        out = f"moved {k}: now at offset {r['offset']} m, rotated {r['rotate']} deg."
        if a.get("check"):
            out += " " + fit(ctx, v, k, k, "its carrier", "", rounds=1)
        return out

    add("attach_object", t_attach_object)
    add("nudge_object", t_nudge_object)

    # player actions (*I load the crate into the offroad*) -> the brain, which uses keys
    desk = ctx.get("desk")
    if desk is not None:
        def to_brain(who, text, obj, kind):
            ctx["director"].push_internal(
                f"PLAYER ACTION by {who}: *{text}*. Do it now: find the KEYS of the object and of the vehicle he means "
                f"(lookup / attachments near player:{who}; 'truck', 'offroad', 'pickup' are cars - never a helicopter unless he says "
                f"so), then {'detach_object' if kind == 'detach' else 'attach_object (where=bed for a pickup or truck)'}. "
                "Reply to him in one short line with what the result says.")
            return True
        desk.attach = types.MethodType(lambda self, who, text, obj: to_brain(who, text, obj, "attach"), desk)
        desk.detach = types.MethodType(lambda self, who, text, obj: to_brain(who, text, obj, "detach"), desk)


# ------------------------------------------------------------------ the camera fit loop
def _shot(ctx, tgt, view, size, frm):
    """One framed picture from a chosen side (V016's camera, with an explicit 'from' point)."""
    from zeus16.camera16 import capture_window, find_panel  # noqa: PLC0415
    vis = ctx.get("vision")
    tools = ctx["tools"]
    with vis._lock:
        vis._colour = (vis._colour + 1) % 2
        col = vis._colour
        r = tools._q(f"[{sqv([round(float(x), 2) for x in tgt])}, {sqv(view)}, {float(size)}, {sqv([float(x) for x in frm])}, "
                     f"{int(getattr(vis, 'size_px_build', 0) or vis.size_px)}, {vis.hold_s}, {col}] call AIZ16_fnc_camShow",
                     spawn=True, timeout=12)
        if not (isinstance(r, dict) and r.get("ok")):
            return None, (r or {}).get("code") if isinstance(r, dict) else "no answer"
        time.sleep(0.15)
        shot, why = capture_window()
        try:
            tools._q("call AIZ16_fnc_camHide", timeout=4)
        except Exception:                                  # noqa: BLE001
            pass
        if shot is None:
            return None, why
        pic, why = find_panel(shot, int(r.get("colour", col)), r.get("rect"))
        return pic, why


def _ask(ctx, text, pics):
    from zeus14.vision import jpeg_b64  # noqa: PLC0415
    from zeus8.models import parse_json_text  # noqa: PLC0415
    router = ctx["client"]
    s, c = router._resolve("role:vision")
    content = [{"type": "text", "text": text}] + [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg_b64(p, q=85)}"}}
                                                  for p in pics]
    body = {"model": s["model"], "max_tokens": 300, "messages": [{"role": "system", "content": FIT_SYS}, {"role": "user", "content": content}]}
    if s["provider"] == "deepseek":
        body["thinking"] = {"type": "disabled"}
    raw = c.http.post(body, timeout=90)
    msg = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    out = parse_json_text(msg)
    return out if isinstance(out, dict) else {"verdict": "cannot_see", "why": msg[:120]}


def _in_fight(ctx) -> bool:
    try:
        t = (ctx["state"].snapshot() or {}).get("tension") or {}
        return bool(t.get("closeHostiles") or str(t.get("contactBearing") or "none") != "none")
    except Exception:                                      # noqa: BLE001
        return False


def fit(ctx, v, okey, oname, vname, where, rounds=3) -> str:
    vis = ctx.get("vision")
    if vis is None or not getattr(vis, "cam_ready", lambda: False)():
        return "Camera not available (host not in the game window / picture-in-picture off): only the game's attachedTo is verified."
    if _in_fight(ctx):
        return "Not checked with the camera (a fight is on): only attachedTo is verified."
    tools = ctx["tools"]
    log = []
    with v.setdefault("fit_lock", threading.Lock()):
        for i in range(rounds):
            info = tools._q(f"[{sqv(okey)}] call AIZ24_fnc_attachView", timeout=6)
            if not (isinstance(info, dict) and info.get("ok")):
                return "Camera check skipped: " + str(info)[:80]
            size = max(0.6, float(info.get("r") or 0.5) * 1.4)
            pics, whys = [], []
            for view in ("top", "close"):
                p, why = _shot(ctx, info["pos"], view, size, info["side"])
                (pics.append(p) if p is not None else whys.append(why))
            if not pics:
                return "Camera failed (" + "; ".join(map(str, whys))[:100] + "): only attachedTo is verified."
            res = _ask(ctx, f"Object: {oname} ({okey}), attached to {vname}{' - ' + where if where else ''}. Round {i + 1}.", pics)
            verdict = str(res.get("verdict") or "cannot_see")
            mv = res.get("move_cm") or {}
            log.append(f"round {i + 1}: {verdict} - {str(res.get('why') or '')[:90]}")
            cprint("game", f"attach check {okey}: {log[-1]}")
            if verdict != "adjust":
                break
            d = [max(-150, min(150, float(mv.get(k) or 0))) / 100 for k in ("right", "forward", "up")]
            if all(abs(x) < 0.03 for x in d):
                break
            tools._q(f"[{sqv(okey)}, {sqv(d)}, 0] call AIZ24_fnc_nudge", timeout=8)
            log[-1] += f" -> moved right {int(d[0] * 100)} cm, forward {int(d[1] * 100)} cm, up {int(d[2] * 100)} cm"
    final = log[-1].split(":")[1].strip().split(" ")[0] if log else "?"
    return ("CAMERA CHECK (close up, 2 angles): " + " | ".join(log)
            + (". Looks right." if final == "ok" else (". Could not confirm by eye - say so if asked." if final == "cannot_see"
                                                       else ". Still not perfect - ask the player or nudge_object.")))
