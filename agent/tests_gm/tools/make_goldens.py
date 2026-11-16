"""Produce the T0.3 golden files from V020P's UNCHANGED curator package.

usage:  python tests_gm/tools/make_goldens.py <path to Agent_V020P>

It imports V020P's `curator` from that folder (read-only; nothing is written there), replays each filtered .rpt in
tests_gm/fixtures/rpt/ with tests_gm/replay.py, once without a model and once with the deterministic fake model,
and writes tests_gm/fixtures/golden/<rpt>.<policy|mind>.json. Run it once when V021 is made; the goldens then never
change. The test compares the V021 package's replay with these files.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # tests_gm/


def main(argv) -> int:
    v020p = Path(argv[0]).resolve()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(v020p))
    sys.path.insert(0, str(HERE))
    from curator import config as cconfig                # noqa: E402  (V020P's code)
    from curator.app import Session                      # noqa: E402
    from curator.journal import Journal, read            # noqa: E402
    from curator.mind import Mind                        # noqa: E402
    import replay                                        # noqa: E402
    api = {"Session": Session, "Journal": Journal, "read": read, "Mind": Mind,
           "load_cfg": lambda: cconfig.load(Path("/nonexistent/curator.json"))}
    standing = HERE / "fixtures" / "standing_brief_v020p.json"
    out = HERE / "fixtures" / "golden"
    out.mkdir(parents=True, exist_ok=True)
    for rpt in sorted((HERE / "fixtures" / "rpt").glob("*.rpt.gz")):
        for mode in ("policy", "mind"):
            res = replay.replay(api, rpt, with_mind=(mode == "mind"), standing_file=standing)
            res["produced_by"] = f"V020P curator package at {v020p.name}"
            p = out / f"{rpt.name[:-7]}.{mode}.json"
            p.write_text(json.dumps(res, indent=1, sort_keys=True), encoding="utf-8")
            print(f"{p.name}: {len(res['phases'])} phase changes, {len(res['decisions'])} decisions, "
                  f"{len(res['alarms'])} alarms, {len(res['prints'])} model prints")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
