"""V029 FIXES from the V028 playtest (2026-11-29, "The Beer I Owe") - each one tested in tests/test_v029.py.

1. The director brain crashed on every turn (KeyError: 'deployed'): V028 plans reach the PhaseRunner without the
   `deployed` / `trigger` keys that PhaseRunner.load() of the old designer added. Plans are normalised when loaded and
   whenever the runner is read; a plan run by the operation controller is summarised from the controller.
2. NPCs never get a player's name (the informant was called "Mahdi", the player).
3. No automatic decoration around operation sites (observation post, supply dump and 2 extra enemies at each lead).
4. Voice cutting: a tiny first sentence ("Listen up.") no longer eats the facts; a line the model wrote as `voice` is
   spoken whole (up to `whole_words`); briefing lines are never cut.
5. NPC hearing: when the game can't find the NPC object, his last known position is used; a player who just spoke to
   him always hears the answer.
6. NPC honesty: an NPC may not claim an action he has no way to do ("I've got it" - the weapon he can't pick up).
7. Local words ("Endaxi", "Panagia mou") are stripped from the lines of anyone who is not a local.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import time
from pathlib import Path

from zeus5.runtime import cprint

# ====================================================================== 1. the director crash
def normalise_plan(plan):
    """Every phase gets the keys the old PhaseRunner code reads (name, trigger, elements, deployed)."""
    if not isinstance(plan, dict):
        return plan
    for i, ph in enumerate(plan.get("phases") or []):
        if isinstance(ph, dict):
            ph.setdefault("name", f"phase {i + 1}")
            ph.setdefault("trigger", "start")
            ph.setdefault("elements", [])
            ph.setdefault("deployed", False)
    return plan


def controlled_summary(ctx, plan) -> str:
    """A plan the operation controller runs: its phases with what is really built (from the controller's store)."""
    ctl = ctx.get("controller")
    built: dict = {}
    try:
        cur = ctl.store.current_op() if ctl is not None else None
        for e in (ctl.store.elements(cur["id"]) if cur else []):
            ph = str(e["spec"].get("_phase") or "")
            b = built.setdefault(ph, [0, 0])
            b[1] += 1
            if e["build"] in ("built", "skip"):
                b[0] += 1
    except Exception:                                      # noqa: BLE001
        built = {}
    parts = []
    for ph in plan.get("phases") or []:
        n = built.get(ph.get("name") or "")
        state = (f"built {n[0]}/{n[1]}" if n and n[0] < n[1] else "BUILT") if n else "waiting"
        parts.append(f"{ph.get('name')} [{ph.get('trigger')}] {state}")
    return f"MISSION PLAN '{plan.get('name')}' (run by the operation controller - don't deploy it yourself): " + " | ".join(parts)


def install_runner(ctx):
    runner = ctx.get("phases")
    if runner is None or getattr(runner, "_v029", False):
        return
    orig_load = runner.load

    def load(plan):
        return orig_load(normalise_plan(plan))

    orig_summary = getattr(runner, "summary", None)

    def summary():
        plan = getattr(runner, "plan", None)
        normalise_plan(plan)
        try:
            if isinstance(plan, dict) and (plan.get("_v028") or getattr(runner, "controlled", False)):
                return controlled_summary(ctx, plan)
            return orig_summary() if orig_summary else ""
        except Exception as e:                             # noqa: BLE001 - never again a dead brain over a summary
            return f"MISSION PLAN: (no summary: {type(e).__name__})"

    orig_due = getattr(runner, "due", None)

    def due(now=None):
        if getattr(runner, "controlled", False):
            return []                                      # the operation controller builds its own phases
        normalise_plan(getattr(runner, "plan", None))
        return orig_due(now) if orig_due else []

    runner.load, runner.summary, runner.due = load, summary, due
    runner._v029 = True


# ====================================================================== 2. no player names for NPCs
FIRST = ["Kostas", "Nikos", "Giorgos", "Yannis", "Dimitris", "Stavros", "Petros", "Vasilis", "Christos", "Andreas", "Spyros",
         "Manolis", "Thanasis", "Lefteris", "Michalis", "Panos", "Sotiris", "Takis", "Elias", "Markos"]
LAST = ["Vlachos", "Papadakis", "Karras", "Doukas", "Ioannou", "Nikolaidis", "Georgiou", "Antoniou", "Pappas", "Kyriakou",
        "Stathopoulos", "Manolakis", "Zervas", "Raptis", "Galanis"]
RANKS = {"corporal", "sergeant", "private", "lieutenant", "captain", "major", "colonel", "general", "doctor", "dr", "mr", "mrs"}


def _tokens(name) -> set:
    return {w for w in re.findall(r"[a-zà-ÿ]{3,}", str(name or "").lower()) if w not in RANKS}


def clashes(name, players) -> bool:
    mine = _tokens(name)
    for p in players or []:
        for t in _tokens(p):
            if t in mine or any(difflib.SequenceMatcher(None, t, m).ratio() >= 0.85 for m in mine):
                return True
    return False


def safe_name(name, players, taken=()) -> str:
    """A local name that is no player's (keeps a rank: 'Corporal Mahdi Marsh' -> 'Corporal Petros Marsh')."""
    words = str(name or "").split()
    rank = [w for w in words if w.lower().strip(".") in RANKS]
    rest = [w for w in words if w not in rank]
    bad = {t for p in players or [] for t in _tokens(p)}
    keep = [w for w in rest if not (_tokens(w) & bad) and not clashes(w, players)]
    seed = sum(map(ord, str(name)))
    for i in range(len(FIRST) * len(LAST)):
        first, last = FIRST[(seed + i) % len(FIRST)], LAST[(seed // 3 + i) % len(LAST)]
        if len(rest) <= 1:
            cand = " ".join(rank + [first])
        elif keep:
            cand = " ".join(rank + [first] + keep[-1:])
        else:
            cand = " ".join(rank + [first, last])
        if not clashes(cand, players) and cand.lower() not in {str(t).lower() for t in taken}:
            return cand
    return " ".join(rank + ["Kostas Vlachos"])


def player_names(ctx, cfg=None) -> list:
    out = []
    st = ctx.get("state")
    try:
        out += [p.get("name") for p in st.players() if p.get("name")]
    except Exception:                                      # noqa: BLE001
        pass
    root = Path(ctx.get("root") or Path(__file__).resolve().parents[1])
    try:
        for f in (root / "memory" / "players").glob("*.json"):
            out.append(f.stem)
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(d, dict) and d.get("name"):
                    out.append(str(d["name"]))
            except Exception:                              # noqa: BLE001
                pass
    except Exception:                                      # noqa: BLE001
        pass
    out += list((cfg or {}).get("admins") or [])
    out += list(((cfg or {}).get("v027") or {}).get("ts_names", {}).values())
    seen, res = set(), []
    for n in out:
        if n and str(n).lower() not in seen and str(n).lower() not in ("operator", "console"):
            seen.add(str(n).lower())
            res.append(str(n))
    return res


TEXT_KEYS = ("title", "premise", "player_goal")


def rename_in_premise(prem: dict, players: list) -> list:
    """Characters whose name matches a player get a local name, everywhere in the premise. -> [(old, new)]"""
    changes = []
    taken = [c.get("name") for c in prem.get("characters") or [] if isinstance(c, dict)]
    for c in prem.get("characters") or []:
        if isinstance(c, dict) and c.get("name") and clashes(c["name"], players):
            old = c["name"]
            new = safe_name(old, players, taken)
            c["name"] = new
            taken.append(new)
            changes.append((old, new))
    if not changes:
        return changes

    def fix(t):
        s = str(t)
        for old, new in changes:
            s = re.sub(re.escape(old), new, s, flags=re.I)
            o_first = [w for w in old.split() if w.lower().strip(".") not in RANKS]
            n_first = [w for w in new.split() if w.lower().strip(".") not in RANKS]
            if o_first and n_first:
                s = re.sub(r"\b" + re.escape(o_first[0]) + r"\b", n_first[0], s, flags=re.I)
        return s

    for k in TEXT_KEYS:
        if isinstance(prem.get(k), str):
            prem[k] = fix(prem[k])
    for o in prem.get("objectives") or []:
        if isinstance(o, dict):
            for k in ("intent", "clue"):
                if isinstance(o.get(k), str):
                    o[k] = fix(o[k])
    for c in prem.get("characters") or []:
        if isinstance(c, dict) and isinstance(c.get("where_hint"), str):
            c["where_hint"] = fix(c["where_hint"])
    if isinstance(prem.get("hq_knows"), list):
        prem["hq_knows"] = [fix(x) for x in prem["hq_knows"]]
    return changes


def install_names(ctx, cfg):
    from zeus18 import premise as P  # noqa: PLC0415
    orig = P.clean_premise
    if not getattr(orig, "_v029", False):
        def clean_premise(p, towns):
            out, probs = orig(p, towns)
            try:
                ch = rename_in_premise(out, player_names(ctx, cfg))
                for old, new in ch:
                    cprint("op", f"V029: the premise named an NPC '{old}' - that is a player's name; he is '{new}' now")
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V029 names: {e}")
            return out, probs

        clean_premise._v029 = True
        P.clean_premise = clean_premise
    reg = ctx.get("registry")
    if reg is not None and not getattr(reg, "_v029_names", False):
        orig_add = reg.add_character

        def add_character(key, name, *a, **k):
            pl = player_names(ctx, cfg)
            if name and clashes(name, pl):
                new = safe_name(name, pl)
                cprint("warn", f"V029: an NPC was to be called '{name}' (a player's name) - '{new}' instead")
                name = new
            return orig_add(key, name, *a, **k)

        reg.add_character, reg._v029_names = add_character, True


# ====================================================================== 3. no automatic decoration around operation sites
OP_AGENTS = ("controller18", "designer", "comms18")


def install_decor(ctx, cfg):
    c = cfg.get("v029") or {}
    if not c.get("no_op_decoration", True):
        return
    runner = ctx.get("phases")
    if runner is not None:
        runner.decorate = False
    dec = ctx.get("ambience")
    if dec is None or not hasattr(dec, "on_site") or getattr(dec, "_v029", False):
        return
    orig = dec.on_site

    def on_site(tool, args, out, agent=""):
        if agent in OP_AGENTS:
            return False                                   # operation sites are laid out by code, with one budget
        return orig(tool, args, out, agent)

    dec.on_site, dec._v029 = on_site, True


# ====================================================================== 4. voice cutting
def voice_line29(text, words=14) -> str:
    from zeus28 import voice28  # noqa: PLC0415
    t = re.sub(r"\s+", " ", re.sub(r"[*_#\[\]]", "", str(text or ""))).strip()
    if not t:
        return ""
    sents = re.split(r"(?<=[.!?])\s+", t)
    if len(sents) > 1 and len(sents[0].split()) <= 3:
        # "Listen up." / "Copy." / "Roger that." - a tiny opener is not the line: keep it, then the facts
        head = sents[0]
        rest = voice28.voice_line(" ".join(sents[1:]), max(8, words - len(head.split())))
        return f"{head} {rest}".strip()
    return voice28.voice_line(t, words)


def install_voice(ctx, cfg, link):
    from zeus27 import voice27  # noqa: PLC0415
    c = cfg.get("v029") or {}
    words = int((cfg.get("v027") or {}).get("voice_words", 14))
    whole = int(c.get("whole_words", 26))
    voice27.voice_cut = lambda text, w=words: voice_line29(text, w)
    if getattr(link, "_v029_pub", False):
        return

    def publish(kind, speaker, text, **extra):
        keep = bool(extra.pop("whole", False))
        t = re.sub(r"\s+", " ", str(text or "")).strip()
        line = t if keep and len(t.split()) <= whole else voice_line29(t, words if not keep else whole)
        if not line:
            return
        with link.cv:
            link.seq += 1
            full = str(extra.pop("full", "") or text)
            link.out.append(dict(extra, id=link.seq, t=time.time(), kind=kind, speaker=speaker, text=line, full=full))
            link.stats["spoken"] += 1
            link.cv.notify_all()

    link.publish, link._v029_pub = publish, True


# ====================================================================== 5. NPC hearing with a position fallback
def install_hearing(ctx, cfg):
    v = ctx.get("voice28")
    if v is None or getattr(v, "_v029", False):
        return
    orig_hear = v.hearers
    orig_tool = v.on_tool
    pending = {"player": ""}

    def hearers(key):
        r = orig_hear(key)
        if r:
            return r
        extra = fallback_hearers(ctx, key, v.npc_m)
        if pending["player"] and pending["player"] not in extra:
            extra = extra + [pending["player"]]            # he just spoke to this NPC: he is there
        return extra if (extra or r == []) else r

    def on_tool(name, args, out):
        pending["player"] = str((args or {}).get("player") or "") if name == "npc_say" else ""
        whole = bool(str((args or {}).get("voice") or "").strip())
        if whole and name in ("npc_say", "radio"):
            link = v.link
            orig_pub = link.publish

            def pub(*a, **k):
                k.setdefault("whole", True)                # the model wrote this spoken line: say it whole
                return orig_pub(*a, **k)

            link.publish = pub
            try:
                return orig_tool(name, args, out)
            finally:
                link.publish = orig_pub
        return orig_tool(name, args, out)

    v.hearers, v.on_tool, v._v029 = hearers, on_tool, True
    if v.link is not None:
        v.link.on_tool = on_tool


def fallback_hearers(ctx, key, radius) -> list:
    """Players within radius of the NPC's last known position (registry / state), when the game object wasn't found."""
    pos = None
    reg = ctx.get("registry")
    try:
        e = reg.entity(key) if reg is not None else None
        if e and e.get("x") is not None:
            pos = [float(e["x"]), float(e["y"])]
    except Exception:                                      # noqa: BLE001
        pos = None
    st = ctx.get("state")
    if pos is None and st is not None:
        n = (getattr(st, "npcs", {}) or {}).get(key) or {}
        if n.get("pos"):
            pos = list(n["pos"][:2])
    if pos is None or st is None:
        return []
    link = (ctx.get("voice_link"))
    back = {str(g).lower(): ts for ts, g in ((link.names if link is not None else {}) or {}).items()}
    return [back.get(str(p["name"]).lower(), p["name"]) for p in st.players()
            if p.get("pos") and p.get("name") and math.dist(p["pos"][:2], pos) <= radius + 3]


# ====================================================================== 6-7. NPC honesty and local words
ACTION_CLAIM = re.compile(
    r"\b(i'?ve got it|i got it|got it in my hands|i'?m grabbing|i'?ll grab|i grab|grabb(ed|ing) (it|the)|i picked|picked (it|the \w+) up|"
    r"i'?ll pick (it|that|the \w+) up|i'?m picking|i'?ll take (it|that|the)|i took (it|the)|i'?ll drive|i'?m driving|i'?ll shoot|i'?m shooting|"
    r"i'?ll cover (you|us)|covering you|i'?ll carry|i'?m carrying|here,? take (it|this)|handing (it|you)|i'?ll hand you|i'?ve armed myself|"
    r"i'?ll arm myself|i'?m arming)\b", re.I)
CAN_DO = ("talk, follow a player, lead the way, wait, get in or out of a vehicle with you, point and tell")
LOCAL_WORDS = re.compile(
    r"(?<![\w'])(endaxi|entaxei|panagia( mou)?|christe mou|theos mou|malaka|ela( re)?|opa|yassou|yia sou|geia sou|efharisto|efcharisto|"
    r"parakal[oó]|kalimera|kalispera|kalinixta|signomi|re file|file mou|ti kaneis|ne ne|amesos|po po|oriste|bravo sou)(?![\w'])[,!.]?\s*",
    re.I)
SOLDIER_RX = re.compile(r"\b(corporal|sergeant|private|lieutenant|captain|major|colonel|general|commander|officer|soldier|pilot|marine|"
                        r"nato|courier|medic|driver|operator|trooper|cdf|army)\b", re.I)


def is_local(ctx, key) -> bool:
    reg = ctx.get("registry")
    blob = ""
    try:
        with reg._lock:
            r = reg.con.execute("SELECT name, role, persona FROM characters WHERE key=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
        blob = " ".join(str(x or "") for x in (r or []))
        if not r:
            e = reg.entity(key) or {}
            blob = " ".join(str(e.get(k) or "") for k in ("name", "description", "role", "side"))
    except Exception:                                      # noqa: BLE001
        return True
    if (ctx.get("v029") or {}).get("commander_key") == key:
        return False
    return not SOLDIER_RX.search(blob)


def strip_local(text: str) -> str:
    s = LOCAL_WORDS.sub("", str(text or ""))
    s = re.sub(r"\s{2,}", " ", s).strip(" ,")
    return s[:1].upper() + s[1:] if s else s


def honesty_check(message: str) -> str | None:
    m = ACTION_CLAIM.search(str(message or ""))
    if not m:
        return None
    return (f"REFUSED: '{m.group(0)}' - an NPC can't do that in this game (he can only {CAN_DO}). Don't claim it: say plainly "
            f"that you can't, or offer what you can do.")


def install_npc_lines(ctx, cfg):
    tools = ctx["tools"]
    if getattr(tools, "_v029_npc", False):
        return
    inner = tools.run

    def run(name, args, agent_name="director"):
        if name == "npc_say" and isinstance(args, dict):
            a = dict(args)
            why = honesty_check(a.get("message")) or honesty_check(a.get("voice"))
            if why:
                cprint("warn", f"V029 NPC honesty: {why[:140]}")
                return why
            key = str(a.get("npc") or "")
            if key and not is_local(ctx, key):
                for k in ("message", "voice"):
                    if a.get(k):
                        a[k] = strip_local(a[k])
                if not str(a.get("message") or "").strip():
                    return "REFUSED: say it in plain English - you are not a local."
            args = a
        return inner(name, args, agent_name)

    tools.run, tools._v029_npc = run, True
