"""AI Zeus V022 - one brain on V020's tools, planned operations, an honest HQ, memory per player.

Runs V020's application (zeus_v020.py, unchanged) with:
  * zeus22/brain.py   the Brain replaces the Director and answers the players (one decider);
  * zeus22/app.py     operation.json, the plan, planned events, HQ's knowledge, player memory, console /op ...;
  * zeus22/guard.py   speech guard, new tools, re-sending skipped command files.
Read V022_DESIGN.md. Start with start_v022.bat.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
from zeus22 import app as app22  # noqa: E402
from zeus22.brain import Brain, ChatAgent22  # noqa: E402
from zeus22.guard import patch_bridge  # noqa: E402

VERSION = "V022"


def install():
    z.VERSION = VERSION
    z.DirectorAgent = Brain
    z.ChatAgent = ChatAgent22
    z.Bridge = patch_bridge(z.Bridge)
    orig_build = z.build

    def build(cfg, client):
        ctx = orig_build(cfg, client)
        app22.setup(ctx, cfg)
        return ctx

    z.build = build
    orig_console = z.console_v018

    def console_op(ctx, text):
        r = app22.console(ctx, text)
        return r if r is not None else orig_console(ctx, text)

    z.console_v018 = console_op
    z.HELP = z.HELP + ("\nV022:  /op plan (make the plan from operation.json)  /op plan events (new events, same story)  "
                       "/op start  /op events  /op event E3  /op brief  /op behavior  /op hq  /op file (reload)  /op brain")


if __name__ == "__main__":
    install()
    z.main()
