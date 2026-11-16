"""Runs V020's tool layer inside V021. See gm/v020tools/__init__.py.

  * V020Tools(root, cfg21, out, say)    loads the agent's own frozen copy of V020 (zeus_v020.py), builds V020's ctx (tools, world, memory) with a
                                        bridge that writes through V021's Outbound; nothing starts on its own.
  * feed(line)                          every processed .rpt line; V020's world/bridge lines are taken, the rest ignored
  * order(text, who, god)               carry out one order with V020's Director tool loop (blocking; call it in a
                                        worker thread) -> {"text", "used", "outs", "ok"}
  * run_tool(name, args, who)           one V020 tool call (blocking) -> V020's result text
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

# lines that belong to V020's tool layer: not a foreign controller while it is on (gm/sense/sensing.py asks this)
LEGACY_LINE = re.compile(r"^(AIZ5_RES|AIZ5_EVT|AIZ3_ACT|AIZ3_RX|AIZ3_DONE|AIZEUS_ACT|AIZEUS_ERROR)\b")


class _Printer:
    """V020's console printer -> V021's console (one line each, plain text)."""

    def __init__(self, say):
        self.say = say

    def put(self, colored, plain):
        if plain:
            text = plain.split("] ", 1)[-1] if "] " in plain else plain
            if "[HB" not in plain:
                self.say("v020", text[:400])


def _shim_class(rt):
    """V020's Bridge with its file writing replaced by V021's Outbound (subclass, so every wait/query/reply/action
    method is V020's own code)."""

    class Bridge21(rt.Bridge):
        def __init__(self, out, timeout=8.0):              # noqa: D401  (no V020 constructor: it deletes files)
            self.out = out
            self.dir = None
            self.dll_dir = None
            self.mode = "dll"
            self.timeout = timeout
            self._lock = threading.Lock()
            self._cv = threading.Condition(self._lock)
            self._n = 0
            self.batches, self.replies, self.actions, self.bodies = {}, {}, {}, {}
            self.inbox, self.resent = [], {}
            self.heartbeat_at = 0.0
            self._qn = 0
            self.notice = ""
            self.mine: set = set()

        def _dirs(self):
            return []

        def _write_inbox(self):
            pass

        def _prune_dll(self, engine_expects, min_age_s=30):
            pass

        def resync(self, engine_expects, mode=None):
            with self._lock:
                self.heartbeat_at = time.time()

        def send(self, code: str, label: str = "", spawn: bool = False) -> int:
            code = rt.strip_sqf_comments(code)

            def text(n):
                return (f"[] spawn {{\n{code}\n    diag_log \"AIZ5_DONE {n}\";\n}};\n" if spawn else code + "\n")

            # registered before the write returns: the mission may answer at once
            holder = {}

            def make(n):
                with self._lock:
                    self.batches[n] = {"lines": [], "end": False, "done": not spawn, "spawn": spawn, "label": label,
                                       "active": False}
                    self.bodies[n] = (code, label, spawn)
                    self.mine.add(n)
                holder["n"] = n
                return text(n)

            return self.out.send_legacy(make)

        def _consumed(self, n):
            self.bodies.pop(n, None)          # V021's Outbound removes its own file after AIZ5_END

    return Bridge21


class V020Tools:
    def __init__(self, root, cfg21: dict, out, say=None, mission_dir: str = "", keys: dict | None = None,
                 state_dir=None):
        """`root`: the agent folder (it holds V020's code, frozen: zeus_v020.py, zeus5 ... zeus18, config.json).
        `state_dir`: where V020's run-time files go (databases, notes, seeded skills); default <root>/v020_state, so
        no frozen file of the agent is ever rewritten."""
        import shutil
        self.root = Path(root)
        self.state = Path(state_dir) if state_dir else self.root / "v020_state"
        self.state.mkdir(parents=True, exist_ok=True)
        if not (self.state / "skills").exists() and (self.root / "skills").is_dir():
            shutil.copytree(self.root / "skills", self.state / "skills")
        self.say = say or (lambda k, t: None)
        self.out = out
        self.lock = threading.Lock()
        self.busy = False
        self.last_used = 0.0                  # time.time() of the last tool call (census attribution)
        self.history: list = []               # [{t, who, order, used, text}]
        if str(self.root) not in sys.path:
            sys.path.insert(0, str(self.root))
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        self.rt = importlib.import_module("zeus5.runtime")
        self.rt.PRINTER = _Printer(self.say)
        self.z = importlib.import_module("zeus_v020")
        for name in ("MEMORY_PATH", "TASKS_PATH", "COMMS_PATH"):             # notes live in the state folder
            setattr(self.z, name, self.state / Path(str(getattr(self.z, name))).name)
        models = importlib.import_module("zeus8.models")
        cfg = self.rt.load_config(self.root / "config.json")
        for k in ("trace_path", "db_path", "skills_dir", "log_dir", "world_db", "wishlist_path"):
            if cfg.get(k):
                cfg[k] = str(self.state / Path(cfg[k]).name)
        ops = dict(cfg.get("operations") or {})
        ops["db"] = str(self.state / Path(str(ops.get("db") or "ops")).name)
        cfg["operations"] = ops
        lc = ((cfg21.get("sections") or cfg21).get("v020_tools") or {})
        cfg["mission_dir"] = mission_dir or lc.get("mission_dir") or cfg.get("mission_dir", "")
        cfg["autonomous"] = False
        cfg["admins"] = list(lc.get("admins") or cfg.get("admins") or [])
        self.cfg = cfg
        if keys is None:
            keys = models.load_keys(self.root, "start_v021.bat", self.rt._SECRETS)
        self.router = models.Router(cfg, keys, self.rt._SECRETS, self.rt.cprint)
        self.has_model = bool(keys.get("DEEPSEEK_API_KEY") or keys.get("OPENROUTER_API_KEY"))
        Bridge21 = _shim_class(self.rt)
        real = self.z.Bridge
        self.z.Bridge = lambda *a, **k: Bridge21(out, cfg.get("query_timeout", 8.0))     # build() constructs it
        try:
            self.ctx = self.z.build(cfg, self.router)
        finally:
            self.z.Bridge = real
        self.bridge = self.ctx["bridge"]
        self.world = self.ctx["state"]
        self.tools = self.ctx["tools"]
        self.asm = self.rt.Assembler()
        self.names = sorted(self.z.T)

    # ---------------------------------------------------------------- .rpt lines
    def feed(self, line: str):
        z = self.z
        m = z.CHUNKED.match(line)
        if m:
            data = self.asm.feed(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4))
            if data is not None:
                self.world.ingest(m.group(1), data)
            return
        m = z.AIZ_CHUNK.match(line)
        if m:
            tag, key = m.group(1), m.group(2)
            data = self.asm.feed((tag, key), int(m.group(3)), int(m.group(4)), m.group(5))
            if data is None:
                return
            if tag == "AIZ5_RES":
                self.bridge.on_reply(key, data)
            elif tag == "AIZ3_ACT":
                self.bridge.on_action(key, data)
            elif tag == "AIZ3_SNAP":
                with self.world._lock:
                    self.world.skill_snap = data
            elif tag == "AIZ5_EVT":
                try:                                    # V020's own event handling (transport stages, kills...)
                    z.dispatch(line, self.world, self.bridge, _Replay(data), None, None, {})
                except Exception:                       # noqa: BLE001  (needs V020's chat/director: not running here)
                    pass
            return
        m = z.MARK_RE.match(line)
        if m:
            n = int(m.group(2))
            if n in self.bridge.mine:
                self.bridge.on_marker(m.group(1), n)
            return
        m = z.HB_RE.match(line)
        if m:
            self.bridge.resync(int(m.group(1)), m.group(2))
            return
        if z.SCRIPT_ERR.match(line) or line.startswith(("AIZEUS_ACT", "AIZEUS_ERROR", "AIZEUS: ")):
            self.bridge.on_line(line)

    # ---------------------------------------------------------------- doing things
    def run_tool(self, name: str, args: dict, who: str = "director") -> str:
        self.last_used = time.time()
        try:
            return str(self.tools.run(name, dict(args or {}), who))
        finally:
            self.last_used = time.time()

    def order(self, text: str, who: str = "operator", god: bool = False, context: str = "") -> dict:
        """One order carried out the way V020's Director carried out an @zeus order."""
        z, cfg, ctx = self.z, self.cfg, self.ctx
        if not self.has_model:
            return {"ok": False, "text": "no model key", "used": [], "outs": []}
        with self.lock:
            self.busy = True
            self.last_used = time.time()
            director = ctx["director"]
            mem = ctx["memory"]
            oid = mem.add_order(text, who)
            ctx["current_order"] = oid
            ctx["cost_order"] = oid
            ctx["god_mode"] = bool(god or who == "operator" or who in (cfg.get("admins") or []))
            try:
                director._cycle += 1
                user = director.obs(oid, None)
                if context:
                    user = user + "\n\nFROM THE V021 GAME MASTER (what it knows about this player and the moment):\n" + context
                tools = z.director_bundle(cfg, z.director_tools(cfg), "order", ctx)
                res = z.run_llm(ctx, cfg, "director", "role:director", director.system(), user, tools,
                                cfg["directive_actions"], cfg["director_max_tokens"], rounds=6, must_act=True,
                                temperature=director.temp())
            except Exception as e:                      # noqa: BLE001
                res = {"text": "", "used": [], "outs": [], "error": f"{type(e).__name__}: {e}"}
            finally:
                ctx["current_order"] = None
                ctx["cost_order"] = None
                ctx["god_mode"] = False
                self.busy = False
                self.last_used = time.time()
            if oid and not any(u in ("complete_order",) for u in res.get("used") or []):
                try:
                    mem.complete_order(oid, "done by V021 (one V020 tool loop)")
                except Exception:                       # noqa: BLE001
                    pass
        bad = ("REFUSED", "INVALID", "FAILED", "NOT", "UNKNOWN", "tool error", "TOO_HEAVY", "NO_", "WHICH")
        acted = [(n, o) for n, o in res.get("outs") or [] if n not in z.OBSERVE and n not in z.META]
        ok = any(not str(o).startswith(bad) for _, o in acted)
        out = {"ok": ok, "text": res.get("text") or "", "used": res.get("used") or [], "outs": res.get("outs") or [],
               "error": res.get("error", "")}
        self.history = (self.history + [{"t": time.time(), "who": who, "order": text[:200], "used": out["used"],
                                         "ok": ok}])[-30:]
        return out

    def catalog(self) -> str:
        """One line per tool (name: first sentence of its description) for prompts and /v20 tools."""
        out = []
        for n in self.names:
            d = str((self.z.T[n] or {}).get("description") or "")
            out.append(f"{n}: {d.split('. ')[0][:140]}")
        return "\n".join(out)

    def status(self) -> str:
        last = self.history[-1] if self.history else None
        return (f"V020 tools: {len(self.names)} loaded, model {'on' if self.has_model else 'OFF'}, "
                f"{'busy' if self.busy else 'idle'}, world {'ready' if self.world.ready() else 'waiting for AIZEUS_STATE'}"
                + (f"; last order: {last['order'][:60]} -> {', '.join(last['used'][:6]) or 'nothing'}" if last else ""))


class _Replay:
    """An Assembler that hands back one already-assembled chunk (V020's dispatch re-parses the line)."""

    def __init__(self, data):
        self.data = data

    def feed(self, *a):
        return self.data
