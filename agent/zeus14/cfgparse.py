"""A small parser for Arma config text (.hpp / .cpp / .sqe): classes, attributes, arrays, #include."""
from __future__ import annotations

import re
from pathlib import Path

TOKEN = re.compile(r'"(?:[^"]|"")*"|//[^\n]*|/\*.*?\*/|#include\s+"[^"]+"|[A-Za-z_][A-Za-z0-9_]*\[\]|[A-Za-z_][A-Za-z0-9_]*|-?\d+(?:\.\d+)?(?:e-?\d+)?|[{}=;,:]', re.S)


def tokens(path: Path, base: Path) -> list:
    text = path.read_text(encoding="utf-8", errors="replace")
    out = []
    for t in TOKEN.findall(text):
        if t.startswith(("//", "/*")):
            continue
        if t.startswith("#include"):
            inc = re.search(r'"([^"]+)"', t).group(1).replace("\\", "/")
            p = (path.parent / inc)
            if not p.exists():
                p = base / inc
            if p.exists():
                out.extend(tokens(p, base))
            continue
        out.append(t)
    return out


def parse(toks: list, i: int = 0):
    """-> (dict of attributes + '_classes': {name: dict}, next index)."""
    node = {"_classes": {}}
    while i < len(toks):
        t = toks[i]
        if t == "}":
            return node, i + 1
        if t == "class":
            name = toks[i + 1]
            if toks[i + 2] == ";":                         # forward declaration
                i += 3
                continue
            j = i + 2
            if toks[j] == ":":
                j += 2
            assert toks[j] == "{", (name, toks[j:j + 5])
            child, i = parse(toks, j + 1)
            if i < len(toks) and toks[i] == ";":
                i += 1
            node["_classes"][name] = child
            continue
        if i + 1 < len(toks) and toks[i + 1] == "=":
            key = t[:-2] if t.endswith("[]") else t
            if toks[i + 2] == "{":
                vals, j = [], i + 3
                while toks[j] != "}":
                    if toks[j] != ",":
                        vals.append(_val(toks[j]))
                    j += 1
                node[key] = vals
                i = j + 1
            else:
                node[key] = _val(toks[i + 2])
                i += 3
            if i < len(toks) and toks[i] == ";":
                i += 1
            continue
        i += 1
    return node, i


def _val(t):
    if t.startswith('"'):
        return t[1:-1].replace('""', '"')
    try:
        return float(t) if "." in t or "e" in t else int(t)
    except ValueError:
        return t


