"""SQF literals for command files (D4 §2.1).

`encode` turns plain Python data into an SQF literal that can only be data: strings are double-quoted with every
inner quote doubled, control characters are refused, numbers must be finite. Nothing else is accepted, so no
argument can change the grammar of a command (ST-4).

`decode` is the inverse for the forms `encode` produces. The simulator and the tests use it to read command files
back; the agent itself never needs it.
"""
from __future__ import annotations

import math
import re

MAX_DEPTH = 4
MAX_LEN = 4000
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class EncodeError(ValueError):
    pass


def _enc(v, depth: int) -> str:
    if depth > MAX_DEPTH:
        raise EncodeError("nesting deeper than 4")
    if v is None:
        return '""'
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        if abs(v) >= 10 ** 9:
            raise EncodeError("number out of range")
        return str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise EncodeError("number is not finite")
        if abs(v) >= 1e9:
            raise EncodeError("number out of range")
        r = f"{v:.4f}".rstrip("0").rstrip(".")
        return "0" if r in ("", "-0") else r
    if isinstance(v, str):
        if _CTRL.search(v):
            raise EncodeError("control character in a string")
        return '"' + v.replace('"', '""') + '"'
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_enc(x, depth + 1) for x in v) + "]"
    raise EncodeError(f"type {type(v).__name__} cannot be sent")


def encode(value) -> str:
    out = _enc(value, 0)
    if len(out) > MAX_LEN:
        raise EncodeError(f"literal longer than {MAX_LEN} characters")
    return out


# ---------------------------------------------------------------- the two fixed command forms (D1 §8)
def gate_command(id_: str, epoch: str, controller: str, not_after: float, verb: str, args: list) -> str:
    return f"[1,{encode(id_)},{encode(epoch)},{encode(controller)},{encode(float(not_after))},{encode(verb)},{encode(list(args))}] call AIZ21_fnc_gate;"


def query_command(qid: str, epoch: str, query: str, args: list) -> str:
    return f"[1,{encode(qid)},{encode(epoch)},{encode(query)},{encode(list(args))}] call AIZ21_fnc_query;"


_STR = r'"(?:[^"]|"")*"'
_NUM = r"-?\d+(?:\.\d+)?(?:e-?\d+)?"
GATE_RE = re.compile(r"^\[1,(" + _STR + r"),(" + _STR + r"),(" + _STR + r"),(" + _NUM + r"),(" + _STR + r"),(\[.*\])\] call AIZ21_fnc_gate;$", re.S)
QUERY_RE = re.compile(r"^\[1,(" + _STR + r"),(" + _STR + r"),(" + _STR + r"),(\[.*\])\] call AIZ21_fnc_query;$", re.S)


def decode(text: str):
    """SQF literal (as produced by `encode`) -> Python value. Raises ValueError on anything else."""
    pos = 0
    s = text

    def ws():
        nonlocal pos
        while pos < len(s) and s[pos] in " \t\r\n":
            pos += 1

    def val():
        nonlocal pos
        ws()
        if pos >= len(s):
            raise ValueError("unexpected end")
        c = s[pos]
        if c == '"':
            pos += 1
            buf = []
            while True:
                if pos >= len(s):
                    raise ValueError("unterminated string")
                if s[pos] == '"':
                    if pos + 1 < len(s) and s[pos + 1] == '"':
                        buf.append('"')
                        pos += 2
                        continue
                    pos += 1
                    return "".join(buf)
                buf.append(s[pos])
                pos += 1
        if c == "[":
            pos += 1
            out = []
            ws()
            if pos < len(s) and s[pos] == "]":
                pos += 1
                return out
            while True:
                out.append(val())
                ws()
                if pos < len(s) and s[pos] == ",":
                    pos += 1
                    continue
                if pos < len(s) and s[pos] == "]":
                    pos += 1
                    return out
                raise ValueError("bad array")
        if s.startswith("true", pos):
            pos += 4
            return True
        if s.startswith("false", pos):
            pos += 5
            return False
        m = re.compile(_NUM).match(s, pos)
        if not m:
            raise ValueError(f"unexpected {s[pos:pos + 10]!r}")
        pos = m.end()
        t = m.group(0)
        return float(t) if ("." in t or "e" in t) else int(t)

    v = val()
    ws()
    if pos != len(s):
        raise ValueError("trailing text")
    return v


def parse_command(text: str) -> dict | None:
    """A command file's text -> {"form": "gate"|"query", ...fields} or None when it is neither form."""
    m = GATE_RE.match(text.strip())
    if m:
        try:
            return {"form": "gate", "id": decode(m.group(1)), "epoch": decode(m.group(2)),
                    "controller": decode(m.group(3)), "not_after": float(decode(m.group(4))),
                    "verb": decode(m.group(5)), "args": decode(m.group(6))}
        except ValueError:
            return None
    m = QUERY_RE.match(text.strip())
    if m:
        try:
            return {"form": "query", "qid": decode(m.group(1)), "epoch": decode(m.group(2)),
                    "query": decode(m.group(3)), "args": decode(m.group(4))}
        except ValueError:
            return None
    return None
