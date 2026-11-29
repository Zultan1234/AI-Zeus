"""AI Zeus V028 - V027_SPUI plus operations that are spread out with choices (two leads in different towns, then a
building to clear), checked in the game, with one budget; the general's briefing (what HQ knows, today's goal, the
leads, the players' choices: now / dusk / night, loud / stealth / undercover); undercover and stealth in the game;
voice lines that are short and whole, NPC voices heard only within 10 m. Read V028_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v027 as v27  # noqa: E402
from zeus28 import app28  # noqa: E402

VERSION = "V028"


def install():
    v27.install()                       # V022 .. V027
    z.VERSION = VERSION
    z.DirectorAgent = app28.Brain28
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 .. V027 setups ran inside
        app28.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
