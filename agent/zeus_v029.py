"""AI Zeus V029 - V028 plus the 2026-11-29 playtest changes: the director crash fixed; the commander briefs in person in
the barracks and the op starts on "move out"; the hunt (several possible places, the target at the last one checked,
a getaway car); places named only from what is measured; short task markers; the hostage inside the cleared building;
a diversion on every journey; TFAR radio routing (HQ hears only radio calls); ACE support when ACE is loaded; one way to
start an operation; NPCs never named like a player and never claiming what they can't do. Read V029_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import zeus_v020 as z  # noqa: E402
import zeus_v028 as v28  # noqa: E402
from zeus29 import app29  # noqa: E402

VERSION = "V029"


def install():
    v28.install()                       # V022 .. V028
    z.VERSION = VERSION
    z.DirectorAgent = app29.Brain29
    inner_build = z.build

    def build(cfg, client):
        ctx = inner_build(cfg, client)  # V022 .. V028 setups ran inside
        app29.setup(ctx, cfg)
        return ctx

    z.build = build


if __name__ == "__main__":
    install()
    z.main()
