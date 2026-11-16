"""The line formats of the .rpt (moved from V020P curator/sensing.py, unchanged).

The regular expressions in the first block are copies of zeus_v020.py's; tests_gm/test_curator_p0.py checks that
they stay identical (RD14). V021's own `AIZG_` prefixes (WP1) are at the end; an unknown `AIZG_` line is journaled as an alarm.
"""
from __future__ import annotations

import re

# ---- copied verbatim from zeus_v020.py (checked by tests) ---------------------------------------------------------
CHUNKED = re.compile(r"^(AIZEUS_(?:WORLD|STATE|TERRAIN|ASSETS|TENSION))\s+(\d+)\s+(\d+)\s(.*)$")
AIZ_CHUNK = re.compile(r"^(AIZ5_(?:RES|EVT)|AIZ3_(?:ACT|SNAP|EVT))\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
MARK_RE = re.compile(r"^AIZ5_(BEGIN|END|DONE)\s+(\d+)")
HB_RE = re.compile(r"^AIZ5_(?:HB|READY)\s+(\d+)(?:\s+(dll|root|inbox|file|files|none))?")
BRIDGE_RE = re.compile(r"^AIZ5_BRIDGE\s+(dll|root|inbox|file|files)\s*(.*)$")
GAP_RE = re.compile(r"^AIZ5_GAP\s+(\d+)")
CHAT_RE = re.compile(r"^AIZEUS_CHAT\s+(.*?)\|(.*?)(?:\|(-?\d+))?(?:\|(\d+))?(?:\|(\d+))?(?:\|(\d+))?$")
CALLOUT_RE = re.compile(
    r"^\s*(\d+\s*-\s*\w[\w ]*"                                   # "2 - Regroup", "1 - Cease fire"
    r"|contact\s*[-,].*|injured\.?|i'?m hit\.?|man down\.?|reloading\.?|out of ammo\.?|ready( to fire)?\.?|covering\.?"
    r"|moving\.?|target down\.?|enemy (man|infantry|vehicle|armor|soldier).*|report (position|status)\.?|grid:? ?\d+.*"
    r"|.*\b\d+\s*m\s*-\s*(front|back|left|right|bearing \d+)\b.*|(engage|fire|cease fire|hold fire|fall back|regroup|stop|go)( .{0,20})?!?"
    r"|(roger|copy|affirmative|negative)\.?)\s*$", re.I)
SCRIPT_ERR = re.compile(r"^(Error in expression|Error position|Error (?!:)|File .*line \d+)")
CHANNELS = {"0": "global", "1": "side", "2": "command", "3": "group", "4": "vehicle", "5": "direct"}
# ---- V020P control-plane lines (aizeus20p*.sqf) -------------------------------------------------------------------
AIZP_CHUNK = re.compile(r"^(AIZP_(?:STATUS|CENSUS|SITUATION))\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
AIZP_EPOCH = re.compile(r"^AIZP_EPOCH\s+(\S+)(?:\s+(-?\d+))?")
AIZ3_HB = re.compile(r"^AIZ3_HB\s+(\d+)\s+(-?\d+)\s+(\S+)")
# ---- V021 lines (aizeus21_*.sqf): "<prefix> <key> <i> <n> <json chunk>", written by AIZ3_fnc_emitChunked (D4 §2.3) -
AIZG_KINDS = ("HB", "CLAIM", "ACK", "REF", "END", "RUN", "Q", "TAGS", "PACKS", "ERR")
AIZG_CHUNK = re.compile(r"^AIZG_(HB|CLAIM|ACK|REF|END|RUN|Q|TAGS|PACKS|ERR)\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
AIZG_ANY = re.compile(r"^AIZG_")
