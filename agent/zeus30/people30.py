"""V030 PEOPLE WHO CONFUSE (owner: "some civilians could lead the players into traps, based on the scenario").

* THE FALSE GUIDE: an operation may have one local who works for the enemy. The story can make one (character role
  "false_guide"); otherwise one is added with `false_guide_chance`. He stands in the town of the hunt (or of the people
  lead), friendly and a bit too eager. If the players let him show the way, he leads them to a real spot 350-900 m
  from where the target is - where a group lies in ambush (built only then, out of sight). Near it he runs.
  Fair warning is in the world: the real informant distrusts him ("he talks to the militia"), and he is nervous.
* UNRELIABLE LOCALS: about `unreliable_locals` (30 %) of the ordinary locals (not the story's people) guess, mix up
  directions and exaggerate numbers - honestly, not as a trap. They never invent buildings that don't exist.
"""
from __future__ import annotations

import hashlib
import math
import random

from zeus5.runtime import cprint

STORY_ROLES = ("informant", "witness", "hostage", "officer", "commander", "false_guide", "traitor", "hvt", "target")
GUIDE_PERSONA = ("a friendly, talkative local who is a little too eager to help soldiers, laughs nervously, checks his phone, "
                 "avoids saying how he knows things")


def _h(s, mod=100) -> int:
    return int(hashlib.md5(str(s).encode()).hexdigest()[:8], 16) % mod


# ====================================================================== planning
def plan_guide(ctx, plan: dict, prem: dict, env, c30: dict, players: list) -> str:
    from zeus28 import layout28  # noqa: PLC0415
    from zeus29 import fixes29  # noqa: PLC0415
    chars = [c for c in prem.get("characters") or [] if isinstance(c, dict)]
    g = next((c for c in chars if str(c.get("role")) in ("false_guide", "traitor")), None)
    if g is None and random.random() >= float(c30.get("false_guide_chance", 0.5)):
        return ""
    r = layout28.roles(prem)
    final = r["final"]
    sites = plan.get("sites") or {}
    talk = next((k for k, v in sites.items() if v.get("kind") == "talk"), None)
    town = (sites.get(final["id"]) or {}).get("town") if final is not None and final["id"] in sites else ""
    town = town or (sites.get(talk) or {}).get("town") or ""
    tpos = env.town_pos(town) if town else None
    if not tpos:
        return ""
    secret = [c["pos"] for c in (plan.get("shell") or {}).get("cands") or []] or \
             ([sites[final["id"]]["pos"]] if final is not None and final["id"] in sites else [])
    taken = [v["pos"] for v in sites.values()] + secret
    spot = next((s for s in (env.sites(tpos, "market", n=10, max_m=400) or []) + (env.sites(tpos, "building", n=20, max_m=400) or [])
                 if all(math.dist(s["pos"][:2], q[:2]) >= 120 for q in taken)), None)
    trap = next((s for s in (env.sites(tpos, "building", n=30, min_m=350, max_m=1100) or []) +
                 (env.sites(tpos, "ambush", n=10, min_m=350, max_m=1100) or [])
                 if all(math.dist(s["pos"][:2], q[:2]) >= 400 for q in secret) and math.dist(s["pos"][:2], tpos[:2]) >= 300), None)
    if spot is None or trap is None:
        return "false guide: no spot for him or no place for the trap - left out"
    others = players + [c.get("name") for c in chars if c is not g]
    name = g["name"] if g else fixes29.safe_name(random.choice(fixes29.FIRST) + " " + random.choice(fixes29.LAST), others)
    who = next((c.get("name") for c in chars if c.get("role") == "hostage"), "") or "the one the soldiers look for"
    b = plan.get("budget") or {}
    plan["phases"][0]["elements"].append({
        "type": "civilians", "pos": [round(spot["pos"][0]), round(spot["pos"][1])], "count": 2, "informant_name": name,
        "informant_persona": (g or {}).get("where_hint") and f"{g['where_hint']}; {GUIDE_PERSONA}" or GUIDE_PERSONA,
        "informant_knowledge": (f"SECRET (never admit it): you work for the enemy. If soldiers ask about {who} or where to go, "
                                f"say you know the place and offer to show them the way (walk ahead, puppet lead). Be warm and "
                                f"helpful, a little nervous. You don't know the real place."),
        "_stay": True, "_v030_guide": True})
    plan["trap"] = {"name": name, "town": town, "pos": [round(spot["pos"][0]), round(spot["pos"][1])],
                    "trap": [round(trap["pos"][0]), round(trap["pos"][1])], "comp": "fireteam" if int(b.get("players") or 1) >= 2 else "sentries"}
    for ph in plan.get("phases") or []:                    # the real informant distrusts him: fair warning in the world
        for e in ph.get("elements") or []:
            if e.get("type") == "civilians" and e.get("informant_name") and not e.get("_v030_guide") and isinstance(e.get("informant_knowledge"), str):
                e["informant_knowledge"] += f" You don't trust {name} in {town} - he is too friendly with the men behind this."
    return f"false guide: {name} in {town}, the trap {int(math.dist(trap['pos'][:2], secret[0][:2])) if secret else '?'} m from the real place"


# ====================================================================== play
class Guide:
    def __init__(self, ctx, cfg, ctl, v30):
        self.ctx, self.ctl, self.v30 = ctx, ctl, v30

    def info(self):
        cur = self.ctl.store.current_op()
        t = ((cur or {}).get("plan") or {}).get("trap")
        if not t:
            return None, None
        st = dict(((cur or {}).get("contract") or {}).get("v030_trap") or {})
        if not st.get("key"):
            from zeus28.ops28 import character_key  # noqa: PLC0415
            k = character_key(self.ctx, t["name"])
            if k:
                st["key"] = k
        self.v30["trap"] = {"key": st.get("key"), **t}
        return cur, dict(t, **st)

    def save(self, cur, st):
        c = dict(cur.get("contract") or {})
        c["v030_trap"] = {k: v for k, v in st.items() if k in ("key", "sprung", "fled", "built")}
        self.ctl.store.update_op(cur["id"], contract=c)

    def on_tool(self, name, args) -> dict:
        """The guide's lead / directions go to the trap; the ambush is built the first time he leads."""
        cur, t = self.info()
        if not t or not t.get("key") or str(args.get("npc") or args.get("from") or "") != t["key"]:
            return args
        a = dict(args)
        if name == "puppet" and a.get("state") in ("lead", "goto"):
            a["to"] = list(t["trap"])
            if not t.get("built"):
                self._build(cur, t)
        elif name == "directions":
            a["to"] = list(t["trap"])
        return a

    def _build(self, cur, t):
        tools = self.ctx["tools"]
        out = str(tools.run("place_units", {"side": "east", "composition": t.get("comp") or "fireteam", "location": list(t["trap"]),
                                            "posture": "hold", "description": f"men waiting where {t['name']} leads the soldiers (a trap)",
                                            "reason": "V030 false guide"}, "controller18"))
        import re  # noqa: PLC0415
        m = re.search(r"\b(P\d+)\b", out)
        if m:
            tools.run("group_play", {"group": m.group(1), "play": "ambush", "trigger_m": 70, "reason": "V030: the false guide's trap"},
                      "controller18")
        t["built"] = True
        self.save(cur, t)
        cprint("op", f"V030 false guide: {t['name']} leads the players to {t['trap']} - an ambush waits there ({out[:80]})")

    def tick(self):
        cur, t = self.info()
        if not t or not t.get("built") or t.get("fled") or not t.get("key"):
            return
        st = self.ctx.get("state")
        pls = [p for p in (st.players() if st is not None else []) if p.get("pos")]
        if any(math.dist(p["pos"][:2], t["trap"]) <= 130 for p in pls):
            self.ctx["tools"].run("civ_react", {"npc": t["key"], "reaction": "flee"}, "controller18")
            t["fled"] = True
            self.save(cur, t)
            cprint("op", f"V030 false guide: {t['name']} runs - the trap springs")


def install_guide(ctx, cfg, ctl, v30):
    g = Guide(ctx, cfg, ctl, v30)
    v30["guide"] = g
    tools = ctx["tools"]
    if not getattr(tools, "_v030_guide", False):
        inner = tools.run

        def run(name, args, agent_name="director"):
            if name in ("puppet", "directions") and isinstance(args, dict):
                try:
                    args = g.on_tool(name, args)
                except Exception as e:                     # noqa: BLE001
                    cprint("warn", f"V030 guide: {e}")
            return inner(name, args, agent_name)

        tools.run, tools._v030_guide = run, True
    orig = ctl._step_active

    def step_active(op):
        try:
            g.tick()
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 guide tick: {e}")
        return orig(op)

    ctl._step_active = step_active
    return g


# ====================================================================== unreliable locals
UNRELIABLE = ("\nYOU ARE NOT A RELIABLE WITNESS (keep it natural): you guess and say it with confidence, you mix up left and "
              "right and which side of town, you round numbers up ('lots of them'), you repeat rumours as facts. Never invent a "
              "building or a place that isn't there - just be vague or wrong about where and how many.")


class NpcSys(str):
    """ROLE_SYS['npc'] that adds the unreliable-witness rule for some ordinary locals (decided by their key)."""
    share = 0.3
    ctx: dict = {}

    def format(self, *a, **kw):
        s = str.format(str(self), *a, **kw)
        name = str(kw.get("npc_name") or "")
        persona = str(kw.get("npc_persona") or "").lower()
        import re  # noqa: PLC0415
        m = re.search(r"npc key ([A-Z]+\d+)", name)
        if not m or any(r in persona for r in STORY_ROLES) or "secret" in str(kw.get("npc_knowledge") or "").lower():
            return s
        if is_story(self.ctx, m.group(1)):
            return s
        if _h(m.group(1)) < int(self.share * 100):
            s += UNRELIABLE
        return s


def is_story(ctx, key) -> bool:
    reg = ctx.get("registry")
    try:
        with reg._lock:
            r = reg.con.execute("SELECT role FROM characters WHERE key=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
        return bool(r and str(r[0] or "").lower() in STORY_ROLES)
    except Exception:                                      # noqa: BLE001
        return False


def install_locals(ctx, cfg):
    import zeus_v020 as z  # noqa: PLC0415
    share = float((cfg.get("v030") or {}).get("unreliable_locals", 0.3))
    cur = z.ROLE_SYS["npc"]
    if isinstance(cur, NpcSys) or share <= 0:
        return
    s = NpcSys(cur)
    NpcSys.share, NpcSys.ctx = share, ctx
    z.ROLE_SYS["npc"] = s
