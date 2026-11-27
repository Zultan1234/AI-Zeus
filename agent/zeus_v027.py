"""AI Zeus V027_SPUI - V026 plus a web dashboard (http://127.0.0.1:8765): the map of the terrain you play, the
operation's tasks (done / current / coming), the plan, players, characters, objects, attachments, the token tally of
the agent and of the voice agent, and a chat box to command. Also the voice link for Voice Agent V003 (TeamSpeak):
HQ and NPC lines are spoken, players' voice reaches HQ/NPCs, Zeus stays text only. Read V027_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v026 as v26  # noqa: E402
from zeus27 import app27  # noqa: E402

VERSION = "V027_SPUI"


def install():
    v26.install()                       # V022 .. V026
    z.VERSION = VERSION
    z.DirectorAgent = app27.Brain27
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 .. V026 setups ran inside
        ctx.setdefault("client", client)
        app27.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
