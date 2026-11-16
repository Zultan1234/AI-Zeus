"""Run an agent's copied V020 test suite (its tests/ folder) on a temporary copy, with the mission folder placed
next to it, as V020's mission-file tests expect (they look for <agent folder>/../<mission name>.Altis).

usage:  python tests_gm/tools/run_legacy_suite.py [--agent <agent folder>] [--mission <mission folder>]
        defaults: this agent, and the mission named in its zeus21.json (paths.mission_dir)

The copy leaves out the start files (the key stays where it is), journals, caches and databases. Nothing in the
agent or mission folders is written. Prints the unittest summary; exit code 0 when the suite passed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AGENT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AGENT / "migrate"))
import recipe as R  # noqa: E402


def copy_tree(src: Path, dst: Path, exclude):
    for rel, p in R.files(src, exclude).items():
        d = dst / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, d)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default=str(AGENT))
    ap.add_argument("--mission")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    agent = Path(a.agent)
    if a.mission:
        mission = Path(a.mission)
    else:
        mission = Path(json.loads((agent / "zeus21.json").read_text(encoding="utf-8"))["paths"]["mission_dir"])
    if not (agent / "tests").is_dir() or not mission.is_dir():
        print(f"agent tests or mission folder not found: {agent / 'tests'} / {mission}")
        return 2
    with tempfile.TemporaryDirectory(prefix="aizeus_legacy_") as td:
        work = Path(td) / agent.name
        copy_tree(agent, work, R.EXCLUDE + ["tests_gm/*", "migrate/manifest.json"])
        copy_tree(mission, Path(td) / mission.name, R.MISSION_EXCLUDE)
        for bat in sorted(agent.glob("start_*.bat")):          # stand-ins: same lines, every key value blanked
            data = bat.read_bytes()
            for s0, e0, value in reversed(R.key_lines(data, "DEEPSEEK_API_KEY")):
                line = data[s0:e0]
                data = data[:s0] + line[:len(line) - len(line.lstrip())] + b'set "DEEPSEEK_API_KEY=x"' + data[e0:]
            (work / bat.name).write_bytes(data)
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("DEEPSEEK_API_KEY", None)
        # The old suite's Bridge also writes to the game's real extension folder (%LOCALAPPDATA%\AIZeus\bridge)
        # on Windows. Leftover command files there shift the numbering of the next test's bridge, so a test
        # waits for a command that never comes (seen: test_v009 zeus/god mode), and the run would also delete
        # command files a live game is using. Without these the Bridge uses only the temporary mission folder.
        env.pop("LOCALAPPDATA", None)
        env.pop("AIZEUS_BRIDGE_DIR", None)
        p = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", "discover", "-s", "tests"] +
                           ([] if a.quiet else ["-v"]), cwd=work, env=env, text=True,
                           capture_output=a.quiet, timeout=1800)
        if a.quiet:
            print(" | ".join(ln for ln in p.stderr.splitlines() if ln.startswith(("Ran ", "OK", "FAILED"))))
        return p.returncode


if __name__ == "__main__":
    sys.exit(main())
