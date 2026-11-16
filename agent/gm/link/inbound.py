"""Inbound: the .rpt tail and line clean-up (moved from V020P curator/app.py, unchanged in behaviour).

The live agent uses V020's RptTail (through gm.legacy_api.rpt), which strips the timestamp and the outer quotes and
hands over only lines that start with AIZ, Error or File. A replay of an old log uses `clean_line` with the same rules.
"""
from __future__ import annotations

import glob
import os

from gm.legacy_api.rpt import STRIP_TS, RptTail  # noqa: F401


def newest_rpt(rpt_dir: str):
    fs = glob.glob(os.path.join(rpt_dir or "", "*.rpt"))
    return max(fs, key=os.path.getmtime) if fs else None


def clean_line(raw: str) -> str:
    """One raw .rpt line -> what RptTail would deliver ("" when it would deliver nothing)."""
    line = STRIP_TS.sub("", raw.rstrip("\r\n")).strip()
    if len(line) >= 2 and line[0] == '"' and line[-1] == '"':
        line = line[1:-1].replace('""', '"')
    return line if line.startswith(("AIZ", "Error", "File ")) else ""


def start_tail(rpt_dir: str, out_queue) -> RptTail:
    """Start the read-only reader that follows the newest .rpt and puts lines on `out_queue`."""
    t = RptTail(rpt_dir, out_queue)
    t.start()
    return t
