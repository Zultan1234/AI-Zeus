"""AI Zeus V030 - V029 plus the 2026-11-29 evening playtest: operations sized for the group (default 4 players), a QRF
stage and a checkpoint on the way home, find-it-yourselves (search circles, no target marker, clues that describe real
places, NPCs that describe instead of pointing), more road diversions with fights, at most one signposted IED, a false
guide who can lead players into a trap, unreliable locals, and a fresh story every time. Read V030_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v029 as v29  # noqa: E402
from zeus30 import app30, truth30  # noqa: E402

VERSION = "V030"


def install():
    v29.install()                       # V022 .. V029
    z.VERSION = VERSION
    z.DirectorAgent = app30.Brain30
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 .. V029 setups ran inside
        app30.setup(ctx, cfg)
        truth30.install(ctx)            # 5 Dec review: "X's down in front of you" is placed, not dead
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
