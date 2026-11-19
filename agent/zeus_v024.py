"""AI Zeus V024 - V023 plus the V023 playtest fixes: talk less, one task at a time with progress arrows, less clutter,
attach v2 (any two objects, seated, camera-checked from two angles and corrected), operations with travel and
diversions, story places first, objectives apart, secret twist people, scenes off the road, helicopters that stay
down, and the two script errors. Read V024_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v023 as v23  # noqa: E402
from zeus24 import app24  # noqa: E402

VERSION = "V024"


def install():
    v23.install()                       # V022 + V023
    z.VERSION = VERSION
    z.DirectorAgent = app24.Brain24
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 and V023 setups ran inside
        app24.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
