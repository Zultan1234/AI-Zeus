"""AI Zeus V026 - V025 plus the V025 playtest fixes: honest tasks (meet = a real talk, search = a search near the place,
home = travelled there after the rest), a diversion on every journey that no road can skip, map arrows that point the
right way and no route lines, human AI aim, distant fights and flybys, spawn-damage guard, a gun seated IN the truck bed,
and vehicle colours that are real. Read V026_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v025 as v25  # noqa: E402
from zeus26 import app26  # noqa: E402

VERSION = "V026"


def install():
    v25.install()                       # V022 + V023 + V024 + V025
    z.VERSION = VERSION
    z.DirectorAgent = app26.Brain26
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 .. V025 setups ran inside
        app26.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
