"""One controller per mission (moved from V020P curator/lock.py; V021 D1 §6.1, D8 M10).

Two checks, both made at start and again every few seconds while running:
  1. Other agents: every <agents_root>/*/zeus.pid (V006..V020 write one while they run). A pid whose process is alive
     and is a Python process counts as a running controller. V020 cannot see V021 (it only reads its own zeus.pid),
     so V021 must be the one that refuses, and it keeps looking while it runs.
  2. Other prototype or V021 copies: the lock files in %LOCALAPPDATA%\\AIZeus. V021 holds `zeus21.lock`; the scan
     list keeps every older lock name (`curator*.lock` of V020P, `zeus2*.lock` of V021 and later), so a running
     V020P watcher blocks V021 and the other way round (D8 M10). This is the one change from V020P: V020P only read
     its own lock file and let its hand-run tool start beside the watcher; V021 has no hand-run tool.

What this cannot do (stated, not assumed away): if V020 is started AFTER V021, V020 will not refuse. V021 then sees it
on the next re-scan (and in the log, as command traffic it did not send) and raises an alarm.
"""
from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path


class LockError(RuntimeError):
    def __init__(self, conflicts: list):
        self.conflicts = conflicts
        super().__init__("; ".join(c["text"] for c in conflicts))


def process_info(pid: int) -> tuple[bool, str]:
    """(alive, executable name or "") for a pid. Never raises."""
    if pid <= 0:
        return False, ""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                       ctypes.POINTER(wintypes.DWORD)]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False, ""
            try:
                code = wintypes.DWORD()
                k32.GetExitCodeProcess(h, ctypes.byref(code))
                if code.value != 259:                            # STILL_ACTIVE
                    return False, ""
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                name = buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
                return True, Path(name).name if name else ""
            finally:
                k32.CloseHandle(h)
        except Exception:
            return False, ""
    try:
        os.kill(pid, 0)
    except OSError:
        return False, ""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0].decode(errors="replace")
        return True, Path(raw).name
    except OSError:
        return True, ""


def looks_like_python(exe: str) -> bool:
    return exe == "" or "python" in exe.lower()       # unknown name: assume it could be an agent (safe side)


LOCK_SCAN = ("curator*.lock", "zeus2*.lock")          # every lock name of V020P and later; never shrinks (D8 §6)


class ControllerLock:
    def __init__(self, lock_path, agents_root, controller_id: str, agent_dir, proc=process_info, scan=LOCK_SCAN):
        self.lock_path = Path(lock_path)
        self.agents_root = Path(agents_root)
        self.agent_dir = Path(agent_dir)
        self.controller_id = controller_id
        self.proc = proc
        self.scan = tuple(scan)
        self.held = False

    # ------------------------------------------------------------------ what else is running
    def _lock_files(self) -> list:
        out = []
        for pat in self.scan:
            try:
                out += [f for f in self.lock_path.parent.glob(pat) if f not in out]
            except OSError:
                pass
        if self.lock_path not in out:
            out.append(self.lock_path)
        return out

    def curator_pids(self) -> set:
        """Pids holding any lock of the scan list (a V020P watcher, a V021). Such a pid is never a V020 agent: if a
        zeus.pid file names it, Windows reused the number of an agent that has since closed."""
        pids = set()
        files = [f for f in self._lock_files() if f.exists()]
        for f in files:
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
                pid = int(rec.get("pid") or 0)
            except (OSError, ValueError, TypeError):
                continue
            alive, exe = self.proc(pid)
            if alive and looks_like_python(exe) and rec.get("controller"):
                pids.add(pid)
        return pids

    def other_agents(self) -> list:
        out = []
        ours = self.curator_pids()
        try:
            pid_files = sorted(self.agents_root.glob("*/zeus.pid"))
        except OSError:
            pid_files = []
        for pf in pid_files:
            try:
                pid = int(pf.read_text().strip() or 0)
            except (OSError, ValueError):
                continue
            if pid == os.getpid() or pid in ours:
                continue                                 # stale zeus.pid: that number now belongs to the prototype
            alive, exe = self.proc(pid)
            if alive and looks_like_python(exe):
                out.append({"source": str(pf), "pid": pid, "exe": exe,
                            "text": f"{pf.parent.name} is running (pid {pid}, {exe or 'unknown program'}) - stop it first "
                                    f"(its stop_*.bat or close its window). If it is really not running, the pid was "
                                    f"reused by another program: delete {pf} and start again."})
        return out

    def _read_lock(self) -> dict:
        try:
            return json.loads(self.lock_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def other_prototype(self) -> list:
        out = []
        for f in self._lock_files():
            try:
                cur = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(cur, dict) or not cur or cur.get("controller") == self.controller_id:
                continue
            try:
                pid = int(cur.get("pid") or 0)
            except (TypeError, ValueError):
                continue
            alive, exe = self.proc(pid)
            if not (alive and looks_like_python(exe)):
                continue                                 # a dead holder's lock is stale
            if f == self.lock_path:
                text = (f"another Curator prototype holds the lock ({cur.get('agent_dir')}, pid {cur.get('pid')}, "
                        f"since {cur.get('started')})")
            else:
                text = (f"another AI Zeus agent holds {f.name} ({cur.get('agent_dir')}, pid {cur.get('pid')}, "
                        f"since {cur.get('started')}) - stop it first")
            out.append({"source": str(f), "pid": cur.get("pid"), "exe": exe, "text": text})
        return out

    def conflicts(self) -> list:
        return self.other_agents() + self.other_prototype()

    # ------------------------------------------------------------------ take / keep / give back
    def acquire(self) -> dict:
        found = self.conflicts()
        if found:
            raise LockError(found)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"controller": self.controller_id, "pid": os.getpid(), "agent_dir": str(self.agent_dir),
               "host": socket.gethostname(), "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        tmp = self.lock_path.with_name(self.lock_path.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        os.replace(tmp, self.lock_path)                  # a dead holder's lock is simply replaced
        time.sleep(0.05)
        if self._read_lock().get("controller") != self.controller_id:      # two starts at the same moment
            raise LockError([{"source": str(self.lock_path), "pid": None, "exe": "",
                              "text": "another prototype took the lock at the same moment"}])
        self.held = True
        return rec

    def still_ours(self) -> bool:
        return self.held and self._read_lock().get("controller") == self.controller_id

    def release(self):
        if self.still_ours():
            try:
                self.lock_path.unlink()
            except OSError:
                pass
        self.held = False
