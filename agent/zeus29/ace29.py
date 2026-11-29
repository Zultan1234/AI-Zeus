"""V029 ACE (agent side). The mission's ACE layer (aizeus29_ace.sqf) switches itself on only when ace_main is loaded and
reports it ("ace_status"). Then:
  * a player going UNCONSCIOUS is down, not dead - the director hears it as such, and a heal (set_properties heal=true,
    nearby help) is a full ACE heal (wounds, blood, unconsciousness) - "revive";
  * a hostage is zip-tied: released with the ACE interaction (or the hold action) -> hostage_freed as before;
  * a surrendering group puts its hands up the ACE way; an enemy zip-tied by a player -> a "captured" event (the
    operation counts it);
  * every hold action is also an ACE interaction; an IED defused with ACE is reported;
  * ACE Arsenal (when ace_arsenal is loaded): one arsenal box at HQ with everything the loaded mods have, marked
    "Arsenal" on the map (`v029.ace_arsenal`).
Without ACE nothing here does anything.
"""
from __future__ import annotations

import threading
import time

from zeus5.runtime import cprint

ACE_RULE = """
V029 ACE IS LOADED: an unconscious player is ALIVE and down, not dead - never report him killed; a medic or a heal
(set_properties heal=true on 'player:<name>') is a full ACE heal and wakes him. Hostages are zip-tied: players release
them with the ACE interaction (or hold space). Prisoners: players can zip-tie surrendered enemies (ACE). IEDs are real
mines: players can defuse them with a defusal kit. If ACE Arsenal is loaded there is an arsenal box at HQ ("Arsenal" on
the map): players change their own kit there - point them to it. Don't promise ACE things that are not listed here."""


def install(ctx, cfg, ctl, v29):
    ace = v29.setdefault("ace", {"on": False, "parts": {}})
    if ctl is None or getattr(ctl.on_event, "_v029", False):
        return ace
    orig = ctl.on_event

    def on_event(etype, data):
        try:
            handle(ctx, v29, etype, data or {})
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 event {etype}: {e}")
        return orig(etype, data)

    on_event._v029 = True
    ctl.on_event = on_event

    def status():                                          # ask once the game is up (the load event may be older than the agent)
        for _ in range(120):
            time.sleep(5)
            st = ctx.get("state")
            try:
                if st is None or not st.ready():
                    continue
                r = ctx["tools"]._q("call AIZ29_fnc_status", timeout=8)
            except Exception:                              # noqa: BLE001
                continue
            if isinstance(r, dict) and r.get("ok"):
                ace["on"], ace["parts"] = bool(r.get("ace")), dict(r.get("ace_parts") or {})
                radio = v29.get("radio")
                if radio is not None and r.get("tfar") and radio.mode == "auto":
                    radio.seen = True
                if ace["on"]:
                    place_arsenal(ctx, cfg, v29)
                cprint("system", f"V029 mods: ACE {'on ' + str(ace['parts']) if ace['on'] else 'not loaded'} | TFAR "
                                 f"{'on - HQ hears only radio calls' if r.get('tfar') else 'not loaded'}")
                return
    threading.Thread(target=status, daemon=True, name="v029-mods").start()
    return ace


def place_arsenal(ctx, cfg, v29) -> str:
    """One ACE Arsenal box at HQ (only with ace_arsenal, once per mission)."""
    c = (cfg.get("v029") or {}).get("ace_arsenal") or {}
    ace = v29.get("ace") or {}
    if not c.get("enabled", True) or not ace.get("on") or not (ace.get("parts") or {}).get("arsenal") or ace.get("arsenal"):
        return ""
    hq = None
    ctl = ctx.get("controller")
    try:
        hq = ctl._hq() if ctl is not None else None
    except Exception:                                      # noqa: BLE001
        hq = None
    if not hq:
        try:
            hq = ctx["state"].resolve("HQ")
        except Exception:                                  # noqa: BLE001
            hq = None
    if not hq:
        return "no HQ"
    from zeus5.dsl import sqf_value as sqv  # noqa: PLC0415
    try:
        r = ctx["tools"]._q(f"[{sqv(list(hq[:2]))}, {'true' if c.get('full', True) else 'false'}] call AIZ29_fnc_arsenal", timeout=15)
    except Exception as e:                                 # noqa: BLE001
        return f"arsenal: {e}"
    if isinstance(r, dict) and r.get("ok"):
        ace["arsenal"] = r.get("pos")
        cprint("game", f"V029: ACE Arsenal box at HQ {r.get('pos')} ({r.get('class')}) - 'Arsenal' on the map")
        reg = ctx.get("registry")
        if reg is not None:
            try:
                reg.event("arsenal", f"an ACE Arsenal box stands at HQ {r.get('pos')}", "", "game")
            except Exception:                              # noqa: BLE001
                pass
        return "placed"
    cprint("warn", f"V029: no ACE Arsenal box ({r})")
    return f"failed: {r}"


def handle(ctx, v29, etype, d):
    reg = ctx.get("registry")
    director = ctx.get("director")
    if etype == "tangent":
        radio = v29.get("radio")
        if radio is not None:
            radio.on_tangent(d)
        return
    if etype == "ace_status":
        a = v29.setdefault("ace", {})
        a["on"], a["parts"] = True, dict(d.get("parts") or {})
        cprint("system", f"V029: ACE is loaded - {a['parts']}")
        return
    if etype == "unconscious":
        name = str(d.get("name") or "someone")
        txt = (f"{name} is unconscious (ACE) - alive and down, needs a medic" if d.get("down") else f"{name} is conscious again")
        cprint("game", txt)
        if reg is not None:
            try:
                reg.event("unconscious" if d.get("down") else "awake", txt, str(d.get("key") or name), "game", important=bool(d.get("down")))
            except Exception:                              # noqa: BLE001
                pass
        if director is not None and d.get("down") and d.get("player"):
            director.push_internal(f"EVENT: {txt}. Unconscious is NOT dead - don't call him killed. A teammate can treat him; "
                                   f"help only if they ask or are stuck.")
        return
    if etype == "ied_defused":
        txt = f"{d.get('by') or 'a player'} defused an IED at {d.get('pos')}"
        cprint("game", txt)
        if reg is not None:
            try:
                reg.event("ied_defused", txt, "", "game", important=True)
            except Exception:                              # noqa: BLE001
                pass
        if director is not None:
            director.push_internal(f"EVENT: {txt} - a nod from HQ fits if they report it; nothing else needed")
        return
    if etype == "captured":
        cprint("game", f"{d.get('name')} was taken prisoner by {d.get('by') or 'the players'} ({d.get('how') or 'captured'})")
