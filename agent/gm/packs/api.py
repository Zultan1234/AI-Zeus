"""Pack API (D7): what a pack may provide in V021.0 - vehicle words -> classes per side, faction names per side, and
notes for the brief. The closed list of hooks is exactly these three; a pack needing anything else is a STOP."""
from __future__ import annotations

HOOKS = ("vehicles", "factions", "notes")
