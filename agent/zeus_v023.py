"""AI Zeus V023 - V022 (one brain, planned operations, honest HQ, memory per player) plus the V022 playtest fixes:
attach by key with a ledger, map features (docks where docks are), no pop-in, intel inside vehicles, directions and
purposeful markers, honest objectives, passive enemies that react, wider camera checks. Read V023_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v022 as v22  # noqa: E402
from zeus23 import app23  # noqa: E402

VERSION = "V023"


def install():
    v22.install()                       # V022: Brain, ChatAgent22, Bridge22, setup, console
    z.VERSION = VERSION
    z.DirectorAgent = app23.Brain23
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022's setup ran inside
        app23.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
