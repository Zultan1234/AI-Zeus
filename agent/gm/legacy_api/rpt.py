"""V020's .rpt reader and chunk assembler (zeus5/runtime.py), unchanged and read-only [ARMA].

  RptTail    a thread that follows the newest .rpt in a folder and puts each processed line on a queue. It only
             reads files; it constructs nothing that sends.
  Assembler  joins chunked report lines (AIZ3_fnc_emitChunked) back into one JSON object. Pure.
  STRIP_TS   the regular expression that removes the .rpt timestamp. Pure.
"""
from __future__ import annotations

from zeus5.runtime import STRIP_TS, Assembler, RptTail  # noqa: F401

__all__ = ["RptTail", "Assembler", "STRIP_TS"]
