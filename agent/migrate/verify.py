"""Check a deployed agent version against its manifest (V021 D8 §3: M8 unit part, M9, M11, M12).

usage:  python migrate/verify.py [--missions-root <mpmissions folder>]     (run in the agent folder)

Run it after every package and after every deploy to the owner's PC. It changes nothing. It never prints the key.
Exit code 0 when every check passes, 1 otherwise. Each line says PASS or FAIL and what was checked.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import recipe as R  # noqa: E402


def code_only(sqf: str) -> str:
    s = re.sub(r"/\*.*?\*/", "", sqf, flags=re.S)
    return re.sub(r"//[^\n]*", "", s)


def check_m8(md: Path) -> list:
    """The legacy loops are switched off at their source, after their defaults are set (static part of M8)."""
    out = []
    init = code_only((md / "init.sqf").read_text(encoding="utf-8"))
    sw = code_only((md / "aizeus20p_init.sqf").read_text(encoding="utf-8"))
    out.append(("dig-in off in init.sqf before aizeus13 loads",
                "AIZ13_digIn = false;" in init and 'execVM "aizeus13_init.sqf"' in init
                and init.index("AIZ13_digIn = false;") < init.index('execVM "aizeus13_init.sqf"')))
    out.append(("legacy importers off in init.sqf", "AIZ12_legacyImport = false;" in init))
    last = init.rstrip().splitlines()[-1].strip() if init.strip() else ""
    out.append(("aizeus20p_init.sqf loaded after every V020 file (then only aizeus21_init.sqf)",
                'execVM "aizeus20p_init.sqf"' in init and last in ('[] execVM "aizeus20p_init.sqf";', '[] execVM "aizeus21_init.sqf";')
                and init.rfind('execVM "aizeus20p_init.sqf"') > max(init.rfind(f'execVM "aizeus{n}_init.sqf"') for n in
                                                                   ("", "3", "5", "13", "15", "18"))))
    wait = sw.find("waitUntil")
    for line in ("AIZ13_digIn = false;", "AIZ15_checkOn = false;", "AIZEUS_autoCleanup = false;"):
        out.append((f"{line} after the defaults are set", wait >= 0 and sw.find(line) > wait))
    out.append(("switches reported as the loops read them", "AIZP_SWITCHES" in sw))
    return out


def run_structural() -> tuple[bool, str]:
    names = ["TestST1ImportAudit", "TestST2NetworkAudit", "TestST3SenderAudit", "TestST7StoreAudit"]
    args = [sys.executable, "-W", "ignore", "-m", "unittest"] + [f"tests_gm.test_structure.{n}" for n in names]
    p = subprocess.run(args, cwd=AGENT, capture_output=True, text=True, timeout=600,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    tail = " | ".join(ln for ln in p.stderr.splitlines() if ln.startswith(("Ran ", "OK", "FAILED")))
    return p.returncode == 0, tail


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Verify a deployed agent version against migrate/manifest.json")
    ap.add_argument("--missions-root", help="the mpmissions folder (default: from zeus21.json paths.mission_dir)")
    ap.add_argument("--agents-root", help="the folder holding the agent folders (default: this agent's parent)")
    ap.add_argument("--skip-structural", action="store_true", help="skip M9 (the structural tests)")
    a = ap.parse_args(argv)
    man = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    cfg = json.loads((AGENT / "zeus21.json").read_text(encoding="utf-8"))
    agents = Path(a.agents_root) if a.agents_root else AGENT.parent
    mname = cfg["mission_name"] + ".Altis"
    missions = Path(a.missions_root) if a.missions_root else Path(cfg["paths"]["mission_dir"]).parent
    md = missions / mname
    results = []

    def res(step, what, ok, detail=""):
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'} {step:<4} {what}" + (f" - {detail}" if detail else ""), flush=True)

    if not md.is_dir():
        res("--", f"mission folder {md} exists", False, "give --missions-root")
        return 1
    # M8
    for what, ok in check_m8(md):
        res("M8", what, ok)
    print("NOTE M8   seen off in the game (first AIZP_STATUS): [ARMA] needed once per version - not checked here",
          flush=True)
    # M9
    if a.skip_structural:
        res("M9", "structural tests ST-1, ST-2, ST-3, ST-7", True, "skipped by request")
    else:
        ok, tail = run_structural()
        res("M9", "structural tests ST-1, ST-2, ST-3, ST-7", ok, tail)
    # M11
    kf = AGENT / man["key_file"]
    lines = R.key_lines(kf.read_bytes(), "DEEPSEEK_API_KEY") if kf.exists() else []
    res("M11", f"{man['key_file']} holds exactly one key line", len(lines) == 1, f"{len(lines)} found")
    if len(lines) == 1 and not R.is_placeholder(lines[0][2]):
        value = lines[0][2]
        hits = [rel for rel, p in R.files(AGENT).items() if value in p.read_bytes()]
        res("M11", "the key appears in exactly one file of the agent", hits == [man["key_file"]],
            f"{len(hits)} file(s)" + ("" if hits == [man["key_file"]] else ": " + ", ".join(h for h in hits if h != man["key_file"])))
    else:
        res("M11", "a real key is in the start file", False, "only the placeholder - the key was not spliced")
    # M12 frozen files in the new agent and mission
    bad = [r for r, m in man["frozen"]["agent_files"].items() if not (AGENT / r).is_file() or R.md5(AGENT / r) != m]
    res("M12", f"{len(man['frozen']['agent_files'])} frozen agent files byte-identical to {man['frozen']['agent_source']}",
        not bad, ", ".join(bad[:5]))
    bad = [r for r, m in man["frozen"]["mission_files"].items() if not (md / r).is_file() or R.md5(md / r) != m]
    res("M12", f"{len(man['frozen']['mission_files'])} frozen mission files byte-identical to "
               f"{man['frozen']['mission_source']}", not bad, ", ".join(bad[:5]))
    inh = [r for r in man["mission_inherited_additive"] if R.md5(md / r) != man["previous"]["mission_md5"].get(r)]
    res("M12", "inherited mission files identical to the previous version's", not inh, ", ".join(inh))
    res("M12", "init.sqf as written by the migration", R.md5(md / "init.sqf") == man["init_sqf_md5"])
    extra = sorted(r for r in R.files(md, R.MISSION_EXCLUDE) if r not in man["frozen"]["mission_files"]
                   and r not in man["mission_inherited_additive"] and r != "init.sqf"
                   and not R.matches(r, man["mission_additive"]))
    res("M12", "no other file in the mission", not extra, ", ".join(extra[:5]))
    # M12 the previous version and the frozen sources are unchanged
    for label, root, recorded, excl in (
            (man["previous"]["agent"], agents / man["previous"]["agent"], man["previous"]["agent_md5"], R.EXCLUDE),
            (man["previous"]["mission"], missions / man["previous"]["mission"], man["previous"]["mission_md5"], R.MISSION_EXCLUDE),
            (man["frozen"]["agent_source"], agents / man["frozen"]["agent_source"], man["frozen_sources_md5"]["agent"], R.EXCLUDE),
            (man["frozen"]["mission_source"], missions / man["frozen"]["mission_source"], man["frozen_sources_md5"]["mission"], R.MISSION_EXCLUDE)):
        if not root.is_dir():
            res("M12", f"{label} unchanged", False, "folder not found")
            continue
        now = R.checksums(root, excl)
        diff = sorted(set(now) ^ set(recorded)) + sorted(r for r in now if r in recorded and now[r] != recorded[r])
        res("M12", f"{label} unchanged ({len(recorded)} files)", not diff, ", ".join(diff[:5]))
    ok = all(results)
    print(("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED - see the FAIL lines above (stop and ask)"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
