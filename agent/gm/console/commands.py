"""Console commands (moved from V020P curator/app.py Session.command, unchanged in behaviour).

The commands of D10 §5.1 that need later packages (/selftest, /level, /shadow, /populate, /op, /say, /order, /end)
are added with those packages.
"""
from __future__ import annotations

import json
import time

from gm.console.console import HELP

MARKERS = ("fun", "funend", "boring", "good", "bad")


def phase_text(s) -> str:
    a = s.asmt
    if not a:
        return "no assessment yet (waiting for the mission's situation report, every 10 s)"
    f = a["features"]
    sd = a["standdown"]
    return (f"phase {a['phase']} {a['belief']} | quiet for {f['since_event_s']} s | speed {f['mean_speed_kmh']} km/h"
            f" | in vehicle {f['in_vehicle']}/{f['players']} | nearest enemy {f['nearest_enemy']}"
            f" | aware {f['aware_groups']} | stand-down {sd['source'] + ' (' + str(sd['evidence']) + ')' if sd else 'no'}"
            f" | drought {a['drought']} | data {a['data_age_s']} s old")


def census_text(s) -> str:
    c = s.plane.census_last
    if not c:
        return "no census yet (the mission sends one at start and every 60 s)"
    lines = [f"census #{c.get('seq')} epoch {c.get('epoch')} at mission time {c.get('time')}: "
             f"{len(c.get('groups') or [])} non-player groups, {len(c.get('vehicles') or [])} vehicles"]
    for g in (c.get("groups") or [])[:25]:
        lines.append(f"  {str(g.get('name', ''))[:14]:<14} {g.get('id'):<8} {g.get('side'):<5} alive {g.get('alive'):<3} wps {g.get('wps')} "
                     f"key {g.get('key') or '-':<6} play {g.get('play') or '-'} at {g.get('pos')}")
    if s.plane.unattributed:
        lines.append("unattributed changes this run:")
        lines += [f"  {d['text']}" for d in s.plane.unattributed[-10:]]
    return "\n".join(lines)


def handle(s, text: str):
    """One console line -> text to print, or None for /quit. `s` is the running gm.app.Session."""
    parts = text.strip().split(None, 1)
    cmd = parts[0].lstrip("/").lower() if parts else ""
    arg = parts[1] if len(parts) > 1 else ""
    if cmd in ("quit", "exit"):
        return None
    if cmd in ("status", "s"):
        return s.plane.render()
    if cmd == "census":
        return census_text(s)
    if cmd == "chat":
        return "\n".join(f"  [{c['channel']}] {c['who']}: {c['text']}" for c in s.chat[-12:]) or "no chat yet"
    if cmd == "note":
        s.rec_desk.write("host_note", text=arg)
        return f"noted: {arg}"
    if cmd == "fun" and arg.strip().lower() in ("end", "stop", "over", "off", "done"):
        cmd, arg = "funend", ""                 # typed '/fun end' in game 2026-11-15
    if cmd in MARKERS:
        return s.marker(cmd, arg)
    if cmd == "phase":
        return phase_text(s)
    if cmd == "mind":
        lat = sorted(s.stats["latencies"])
        p90 = lat[int(0.9 * (len(lat) - 1))] if lat else None
        return (f"model {'ON (' + s.cfg['mind']['model'] + ')' if s.mind else 'OFF (no key in start_v021.bat)'}"
                f" | calls {s.stats['calls']} | cost ${s.stats['cost_usd']:.4f} | decision time p90 {p90} s"
                f" | in flight {s.desk.in_flight or '-'} | prepared moves {len(s.desk.prepared)}")
    if cmd == "why":
        d = next((x for x in s.desk.decisions if x["id"].lower() == arg.strip().lower()), None)
        return json.dumps(d, indent=1, default=str)[:3000] if d else f"no decision {arg!r}"
    if cmd == "decisions":
        ds = s.desk.decisions[-8:]
        return "\n".join(f"  {d['id']} {time.strftime('%H:%M:%S', time.localtime(d['t']))} [{d['trigger']}] "
                         f"{d['outcome']} ({d['decided_by']}): {d.get('reason', '')}" for d in ds) or "no decisions yet"
    if cmd == "journal":
        return str(s.journal.path)
    h = getattr(s, "hands", None)
    if h is not None:
        if cmd in ("acting", "act", "level") and not arg.strip():
            return h.status_text()
        if cmd == "level":
            try:
                n = int(arg.strip())
            except ValueError:
                return "usage: /level 0..3"
            h.levels.set_admin(n)
            s.rec_desk.write("level", level=h.levels.current(), admin=n, describe=h.levels.describe())
            return f"acting level: {h.levels.describe()}"
        if cmd == "selftest":
            if arg.strip().lower() in ("table", "result", "results"):
                return h.selftest.table()
            secs = [x.upper() for x in arg.split() if x.upper() in ("A", "B", "C", "D", "E")] or ["A", "B", "C", "D", "E"]
            return h.selftest.start(secs)
        if cmd == "populate":
            a = arg.strip().lower()
            if a == "off":
                h.population.enabled = False
                return "population: off (nothing more is built; nothing is removed)"
            if a in ("light", "medium", "heavy"):
                h.population.enabled = True
                h.style["density"] = a
                h.population_epoch = None
                return f"population: {a} - planned again at the next step (L3 needed: {h.levels.describe()})"
            return h.population.summary()
        if cmd == "say" and arg.strip():
            r = h.voice.line("zeus", arg.strip(), f"admin:say:{s.clock():.0f}", reply=True, lane="admin")
            return f"Zeus line: {r.get('dropped') or r.get('refused') if isinstance(r, dict) else 'sent ' + r.id}"
    v20 = getattr(s, "v20", None)
    if cmd in ("v20", "v020"):
        if v20 is None:
            return "V020 tools are off (zeus21.json: v020_tools.enabled)"
        a = arg.strip()
        if not a or a == "status":
            return v20.status()
        if a == "tools":
            return v20.catalog()
        if a.startswith("tool "):                 # /v20 tool <name> {json args}  - one tool, as the operator
            parts = a.split(None, 2)
            if len(parts) < 2:
                return "usage: /v20 tool <name> {json args}"
            try:
                targs = json.loads(parts[2]) if len(parts) > 2 else {}
            except ValueError as e:
                return f"args are not JSON: {e}"
            import threading
            threading.Thread(target=lambda: s.say("game", f"V020 {parts[1]}: {v20.run_tool(parts[1], targs, 'operator')[:500]}"),
                             daemon=True).start()
            return f"running V020 tool {parts[1]}..."
        return s.v20_order(a, "", {"id": f"op{s.clock():.0f}", "line": {}}, god=True)   # an operator order
    if not text.startswith("/"):
        return "type a command starting with / (see /help)"
    return HELP
