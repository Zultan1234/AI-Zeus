#!/usr/bin/env python3
"""AI Zeus Curator prototype (V020P) - the prototype's only entry point.

Stage P0 watches the mission and reports what is running. It sends nothing to the game, calls no model and reads no
API key. V020's own start script (zeus_v020.py) is NOT used by the prototype.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from curator.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
