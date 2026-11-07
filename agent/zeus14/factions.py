"""V014 FACTIONS: "use RHS assets - RHS enemies, RHS friendlies" (V013 failed: change_arsenal found no target).

The mission lists every loaded faction with enough soldiers (vanilla, RHS AFRF / USAF / GREF / SAF, 3CB, Project
OPFOR, Drongo's...). set_faction(side, words) picks the best match ("rhs russian", "us army", "insurgents", or an
exact class like rhs_faction_msv) and the mission sorts that faction's soldiers into roles (squad leader, team leader,
autorifleman, grenadier, AT, AA, medic, marksman, crew...) and vehicles (car, truck, APC, tank, helicopter, statics).
From then on that side's squads, fireteams, sentries, set guards, gunners and %CAR / %TRUCK tokens use it."""
from __future__ import annotations

import re

HINTS = {
    "rhs": {"east": ["rhs_faction_msv", "rhs_faction_vdv", "rhs_faction_vmf", "rhs_faction_tv"],
            "west": ["rhs_faction_usarmy_d", "rhs_faction_usarmy_wd", "rhs_faction_usmc_d", "rhs_faction_usmc_wd"],
            "independent": ["rhsgref_faction_chdkz_g", "rhsgref_faction_nationalist", "rhsgref_faction_cdf_ground", "rhssaf_faction_army"]},
    "russian": {"east": ["rhs_faction_msv", "rhs_faction_vdv"]},
    "american": {"west": ["rhs_faction_usarmy_d", "rhs_faction_usmc_d", "BLU_F"]},
    "us army": {"west": ["rhs_faction_usarmy_d", "rhs_faction_usarmy_wd"]},
    "marines": {"west": ["rhs_faction_usmc_d", "rhs_faction_usmc_wd"]},
    "insurgent": {"east": ["rhsgref_faction_chdkz", "OPF_G_F"], "independent": ["rhsgref_faction_chdkz_g", "IND_G_F"]},
    "militia": {"independent": ["rhsgref_faction_nationalist", "IND_G_F"]},
    "vanilla": {"east": ["OPF_F"], "west": ["BLU_F"], "independent": ["IND_F"]},
    "default": {"east": ["OPF_F"], "west": ["BLU_F"], "independent": ["IND_F"]},
    "csat": {"east": ["OPF_F"]}, "nato": {"west": ["BLU_F"]}, "aaf": {"independent": ["IND_F"]},
}


class Factions:
    def __init__(self, ctx, log=None):
        self.ctx, self.log = ctx, log or (lambda *a: None)
        self.list_cache: list = []
        self.applied: dict = {}

    def available(self) -> list:
        if not self.list_cache:
            r = self.ctx["tools"]._q("call AIZ14_fnc_factions", spawn=True, timeout=30)
            self.list_cache = r if isinstance(r, list) else []
        return self.list_cache

    def match(self, side: str, words: str):
        side = str(side).lower()
        w = str(words).strip()
        facs = [f for f in self.available() if f[0] == side]
        if not facs:
            return None
        exact = [f for f in facs if f[1].lower() == w.lower()]
        if exact:
            return exact[0]
        low = w.lower()
        for k, by in sorted(HINTS.items(), key=lambda kv: -len(kv[0])):
            if k in low:
                for cls in by.get(side, []):
                    hit = [f for f in facs if f[1].lower() == cls.lower()]
                    if hit:
                        return hit[0]
        toks = [t for t in re.findall(r"[a-z0-9]{3,}", low) if t not in ("the", "and", "use", "faction", "enemies", "friendlies", "assets")]
        scored = []
        for f in facs:
            name = (f[1] + " " + f[2]).lower()
            s = sum(3 for t in toks if t in name)
            if s:
                scored.append((s, f[3], f))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return scored[0][2] if scored else None

    def apply(self, side: str, words: str) -> str:
        f = self.match(side, words)
        if f is None:
            names = ", ".join(f"{x[2]} ({x[1]})" for x in self.available() if x[0] == str(side).lower())[:400]
            return f"NOT_FOUND: no loaded {side} faction matches {words!r}. Available: {names or 'none'}"
        r = self.ctx["tools"]._q(f'["{f[0]}", "{f[1]}"] call AIZ14_fnc_factionApply', spawn=True, timeout=30)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {f[1]}: {r}"
        self.applied[f[0]] = f[1]
        roles = ", ".join(f"{k} {v}" for k, v in (r.get("roles") or {}).items())
        veh = ", ".join(f"{k} {v}" for k, v in (r.get("vehicles") or {}).items())
        self.log("game", f"faction: {f[0]} now uses {f[2]} ({f[1]})")
        return f"{side} now uses {f[2]} ({f[1]}): soldiers by role - {roles}; vehicles - {veh or 'none'}. New squads, sets and gunners use them."
