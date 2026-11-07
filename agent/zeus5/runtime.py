"""V006 runtime pieces shared by all agents: config, logging, RPT tail, fast bridge, world state,
memory/orders/operation, model client. (Agents and tools live in zeus_v006.py, V006 parts in zeus6/.)"""
from __future__ import annotations

import glob
import json
import math
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CONFIG = {
    "rpt_dir": "", "mission_dir": "",
    "director_model": "deepseek-flash", "chat_model": "deepseek-flash", "coder_model": "deepseek-flash",
    "director_max_tokens": 3000, "chat_max_tokens": 1500, "coder_max_tokens": 6000,
    "director_cycle": 90, "order_followup_s": 45,
    "director_actions": 3, "directive_actions": 8, "observe_budget": 3,
    "query_timeout": 8.0, "spawn_wait": 6.0, "skill_wait": 20.0,
    "autonomous": False,
    "ambient_hints": True, "ambient_every_min": [3, 6],
    "npc_hearing_m": 15,
    "persona": ("You are the Zeus of this Arma 3 session: an experienced, friendly player running the game, "
                "not a real commander. Light, dry humour now and then (never overboard); fair; you reward "
                "creativity. If a player is rude or trolls, a small funny consequence (push-ups, squats) is fair game."),
    "hq_tone": "HQ radio: short, professional military radio voice. No humour on the radio net.",
    "trace_path": "zeus_trace.jsonl", "db_path": "zeus_v5.db", "skills_dir": "skills",
    "skill_repair_attempts": 1, "auto_repair_on_engine_failure": True,
    "max_units_per_action": 16, "duplicate_window_s": 90, "order_ttl_min": 45,
    "api_key_env": "DEEPSEEK_API_KEY",
    # V006: the key lives ONLY in this agent folder (start_v011.bat) - no external files
    "api_key_fallback_files": ["start_v011.bat"],
    "start_bat": "start_v011.bat",
    # ---- V008
    "models": {"default": {"provider": "deepseek", "model": "deepseek-flash", "thinking": False},
               "director": {"thinking": True}, "designer": {"thinking": True},
               "director_fast": {"thinking": False}, "ambience": {"thinking": False}},
    # ---- V009
    "map_culture": {"altis": "christian", "stratis": "christian", "malden": "christian", "tanoa": "christian",
                    "enoch": "christian", "takistan": "muslim", "zargabad": "muslim", "kunduz": "muslim",
                    "lythium": "muslim", "fallujah": "muslim", "default": "none"},
    "ambience": {"max_calls_per_30min": 4, "area_cooldown_s": 600, "max_objects": 160, "survey_radius": 250,
                 "max_tokens": 700, "culture_min_gap_s": 1200},
    "order_cost_soft_usd": 0.02, "order_cost_hard_usd": 0.045, "skill_fail_limit": 1,
    "idle_recheck_s": 180, "followup_rounds": 2, "wishlist_path": "wishlist.json",
    "admins": [],
    "world_db": "world_v011.db", "keep_world": False, "livesync_every_s": 10,
    "comms_ctx_max_tokens": 3000, "batch_window_s": 2.5, "obs_max_chars": 7000,
    # ---- V006
    "officer_model": "deepseek-flash", "designer_model": "deepseek-flash",
    "officer_max_tokens": 3000, "designer_max_tokens": 6000, "consult_max_tokens": 2000,
    "temperatures": {"director": 0.3, "officer": 0.2, "consult": 0.3, "designer": 0.9, "hq": 0.9,
                     "npc": 1.3, "gm": 1.1, "ambient": 1.2, "skillsmith": 0.0, "ambience": 0.8},
    "features": {"task_board": True, "verifier": True, "honest_comms": True, "spatial": True,
                 "task_officers": True, "comms_director_link": True, "governor": True,
                 "mission_designer": True, "persona": True, "pilot_voice": True,
                 # V007
                 "quiet_radio": True, "duplicate_guard": True, "nearby_help": True, "npc_any_ai": True,
                 "npc_initiative": True, "encounters": True, "markers": True,
                 # V008
                 "registry": True, "comms_context": True, "comms_batching": True,
                 # V009
                 "ambience": True, "buildings": True, "cost_rules": True, "skip_idle": True, "thinking_on_demand": True,
                 # V010
                 "action_rules": True, "shortcut": True, "tactics": True, "auto_decorate": True,
                 "fuzzy_enemy_info": True, "map_draw": True, "location_tools": True, "surrender_talk": True},
    # ---- V010
    "arma_dir": "",
    "limits": {"vehicle": {"every_s": 300, "alive": 1, "far_m": 1000}, "crate": {"every_s": 180}, "resupply": {"every_s": 180},
               "medic": {"busy_s": 480}, "engineers": {"busy_s": 480}, "transport": {"busy_s": 600},
               "soldiers": {"max_total": 4, "every_s": 120}},
    "tactics": {"difficulty": 0.6, "every_s": 12, "min_task_s": 120, "range_m": 1500, "warn_gap_s": 120, "recovery_s": 60,
                "max_squad_damage": 0.55},
    "verify_every_s": 5, "stall_after_s": 100, "task_attempts": 2, "default_task_minutes": 10,
    "consult_timeout_s": 45,
    "governor": {"max_active_tasks": 3, "force_actions_per_window": 5, "window_s": 300,
                 "hint_min_gap_s": 40, "max_ai_units": 70,
                 "friendly_per_window": 2, "friendly_window_s": 600, "encounter_min_gap_s": 480},
    # ---- V007 quiet radio / chatter
    "radio_max_words": 30, "gm_max_words": 40, "radio_min_gap_s": 45, "contact_quiet_m": 150,
    "npc_chatter_every_min": [8, 15], "duplicate_task_window_s": 300,
    "hq_persona": {"name": "Captain Lena Varga", "callsign": "Overlord",
                   "personality": ("Calm, warm and dry-humoured; has run this sector for months and knows the "
                                   "players by name. Gets audibly tense when people are hurt, relieved when they "
                                   "make it. Small human details now and then (cold coffee, a long shift). "
                                   "Says 'stand by, checking' instead of guessing. Never robotic.")},
    "pilots": [{"callsign": "Hawk 2-1", "name": "Lt. Danny Reyes"}, {"callsign": "Hawk 2-2", "name": "Lt. Sam Okafor"}],
    "log_dir": "logs",
}


def load_config(path: Path | None = None) -> dict:
    path = path or ROOT / "config.json"
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    if not cfg["rpt_dir"]:
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            cfg["rpt_dir"] = str(Path(local) / "Arma 3")
    for k in ("features", "temperatures", "governor", "hq_persona", "models", "map_culture", "ambience", "limits", "tactics"):
        merged = dict(DEFAULT_CONFIG[k])
        merged.update(cfg.get(k) or {})
        cfg[k] = merged
    for k in ("trace_path", "db_path", "skills_dir", "log_dir", "world_db", "wishlist_path"):
        if not os.path.isabs(cfg[k]):
            cfg[k] = str(ROOT / cfg[k])
    return cfg


_SECRETS: set = set()


def load_api_key(cfg) -> tuple[Optional[str], str]:
    name = cfg["api_key_env"]
    if os.environ.get(name):
        _SECRETS.add(os.environ[name])
        return os.environ[name], f"environment variable {name}"
    for rel in cfg["api_key_fallback_files"]:
        p = (ROOT / rel).resolve()
        if not p.exists():
            continue
        for m in re.finditer(r'(?:set\s+"?)?' + name + r'\s*=\s*"?([^"\r\n]+)"?', p.read_text(errors="replace"), re.I):
            key = m.group(1).strip()
            if key and "put-your-key" not in key.lower() and "paste" not in key.lower():
                _SECRETS.add(key)
                return key, f"{p.name} (read at runtime, not copied)"
    return None, "not found"


def redact(s: str) -> str:
    for k in _SECRETS:
        s = s.replace(k, "***")
    return s


_print_lock = threading.Lock()
COLORS = {"director": "\033[96m", "chat": "\033[92m", "hq": "\033[92m", "npc": "\033[93m", "gm": "\033[95m",
          "skill": "\033[94m", "system": "\033[90m", "warn": "\033[91m", "game": "\033[35m", "order": "\033[33m",
          "think": "\033[37m", "op": "\033[1;36m", "RESET": "\033[0m"}
if os.name == "nt":
    os.system("")
QUIET = False
PRINTER = None   # V006: zeus6.console.AsyncPrinter - agents never block on the console window


def cprint(role: str, msg: str) -> None:
    if QUIET:
        return
    ts = time.strftime("%H:%M:%S")
    col, rst = COLORS.get(role, ""), COLORS["RESET"]
    text = redact(str(msg))
    if PRINTER is not None:
        if role == "hb":                      # heartbeat: log file only
            PRINTER.put(None, f"{ts} [HB      ] {text}")
            return
        PRINTER.put(f"{col}{ts} [{role.upper():<8}]{rst} {text}", f"{ts} [{role.upper():<8}] {text}")
        return
    with _print_lock:
        try:
            print(f"{col}{ts} [{role.upper():<8}]{rst} {text}", flush=True)
        except UnicodeEncodeError:
            print(f"{ts} [{role.upper():<8}] {text.encode('ascii', 'replace').decode()}", flush=True)


# USD per 1M tokens: (input cache-miss, output, input cache-hit). DeepSeek peak prices; off-peak is half.
MODEL_PRICE = {"deepseek-flash": (0.30, 1.20, 0.006), "deepseek-v4-pro": (1.32, 3.96, 0.044), "deepseek-v4-flash": (0.30, 1.20, 0.006)}


class ZeusTrace:
    def __init__(self, path: Path):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._start = time.time()
        self._cost: dict = {}
        self._calls: dict = {}

    def _write(self, rec):
        with self._lock:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(redact(json.dumps(rec, default=str)) + "\n")

    def record(self, agent, trigger, tools, latency, tok_in, tok_out, model, meta=None, cached=0):
        pi, po, pc = MODEL_PRICE.get(model, MODEL_PRICE["deepseek-flash"])
        cached = min(cached or 0, tok_in)
        cost = ((tok_in - cached) * pi + cached * pc + tok_out * po) / 1_000_000
        with self._lock:
            self._cost[agent] = self._cost.get(agent, 0.0) + cost
            self._calls[agent] = self._calls.get(agent, 0) + 1
        self._write({"ts": time.strftime("%H:%M:%S"), "agent": agent, "trigger": trigger, "tools": tools,
                     "latency_s": round(latency, 2), "tok_in": tok_in, "tok_out": tok_out,
                     "cached": cached, "cost_usd": round(cost, 5), "model": model, "meta": meta})

    def event(self, **rec):
        self._write({"ts": time.strftime("%H:%M:%S"), **rec})

    def summary(self) -> dict:
        with self._lock:
            tc = sum(self._cost.values())
            em = (time.time() - self._start) / 60
            return {"elapsed_min": round(em, 1), "total_calls": sum(self._calls.values()),
                    "total_cost_usd": round(tc, 4), "proj_2h_usd": round(tc / max(em, 0.1) * 120, 2),
                    "per_agent": {k: {"calls": self._calls[k], "cost": round(v, 4)} for k, v in self._cost.items()}}


class Assembler:
    def __init__(self):
        self._buf: dict = {}

    def feed(self, key, idx, total, chunk):
        b = self._buf.setdefault(key, {})
        if idx == 0:
            b.clear()
        b[idx] = chunk
        if len(b) >= total:
            raw = "".join(b[i] for i in range(total) if i in b)
            b.clear()
            try:
                return json.loads(raw)
            except Exception:
                return None
        return None


STRIP_TS = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}(?:\.\d+)?\s+")


class RptTail(threading.Thread):
    def __init__(self, rpt_dir, out):
        super().__init__(daemon=True)
        self.rpt_dir, self.out, self._cur = rpt_dir, out, None

    def _newest(self):
        fs = glob.glob(os.path.join(self.rpt_dir, "*.rpt"))
        return Path(max(fs, key=os.path.getmtime)) if fs else None

    def run(self):
        handle, last = None, 0.0
        while True:
            now = time.time()
            if now - last > 5:
                last = now
                n = self._newest()
                if n and n != self._cur:
                    if handle:
                        handle.close()
                    self._cur = n
                    handle = open(n, encoding="utf-8", errors="replace")
                    handle.seek(0, os.SEEK_END)
                    cprint("system", f"tailing {n.name}")
            if handle is None:
                time.sleep(1)
                continue
            line = handle.readline()
            if not line:
                time.sleep(0.05)
                continue
            line = STRIP_TS.sub("", line.rstrip("\r\n")).strip()
            if len(line) >= 2 and line[0] == '"' and line[-1] == '"':
                line = line[1:-1].replace('""', '"')
            if line.startswith(("AIZ", "Error", "File ")):
                self.out.put(line)
            elif "xtension" in line and ("aizeus" in line.lower() or "allExtension" in line):
                self.out.put("AIZ_EXTLOG " + line)          # V009b: Arma's own message about loading the DLL


# =====================================================================
# FAST BRIDGE (V010: three channels, stateless DLL, gap resend)
# =====================================================================
def default_dll_dir():
    """The folder the aizeus extension reads (%LOCALAPPDATA%\\AIZeus\\bridge). Also the target of the
    <Arma 3>\\aizeus_cmd junction (file-patching channel)."""
    base = os.environ.get("AIZEUS_BRIDGE_DIR")
    if base:
        return Path(base)
    la = os.environ.get("LOCALAPPDATA")
    return Path(la) / "AIZeus" / "bridge" if la else None


def strip_sqf_comments(code: str) -> str:
    """// and /* */ comments out, strings untouched. The DLL and inbox channels run `compile` on the raw text
    (no preprocessor), so a comment written by a model or a skill must never reach them."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        if c in "\"'":                       # SQF string: a doubled quote is an escaped quote
            j = i + 1
            while j < n:
                if code[j] == c:
                    if j + 1 < n and code[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            out.append(code[i:j + 1])
            i = j + 1
        elif code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
        elif code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif code.startswith("#line", i) or (c == "#" and (i == 0 or code[i - 1] == "\n")):
            j = code.find("\n", i)              # preprocessor lines can't be compiled either
            i = n if j < 0 else j
        else:
            out.append(c)
            i += 1
    return "".join(out)


class Bridge:
    """V010: every command goes out on ALL channels; the mission runs batch N from whichever channel has it first
    and its counter only goes up, so nothing ever runs twice:
      dll   - %LOCALAPPDATA%\\AIZeus\\bridge\\c_N.sqf, read by aizeus_x64.dll with plain file I/O (no engine cache)
      root  - the same folder through the <Arma 3>\\aizeus_cmd junction (file patching from the game folder)
      inbox - inbox.sqf in both folders: one file whose CONTENT changes ([[n,"code"],...], the last 24 batches)
      file  - <mission>\\aizeus5\\c_N.sqf (the V5 importer; kept so a restarted mission can find its place)
    The extension folder is cleaned at start and a command file there is deleted once the mission ran it
    (the DLL itself is read-only). If the mission reports AIZ5_GAP N (it never saw batch N while later ones were
    there), the batch is sent again under a new number."""

    INBOX_KEEP = 24

    def __init__(self, mission_dir, timeout=8.0, dll_dir="auto"):
        self.dir = Path(mission_dir) / "aizeus5"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.dll_dir = default_dll_dir() if dll_dir == "auto" else (Path(dll_dir) if dll_dir else None)
        if self.dll_dir is not None:
            try:
                self.dll_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.dll_dir = None
        self.mode = None                     # the channel that delivered last: dll | root | inbox | file
        self.timeout = timeout
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._n = self._next_n()
        self.batches: dict = {}
        self.replies: dict = {}
        self.actions: dict = {}
        self.bodies: dict = {}               # n -> (code, label, spawn) until the mission ran it (for resends)
        self.inbox: list = []                # [(n, body)]
        self.resent: dict = {}               # old n -> new n
        self.heartbeat_at = 0.0
        self._qn = 0
        self.notice = ""
        self._clean_dll_dir()
        for d in self._dirs():
            try:
                (d / "probe.sqf").write_text('diag_log "AIZ5_DIAG probe ok";\n', encoding="utf-8")
            except OSError:
                pass
        self._write_inbox()

    def _dirs(self):
        return [self.dir] + ([self.dll_dir] if self.dll_dir is not None else [])

    def _next_n(self):
        hi = 0
        for f in [f for d in self._dirs() for f in d.glob("c_*.sqf")]:
            m = re.match(r"c_(\d+)\.sqf$", f.name)
            if m:
                hi = max(hi, int(m.group(1)))
        return hi + 1

    def _clean_dll_dir(self):
        """Old commands in the extension folder are from an earlier session: never run them (numbering still
        continues above them, see _next_n)."""
        if self.dll_dir is None:
            return
        for f in list(self.dll_dir.glob("c_*.sqf")) + list(self.dll_dir.glob(".c_*.tmp")):
            try:
                f.unlink()
            except OSError:
                pass

    def alive(self, max_age=25):
        return time.time() - self.heartbeat_at < max_age

    def resync(self, engine_expects: int, mode: str | None = None):
        with self._lock:
            if engine_expects > self._n:
                self._n = engine_expects
            self.heartbeat_at = time.time()
        if mode:
            self.set_mode(mode)
        self._prune_dll(engine_expects)

    def _prune_dll(self, engine_expects: int, min_age_s: float = 30):
        """Commands the mission will never read (below its counter: skipped at mission start, or run through another
        channel) are removed from the extension folder."""
        if self.dll_dir is None:
            return
        now = time.time()
        for f in self.dll_dir.glob("c_*.sqf"):
            m = re.match(r"c_(\d+)\.sqf$", f.name)
            try:
                if m and int(m.group(1)) < engine_expects and now - f.stat().st_mtime > min_age_s:
                    f.unlink()
            except OSError:
                pass

    def set_mode(self, mode: str) -> bool:
        """Records which channel the mission is reading (status only; every channel is always written).
        Returns True if it changed."""
        mode = {"files": "file"}.get(mode, mode)
        with self._lock:
            if mode == self.mode:
                return False
            self.mode = mode
        return True

    def targets(self):
        return self._dirs()

    @staticmethod
    def _atomic(path: Path, text: str):
        tmp = path.with_name("." + path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        for _ in range(25):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:          # Arma or OneDrive may hold the file for a moment
                time.sleep(0.02)
        try:
            path.write_text(text, encoding="utf-8")
            return True
        except OSError:
            return False

    def _write_inbox(self):
        text = "[" + ",".join(f'[{n},"{b.replace(chr(34), chr(34) * 2)}"]' for n, b in self.inbox) + "]"
        for d in self._dirs():
            try:
                self._atomic(d / "inbox.sqf", text)
            except OSError:
                pass

    def send(self, code: str, label: str = "", spawn: bool = False) -> int:
        code = strip_sqf_comments(code)
        with self._lock:
            n = self._n
            self._n += 1
            self.batches[n] = {"lines": [], "end": False, "done": not spawn, "spawn": spawn, "label": label, "active": False}
            self.bodies[n] = (code, label, spawn)
            if len(self.bodies) > 300:
                for k in sorted(self.bodies)[:100]:
                    self.bodies.pop(k, None)
        body = (f"[] spawn {{\n{code}\n    diag_log \"AIZ5_DONE {n}\";\n}};\n" if spawn else code + "\n")
        for d in self.targets():
            try:
                self._atomic(d / f"c_{n}.sqf", body)
            except OSError:
                pass
        with self._lock:
            self.inbox = (self.inbox + [(n, body)])[-self.INBOX_KEEP:]
            self._write_inbox()
        return n

    def resend(self, n: int):
        """AIZ5_GAP n: the mission skipped batch n. Send it again (once) under a new number."""
        with self._lock:
            body = self.bodies.pop(n, None)
            if body is None or n in self.resent:
                return None
        m = self.send(body[0], f"resend {n}: {body[1]}"[:80], spawn=body[2])
        with self._cv:
            self.resent[n] = m
            self._cv.notify_all()
        return m

    def _consumed(self, n):
        self.bodies.pop(n, None)
        if self.dll_dir is not None:
            try:
                (self.dll_dir / f"c_{n}.sqf").unlink()
            except OSError:
                pass

    def on_marker(self, kind, n):
        with self._cv:
            b = self.batches.setdefault(n, {"lines": [], "end": False, "done": False, "spawn": False, "label": "", "active": False})
            if kind == "BEGIN":
                b["active"] = True
            elif kind == "END":
                b["end"] = True
                b["active"] = b["spawn"] and not b["done"]
                self._consumed(n)
            elif kind == "DONE":
                b["done"], b["active"] = True, False
            self._cv.notify_all()
            if len(self.batches) > 400:
                for k in sorted(self.batches)[:150]:
                    self.batches.pop(k, None)

    def on_line(self, line):
        with self._cv:
            for b in self.batches.values():
                if b.get("active") and len(b["lines"]) < 12:
                    b["lines"].append(line[:300])
                    if line.startswith(("Error", "File ")) and "err_t" not in b:
                        b["err_t"] = time.time()
            self._cv.notify_all()

    def _follow(self, n):
        """The batch number that really carries batch n (n itself, or its resend)."""
        seen = set()
        while n in self.resent and n not in seen:
            seen.add(n)
            n = self.resent[n]
        return n

    def wait(self, n, timeout, until="end") -> dict:
        end = time.time() + timeout
        key = "end" if until == "end" else "done"
        with self._cv:
            while not self.batches.get(self._follow(n), {}).get(key):
                left = end - time.time()
                if left <= 0:
                    break
                self._cv.wait(left)
            b = self.batches.get(self._follow(n), {"lines": [], "end": False, "done": False})
            return {"end": b["end"], "done": b["done"], "lines": list(b["lines"])}

    def on_reply(self, qid, data):
        with self._cv:
            self.replies[qid] = data
            self._cv.notify_all()

    def on_action(self, aid, rec):
        with self._cv:
            if rec.get("event") in ("end", "reject"):
                self.actions[aid] = rec
                self._cv.notify_all()

    def wait_action(self, aid, timeout):
        end = time.time() + timeout
        with self._cv:
            while aid not in self.actions:
                left = end - time.time()
                if left <= 0:
                    return None
                self._cv.wait(left)
            return self.actions.pop(aid)

    def query(self, expr: str, timeout: float | None = None, spawn: bool = False):
        """Evaluate an SQF expression in the mission and return its JSON value.
        Errors are detected from the engine log between BEGIN and END - no blind timeouts."""
        timeout = timeout or self.timeout
        with self._lock:
            self._qn += 1
            qid = f"Q{self._qn}_{int(time.time()) % 100000}"
        n = self.send(f'["{qid}", ({expr})] call AIZ5_fnc_reply;', f"query {qid}", spawn=spawn)
        end = time.time() + timeout
        with self._cv:
            while qid not in self.replies:
                b = self.batches.get(self._follow(n), {})
                errs = [ln for ln in b.get("lines", []) if ln.startswith(("Error", "File "))]
                finished = b.get("done") if spawn else b.get("end")
                if finished and (errs or time.time() > b.setdefault("_grace", time.time() + 1.0)):
                    return {"ok": False, "error": "script error" if errs else "no reply", "details": errs[:3]}
                # V011: a script error stops the batch before AIZ5_END - report it as a script error after 1.5 s,
                # not as "mission did not read the command" (V010 made the Director believe the game was paused)
                if errs and not finished and time.time() - b.get("err_t", time.time()) > 1.5:
                    return {"ok": False, "error": "script error in the mission (a code bug, not a paused game)", "details": errs[:3]}
                left = end - time.time()
                if left <= 0:
                    seen = b.get("end", False)
                    return {"ok": False, "error": "mission busy - no answer in time" if seen else
                            "mission did not read the command (not running / paused?)"}
                self._cv.wait(min(left, 0.25))
            return self.replies.pop(qid)


# =====================================================================
# WORLD STATE
# =====================================================================
class WorldState:
    def __init__(self):
        self._lock = threading.RLock()
        self.world, self.state, self.terrain, self.tension = {}, {}, {}, {}
        self.skill_snap: dict = {}
        self.places: list = []            # [name, type, [x,y]]
        self.base: list | None = None
        self.transports: dict = {}        # task -> {vehicle, stage, note, t}
        self.placed: dict = {}            # group key -> {side, units, posture, pos}
        self.npcs: dict = {}              # npc key -> {name, persona, knowledge}
        self.sites: dict = {}             # V006: site id (S1..) -> {pos, purpose, ...} from find_site
        self.supports: dict = {}          # V006: support task id -> {group, vehicle, stage, note}
        self.markers: list = []           # V007: map markers the players placed [{text, type, color, pos}]
        self._markers_t = 0.0
        self.events: list = []
        self.last_t = 0.0
        self.query = None                 # set by the app: query(expr) for on-demand lookups

    def ingest(self, tag, data):
        with self._lock:
            if tag == "AIZEUS_WORLD":
                self.world = data
            elif tag == "AIZEUS_STATE":
                self.state, self.last_t = data, time.time()
            elif tag == "AIZEUS_TERRAIN":
                self.terrain = data
            elif tag == "AIZEUS_TENSION":
                self.tension = data

    def snapshot(self) -> dict:
        with self._lock:
            return {"world": dict(self.world), "state": dict(self.state), "terrain": dict(self.terrain),
                    "tension": dict(self.tension), "skill": dict(self.skill_snap)}

    def ready(self) -> bool:
        with self._lock:
            return bool(self.state) and self.state.get("playerCount", 0) > 0

    def players(self) -> list:
        with self._lock:
            return list(self.state.get("players") or [])

    def push_event(self, ev):
        with self._lock:
            self.events = (self.events + [ev])[-40:]

    # ---------------------------------------------------------- places / base
    def ensure_places(self):
        if self.places or not self.query:
            return
        r = self.query("call AIZ5_fnc_places")
        if isinstance(r, dict) and r.get("places"):
            with self._lock:
                self.places = r["places"]

    def ensure_base(self):
        if self.base or not self.query:
            return self.base
        r = self.query("call AIZ5_fnc_base")
        if isinstance(r, list) and len(r) >= 2:
            self.base = [float(r[0]), float(r[1])]
        return self.base

    def places_near(self, pos, n=6):
        self.ensure_places()
        out = []
        for p in self.places:
            d = math.dist(pos[:2], p[2][:2])
            b = (math.degrees(math.atan2(p[2][0] - pos[0], p[2][1] - pos[1])) + 360) % 360
            out.append((d, p[0], p[1], p[2], b))
        out.sort()
        return out[:n]

    def refresh_markers(self, max_age=20.0) -> list:
        """V007: the players' own map markers ("the hill marked with OPFOR markers")."""
        if self.query and time.time() - self._markers_t > max_age:
            self._markers_t = time.time()
            r = self.query("call AIZ7_fnc_markers")
            if isinstance(r, dict) and r.get("ok"):
                with self._lock:
                    self.markers = r.get("markers") or []
        with self._lock:
            return list(self.markers)

    def marker_pos(self, word):
        w = str(word).strip().lower()
        try:
            self.refresh_markers()
        except Exception:
            pass
        with self._lock:
            ms = list(self.markers)
        for test in (lambda m: str(m.get("text", "")).lower() == w,
                     lambda m: w and w in str(m.get("text", "")).lower(),
                     lambda m: w and w in str(m.get("type", "")).lower(),
                     lambda m: w in ("enemy", "opfor", "hostile") and str(m.get("type", "")).lower().startswith("o_")):
            for m in ms:
                if test(m):
                    return [float(m["pos"][0]), float(m["pos"][1])]
        return None

    def objectives(self) -> list:
        """V014: live from the mission (the V2/V3 state export that filled skill_snap is off since V012 - the verifier saw
        'objective missing' for an objective that existed), cached 5 s; the old snapshot as a fallback."""
        now = time.time()
        if self.query and now - getattr(self, "_obj_t", 0) > 5:
            try:
                r = self.query("call AIZ3_fnc_qObjectives")
                if isinstance(r, dict) and isinstance(r.get("objectives"), list):
                    self._obj_cache = r["objectives"]
                    self._obj_t = now
            except Exception:  # noqa: BLE001
                pass
        cache = getattr(self, "_obj_cache", None)
        if cache is not None:
            return list(cache)
        with self._lock:
            return list(self.skill_snap.get("objectives") or [])

    # ---------------------------------------------------------- locations
    def resolve(self, v, offset_m=0.0, offset_bearing=0.0):
        """Location reference -> [x, y].  Accepts [x,y], 'place:Telos' or just 'Telos', 'player:<name>',
        'players', 'HQ'/'base', 'grid:123456', 'objective:<id>'."""
        p = self._resolve(v)
        if p is None:
            return None
        if offset_m:
            p = [p[0] + offset_m * math.sin(math.radians(offset_bearing)), p[1] + offset_m * math.cos(math.radians(offset_bearing))]
        return [round(p[0]), round(p[1])]

    def _resolve(self, v):
        if isinstance(v, dict) and "x" in v and "y" in v:
            v = [v["x"], v["y"]]
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            try:
                return [float(v[0]), float(v[1])]
            except (TypeError, ValueError):
                return None
        if not isinstance(v, str):
            return None
        s = v.strip()
        low = s.lower()
        m = re.fullmatch(r"\[?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]?", s)
        if m:
            return [float(m.group(1)), float(m.group(2))]
        pl = [p for p in self.players() if p.get("pos")]
        if low in ("players", "players_center", "player", "players center"):
            return [sum(p["pos"][0] for p in pl) / len(pl), sum(p["pos"][1] for p in pl) / len(pl)] if pl else None
        if low.startswith("player:"):
            n = low[7:].strip()
            for p in pl:
                if n and (str(p.get("name", "")).lower() == n or n in str(p.get("name", "")).lower()):
                    return [float(p["pos"][0]), float(p["pos"][1])]
            return None
        if low in ("hq", "base", "home", "start", "hq:base"):
            return self.ensure_base()
        if low.startswith("grid:"):
            g = re.sub(r"\D", "", low[5:])
            if len(g) == 6:
                return [int(g[:3]) * 100 + 50.0, int(g[3:]) * 100 + 50.0]
            if len(g) == 8:
                return [int(g[:4]) * 10 + 5.0, int(g[4:]) * 10 + 5.0]
            return None
        if low.startswith("marker:"):
            return self.marker_pos(s[7:])
        if low.startswith("site:"):
            with self._lock:
                st = self.sites.get(s[5:].strip().upper())
            return [float(st["pos"][0]), float(st["pos"][1])] if st else None
        if low.startswith("objective:"):
            oid = s[10:].strip().lower()
            for o in self.objectives():
                if str(o.get("id", "")).lower() == oid or oid in str(o.get("name", "")).lower():
                    return [float(o["pos"][0]), float(o["pos"][1])]
            return None
        an = (getattr(self, "anchors", None) or {}).get(re.sub(r"^(building|inside|road|open):", "", low).strip().upper())
        if an and an.get("pos"):                          # V009: building keys / road ids from find_building / surveys
            return [float(an["pos"][0]), float(an["pos"][1])]
        name = low[6:].strip() if low.startswith("place:") else low
        self.ensure_places()
        with self._lock:
            places = list(self.places) or [[pc[0], pc[1], pc[2]] for pc in (self.world.get("places") or [])]
        for pc in places:
            if str(pc[0]).lower() == name:
                return [float(pc[2][0]), float(pc[2][1])]
        for pc in places:
            if name and name in str(pc[0]).lower():
                return [float(pc[2][0]), float(pc[2][1])]
        return None


# =====================================================================
# MEMORY: notes, beats, ORDERS (persistent until done), OPERATION (timed)
# =====================================================================
MINUTES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:min|mins|minute|minutes)\b", re.I)


class Memory:
    def __init__(self, path, ttl_min=45):
        self._path, self.ttl = Path(path), ttl_min * 60
        self._lock = threading.Lock()
        self._data = {"notes": [], "beats": [], "orders": [], "operation": None}
        if self._path.exists():
            try:
                d = json.loads(self._path.read_text())
                self._data["notes"] = d.get("notes", [])[-20:]
            except Exception:
                pass
        self.operation: dict | None = None

    def _save(self):
        try:
            self._path.write_text(json.dumps({**self._data, "operation": self.operation}, indent=1, default=str))
        except OSError:
            pass

    def note(self, text):
        with self._lock:
            self._data["notes"] = (self._data["notes"] + [{"t": time.strftime("%H:%M"), "text": text}])[-40:]
            self._save()

    def beat(self, kind, detail):
        with self._lock:
            self._data["beats"] = (self._data["beats"] + [{"t": time.strftime("%H:%M"), "kind": kind, "detail": detail}])[-60:]
            self._save()

    def add_order(self, text, who="operator") -> str:
        with self._lock:
            oid = f"O{len(self._data['orders']) + 1}"
            m = MINUTES_RE.search(text)
            self._data["orders"].append({"id": oid, "text": text, "from": who, "ts": time.time(), "status": "open", "log": [],
                                         "time_limit_min": float(m.group(1)) if m else None})
            self._save()
            return oid

    def complete_order(self, oid, summary) -> str:
        with self._lock:
            for o in self._data["orders"]:
                if o["id"] == oid and o["status"] == "open":
                    o["status"], o["summary"] = "done", summary
                    self._save()
                    return f"order {oid} marked done"
            return f"no open order {oid}"

    def order_progress(self, oid, what):
        with self._lock:
            for o in self._data["orders"]:
                if o["id"] == oid:
                    o["log"] = (o.get("log") or [])[-6:] + [what[:120]]
            self._save()

    def open_orders(self) -> list:
        now = time.time()
        with self._lock:
            for o in self._data["orders"]:
                if o["status"] == "open" and now - o["ts"] > self.ttl:
                    o["status"] = "expired"
            return [dict(o) for o in self._data["orders"] if o["status"] == "open"]

    # ---- operation
    def start_operation(self, name, area, minutes, summary) -> dict:
        with self._lock:
            now = time.time()
            self.operation = {"name": name, "area": area, "summary": summary, "started": now,
                              "deadline": now + minutes * 60 if minutes else None, "minutes": minutes,
                              "warned": False, "time_up_sent": False, "status": "active"}
            self._save()
            return self.operation

    def end_operation(self, outcome) -> Optional[dict]:
        with self._lock:
            op = self.operation
            if op:
                op["status"], op["outcome"] = "ended", outcome
                self._save()
            self.operation = None
            return op

    def summary(self):
        notes = self._data["notes"][-8:]
        beats = self._data["beats"][-10:]
        out = []
        if notes:
            out.append("Notes:\n" + "".join(f"  [{n['t']}] {n['text']}\n" for n in notes))
        if beats:
            out.append("Recent actions:\n" + "".join(f"  [{b['t']}] {b['kind']}: {b['detail']}\n" for b in beats))
        return "".join(out) or "(nothing yet)"


# =====================================================================
# MODEL CLIENT
# =====================================================================
class DeepSeekClient:
    API = os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com/anthropic/v1/messages")
    VER = "2023-06-01"

    def __init__(self, api_key):
        self._key = api_key

    def _post(self, payload, timeout=120):
        req = urllib.request.Request(self.API, data=json.dumps(payload).encode(),
                                     headers={"content-type": "application/json", "x-api-key": self._key,
                                              "anthropic-version": self.VER})
        last = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                last = f"API {e.code}: {redact(e.read()[:400].decode(errors='replace'))}"
                if e.code < 500 and e.code != 429:
                    break
            except Exception as e:
                last = redact(str(e))
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(last)

    def create(self, model, max_tokens, system, messages, tools, temperature=None):
        """Tool-calling request. If the reply is cut off at max_tokens (V4 saw directive cycles
        silently doing nothing), retry once with double the room. V006: per-role temperature."""
        body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages, "tools": tools}
        if temperature is not None:
            body["temperature"] = float(temperature)
        r = self._post(body)
        if r.get("stop_reason") == "max_tokens" and not any(b.get("type") == "tool_use" for b in r.get("content", [])):
            body["max_tokens"] = min(16000, max_tokens * 2)
            r = self._post(body)
        return r

    def json_call(self, model, system, payload, max_tokens, temperature=None):
        body = {"model": model, "max_tokens": max_tokens,
                "system": system + "\n\nReply with ONE JSON object inside a ```json code block.",
                "messages": [{"role": "user", "content": json.dumps(payload, default=str)}]}
        if temperature is not None:
            body["temperature"] = float(temperature)
        for _ in range(2):
            r = self._post(body, timeout=180)
            usage = r.get("usage", {})
            if r.get("stop_reason") == "max_tokens" and body["max_tokens"] < 16000:
                body["max_tokens"] = min(16000, body["max_tokens"] * 2)
                continue
            text = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
            v = parse_json_text(text)
            if v is None:
                raise ValueError(f"reply was not a JSON object (stop={r.get('stop_reason')}): {text[:160]!r}")
            return v, usage
        raise ValueError("reply truncated even at 16000 tokens")


def parse_json_text(text: str):
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    t = t[i:j + 1]
    for cand in (t, re.sub(r",\s*([}\]])", r"\1", t)):
        try:
            v = json.loads(cand)
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            continue
    return None


def jitter_minutes(rng):
    return random.uniform(float(rng[0]), float(rng[1])) * 60
