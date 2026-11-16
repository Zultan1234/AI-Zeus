"""A simulated V021 session that writes every journal kind WP0 can write. Used by T0.4 (tests_gm/test_wp0_journal.py)
and by tests_gm/tools/make_journal_schemas.py. Offline only: real logs replayed, a scripted model, a short live run
of the real runner in a separate Python with its own temporary LOCALAPPDATA. Nothing touches the game or the bridge.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gm import config as cconfig  # noqa: E402
from gm.app import Session, model_check  # noqa: E402
from gm.core.journal import Journal, read  # noqa: E402
from gm.mind.calls import Mind  # noqa: E402
from gm.mind.client import ModelError  # noqa: E402
from tests_gm import replay  # noqa: E402


def _cfg():
    c = cconfig.load(Path("/nonexistent/zeus21.json"))
    c["mission_tag"] = "V020P"
    return c


class _Failing:
    def json_call(self, *a, **k):
        raise ModelError("late: 31 s > 25 s")


def records() -> list:
    """Every record of the simulated session, as dictionaries (kind included)."""
    out = []
    api = {"Session": Session, "Journal": Journal, "read": read, "Mind": Mind, "load_cfg": _cfg}
    # (a) the three real logs with the scripted model; keep the whole journal this time
    for rpt in sorted((HERE / "fixtures" / "rpt").glob("*.rpt.gz")):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg()
            cfg["journal_dir"] = td
            j = Journal(Path(td), "C1-sim0000")
            client = replay.FakeClient()
            clock = [replay.T0]
            s = Session(cfg, j, clock=lambda: clock[0], mind=Mind(cfg, client, journal=j, clock=lambda: clock[0]),
                        inline=True)
            s.plane.probes = {"threads": list, "modules": list, "bridges": lambda: 0}
            s.plane.set_conflicts([], True)
            nxt = replay.T0 + 1
            for rel, line in replay.rpt_lines(rpt):
                while nxt <= replay.T0 + rel:
                    clock[0] = nxt
                    s.think(nxt, journal_it=False)
                    nxt += 1
                clock[0] = replay.T0 + rel
                s.feed(line)
            # (b) lines the logs did not contain: script errors, foreign traffic, a mission actor, console commands
            for ln in ("Error in expression <_x setPos>", "File C:\\m\\AI_ZEUS_TEST_ALTIS_V021.Altis\\aizeus20p.sqf..., line 3",
                       "AIZ5_BEGIN 12", "AIZ12_MISSION AI_ZEUS_TEST_ALTIS_V020 Altis"):
                s.feed(ln)
            for cmd in ("/note driving past E2", "/fun jumps", "/funend", "/boring", "/good", "/bad"):
                s.command(cmd)
            # (c) a model that fails: model_unavailable
            s.mind = Mind(cfg, _Failing(), journal=s.rec_mind, clock=lambda: clock[0])
            s.desk.mind = s.mind
            s.mind.deliberate("DX", {"x": 1}, lambda q: {})
            s.mind.interpret({"who": "m", "text": "hi", "channel": "side"}, [])
            j.close()
            out += read(j.path)
    # (d) the model check with the scripted model
    import gm.mind.client as mc
    saved = (mc.ModelClient, os.environ.get("DEEPSEEK_API_KEY"))
    mc.ModelClient = lambda model: replay.FakeClient()
    os.environ["DEEPSEEK_API_KEY"] = "sk-fake-000000000000000"
    try:
        with tempfile.TemporaryDirectory() as td:
            c = _cfg()
            c["journal_dir"] = td
            model_check(c)
            for f in Path(td).glob("*.jsonl"):
                out += read(f)
    finally:
        mc.ModelClient = saved[0]
        if saved[1] is None:
            os.environ.pop("DEEPSEEK_API_KEY", None)
        else:
            os.environ["DEEPSEEK_API_KEY"] = saved[1]
    # (e) a short live run, and a refused start, of the real runner in a separate Python
    out += live_run_records()
    # (f) V021 WP1-WP8: a whole acting session against the mission simulator
    out += acting_records()
    return out


def acting_records() -> list:
    """Self-test, population, an HQ answer, a vehicle request, a granted decision, a dropped line, faults: every
    journal kind the acting side writes."""
    from tests_gm.sim_live import Live, ScriptClient, chat_line
    dec = [{"final": {"read": "quiet", "decision": "ACT", "intents": [
        {"verb": "move_group", "group": "E2", "to": "Telos", "purpose": "meet them", "rung": 2}]}}]
    L = Live(players=[{"name": "mahdi", "pos": [15193.0, 17347.0]}])
    L.sim.los_m = 150.0
    L.sim.add_group(side="east", n=4, pos=(17300.0, 18000.0), name="E2")
    try:
        L.s.mind = Mind(L.cfg, ScriptClient(dec), journal=L.s.rec_mind, clock=lambda: L.clock[0])
        L.s.desk.mind = L.s.mind
        L.run(1500, until=lambda: L.h.population.items and all(i.status in ("done", "dropped", "skipped")
                                                                for i in L.h.population.items))
        L.s.feed(chat_line("mahdi", "Overlord, anything near Telos?", "side"))
        L.s.feed(chat_line("mahdi", "Contact, we see trucks near Telos", "side"))
        L.s.feed(chat_line("mahdi", "Zeus can I get a quad please", "global"))
        L.run(120)
        L.s.command("/say There are 5 men north of you")            # dropped by the post-check (counts men)
        L.s.command("/level 2")
        try:
            L.h.knowledge.add("situation", L.clock[0], content="x")
        except Exception:      # noqa: BLE001  (the refusal is the record)
            pass
        L.sim.faults["drop_next_reply"] = True
        L.h.faults.arm("drop_next_reply")
        L.s.command("/selftest A")
        L.run(60)
    finally:
        L.close()
    return read(L.journal.path)


def live_run_records() -> list:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        la = td / "la"
        (la / "Arma 3").mkdir(parents=True)
        (la / "Arma 3" / "x.rpt").write_text("x\n", encoding="utf-8")
        jdir = td / "j"
        cfgp = td / "zeus21.json"
        cfgp.write_text(json.dumps({"paths": {"journal_dir": str(jdir), "agents_root": str(td / "agents")},
                                    "control": {"rescan_controllers_s": 0.3}}), encoding="utf-8")
        (td / "agents").mkdir()
        code = textwrap.dedent(f"""
            import os, sys, threading, time, json
            sys.path.insert(0, {str(ROOT)!r})
            from gm import app, config
            cfg = config.load(__import__("pathlib").Path({str(cfgp)!r}))
            r, w = os.pipe(); sys.stdin = open(r, "r")
            def driver():
                time.sleep(1.2)
                os.write(w, b"/status\\n/note hello\\n/fun\\n/quit\\n")
            threading.Thread(target=driver, daemon=True).start()
            rc1 = app.run(cfg)
            # a refused start: a live Python (this one) holds a V020P lock beside ours
            lockdir = __import__("pathlib").Path(cfg["lock_path"]).parent
            (lockdir / "curator.lock").write_text(json.dumps({{"controller": "OTHER", "pid": os.getpid(),
                                                               "agent_dir": "Agent_V020P"}}))
            rc2 = app.run(cfg)
            print("RESULT " + json.dumps([rc1, rc2]))
        """)
        env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
        env.update(LOCALAPPDATA=str(la), PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env=env)
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
        if not line or json.loads(line[-1][7:]) != [0, 2]:
            raise RuntimeError("live run failed\n" + p.stdout[-2000:] + p.stderr[-2000:])
        out = []
        for f in sorted(jdir.glob("*.jsonl")):
            out += read(f)
        return out
