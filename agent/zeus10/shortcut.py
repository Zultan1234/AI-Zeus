"""V010 checked shortcut: simple player requests are answered by code in about a second, without the Director -
but only when ALL six checks pass. Anything else goes to HQ / the Director exactly as before.

  1. a clear request      (not a greeting, question, negation or two-part order; unsure -> not handled)
  2. on the allowed list  (vehicle, crate, resupply, medic, engineers, ride, friendly soldiers - never enemies)
  3. a real player        (per-player limits from config.json "limits"; admins skip them)
  4. makes sense now      (alive, not a duplicate, unit cap, already in a vehicle...)
  5. the Director allows  (permission list per operation: set_permissions)
  6. verified afterwards  (the tool's game answer; one retry, then the honest truth) + registry / Director notes
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

REQUEST = re.compile(
    r"\b(give|send|spawn|need|needs|want|request|requesting|bring|drop|deliver|get\s+(me|us)|can\s+(you|i|we|hq|we\s+get|i\s+get)|"
    r"could\s+(you|we|i)|would\s+you|please|pls|plz|i'?d\s+like|extract|evac|evacuate|exfil|pick\s+(me|us)\s+up|"
    r"take\s+(me|us)|fly\s+(me|us)|drive\s+(me|us)|lift\s+(me|us)|need\s+a\s+ride)\b", re.I)
NEGATION = re.compile(r"\b(don'?t|do\s+not|no\s+need|cancel|never\s?mind|nevermind|stop|not\s+needed|forget\s+it|belay)\b", re.I)
COMPOUND = re.compile(r"\b(then|after\s+that|and\s+also|afterwards|while|unless|if\s+they|when\s+they|but)\b|;", re.I)
HOSTILE = re.compile(r"\b(enem(y|ies)|hostiles?|opfor|csat|attack|ambush|assault|operation|mission|tanks?|armou?r|apc|ifv|jets?|"
                     r"planes?|artillery|arty|mortar\s+strike|air\s*strike|cas|bomb|nuke|kill|destroy)\b", re.I)
FOR_ME = re.compile(r"\b(me|us|my|our|i|we)\b", re.I)

VEHICLE = re.compile(r"\b(cars?|trucks?|jeeps?|offroad|off-road|hunter|quad(\s*bike)?|mrap|vans?|hatchback|suv|prowler|qilin|strider|"
                     r"ifrit|motorbike|bike|boats?|rhib|speedboat|vehicles?|ride\s+to\s+drive)\b", re.I)
HELI = re.compile(r"\b(heli(copter)?s?|chopper|hummingbird|ghost\s*hawk|huron|orca|mohawk|hellcat|mh-?9|mh-?6)\b|little\s*bird", re.I)
MODEL_ALIAS = {"little bird": "MH-9 Hummingbird", "littlebird": "MH-9 Hummingbird", "mh-6": "MH-9 Hummingbird", "mh6": "MH-9 Hummingbird",
               "mh-9": "MH-9 Hummingbird", "mh9": "MH-9 Hummingbird", "hummingbird": "MH-9 Hummingbird", "ghost hawk": "UH-80 Ghost Hawk",
               "ghosthawk": "UH-80 Ghost Hawk", "huron": "CH-67 Huron", "orca": "PO-30 Orca", "mohawk": "CH-49 Mohawk",
               "hellcat": "WY-55 Hellcat", "hunter": "Hunter", "offroad": "Offroad", "off-road": "Offroad", "quad": "Quad Bike",
               "prowler": "Prowler", "qilin": "Qilin", "strider": "Strider", "ifrit": "Ifrit", "hatchback": "Hatchback", "suv": "SUV",
               "van": "Van", "rhib": "Assault Boat", "speedboat": "Speedboat"}
DEFAULT_CAR = {"west": "Hunter", "east": "Ifrit", "guer": "Strider", "independent": "Strider"}
CRATE = re.compile(r"\b(crates?|ammo\s*box|boxes|box|arsenal|weapons?|guns?|launchers?|rockets?|rpg|medical\s+supplies|medkits?|"
                   r"first\s+aid\s+kits?)\b", re.I)
RESUPPLY = re.compile(r"\b(re-?supply|ammo|ammunition|supplies|magazines|mags|out\s+of\s+ammo|low\s+on\s+ammo)\b", re.I)
MEDIC = re.compile(r"\b(medics?|medevac|casevac|corpsman|doctor|heal\s+(me|us)|wounded|injured|i'?m\s+hit|bleeding)\b", re.I)
ENGINEER = re.compile(r"\b(engineers?|mechanics?|repair|fix)\b", re.I)
TRANSPORT = re.compile(r"\b(extract(ion)?|exfil(trate)?|evac(uate|uation)?|pick\s+(me|us)\s+up|ride\s+to|lift\s+(me|us)|"
                       r"take\s+(me|us)\s+to|fly\s+(me|us)|drive\s+(me|us)|transport\s+(me|us))\b", re.I)
SOLDIERS = re.compile(r"\b(soldiers?|riflem[ae]n|men|guys|backup|reinforcements?|squad\s*mates?|a\s+medic\s+to\s+join|snipers?|"
                      r"marksm[ae]n|machine\s*gunners?|mg|at\s+soldiers?|anti[\s-]?tank\s+soldiers?)\b", re.I)
JOIN = re.compile(r"\b(join|with\s+me|with\s+us|follow\s+me|in\s+my\s+(group|squad|team)|to\s+my\s+(group|squad|team))\b", re.I)
DEST = re.compile(r"\b(?:to|towards|toward|into)\s+(?:the\s+|a\s+)?([A-Z][\w' -]{1,30}?|base|hq|the\s+base)(?=\s+(?:by|in|with|on|using|via|please|asap|now)\b|[.,!?]|$)")
NUM = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "couple": 2, "pair": 2}
ROLES = [("sniper", re.compile(r"\bsnipers?\b", re.I)), ("marksman", re.compile(r"\bmarksm[ae]n\b", re.I)),
         ("medic", re.compile(r"\bmedics?\b", re.I)), ("engineer", re.compile(r"\bengineers?\b", re.I)),
         ("mg", re.compile(r"\b(mg|machine\s*gunners?|autoriflem[ae]n)\b", re.I)), ("at", re.compile(r"\b(at|anti[\s-]?tank)\b", re.I))]
CRATE_KIND = [("launchers", re.compile(r"\b(launchers?|rockets?|rpg|at\s+ammo)\b", re.I)),
              ("medical", re.compile(r"\b(medical|medkits?|first\s+aid)\b", re.I)),
              ("full", re.compile(r"\b(arsenal|weapons?|guns?)\b", re.I))]

# V011: "bring my heli here", "move the car to the road", "clear the map"
BRING = re.compile(r"\b(?:bring|move|get|put|park)\s+(?:me\s+)?(?:my|the|our|that)\s+(heli\w*|chopper|bird|car|truck|vehicle|boat|plane|jet|ride|"
                   r"offroad|quad|hunter|ifrit|strider)\b", re.I)
BRING_TO = [("helipad", re.compile(r"\b(helipad|heli\s*pad|pad)\b", re.I)), ("airstrip", re.compile(r"\b(airstrip|airfield|airport|runway)\b", re.I)),
            ("road", re.compile(r"\b(road|street)\b", re.I)), ("previous", re.compile(r"\b(back\s+where|where\s+it\s+was|back\s+to\s+where)\b", re.I)),
            ("parking", re.compile(r"\b(park|parking)\b", re.I))]
CLEAR_MAP = re.compile(r"\b(clear|remove|delete|wipe|clean)\s+(?:up\s+)?(?:the\s+|all\s+(?:the\s+|your\s+)?|your\s+|those\s+)?(map|markers?)\b", re.I)

DEFAULT_LIMITS = {"vehicle": {"every_s": 300, "alive": 1, "far_m": 1000}, "crate": {"every_s": 180}, "resupply": {"every_s": 180},
                  "medic": {"busy_s": 480}, "engineers": {"busy_s": 480}, "transport": {"busy_s": 600},
                  "soldiers": {"max_total": 4, "every_s": 120}, "bring_vehicle": {"every_s": 90}}
DEFAULT_PERMISSIONS = {"vehicles": "any", "helicopters": True, "crates": True, "resupply": True, "medic": True, "engineers": True,
                       "transport": True, "soldiers": True}


@dataclass
class Request:
    kind: str                      # vehicle | crate | resupply | medic | engineers | transport | soldiers
    args: dict = field(default_factory=dict)


def parse(text: str) -> Request | None:
    """Check 1 + 2: a clear request for one allowed thing, or None (then HQ / the Director handle it)."""
    t = re.sub(r"^\W*(zeus|hq|overlord|command|base)\W*", "", str(text).strip(), flags=re.I).strip()
    if t and len(t) <= 80 and CLEAR_MAP.search(t) and not re.search(r"\b(don'?t|do\s+not|never)\b", t, re.I):
        return Request("clear_map", {})
    if not t or len(t) > 160 or not (REQUEST.search(t) or BRING.search(t)) or NEGATION.search(t) or COMPOUND.search(t):
        return None
    m = BRING.search(t)
    if m and not HOSTILE.search(t):
        to = next((k for k, rx in BRING_TO if rx.search(t)), "front")
        w = m.group(1).lower()
        kind = "heli" if re.match(r"heli|chopper|bird", w) else ("plane" if w in ("plane", "jet") else "boat" if w == "boat" else
                                                                 "truck" if w == "truck" else "car" if w != "vehicle" and w != "ride" else "any")
        if kind in ("heli", "plane") and to == "front":
            to = "open"                              # a helicopter needs open ground, not the spot in front of you
        return Request("bring_vehicle", {"kind": kind, "to": to})
    if HOSTILE.search(t):
        return None
    if t.rstrip().endswith("?") and not re.search(r"\b(can|could|would|will)\s+(you|we|i|hq)\b", t, re.I):
        return None                                 # a question wants an answer, not a delivery
    if TRANSPORT.search(t):
        m = DEST.search(t)
        dest = (m.group(1).strip() if m else "") or "base"
        dest = "HQ" if dest.lower() in ("base", "the base", "hq") else dest
        return Request("transport", {"dest": dest, "vehicle": "spawn_car" if VEHICLE.search(t) and not HELI.search(t) else "spawn_helicopter"})
    if SOLDIERS.search(t) and (JOIN.search(t) or re.search(r"\b(for\s+me|for\s+us|need)\b", t, re.I)):
        role = next((r for r, rx in ROLES if rx.search(t)), "rifleman")
        n = 1
        m = re.search(r"\b(\d|one|two|three|four|a|an|couple|pair)\b\s+(?:of\s+)?(?:\w+\s+)?(soldiers?|riflem[ae]n|men|guys|snipers?|marksm[ae]n|medics?|engineers?)", t, re.I)
        if m:
            w = m.group(1).lower()
            n = int(w) if w.isdigit() else NUM.get(w, 1)
        return Request("soldiers", {"role": role, "count": max(1, min(4, n))})
    if MEDIC.search(t):
        return Request("medic", {})
    if ENGINEER.search(t):
        return Request("engineers", {})
    if HELI.search(t) and FOR_ME.search(t):
        m = HELI.search(t).group(0).lower()
        return Request("vehicle", {"kind": "helicopter", "model": MODEL_ALIAS.get(re.sub(r"\s+", " ", m), "")})
    if VEHICLE.search(t) and FOR_ME.search(t):
        m = VEHICLE.search(t).group(0).lower()
        return Request("vehicle", {"kind": "boat" if re.search(r"boat|rhib", m) else "car", "model": MODEL_ALIAS.get(m, "")})
    if CRATE.search(t):
        kind = next((k for k, rx in CRATE_KIND if rx.search(t)), "ammo")
        return Request("crate", {"kind": kind})
    if RESUPPLY.search(t):
        return Request("resupply", {})
    return None


class Shortcut:
    def __init__(self, ctx, cfg, log=print):
        self.ctx, self.cfg, self.log = ctx, cfg, log
        lim = {k: dict(v) for k, v in DEFAULT_LIMITS.items()}
        for k, v in (cfg.get("limits") or {}).items():
            if isinstance(v, dict) and not k.startswith("_"):
                lim.setdefault(k, {}).update(v)
        self.limits = lim
        self.ledger: dict = {}               # (player, kind) -> {"last": t, "keys": [...], "count": n}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ helpers
    @property
    def tools(self):
        return self.ctx["tools"]

    def permissions(self) -> dict:
        p = dict(DEFAULT_PERMISSIONS)
        p.update(self.ctx.get("permissions") or {})
        return p

    def cs(self) -> str:
        return (self.cfg.get("hq_persona") or {}).get("callsign", "HQ")

    def radio(self, who, msg):
        if getattr(self, "_text_reply", False):          # V011: asked in global chat -> answered by Zeus in text
            self.tools.run("gm_say", {"message": msg, "display": "global", "player": who}, "shortcut")
        else:
            self.tools.run("radio", {"message": f"{who.split()[0]}, {self.cs()}. {msg}"}, "shortcut")
        cm = self.ctx.get("comms_memory")
        if cm is not None:
            try:
                cm.note(f"HQ to {who}: {msg}")
            except Exception:  # noqa: BLE001
                pass

    def player(self, who) -> dict | None:
        st = self.ctx["state"]
        for p in st.players():
            if str(p.get("name", "")).lower() == who.lower():
                return p
        return None

    @staticmethod
    def _mmss(s):
        s = max(1, int(s))
        return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"

    # ------------------------------------------------------------ checks 3-5
    def blocked(self, who: str, req: Request, now: float | None = None) -> str | None:
        """Returns the honest 'negative' reason, or None if every check passes."""
        now = now or time.time()
        admin = who in (self.cfg.get("admins") or [])
        perm = self.permissions()
        # 5. the Director's permission list
        if req.kind == "vehicle":
            if req.args.get("kind") == "helicopter" and not perm.get("helicopters", True):
                return "no helicopters released for this operation"
            if perm.get("vehicles", "any") in ("none", False):
                return "no vehicles released for this operation"
            if perm.get("vehicles") == "cars" and req.args.get("kind") != "car":
                return "only cars are released right now"
        if req.kind == "clear_map":
            return None
        key = {"vehicle": "vehicles", "crate": "crates", "bring_vehicle": "vehicles"}.get(req.kind, req.kind)
        if perm.get(key, True) in (False, "none"):
            return f"command has not released {req.kind} support for this operation"
        # 4. makes sense now
        p = self.player(who)
        if p is not None and p.get("alive") is False:
            return "you're down - get patched up first"
        if req.kind == "vehicle" and p is not None and p.get("vehicle"):
            return "you're already in a vehicle"
        st = getattr(self.ctx["state"], "state", {}) or {}
        cap = int((self.cfg.get("governor") or {}).get("max_ai_units", 70))
        if req.kind == "soldiers" and int(st.get("aiUnitsAlive") or 0) + req.args.get("count", 1) > cap:
            return "too many units in the field already"
        if admin:
            return None
        # 3. per-player limits
        lim = self.limits.get(req.kind, {})
        with self._lock:
            led = self.ledger.get((who.lower(), req.kind), {})
        last = led.get("last", 0)
        if lim.get("busy_s") and now - last < lim["busy_s"]:
            return f"your last {req.kind} request is still running - one at a time (free again in {self._mmss(lim['busy_s'] - (now - last))})"
        if lim.get("every_s") and now - last < lim["every_s"]:
            return f"your last {req.kind} was {self._mmss(now - last)} ago - next one in {self._mmss(lim['every_s'] - (now - last))}"
        if req.kind == "soldiers" and led.get("count", 0) + req.args.get("count", 1) > lim.get("max_total", 4):
            return f"you already have {led.get('count', 0)} soldiers from us - {lim.get('max_total', 4)} is the most per player"
        if req.kind == "vehicle" and lim.get("alive") and led.get("keys"):
            alive = self.alive_vehicles(who, led["keys"], lim.get("far_m", 1000))
            if len(alive) >= lim["alive"]:
                return "you still have a vehicle from us - lose it or leave it far behind first"
        return None

    def alive_vehicles(self, who, keys, far_m):
        keys_sqf = "[" + ",".join('"' + k + '"' for k in keys) + "]"
        r = self.tools.bridge.query(f'[{keys_sqf}, "{who}"] call AIZ10_fnc_vehStatus', timeout=5)
        if not isinstance(r, list):
            return list(keys)                         # unknown: be safe
        return [k for k, alive, dist in r if alive and (dist < 0 or dist <= far_m)]

    def note(self, who, kind, key=None, count=0):
        with self._lock:
            led = self.ledger.setdefault((who.lower(), kind), {"last": 0, "keys": [], "count": 0})
            led["last"] = time.time()
            if key:
                led["keys"] = (led["keys"] + [key])[-4:]
            led["count"] += count

    # ------------------------------------------------------------ check 6: do it, verify, retry once
    def execute(self, who, req: Request) -> tuple[bool, str, str]:
        """-> (ok, tool output, entity key)"""
        loc = f"player:{who}"
        side = str((self.player(who) or {}).get("side") or "west").lower()
        side = {"guer": "independent", "resistance": "independent"}.get(side, side)
        if req.kind == "vehicle":
            what = req.args.get("model") or ("MH-9 Hummingbird" if req.args["kind"] == "helicopter" else
                                             "Assault Boat" if req.args["kind"] == "boat" else DEFAULT_CAR.get(side, "Hunter"))
            req.args["model"] = what
            out = self.tools.run("spawn_vehicle", {"what": what, "location": loc, "crew": "none", "side": side,
                                                   "description": f"empty {what} requested by {who}", "reason": f"player request ({who})"}, "shortcut")
            m = re.search(r"key (V\d+)", str(out))
            return m is not None, out, m.group(1) if m else ""
        if req.kind == "bring_vehicle":
            out = self.tools.run("move_vehicle", {"vehicle": req.args.get("kind", "any"), "to": req.args.get("to", "front"), "player": who,
                                                  "near": loc, "reason": f"player asked to bring his vehicle ({who})"}, "shortcut")
            m = re.search(r"\((V\d+)\)", str(out))
            req.args["result"] = str(out)
            return str(out).startswith("MOVED"), out, m.group(1) if m else ""
        if req.kind == "clear_map":
            out = self.tools.run("clear_map", {"scope": "all", "reason": f"{who} asked"}, "shortcut")
            return True, out, ""
        if req.kind == "crate":
            out = self.tools.run("arsenal_box", {"location": loc, "kind": req.args.get("kind", "ammo"), "side": side}, "shortcut")
        elif req.kind == "resupply":
            out = self.tools.run("arsenal_box", {"location": loc, "kind": "ammo", "side": side}, "shortcut")
        elif req.kind in ("medic", "engineers"):
            need = "heal" if req.kind == "medic" else "repair"
            out = self.tools.run("nearby_help", {"player": who, "need": need, "reason": f"player request ({who})"}, "shortcut")
            if str(out).startswith(("NO_FRIENDLY", "FAILED", "REFUSED")) or "NO_FRIENDLY_NEAR" in str(out):
                out = self.tools.run("send_support", {"kind": "medic" if req.kind == "medic" else "engineers", "to": loc, "side": side,
                                                      "reason": f"player request ({who})"}, "shortcut")
        elif req.kind == "transport":
            out = self.tools.run("transport", {"passengers": [who], "pickup": loc, "dropoff": req.args.get("dest", "HQ"),
                                               "vehicle": req.args.get("vehicle", "spawn_helicopter"), "side": side,
                                               "reason": f"player asked for a ride ({who})"}, "shortcut")
        elif req.kind == "soldiers":
            r = self.tools.bridge.query(f'["{who}", "{req.args.get("role", "rifleman")}", {int(req.args.get("count", 1))}] '
                                        f'call AIZ10_fnc_giveUnits', timeout=6)
            ok = isinstance(r, dict) and r.get("ok")
            if ok and self.tools.reg is not None:
                for k in r.get("units", []):
                    self.tools._register("character", k, f"{req.args.get('role')} for {who}", f"friendly {req.args.get('role')} who joined {who}",
                                         "player request", side, None, loc)
            return bool(ok), str(r), ""
        else:
            return False, "unknown", ""
        ok = not str(out).startswith(("REFUSED", "INVALID", "FAILED", "tool error", "NOT", "UNKNOWN", "NO_"))
        return ok, out, ""

    OK_LINE = {"vehicle": "{what} dropped off next to you. Keys are in it.",
               "crate": "{kind} crate is down next to you.", "resupply": "ammo crate is down next to you.",
               "medic": "help is coming to you - stay put.", "engineers": "engineers are tasked to you - stay with the vehicle.",
               "transport": "ride requested to {dest}. The pilot will call you.", "soldiers": "{count} {role}{s} joining you now, right behind you.",
               "bring_vehicle": "{moved}.", "clear_map": "map is cleared."}

    def handle(self, who: str, text: str, channel: str = "side") -> bool:
        """True = answered here (done or an honest no). False = not a simple request: HQ / the Director take it.
        V011: also global chat - then the answer comes as a Zeus text line instead of a radio call."""
        req = parse(text)
        self._text_reply = channel == "global"
        if req is None:
            return False
        if req.kind == "bring_vehicle" and not self.cfg.get("features", {}).get("location_tools", True):
            return False
        why = self.blocked(who, req)
        if why:
            self.radio(who, f"Negative - {why}.")
            self.log("hq", f"shortcut refused {req.kind} for {who}: {why}")
            return True
        ok, out, key = self.execute(who, req)
        if not ok:
            self.log("warn", f"shortcut {req.kind} for {who} failed once: {str(out)[:160]} - retrying")
            ok, out, key = self.execute(who, req)
        if not ok:
            self.radio(who, "Negative - I couldn't get that to you. Stand by, passing it up the chain.")
            director = self.ctx.get("director")
            if director is not None:
                director.push_internal(f"EVENT: {who} asked HQ for '{text[:80]}' ({req.kind}); the quick path failed twice "
                                       f"({str(out)[:160]}). Decide: another way, or tell_comms why not.")
            return True
        self.note(who, req.kind, key=key, count=req.args.get("count", 0) if req.kind == "soldiers" else 0)
        what = req.args.get("model") or {"helicopter": "a helicopter", "boat": "a boat"}.get(req.args.get("kind"), "a car")
        moved = re.sub(r"^MOVED\s+", "", str(req.args.get("result", "")))
        moved = re.sub(r"\s*\(V\d+\)\s*to\s*\[[^\]]*\]\s*-\s*", " is ", moved).replace(" (fallback spot)", "")
        line = self.OK_LINE[req.kind].format(moved=moved or "done", what=what[:1].upper() + what[1:], kind=req.args.get("kind", "ammo").capitalize(),
                                             dest=req.args.get("dest", "base"), count=req.args.get("count", 1),
                                             role=req.args.get("role", "rifleman"), s="s" if req.args.get("count", 1) > 1 else "")
        self.radio(who, "Copy, " + line)     # transport / medic / engineers then report real progress themselves
        mem = self.ctx.get("memory")
        if mem is not None:
            mem.beat("shortcut", f"{who}: {req.kind} {req.args} -> {str(out)[:100]}")
        self.log("hq", f"shortcut {req.kind} for {who} ($0): {str(out)[:140]}")
        return True
