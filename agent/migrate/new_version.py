"""Make a new agent version from the previous one: the recipe M1-M13 of V021 D8 §3.

usage (V020P -> V021, from the folder that holds the new version's living files):
  python migrate/new_version.py --from Agent_V020P --to Agent_V021 \
         --mission-from AI_ZEUS_TEST_ALTIS_V020P --mission-to AI_ZEUS_TEST_ALTIS_V021 \
         --frozen-agent Agent_V020 --frozen-mission AI_ZEUS_TEST_ALTIS_V020 \
         --agents-root <Agents folder> --missions-root <mpmissions folder> [--living-from <dir>] [--dry-run]
  python migrate/new_version.py --refresh-packs        (D7 §3; available from WP6)

It prints what it does, step by step, and stops at the first failed check (exit code 2: STOP, ask the owner).
It never edits the previous version, the frozen V020 folders or their missions. It never prints, logs or records
the API key: the key line is copied from the previous start file into the new one by bytes, unseen.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import recipe as R  # noqa: E402


class Stop(Exception):
    """A failed check: stop and ask the owner (D8 §7). Never worked around."""


def say(step: str, text: str):
    print(f"{step:<4} {text}", flush=True)


# ------------------------------------------------------------------------------------------------ M2 helpers
def live_holders(lock_dir: Path, names) -> list:
    """Lock files of the scan list that exist in lock_dir: [(file, controller, pid)]."""
    out = []
    for pat in names:
        for f in sorted(lock_dir.glob(pat)) if lock_dir.is_dir() else []:
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rec = {}
            out.append((f.name, rec.get("controller"), rec.get("pid")))
    return out


def process_alive(pid: int) -> bool | None:
    """True/False on Windows (the owner's PC); None where the agents' processes cannot be seen from here."""
    if os.name != "nt":
        return None
    sys.path.insert(0, str(HERE.parent))
    from gm.core.lock import looks_like_python, process_info   # the lock's own check
    alive, exe = process_info(int(pid or 0))
    return alive and looks_like_python(exe)


# ------------------------------------------------------------------------------------------------ the recipe
def make(a) -> dict:
    rc = R.V021
    agents, missions = Path(a.agents_root), Path(a.missions_root)
    prev, new, frozen = agents / a.from_, agents / a.to, agents / a.frozen_agent
    mprev, mnew, mfrozen = (missions / f"{n}.Altis" for n in (a.mission_from, a.mission_to, a.frozen_mission))
    living = Path(a.living_from) if a.living_from else prev
    man = {"version": rc["version"], "made_from": a.from_, "made_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "agents_root": a.record_agents_root or str(agents), "missions_root": a.record_missions_root or str(missions),
           "made_on": f"{platform.system()} {platform.release()}, Python {platform.python_version()}"}

    # M1 names free
    for p in (new, mnew):
        if p.exists():
            raise Stop(f"M1 destination exists: {p} - stop and ask the owner")
    for p in (prev, frozen, mprev, mfrozen, living):
        if not p.is_dir():
            raise Stop(f"M1 source folder missing: {p}")
    say("M1", f"destinations are free: {new.name}, {mnew.name}")

    # M2 nothing running
    pidfiles = sorted(agents.glob("*/zeus.pid"))
    holders = live_holders(Path(a.lock_dir), rc["lock_names"])
    alive = [(str(f), process_alive(int(f.read_text().strip() or 0))) for f in pidfiles if f.read_text().strip().isdigit()]
    alive += [(f"{n} (pid {pid})", process_alive(pid)) for n, c, pid in holders if pid]
    if any(v is True for _, v in alive):
        raise Stop("M2 an agent is running: " + ", ".join(n for n, v in alive if v))
    unknown = [n for n, v in alive if v is None]
    if unknown and not a.no_live_check_reason:
        raise Stop("M2 cannot see Windows processes from here; these may be live: " + ", ".join(unknown) +
                   " - run on the owner's PC, or give --no-live-check-reason with the evidence")
    man["m2"] = {"pid_files": [str(f.relative_to(agents)) for f in pidfiles], "lock_files": [h[0] for h in holders],
                 "liveness": "checked" if not unknown else f"not checkable here; evidence: {a.no_live_check_reason}"}
    say("M2", f"no agent seen running ({len(pidfiles)} old zeus.pid files, {len(holders)} lock files)"
              + ("" if not unknown else f"; liveness not checkable here - evidence recorded"))

    # M3 record the previous version (runtime files excluded: they may change when V020P is run again)
    man["previous"] = {"agent": a.from_, "mission": mprev.name,
                       "agent_md5": R.checksums(prev, R.EXCLUDE),
                       "mission_md5": R.checksums(mprev, R.MISSION_EXCLUDE)}
    man["frozen_sources_md5"] = {"agent": R.checksums(frozen, R.EXCLUDE), "mission": R.checksums(mfrozen, R.MISSION_EXCLUDE)}
    say("M3", f"recorded {len(man['previous']['agent_md5'])} files of {a.from_}, "
              f"{len(man['previous']['mission_md5'])} of {mprev.name}")

    # plan the agent copy (M4) and check every file is classified
    src = R.files(prev, R.EXCLUDE + rc["not_carried"])
    liv = {rel: p for rel, p in R.files(living, R.LIVING_EXCLUDE).items() if R.matches(rel, rc["living"])}
    clash = sorted(set(src) & set(liv))
    if clash:
        raise Stop(f"M4 a living file would overwrite a copied file: {clash[:5]}")
    fz = man["frozen_sources_md5"]["agent"]
    for rel in src:
        if rel in fz:
            continue
        raise Stop(f"M4 {a.from_}/{rel} is neither a V020 file nor a moved living file - classify it first")
    v020_left = sorted(r for r in fz if r not in src and not R.matches(r, rc["replaced"]))
    if v020_left:
        raise Stop(f"M4 V020 files would be missing from the copy: {v020_left[:5]}")
    if a.dry_run:
        say("--", f"dry run: would copy {len(src)} files, add {len(liv)} living files, stop here")
        return man

    # M4 copy the agent
    new.mkdir(parents=True)
    for rel, p in {**src, **liv}.items():
        d = new / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, d)
    (new / "journal").mkdir(exist_ok=True)
    copied = R.files(new)
    bad = [r for r in copied if R.matches(r, R.EXCLUDE) and r != rc["key_file"]]
    if bad:
        raise Stop(f"M4 excluded files present in the copy: {bad[:5]}")
    prev_size = sum(p.stat().st_size for p in R.files(prev, R.EXCLUDE).values())
    new_size = sum(p.stat().st_size for p in copied.values())
    if new_size > 1.5 * prev_size + 5_000_000:
        raise Stop(f"M4 the copy is {new_size} bytes against {prev_size} - runtime state may be copied (D8 §7.7)")
    say("M4", f"copied {len(src)} files from {a.from_} and {len(liv)} living files; {len(copied)} files, "
              f"{new_size // 1024} KB (previous {prev_size // 1024} KB)")

    # M5 re-point names
    repointed = {}
    for rel in sorted(copied):
        if not R.matches(rel, rc["repoint_files"]) or R.matches(rel, rc["living"]):
            continue
        p = new / rel
        data = p.read_bytes()
        out = data
        for old, nw in rc["renames"]:
            out = out.replace(old.encode(), nw.encode())
        if out != data:
            p.write_bytes(out)
        ref = frozen / rel
        if ref.exists() and R.md5(p) != R.md5(ref):
            new_lines = out.decode("utf-8", errors="replace").splitlines()
            old_lines = ref.read_bytes().decode("utf-8", errors="replace").splitlines()
            if len(new_lines) != len(old_lines):
                raise Stop(f"M5 {rel}: line count differs from V020's after re-pointing")
            for x, y in zip(old_lines, new_lines):
                if x != y and not any(n in y for _, n in rc["renames"]):
                    raise Stop(f"M5 {rel}: a line changed that the renames do not explain")
            repointed[rel] = R.md5(p)
    cfgj = json.loads((new / "config.json").read_text(encoding="utf-8"))
    missing = [cfgj.get(k) for k in ("start_bat", "db_path", "world_db") if cfgj.get(k) and not (new / cfgj[k]).exists()]
    if len(missing) != 3 or not (cfgj.get("operations") or {}).get("db") or (new / cfgj["operations"]["db"]).exists():
        raise Stop("M5 the legacy config.json still points at names that exist")
    man["repointed"] = repointed
    man["legacy_config"] = {"start_bat": cfgj["start_bat"], "db_path": cfgj["db_path"], "world_db": cfgj["world_db"],
                            "operations_db": cfgj["operations"]["db"], "mission_dir": cfgj.get("mission_dir"),
                            "note": "start_bat, databases: do not exist, so the legacy agent finds no key and cannot start"}
    say("M5", f"re-pointed {len(repointed)} copied V020 files ({', '.join(sorted(repointed))}); the legacy "
              f"config.json points at a start file and databases that do not exist")

    # M6 copy the mission, mission.sqm from the frozen mission
    msrc = R.files(mprev, R.MISSION_EXCLUDE)
    mnew.mkdir(parents=True)
    for rel, p in msrc.items():
        d = mnew / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, d)
    (mnew / "aizeus5").mkdir(exist_ok=True)
    shutil.copy2(mfrozen / "mission.sqm", mnew / "mission.sqm")
    if R.md5(mnew / "mission.sqm") != R.md5(mfrozen / "mission.sqm"):
        raise Stop("M6 mission.sqm differs from the frozen source")
    say("M6", f"copied the mission ({len(msrc)} files, no command files, no inbox); mission.sqm from {mfrozen.name}")

    # M7 additive mission changes only
    init_prev = (mprev / "init.sqf").read_bytes()
    init_new = init_prev
    for ln in rc["init_lines_added"]:
        init_new = init_new.rstrip(b"\r\n") + b"\r\n" + ln.encode() + b"\r\n"
    (mnew / "init.sqf").write_bytes(init_new)
    lm = living / "mission"                          # V021 WP1: the new version's own mission files live here
    added = []
    for pat in rc["mission_additive"]:
        hits = {r: p for r, p in R.files(lm).items() if R.matches(r, [pat])} if lm.is_dir() else {}
        if not hits and not pat.endswith("/*"):
            raise Stop(f"M7 additive mission file {pat}: none in {lm}")
        for r, p in hits.items():
            (mnew / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, mnew / r)
            added.append(r)
    mfz = man["frozen_sources_md5"]["mission"]
    inherited = set(rc["mission_inherited_additive"])
    for rel, p in R.files(mnew).items():
        if rel == "init.sqf" or rel in added:
            continue
        if rel in inherited:
            if R.md5(p) != man["previous"]["mission_md5"][rel]:
                raise Stop(f"M7 {rel} differs from {mprev.name}")
        elif rel not in mfz or R.md5(p) != mfz[rel]:
            raise Stop(f"M7 {rel} is not a byte-identical V020 mission file")
    missing = [r for r in mfz if r != "init.sqf" and not (mnew / r).exists()]
    if missing:
        raise Stop(f"M7 V020 mission files missing: {missing[:5]}")
    say("M7", f"mission is additive only: {len(inherited)} inherited V020P files, init.sqf = {mprev.name}'s "
              f"+ {len(rc['init_lines_added'])} line(s); {len(added)} V021 file(s) added")

    # M11 the key, spliced by bytes
    old = (prev / rc["previous_key_file"]).read_bytes() if (prev / rc["previous_key_file"]).exists() else b""
    lines = R.key_lines(old, rc["key_name"])
    if len(lines) != 1 or R.is_placeholder(lines[0][2]):
        raise Stop(f"M11 exactly one real {rc['key_name']} line is needed in {rc['previous_key_file']} "
                   f"(found {len(lines)}{', a placeholder' if lines and R.is_placeholder(lines[0][2]) else ''})")
    s0, e0, value = lines[0]
    kf = new / rc["key_file"]
    tmpl = kf.read_bytes()
    slot = [m for m in R.key_lines(tmpl, rc["key_name"])]
    if len(slot) != 1 or not R.is_placeholder(slot[0][2]):
        raise Stop(f"M11 {rc['key_file']} must hold exactly one placeholder key line")
    s1, e1, _ = slot[0]
    kf.write_bytes(tmpl[:s1] + old[s0:e0] + tmpl[e1:])
    hits = [rel for rel, p in R.files(new).items() if value in p.read_bytes()]
    if hits != [rc["key_file"]]:
        raise Stop(f"M11 the key must be in exactly one file of the new agent; it is in {len(hits)} "
                   f"({', '.join(h for h in hits if h != rc['key_file']) or rc['key_file']})")
    say("M11", f"key line copied from {rc['previous_key_file']} into {rc['key_file']} (value not shown); "
               "it appears in exactly one file")

    # M12 freeze check and manifest
    frozen_agent = {}
    for rel, md in fz.items():
        if R.matches(rel, rc["replaced"]) or rel in repointed:
            continue
        p = new / rel
        if not p.exists() or R.md5(p) != md:
            raise Stop(f"M12 frozen file differs: {rel}")
        frozen_agent[rel] = md
    frozen_mission = {rel: md for rel, md in mfz.items() if rel != "init.sqf"}
    for rel, md in frozen_mission.items():
        if R.md5(mnew / rel) != md:
            raise Stop(f"M12 frozen mission file differs: {rel}")
    if R.checksums(prev, R.EXCLUDE) != man["previous"]["agent_md5"] or \
            R.checksums(mprev, R.MISSION_EXCLUDE) != man["previous"]["mission_md5"]:
        raise Stop(f"M12 {a.from_} or its mission changed during the migration")
    man["frozen"] = {"agent_source": a.frozen_agent, "mission_source": mfrozen.name,
                     "agent_files": frozen_agent, "mission_files": frozen_mission}
    man["living"] = {rel: R.md5(new / rel) for rel in liv if rel != rc["key_file"]}
    man["replaced"] = rc["replaced"]
    man["exclude"], man["mission_exclude"] = R.EXCLUDE, R.MISSION_EXCLUDE
    man["not_carried"] = rc["not_carried"]
    man["renames"] = rc["renames"]
    man["mission_additive"] = rc["mission_additive"]
    man["mission_inherited_additive"] = rc["mission_inherited_additive"]
    man["init_lines_added"] = rc["init_lines_added"]
    man["init_sqf_md5"] = R.md5(mnew / "init.sqf")
    man["mission_sqm_from"] = mfrozen.name
    man["key_file"] = rc["key_file"]
    man["lock_names"] = rc["lock_names"]
    man["suites"] = {"run": False, "why": "not run yet"}
    (new / "migrate").mkdir(exist_ok=True)
    (new / "migrate" / "manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True), encoding="utf-8")
    say("M12", f"{len(frozen_agent)} frozen agent files and {len(frozen_mission)} frozen mission files identical "
               f"to {a.frozen_agent}; {a.from_} unchanged; manifest written")

    # M8, M9, M10 and M13 are checks of the result: verify.py (M8, M9, M11, M12) and the suites
    if a.skip_suites:
        man["suites"] = {"run": False, "why": a.skip_suites}
        say("M13", f"suites not run here: {a.skip_suites}")
    else:
        man["suites"] = run_suites(prev, new, mprev, mnew)
        say("M13", json.dumps(man["suites"]))
        if not man["suites"]["passed"]:
            raise Stop("M13 a suite failed")
    (new / "migrate" / "manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True), encoding="utf-8")
    return man


def run_suites(prev: Path, new: Path, mprev: Path, mnew: Path) -> dict:
    """M13. The V020 suites (the previous version's whole suite, and the new version's copied V020 tests) run on a
    temporary copy with the mission beside the agent, as V020's mission-file tests expect; nothing is written in
    either folder. The new suite runs in place."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("DEEPSEEK_API_KEY", None)
    runner = str(new / "tests_gm" / "tools" / "run_legacy_suite.py")
    out, ok = {}, True
    for name, args in (("previous", [runner, "--quiet", "--agent", str(prev), "--mission", str(mprev)]),
                       ("legacy", [runner, "--quiet", "--agent", str(new), "--mission", str(mnew)]),
                       ("new", ["-m", "unittest", "discover", "-s", "tests_gm", "-t", "."])):
        p = subprocess.run([sys.executable, "-W", "ignore"] + args, cwd=new, capture_output=True, text=True,
                           timeout=1800, env=env)
        text = p.stdout + "\n" + p.stderr
        tail = [ln.strip() for ln in text.splitlines() if ln.strip().startswith(("Ran ", "OK", "FAILED"))]
        out[name] = {"rc": p.returncode, "summary": " | ".join(tail)[-300:]}
        ok = ok and p.returncode == 0
    out["passed"], out["python"], out["run"] = ok, platform.python_version(), True
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Make a new agent version (V021 D8)")
    ap.add_argument("--from", dest="from_")
    ap.add_argument("--to")
    ap.add_argument("--mission-from")
    ap.add_argument("--mission-to")
    ap.add_argument("--frozen-agent", default="Agent_V020")
    ap.add_argument("--frozen-mission", default="AI_ZEUS_TEST_ALTIS_V020")
    ap.add_argument("--agents-root", default=str(HERE.parent.parent))
    ap.add_argument("--missions-root", default=str(Path(os.environ.get("USERPROFILE", "~")).expanduser()
                                                 / "OneDrive" / "Documents" / "Arma 3" / "mpmissions"))
    ap.add_argument("--lock-dir", default=str(Path(os.environ.get("LOCALAPPDATA", "")) / "AIZeus"))
    ap.add_argument("--living-from", help="folder holding the new version's living files (default: --from)")
    ap.add_argument("--record-agents-root", help="the agents folder as the owner's PC names it (for the manifest)")
    ap.add_argument("--record-missions-root", help="the missions folder as the owner's PC names it")
    ap.add_argument("--no-live-check-reason", help="where Windows processes cannot be checked: the evidence instead")
    ap.add_argument("--skip-suites", metavar="WHY", help="do not run M13 here, and say why")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-packs", action="store_true", help="regenerate the mission's pack detection list (WP6)")
    a = ap.parse_args(argv)
    if a.refresh_packs:
        print("--refresh-packs: the pack mechanism is built in WP6; nothing to refresh in WP0")
        return 1
    if not all((a.from_, a.to, a.mission_from, a.mission_to)):
        ap.error("--from, --to, --mission-from and --mission-to are required")
    try:
        make(a)
    except Stop as e:
        print(f"STOP {e}", flush=True)
        return 2
    print("done - now run: python migrate/verify.py (in the new agent folder)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
