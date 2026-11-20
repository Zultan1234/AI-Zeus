"""AI Zeus V025 - V024 plus the V024 playtest fixes: diversions that really happen on the way, one building to clear
room by room in every operation, a map janitor, 'go' that works, kits, vehicles that keep their job and their place,
/note, and the script error. Read V025_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v024 as v24  # noqa: E402
from zeus25 import app25  # noqa: E402

VERSION = "V025"


def install():
    v24.install()                       # V022 + V023 + V024
    z.VERSION = VERSION
    z.DirectorAgent = app25.Brain25
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022, V023 and V024 setups ran inside
        app25.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
