"""Console output and input (moved from V020P curator/app.py, unchanged)."""
from __future__ import annotations

import os
import sys
import time

HELP = """
  AI Zeus V021. It watches, decides, and ACTS at the level its in-game self-test has licensed:
    L0 watch only | L1 link (queries, self-test) | L2 speaks and directs existing groups | L3 creates and populates
  Host markers (type them the moment something happens; text after them is optional):
    /fun      players started having fun (stunts, racing...)      /funend   the fun stopped
    /boring   it is boring right now     /good   Zeus did/said something good     /bad   ...something bad
  /acting   level, link, actions, self-test, packs, population      /level <0-3>   cap the acting level (admin)
  /selftest [A B C D E]   run the self-test now (default all)        /selftest table   its last result
  /populate [light|medium|heavy|off]   the home-area population      /say <text>   one Zeus line in global chat
  /v20 <order>   V020's tools carry out an order (as the operator)   /v20 status | /v20 tools | /v20 tool <name> {json}
  /phase    what Zeus thinks is happening now (phase, quiet time, stand-down)
  /decisions   Zeus's last decisions          /why <Dn>   the full record of one decision
  /mind     the model: on or off, calls, cost, response times
  /status   full control report (what runs, what is switched off, what is unknown)
  /census   the last census of non-player groups and vehicles, and what changed
  /chat     the last chat lines it heard (with channel; engine callouts are dropped)
  /note <text>   write a note into the session journal
  /journal  where the journal file is
  /help  /quit
"""

ROLE_COL = {"warn": "\033[91m", "ok": "\033[92m", "sys": "\033[90m", "game": "\033[35m", "RESET": "\033[0m"}
if os.name == "nt":
    os.system("")


def say(role: str, text: str):
    ts = time.strftime("%H:%M:%S")
    col, rst = ROLE_COL.get(role, ""), ROLE_COL["RESET"]
    try:
        print(f"{col}{ts} [{role.upper():<4}]{rst} {text}", flush=True)
    except UnicodeEncodeError:
        print(f"{ts} [{role.upper():<4}] {text.encode('ascii', 'replace').decode()}", flush=True)


def stdin_reader(q):
    try:
        for ln in sys.stdin:
            q.put(ln.strip())
    except Exception:
        pass
