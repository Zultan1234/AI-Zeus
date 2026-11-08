"""V018 camera inspections: a question about specific things, framed around them, answered PASS / FAIL / UNKNOWN.

Keeps the V016 crop backend (Vision16.look -> cam_shot -> find_panel) and its CamPolicy (no looks in a fight, rare
while players play). Adds:
  * targets + relation: the camera is aimed at the CENTRE of all targets and sized to cover them (parking beside
    another vehicle needs both vehicles and the gap in the picture), from their real bounds (AIZ16_fnc_keyInfo).
  * UNKNOWN is never evidence of absence: one reframed retry (closer, from above), then UNKNOWN stays UNKNOWN.
  * evidence cache: (targets, geometry version, question) -> result; any target moving > 1 m or turning > 5 deg
    changes the version, so a new truck under the shelter invalidates the old clearance check.
  * every result goes to the store (inspections) with the pose and the saved picture path.
"""
from __future__ import annotations

import hashlib
import math

RESULT = {"ok": "PASS", "issues": "FAIL", "cannot_see": "UNKNOWN"}


def parse_look(out: str) -> tuple[str, str]:
    s = str(out or "")
    if s.startswith("[AI camera]"):
        body = s[len("[AI camera]"):].strip()
        verdict, _, rest = body.partition(":")
        return RESULT.get(verdict.strip(), "UNKNOWN"), rest.strip()
    if s.startswith(("camera not used", "vision", "camera failed")):
        return "UNKNOWN", s
    if "not on the host's screen" in s or "cannot" in s.lower():
        return "UNKNOWN", s
    return "UNKNOWN", s[:200]


class Inspector:
    def __init__(self, ctx, store, log=None):
        self.ctx, self.store = ctx, store
        self.log = log or (lambda *a: None)

    def _info(self, keys):
        tools = self.ctx["tools"]
        out = {}
        for k in keys:
            if str(k).startswith("C"):
                g = self.ctx.get("ground")
                sc = (g.scenes.get(k) if g is not None else None) or {}
                if sc.get("pos"):
                    out[k] = {"pos": list(sc["pos"][:2]), "r": 14.0, "dir": 0, "v": f"{k}:{len(sc.get('rows') or [])}"}
                continue
            try:
                r = tools._key_info(k) if hasattr(tools, "_key_info") else {}
            except Exception:  # noqa: BLE001
                r = {}
            if r and r.get("pos"):
                out[k] = {"pos": list(r["pos"][:3]), "r": float(r.get("r") or 3), "dir": float(r.get("dir") or 0),
                          "v": f"{k}:{round(r['pos'][0])}:{round(r['pos'][1])}:{int(float(r.get('dir') or 0) // 5)}"}
        return out

    @staticmethod
    def frame(infos: dict, pos=None):
        """-> (centre [x,y(,z)], size m) covering all targets."""
        if not infos:
            return (list(pos[:2]) if pos else None), 6.0
        pts = [i["pos"] for i in infos.values()]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        spread = max((math.dist([cx, cy], p[:2]) for p in pts), default=0)
        size = spread + max(i["r"] for i in infos.values())
        centre = [cx, cy] + ([pts[0][2]] if len(pts) == 1 and len(pts[0]) > 2 else [])
        return centre, max(3.0, size)

    def inspect(self, targets: list, question: str, purpose: str = "verify", pos=None, subject: str = "") -> dict:
        v = self.ctx.get("vision")
        targets = [t for t in targets if t]
        infos = self._info(targets)
        version = hashlib.sha1("|".join(sorted(i["v"] for i in infos.values())).encode()).hexdigest()[:12] if infos else "nopos"
        cached = self.store.cached_inspection(targets, version, question)
        if cached:
            return {"result": cached["result"], "summary": cached["summary"], "cached": True, "id": cached["id"]}
        if v is None or not hasattr(v, "cam_ready"):
            return {"result": "UNKNOWN", "summary": "no camera available", "cached": False}
        centre, size = self.frame(infos, pos)
        if centre is None:
            return {"result": "UNKNOWN", "summary": "nothing to aim the camera at", "cached": False}
        key = next((t for t in targets if str(t).startswith("C")), None)
        tries = [("over", size), ("top", max(3.0, size * 0.7))]
        result, summary, pose = "UNKNOWN", "", {}
        for view, sz in tries:
            pose = {"centre": [round(c, 1) for c in centre], "size": round(sz, 1), "view": view}
            try:
                out = v.look(question, key, centre if not key else None, purpose=purpose, size=sz, view=view, subject=subject)
            except TypeError:
                out = v.look(question, key, centre)
            result, summary = parse_look(out)
            if result != "UNKNOWN" or str(out).startswith("camera not used"):
                break                                   # an answer, or the policy said no (don't retry then)
        self.store.add_inspection(targets, version, question, pose, result, summary, getattr(v, "last_cam", ""))
        return {"result": result, "summary": summary, "cached": False, "pose": pose}


def check_line(res: dict) -> str:
    r = res.get("result")
    if r == "PASS":
        return f"CAMERA CHECK PASS: {res.get('summary', '')[:200]}" + (" (cached)" if res.get("cached") else "")
    if r == "FAIL":
        return (f"CAMERA CHECK FAIL: {res.get('summary', '')[:200]} -> FIX IT (another mode / target) and tell the truth; "
                f"don't say it is right.")
    return (f"CAMERA CHECK UNKNOWN: {res.get('summary', '')[:160]} - the picture could not show it. This is NOT evidence "
            f"that anything is missing or wrong; rely on the geometry result above and don't claim it was seen.")
