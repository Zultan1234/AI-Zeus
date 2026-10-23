"""V006 console fix.

V5 symptom: in Arma, Comms "did nothing" until you alt-tabbed to the console window.
Cause: Windows console QuickEdit mode. One click in the console window (for example
when you typed an order) puts it in "Select" mode, and from then on every print()
BLOCKS until you return to the window and press a key. V5 printed from every agent
while holding one shared lock, so the whole agent froze while you were in game.

Fix (both parts, so it cannot happen even if QuickEdit stays on):
  1. QuickEdit is switched off for this window at start-up.
  2. Agents never print directly: lines go to a queue and ONE printer thread writes
     them. A frozen window can only delay the text on screen, never the agent.
Every line is also written to logs/console_<date>.log (no colour codes) so you can
send the log after a play session.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
from pathlib import Path


def disable_quickedit() -> str:
    if os.name != "nt":
        return "not Windows - nothing to do"
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)          # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if not k32.GetConsoleMode(h, ctypes.byref(mode)):
            return "no console mode (not a console window?)"
        new = (mode.value & ~0x0040) | 0x0080   # clear ENABLE_QUICK_EDIT_MODE, set ENABLE_EXTENDED_FLAGS
        k32.SetConsoleMode(h, new)
        return "QuickEdit disabled (clicking the console can no longer freeze the agent)"
    except Exception as e:  # never fatal
        return f"could not change console mode: {e}"


class AsyncPrinter(threading.Thread):
    def __init__(self, log_dir: str | Path | None = None, max_queue: int = 5000):
        super().__init__(daemon=True, name="printer")
        self.q: queue.Queue = queue.Queue()
        self.max_queue = max_queue
        self.dropped = 0
        self._log = None
        if log_dir:
            try:
                d = Path(log_dir)
                d.mkdir(parents=True, exist_ok=True)
                fp = d / f"console_{time.strftime('%Y%m%d_%H%M%S')}.log"
                self._log = open(fp, "a", encoding="utf-8")
                self.log_path = str(fp)
            except OSError:
                self._log = None

    def put(self, coloured: str, plain: str):
        if self.q.qsize() > self.max_queue:
            self.dropped += 1
            return
        self.q.put((coloured, plain))

    def run(self):
        while True:
            coloured, plain = self.q.get()
            if self._log:
                try:
                    self._log.write(plain + "\n")
                    self._log.flush()
                except OSError:
                    pass
            if coloured is None:
                continue
            try:
                sys.stdout.write(coloured + "\n")
                sys.stdout.flush()
            except UnicodeEncodeError:
                sys.stdout.write(plain.encode("ascii", "replace").decode() + "\n")
            except Exception:
                pass

    def drain(self, timeout=2.0):
        end = time.time() + timeout
        while not self.q.empty() and time.time() < end:
            time.sleep(0.02)


def install(rt, log_dir) -> str:
    """Route rt.cprint through a background printer. Returns a status line."""
    msg = disable_quickedit()
    p = AsyncPrinter(log_dir)
    p.start()
    rt.PRINTER = p
    return msg + (f" | console log: {getattr(p, 'log_path', '-')}" if p._log else "")
