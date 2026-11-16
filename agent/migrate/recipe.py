"""The migration recipe of V021 D8, as data and small pure functions shared by new_version.py and verify.py.

Three classes of file (D8 §1):
  frozen   everything that came from V020 (library, data folders, every V020 mission file): byte-identical forever
  living   gm/, standing/, migrate/, tests_gm/, the start and check scripts, zeus21.json (and the aizeus21_*.sqf
           and packs21/ mission files from WP1 on): copied into the next version and edited there
  runtime  journals, snapshots, reports, locks, pid files, databases, command files, caches, the key file: never
           copied
Two more, both written down so that nothing is classified silently:
  re-pointed  copies of V020 files whose only change is the renames of M5 (the legacy config.json and the copied
              V020 tests that name the mission, databases or start file)
  replaced    a V020 root script whose name V021 uses for its own living script (run_tests.bat, D1 §9.1)
"""
from __future__ import annotations

import fnmatch
import hashlib
import os
import re
from pathlib import Path

# ---- never copied, never frozen (D8 manifest "exclude", plus V020's other runtime files found in the folders) ----
# Pattern forms: "name*" matches the file name at any depth; "dir/..." is anchored at the folder root;
# "**/dir/*" matches that folder at any depth.
EXCLUDE = ["start_*.bat", "stop_*.bat", "zeus_console.bat", "*.db", "*.db-shm", "*.db-wal", "*.log", "logs/*",
           "shots/*", "zeus.pid", "*.lock", "journal/*", "memory*.json", "*_memory.json", "trace*.jsonl",
           "*_trace*.jsonl", "op_record*.json", "orders_inbox.txt", "**/__pycache__/*", "*.pyc", "aizeus5/c_*.sqf",
           "inbox.sqf"]
LIVING_EXCLUDE = [p for p in EXCLUDE if p != "start_*.bat"]          # the new start file's template is living
MISSION_EXCLUDE = ["aizeus5/c_*.sqf", "aizeus5/inbox.sqf"]

# ---- the step V020P -> V021 (D8 §4) ------------------------------------------------------------------------------
V021 = {
    "version": "V021.0",
    # V020P's own living files: moved into the gm layout (D8 §4.1) and so not copied as they were
    "not_carried": ["curator/*", "handrun/*", "start_curator.py", "curator.json", "standing_brief.json",
                    "check_v020p.bat", "model_check_v020p.bat", "run_curator_tests.bat", "smoke_move_e2.bat",
                    "make_report.bat", "run_tests.bat", "P0_NOTES.md", "tests/test_curator_*.py",
                    "tests/test_handrun_smoke.py"],
    # the living files of V021, taken from --living-from
    "living": ["gm/*", "tests_gm/*", "migrate/*", "standing/*", "start_zeus.py", "start_v021.bat", "check_v021.bat",
               "model_check_v021.bat", "run_tests.bat", "make_report.bat", "zeus21.json"],
    # M5: applied in order to the copy's legacy config.json and copied V020 tests. The first pair points the legacy
    # agent's start file at a name that does not exist, so `python zeus_v020.py` in the V021 folder finds no key
    # and cannot start (D8 M5 check). V020P's copy left it at start_v020p.bat, which does exist.
    # The fourth pair: four copied V020 tests check that the legacy config names a V020 mission; they passed in
    # V020P only because "ALTIS_V020P" contains "ALTIS_V020" (test_v016-v019).
    "renames": [["start_v020p.bat", "no_legacy_start.bat"], ["V020P", "V021"], ["v020p", "v021"],
                ['assertIn("ALTIS_V020", cfg["mission_dir"])', 'assertIn("ALTIS_V021", cfg["mission_dir"])']],
    "repoint_files": ["config.json", "tests/test_v0*.py", "tests/test_v5_regression.py"],
    "replaced": ["run_tests.bat"],
    "mission_additive": ["aizeus21_*.sqf", "packs21/*"],   # V021 mission files (WP1 onward)
    "mission_inherited_additive": ["aizeus20p.sqf", "aizeus20p_init.sqf"],
    "init_lines_added": ['// V021: the gate, queries and reports (aizeus21_*.sqf); loaded last', '[] execVM "aizeus21_init.sqf";'],   # WP1
    "key_file": "start_v021.bat",
    "previous_key_file": "start_v020p.bat",
    "key_name": "DEEPSEEK_API_KEY",
    "key_placeholder": 'set "DEEPSEEK_API_KEY=PASTE-YOUR-KEY-HERE"',
    "lock_names": ["curator*.lock", "zeus2*.lock"],
}


def matches(rel: str, patterns) -> bool:
    rel = rel.replace("\\", "/")
    base = rel.rsplit("/", 1)[-1]
    for p in patterns:
        if p.startswith("**/") and p.endswith("/*"):
            if f"/{p[3:-2]}/" in f"/{rel}":
                return True
        elif p.endswith("/*") and "*" not in p[:-2]:
            if rel.startswith(p[:-2] + "/"):
                return True
        elif "/" in p:
            if fnmatch.fnmatchcase(rel, p):
                return True
        elif fnmatch.fnmatchcase(base, p):
            return True
    return False


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def files(root: Path, exclude=()) -> dict:
    """{relative posix path: absolute Path} for every file under root that no exclude pattern matches."""
    out = {}
    root = Path(root)
    for d, dirs, fs in os.walk(root):
        dirs.sort()
        for f in sorted(fs):
            p = Path(d) / f
            rel = p.relative_to(root).as_posix()
            if not matches(rel, exclude):
                out[rel] = p
    return out


def checksums(root: Path, exclude=()) -> dict:
    return {rel: md5(p) for rel, p in files(root, exclude).items()}


KEY_LINE = re.compile(rb'(?im)^[ \t]*set[ \t]+"?([A-Z_]+)=([^"\r\n]*)"?[ \t]*(?=\r?$)')


def key_lines(data: bytes, name: str) -> list:
    """[(start, end, value)] of every `set "NAME=value"` line (end excludes the line ending)."""
    return [(m.start(), m.end(), m.group(2).strip()) for m in KEY_LINE.finditer(data) if m.group(1).decode() == name]


def is_placeholder(value: bytes) -> bool:
    v = value.decode(errors="replace").strip().upper()
    return len(v) < 12 or v.startswith(("PASTE", "YOUR", "%"))
