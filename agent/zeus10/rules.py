"""V010 action rulebook: the SAME *action* in the SAME situation always gets the SAME answer.

    *action*  ->  classify (rulebook words; else the model ONCE, then saved)  ->  facts from the game
              ->  decide (pure code, below)  ->  fixed reply + timed effect in the game

The model never decides whether an action works. It is only asked which TYPE an unknown action is, and that answer
is stored in learned_actions.json, so the next time the same words get the same type without a model call.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "actions.json"
LEARNED_PATH = ROOT / "learned_actions.json"
ROLE_NAME = {"Engineer": "engineer", "Medic": "medic", "ExplosiveSpecialist": "explosives specialist", "UAVHacker": "UAV operator"}
ITEM_NAME = {"ToolKit": "toolkit", "Medikit": "medikit", "FirstAidKit": "first aid kit", "MineDetector": "mine detector"}
# checked first to last: specific actions before general ones ("put the mortar on the truck" is attach, not place)
PRIORITY = ["impossible", "defuse_explosive", "plant_explosive", "hack_device", "treat_wounded", "repair_vehicle", "refuel_vehicle",
            "rearm_vehicle", "flip_vehicle", "push_vehicle", "detach_load", "attach_load", "fortify", "place_object"]
NOT_RULES = {"other"}             # social / search / trolling actions stay with the game master


def phrase_rx(phrase: str) -> str:
    """'set up' also matches 'sets up', 'setting up'; 'repair' matches 'repairs', 'repairing', 'repaired'."""
    toks = phrase.lower().split()
    parts = []
    for i, tk in enumerate(toks):
        e = re.escape(tk)
        parts.append(e + (r"(?:s|es|ed|d|ing|ting|ping)?" if tk[-1:].isalpha() and len(tk) > 2 else ""))
    return r"(?<![\w])" + r"\s+".join(parts) + r"(?![\w])"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s'.-]", " ", str(text).lower())).strip()


def _a(name: str) -> str:
    return ("an " if name[:1] in "aeiou" else "a ") + name


@dataclass
class Ruling:
    type: str
    verdict: str                      # done | timed | refused | engine | other
    code: str = ""                    # why refused: need_people need_role need_item need_source no_target impossible ...
    seconds: int = 0
    effect: str = ""
    target: dict | None = None
    obj: str | None = None
    cls: str | None = None
    chance: float | None = None
    heal_to: float = 0.0
    helpers: list = field(default_factory=list)
    missing: str = ""
    hint: str = ""

    def key(self) -> tuple:
        """What must be identical for the same situation (used by the tests)."""
        return (self.type, self.verdict, self.code, self.seconds, self.effect, (self.target or {}).get("key"), self.obj,
                None if self.chance is None else round(self.chance, 2))


class Rulebook:
    def __init__(self, path: Path = RULES_PATH, learned_path: Path = LEARNED_PATH):
        self.path, self.learned_path = Path(path), Path(learned_path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.types = data["types"]
        self.objects = {k: v for k, v in data.get("objects", {}).items() if not k.startswith("_")}
        self._lock = threading.Lock()
        try:
            self.learned = json.loads(self.learned_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.learned = {}

    # ------------------------------------------------------------ classify
    def find_object(self, text: str) -> str | None:
        t = " " + norm(text) + " "
        best, best_len = None, 0
        for k, o in self.objects.items():
            for w in o.get("words", []):
                if re.search(phrase_rx(w), t) and len(w) > best_len:
                    best, best_len = k, len(w)
        return best

    def classify(self, text: str) -> tuple[str | None, str | None, str]:
        """-> (type or None, object key or None, source: words|learned|none)."""
        t = norm(text)
        with self._lock:
            hit = self.learned.get(t)
        if hit:
            return hit.get("type"), hit.get("object") or self.find_object(t), "learned"
        padded = " " + t + " "
        for ty in PRIORITY:
            for w in self.types.get(ty, {}).get("words", []):
                if re.search(phrase_rx(w), padded):
                    return ty, self.find_object(t), "words"
        return None, self.find_object(t), "none"

    def learn(self, text: str, ty: str, obj: str | None = None):
        """Store the model's answer for these words, so the next time is identical and free."""
        if ty not in self.types and ty not in NOT_RULES:
            return
        with self._lock:
            self.learned[norm(text)] = {"type": ty, "object": obj}
            try:
                self.learned_path.write_text(json.dumps(self.learned, indent=1, sort_keys=True), encoding="utf-8")
            except OSError:
                pass

    def type_menu(self) -> str:
        return ", ".join(PRIORITY) + ", other (talking, searching, social, jokes - not a physical task)"

    # ------------------------------------------------------------ decide
    @staticmethod
    def _people(f):
        return [p for p in f.get("players", []) if p.get("dist", 99) <= 10]

    @staticmethod
    def _has_role(people, roles):
        return [p for p in people if any(p.get(r) for r in roles)]

    @staticmethod
    def _has_item(people, items):
        return [p for p in people if any(p.get(i) for i in items)]

    @staticmethod
    def _vehicle_near(f, metres, kinds=None, exclude=None):
        vs = [v for v in f.get("vehicles", []) if v.get("dist", 999) <= metres and v.get("key") != exclude
              and v.get("kind") != "static" and (not kinds or v.get("kind") in kinds)]
        return sorted(vs, key=lambda v: v.get("dist", 999))

    def _meets(self, cond: dict, f: dict, exclude=None) -> tuple[bool, str]:
        people = self._people(f)
        if "people" in cond and len(people) < cond["people"]:
            n = cond["people"] - len(people)
            return False, f"{n} more player{'s' if n > 1 else ''} within 10 m"
        if "vehicle_m" in cond and not self._vehicle_near(f, cond["vehicle_m"], cond.get("vehicle_kind"), exclude):
            kinds = " or ".join(cond.get("vehicle_kind") or ["vehicle"])
            return False, f"{_a(kinds)} within {cond['vehicle_m']} m"
        if "role" in cond and not self._has_role(people, cond["role"]):
            return False, " or ".join(_a(ROLE_NAME.get(r, r)) for r in cond["role"])
        if "item" in cond and not self._has_item(people, cond["item"]):
            return False, " or ".join(_a(ITEM_NAME.get(i, i)) for i in cond["item"])
        return True, ""

    def _any_of(self, alts: list, f: dict, exclude=None) -> tuple[bool, str]:
        missing = []
        for c in alts:
            ok, why = self._meets(c, f, exclude)
            if ok:
                return True, ""
            missing.append(why)
        return False, ", or ".join(missing)

    def _target(self, kind: str, f: dict, rng: float, obj_key: str | None = None):
        if kind == "vehicle":
            vs = [v for v in f.get("vehicles", []) if v.get("dist", 999) <= rng and v.get("kind") != "static"]
            return sorted(vs, key=lambda v: (not v.get("mine"), v.get("dist", 999)))[0] if vs else None
        if kind == "wounded":
            ws = [w for w in f.get("wounded", []) if w.get("dist", 99) <= rng]
            return sorted(ws, key=lambda w: (-w.get("damage", 0), w.get("dist", 99)))[0] if ws else None
        if kind in ("mine", "terminal"):
            os_ = [o for o in f.get("objects", []) if o.get("kind") == kind and o.get("dist", 99) <= rng]
            return sorted(os_, key=lambda o: o.get("dist", 99))[0] if os_ else None
        if kind == "object_or_vehicle":
            cands = [o for o in f.get("objects", []) if o.get("kind") in ("object", "crate") and o.get("dist", 99) <= rng] + \
                    [v for v in f.get("vehicles", []) if v.get("dist", 999) <= rng and not v.get("mine")]
            return sorted(cands, key=lambda o: o.get("dist", 99))[0] if cands else None
        return None

    def _helpers(self, f):
        return [p["name"] for p in self._people(f) if not p.get("self")]

    def decide(self, ty: str, obj: str | None, f: dict) -> Ruling:
        """Pure code. f = AIZ10_fnc_actionCheck facts."""
        if ty in NOT_RULES or ty is None:
            return Ruling(ty or "other", "other")
        r = self.types.get(ty)
        if r is None:
            return Ruling(ty, "other")
        eff = r.get("effect", "")
        if ty == "impossible":
            return Ruling(ty, "refused", "impossible", effect="none")
        if r.get("target") == "engine":
            return Ruling(ty, "engine", effect=eff, obj=obj)
        if f.get("inVehicle") and ty not in ("treat_wounded",):
            return Ruling(ty, "refused", "in_vehicle", effect=eff, missing="get out of the vehicle first")
        people = self._people(f)
        target = None
        if r.get("target") not in (None, "none"):
            target = self._target(r["target"], f, r.get("target_range", 10), obj)
            if target is None:
                return Ruling(ty, "refused", "no_target", effect=eff, missing={
                    "vehicle": f"a vehicle within {r.get('target_range', 10)} m", "wounded": "someone wounded next to you",
                    "mine": "a mine or IED within 8 m", "terminal": "a laptop or terminal next to you",
                    "object_or_vehicle": "something to blow up within 8 m"}.get(r["target"], "a target"))
            need = r.get("target_need")
            if need == "damaged" and target.get("damage", 0) < 0.05 and target.get("canMove", True):
                return Ruling(ty, "refused", "not_needed", effect=eff, target=target, missing=f"{target.get('name')} is not damaged")
            if need == "low_fuel" and target.get("fuel", 0) > 0.95:
                return Ruling(ty, "refused", "not_needed", effect=eff, target=target, missing=f"{target.get('name')} is already full")
            if need == "flipped" and target.get("upright", 1) > 0.7:
                return Ruling(ty, "refused", "not_needed", effect=eff, target=target, missing=f"{target.get('name')} is on its wheels")
        seconds = int(r.get("seconds", 0))
        chance = None
        heal_to = 0.0
        cls = None
        # --- size / mass dependent requirements
        if ty == "place_object":
            if not obj:
                return Ruling(ty, "refused", "unknown_object", effect=eff,
                              missing="something from the list: " + ", ".join(sorted(self.objects)))
            o = self.objects[obj]
            size = o.get("size", "small")
            if size == "impossible":
                return Ruling(ty, "refused", "impossible", effect=eff, obj=obj)
            side = {"WEST": "west", "EAST": "east", "GUER": "guer"}.get(str(f.get("side", "WEST")).upper(), "west")
            cls = o["class"].get(side) or o["class"].get("any") or next(iter(o["class"].values()))
            req = r["by_size"][size]
            ok, why = self._any_of(req["any_of"], f)
            if ok and req.get("role"):
                ok, why = self._meets({"role": req["role"]}, f)
            if not ok:
                return Ruling(ty, "refused", "need_people" if "player" in why else "need_role" if any(
                    ROLE_NAME[x] in why for x in ROLE_NAME) else "need_equipment", effect=eff, obj=obj, missing=why, hint=self._who_has(f, req.get("role")))
            seconds = int(req.get("seconds", 0))
        elif "by_mass" in r:
            mass = (target or {}).get("mass", 0)
            band = next(b for b in r["by_mass"] if mass <= b["max_kg"])
            ok, why = self._any_of(band["any_of"], f, exclude=(target or {}).get("key"))
            if not ok:
                return Ruling(ty, "refused", "need_people" if "player" in why else "need_equipment", effect=eff, target=target,
                              missing=why)
            seconds = int(band["seconds"])
        elif ty == "treat_wounded":
            level = None
            for lv in r["levels"]:
                ok, why = self._meets({k: lv[k] for k in ("role", "item") if k in lv}, f)
                if ok:
                    level = lv
                    break
            if level is None:
                return Ruling(ty, "refused", "need_item", effect=eff, target=target, missing="a first aid kit or a medikit")
            seconds, heal_to = int(level["seconds"]), float(level.get("heal_to", 0))
            if f.get("underFire") and level.get("risky_under_fire"):
                chance = float(level["risky_under_fire"])
        else:
            for k in ("role", "item"):
                if k in r:
                    ok, why = self._meets({k: r[k]}, f)
                    if not ok:
                        code = "need_role" if k == "role" else "need_item"
                        return Ruling(ty, "refused", code, effect=eff, target=target, missing=why,
                                      hint=self._who_has(f, r[k]) if k == "role" else "")
            if "any_of" in r:
                ok, why = self._any_of(r["any_of"], f)
                if not ok:
                    return Ruling(ty, "refused", "need_people" if "player" in why else "need_role", effect=eff, target=target, missing=why)
            if r.get("source"):
                srcs = [x for x in f.get("vehicles", []) + f.get("objects", [])
                        if x.get("dist", 999) <= r.get("source_m", 20) and any(x.get(s) for s in r["source"])
                        and x.get("key") != (target or {}).get("key")]
                if not srcs:
                    what = {"fuelSource": "a fuel truck, fuel station or jerrycan", "ammoSource": "an ammo truck or ammo crate"}
                    return Ruling(ty, "refused", "need_source", effect=eff, target=target,
                                  missing=" or ".join(what.get(s, s) for s in r["source"]) + f" within {r.get('source_m', 20)} m")
            if r.get("need_explosives") and not any(p.get("explosives", 0) > 0 for p in people):
                return Ruling(ty, "refused", "need_item", effect=eff, target=target, missing="explosives (a demo charge or satchel)")
        fast = r.get("faster")
        if fast:
            if ("role" in fast and self._has_role(people, fast["role"])) or \
               ("vehicle_flag" in fast and any(v.get(fast["vehicle_flag"]) for v in f.get("vehicles", []) if v.get("dist", 999) <= 30)):
                seconds = min(seconds, int(fast["seconds"]))
        if r.get("risky"):
            rk = r["risky"]
            c = float(rk.get("base", 0.75))
            for role, bonus in (rk.get("role_bonus") or {}).items():
                if self._has_role(people, [role]):
                    c += bonus
                    break
            if f.get("underFire"):
                c += float(rk.get("under_fire", 0))
            chance = max(float(rk.get("min", 0.05)), min(float(rk.get("max", 0.98)), c))
        verdict = "done" if seconds <= 0 and chance is None else "timed"
        return Ruling(ty, verdict, effect=eff, seconds=seconds, target=target, obj=obj, cls=cls, chance=chance, heal_to=heal_to,
                      helpers=self._helpers(f))

    def _who_has(self, f, roles):
        if not roles:
            return ""
        for p in sorted(f.get("players", []), key=lambda p: p.get("dist", 99)):
            if not p.get("self") and any(p.get(r) for r in roles):
                role = next(ROLE_NAME.get(r, r) for r in roles if p.get(r))
                return f"{p['name']} is {_a(role)}, {p.get('dist', '?')} m away."
        return ""

    # ------------------------------------------------------------ reply (fixed shapes)
    def reply(self, ru: Ruling, who: str) -> str:
        first = who.split()[0] if who else "You"
        tname = (ru.target or {}).get("name", "it")
        oname = (ru.obj or "it").replace("_", " ")
        if ru.verdict == "done":
            return f"Done. {first} sets up the {oname}."
        if ru.verdict == "timed":
            what = {"place": f"setting up the {oname}", "fortify": "building a sandbag position", "repair": f"repairing the {tname}",
                    "refuel": f"refuelling the {tname}", "rearm": f"rearming the {tname}", "flip": f"flipping the {tname}",
                    "push": f"pushing the {tname}", "heal": f"treating {tname}", "plant": f"setting a charge on the {tname}",
                    "defuse": f"defusing the {tname}", "hack": f"hacking the {tname}"}.get(ru.effect, "working on it")
            crew = f" with {', '.join(ru.helpers[:3])}" if ru.helpers and ru.effect in ("place", "flip", "push") else ""
            odds = f" Risky: {round(ru.chance * 100)}% chance." if ru.chance is not None else ""
            return f"{first} starts {what}{crew}. Stay within 5 m for {ru.seconds} s.{odds}"
        if ru.verdict == "refused":
            if ru.code == "impossible":
                return f"Not happening, {first}. That's beyond what people can do here."
            if ru.code == "in_vehicle":
                return f"{first}, get out of the vehicle first."
            if ru.code == "not_needed":
                return f"No need - {ru.missing}."
            if ru.code == "unknown_object":
                return f"Place what exactly? You can set up {ru.missing.split(': ', 1)[-1]}."
            lead = {"need_people": "Too heavy for that. You need", "need_equipment": "Not like this. You need",
                    "need_role": "That needs", "need_item": "You need", "need_source": "You need", "no_target": "There's no target: you need"
                    }.get(ru.code, "You need")
            if ru.code == "need_people" and "vehicle" not in ru.missing:
                lead = "Too heavy alone. You need"
            return f"{lead} {ru.missing}." + (f" {ru.hint}" if ru.hint else "")
        return ""

    def sqf_args(self, ru: Ruling) -> list:
        """extra parameters for AIZ10_fnc_actionDo / timedAction"""
        if ru.effect == "place":
            return [ru.cls or "", 0]
        if ru.effect == "heal":
            return [ru.heal_to]
        return []
