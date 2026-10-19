"""Static checks on SQF emitted by the translator (defence in depth).

1. Lexical check: balanced brackets/braces/parentheses and strings.
2. Identifier whitelist: every non-local identifier must be one of the few
   SQF commands the translator emits or a whitelisted AIZ3_* function.
   This makes it impossible for a translator bug or a crafted string to
   smuggle arbitrary commands into the engine.
3. Optional `sqflint` parse (if installed). sqflint (0.3.x) predates hashmap
   commands, so it is only run on skill bodies, which never use them, and
   only its *error* lines are reported.

None of this proves engine behaviour - only Arma can do that.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile

from .primitives import ALLOWED_SQF_FUNCTIONS

ALLOWED_COMMANDS = {
    "params", "private", "call", "if", "then", "else", "for", "from", "to", "do", "forEach",
    "select", "count", "pushBack", "format", "min", "max", "floor", "round", "abs", "true", "false",
    "nil", "isEqualTo", "isNotEqualTo", "str",
}
LOCAL_RE = re.compile(r"^_(?:in|x|forEachIndex|(?:i|v|ix)_[a-z][a-z0-9_]{0,30})$")
TOKEN_RE = re.compile(r'"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|&&|\|\||[-+*/%<>=!]=?|[()\[\]{};,]|\s+|.', re.S)


def lexical_check(code: str) -> list[str]:
    errors = []
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for m in TOKEN_RE.finditer(code):
        t = m.group(0)
        if t.startswith('"'):
            if len(t) < 2 or not t.endswith('"'):
                errors.append(f"unterminated string at {m.start()}")
            continue
        if t in "([{":
            stack.append((t, m.start()))
        elif t in ")]}":
            if not stack or stack[-1][0] != pairs[t]:
                errors.append(f"unbalanced '{t}' at {m.start()}")
                return errors
            stack.pop()
        elif t == '"':
            errors.append(f"unterminated string at {m.start()}")
            return errors
    for t, pos in stack:
        errors.append(f"'{t}' opened at {pos} never closed")
    return errors


def identifier_check(code: str) -> list[str]:
    errors = []
    allowed = ALLOWED_COMMANDS | set(ALLOWED_SQF_FUNCTIONS)
    for m in TOKEN_RE.finditer(code):
        t = m.group(0)
        if t.startswith('"') or not re.match(r"^[A-Za-z_]", t):
            continue
        if t.startswith("_"):
            if not LOCAL_RE.match(t):
                errors.append(f"local variable '{t}' does not follow the translator naming scheme")
        elif t not in allowed:
            errors.append(f"identifier '{t}' is not on the SQF whitelist")
    return sorted(set(errors))


def sqflint_check(code: str) -> tuple[bool, list[str]]:
    """Returns (ran, errors). ran=False when sqflint is not installed."""
    exe = shutil.which("sqflint")
    if not exe:
        return False, []
    with tempfile.NamedTemporaryFile("w", suffix=".sqf", delete=False, encoding="utf-8") as f:
        f.write(code)
        path = f.name
    try:
        r = subprocess.run([exe, path], capture_output=True, text=True, timeout=30)
        errs = [ln for ln in (r.stdout + r.stderr).splitlines() if ":error:" in ln]
        return True, errs
    except Exception as e:  # pragma: no cover
        return True, [f"sqflint failed to run: {e}"]
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def check_body(code: str) -> dict:
    lex = lexical_check(code)
    ids = identifier_check(code)
    ran, lint = sqflint_check(code)
    return {"ok": not lex and not ids and not lint, "lexical": lex, "identifiers": ids,
            "sqflint_ran": ran, "sqflint_errors": lint}
