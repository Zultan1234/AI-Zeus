#!/usr/bin/env python3
"""AI Zeus V021 - the only entry point (start_v021.bat, check_v021.bat, model_check_v021.bat run it).

Work package WP0 watches the mission and records what Zeus would do. It sends nothing to the game. V020's own start
script (zeus_v020.py) is NOT used by V021.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gm.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
