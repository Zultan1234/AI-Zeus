"""Outbound: the only writer of command files (D4 §2.1, ST-3).

Passive: the constructor creates, deletes and rewrites nothing. A command is written as a temporary file and then
renamed to `c_<N>.sqf` in the bridge folder (%LOCALAPPDATA%\\AIZeus\\bridge), the folder the mission's extension
reads. That is the channel V020P's one gated order used in the game (AIZ5_BRIDGE dll, 2026-11-15) [ARMA].

N is the mission's expected-next number from the last `AIZ5_HB` line, advanced locally after each write. A heartbeat
that expects a higher number resynchronises. Until the first heartbeat nothing can be sent.

Each file holds exactly one of the two fixed forms of D1 §8, built by gm.link.sqf.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from pathlib import Path

from gm.link import sqf


@dataclass(frozen=True)
class GateCommand:
    id: str
    epoch: str
    controller: str
    not_after: float
    verb: str
    args: list


@dataclass(frozen=True)
class QueryCommand:
    qid: str
    epoch: str
    query: str
    args: list


class NotReady(Exception):
    """No heartbeat seen yet: the next file number is unknown."""


class Outbound:
    def __init__(self, bridge_dir, journal=None):
        self.dir = Path(bridge_dir)
        self.journal = journal
        self._next = None
        self._lock = threading.Lock()
        self.written: list = []          # (n, text) - for tests and the status report

    # ---------------------------------------------------------------- sequence
    def on_heartbeat(self, seq: int):
        """AIZ5_HB <seq>: the mission expects file <seq> next."""
        with self._lock:
            if self._next is None or int(seq) > self._next:
                self._next = int(seq)

    def reset(self):
        with self._lock:
            self._next = None

    def expected_next(self):
        return self._next

    # ---------------------------------------------------------------- writing
    def _write(self, text) -> int:
        """`text`: the file's text, or a callable n -> text (the V020 tool layer puts its batch number inside)."""
        with self._lock:
            if self._next is None:
                raise NotReady("no AIZ5_HB seen yet")
            n = self._next
            if callable(text):
                text = text(n)
            self.dir.mkdir(parents=True, exist_ok=True)
            final = self.dir / f"c_{n}.sqf"
            tmp = self.dir / f".c_{n}.v021.tmp"
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, final)
            self._next = n + 1
            self.written.append((n, text))
            del self.written[:-200]
        if self.journal is not None:
            self.journal.write("command_file", n=n, text=text)
        return n

    def send_gate(self, cmd: GateCommand) -> int:
        return self._write(sqf.gate_command(cmd.id, cmd.epoch, cmd.controller, cmd.not_after, cmd.verb, cmd.args))

    def send_query(self, q: QueryCommand) -> int:
        return self._write(sqf.query_command(q.qid, q.epoch, q.query, q.args))

    def send_legacy(self, make_text) -> int:
        """2026-11-16 owner decision: V020's own tools run inside V021 (gm/legacy20). Their SQF batches go out here,
        numbered with ours, exactly as V020's Bridge wrote them. `make_text(n)` -> the file text."""
        return self._write(make_text)

    def done(self, n: int):
        """AIZ5_END <n> for a file this agent wrote: the mission has read it, so the file is removed (as V020's Bridge
        did). Only our own files, only after the mission's own end marker; nothing else in the folder is touched."""
        if not any(w[0] == n for w in self.written):
            return
        p = self.dir / f"c_{n}.sqf"
        try:
            p.unlink()
        except OSError:
            pass

    def send_text(self, text: str) -> int:
        """Re-send the exact text of an earlier command (same id: the mission dedups). Refuses anything that is not
        one of the two fixed forms."""
        if sqf.parse_command(text) is None:
            raise ValueError("not a gate or query command")
        return self._write(text)
