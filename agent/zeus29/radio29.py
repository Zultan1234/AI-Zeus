"""V029 TFAR RADIO ROUTING (owner, 2026-11-29): HQ answers only real radio calls.

The mission sends every TFAR radio key press / release (CBA event TFAR_event_OnTangent: who, SR / LR, frequency).
Once the agent has seen one (`v029.tfar` "auto"), a player's VOICE is routed like this:
  * spoken while he transmits on the HQ net -> HQ ("Overlord" is not needed);
  * otherwise -> face to face: the NPC next to him, or nobody (team chatter). Saying "Overlord" off the radio reaches
    no one.
The HQ net: any long-range (LR) radio when `hq_lr_any` is true, plus the frequencies in `hq_freqs` (e.g. ["100"] for
an SR channel). Typed side chat still reaches HQ (it is the in-game radio text). Without TFAR nothing changes.
"""
from __future__ import annotations

import collections
import re
import time

from zeus5.runtime import cprint


def _f(x) -> str:
    try:
        return f"{float(str(x).strip()):.1f}"
    except (TypeError, ValueError):
        return str(x or "").strip()


class Radio:
    def __init__(self, ctx, cfg):
        c = (cfg.get("v029") or {}).get("tfar") or {}
        self.mode = str(c.get("mode", "auto"))
        self.lr_any = bool(c.get("hq_lr_any", True))
        self.freqs = {_f(x) for x in c.get("hq_freqs") or []}
        self.slack = float(c.get("slack_s", 6))
        self.seen = False
        self.tx: dict = {}                                 # player(lower) -> {"down", "t0", "type", "freq", "hq"}
        self.hist = collections.deque(maxlen=200)          # (player, t0, t1, hq)

    def active(self) -> bool:
        return self.mode == "on" or (self.mode == "auto" and self.seen)

    def hq_net(self, typ, freq) -> bool:
        typ = str(typ or "").lower()
        return (typ == "lr" and self.lr_any) or (_f(freq) in self.freqs if freq else False)

    def on_tangent(self, d: dict, now=None):
        now = now or time.time()
        self.seen = True
        p = str(d.get("player") or "").lower()
        if not p:
            return
        hq = self.hq_net(d.get("type"), d.get("freq"))
        if d.get("down"):
            self.tx[p] = {"down": True, "t0": now, "type": d.get("type"), "freq": d.get("freq"), "hq": hq}
        else:
            cur = self.tx.get(p) or {"t0": now - 1, "hq": hq}
            self.hist.append((p, float(cur.get("t0") or now), now, bool(cur.get("hq")) or hq))
            self.tx[p] = {"down": False, "t0": cur.get("t0"), "type": d.get("type"), "freq": d.get("freq"), "hq": hq}

    def radio_call(self, player, secs=0.0, now=None) -> bool:
        """Was this utterance (ending about now, `secs` long) spoken while he keyed the HQ net?"""
        now = now or time.time()
        p = str(player or "").lower()
        cur = self.tx.get(p) or {}
        if cur.get("down") and cur.get("hq"):
            return True
        a, b = now - float(secs or 0) - self.slack, now
        return any(q == p and hq and t1 >= a and t0 <= b for q, t0, t1, hq in self.hist)


def install(ctx, cfg, link, v29):
    from zeus27 import voice27  # noqa: PLC0415
    from zeus28 import voice28  # noqa: PLC0415
    radio = Radio(ctx, cfg)
    v29["radio"] = radio
    if link is None or getattr(link, "_v029_radio", False):
        return radio
    inner = link.heard

    def heard(ts_name, text, secs=0.0):
        if not radio.active():
            return inner(ts_name, text, secs)
        player = link.player_name(ts_name)
        t = str(text or "").strip()
        if not t:
            return {"route": "empty"}
        if voice27.ZEUS_RX.match(t):
            return inner(ts_name, t, secs)
        if radio.radio_call(player, secs):
            if not voice27.HQ_RX.search(t):
                t = "Overlord, " + t                       # on the HQ net: it is for HQ, callsign or not
            return inner(ts_name, t, secs)
        # face to face: never HQ
        t = voice28.correct_names(t, (ctx.get("voice28").names() if ctx.get("voice28") is not None else []))
        chat = ctx.get("chat")
        npc = link._near_npc(player)
        if npc and chat is not None:
            chat.push(player, t, "direct")
            route = f"npc {npc}"
            link.stats["to_npc"] += 1
        else:
            link._chatter(player, t)
            route = "chatter"
            link.stats["chatter"] += 1
        link.stats["heard"] += 1
        link.heard_log.append({"t": time.time(), "player": player, "text": t[:300], "route": route + " (not on the radio)",
                               "secs": round(float(secs or 0), 1)})
        if voice27.HQ_RX.search(t):
            cprint("hb", f"V029 voice {player}: \"{t[:80]}\" - not on the radio, so HQ didn't hear it -> {route}")
        else:
            cprint("chat" if route != "chatter" else "hb", f"V029 voice {player}: \"{t[:100]}\" -> {route}")
        return {"route": route, "player": player}

    link.heard, link._v029_radio = heard, True
    return radio


_ = re
