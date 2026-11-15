"""Configuration for the Curator prototype: curator.json in the agent folder, merged over these defaults.
Every threshold lives here (handoff ground rule 10). V020's config.json is NOT used by the prototype."""
from __future__ import annotations

import json
import os
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent.parent

DEFAULTS = {
    # where to read the game's log; "" = %LOCALAPPDATA%\Arma 3
    "rpt_dir": "",
    # the prototype mission; the running mission's name must contain "mission_tag"
    "mission_dir": "",
    "mission_tag": "V020P",
    # folder with the other agents (their zeus.pid files are checked so two controllers never run at once)
    "agents_root": "",
    # lock file shared by every prototype copy on this PC; "" = %LOCALAPPDATA%\AIZeus\curator.lock
    "lock_path": "",
    "journal_dir": "journal",
    # what the mission must report for the prototype to count as isolated (handoff M8, plan 4.3)
    "expected_switches": {"digIn": False, "unitCheck": False, "autoCleanup": False, "legacyImport": False},
    # lists an always-running mission loop acts on; non-zero means that loop has something to drive
    "expected_lists": {"playGroups": 0, "puppets": 0, "townsWithLife": 0},
    # a status report older than this is treated as UNKNOWN, never as "still fine" (handoff 8: heartbeat gap 20 s)
    "status_stale_s": 20,
    "heartbeat_stale_s": 25,
    # how often the agent re-checks for another controller
    "rescan_controllers_s": 10,
    # how often the console prints the control report unprompted when something changed
    "report_every_s": 60,
    # ---- P3: reading the situation (handoff 5.1 and 8) ----
    "base": {"pos": [15193, 17347], "radius_m": 400},
    "assess": {
        "contact_decay_s": 45,        # contact ends after this long without fire, casualties or hostile awareness
        "recovery_floor_s": 90,       # recovery lasts at least this long, and until the players move again
        "awareness_knows": 1.5,       # a group "knows about" a player at or above this engine value...
        "awareness_dist_m": 500,      # ...and is this close: hostile awareness
        "hostile_near_m": 500,        # shots with no hostile group this close are not contact
        "moving_kmh": 3,
        "drought_s": 300,             # in movement, this long with nothing meaningful happening
        "standdown_onset_s": 30,      # stunt signs seen twice within this window start a stand-down
        "standdown_release_s": 60,    # ...which ends this long after the last sign (or after /funend)
        "standdown_max_mind_s": 300,
    },
    "desk": {
        "checkin_s": {"movement": 120, "staging": 300},
        "recovery_checkin_after_s": 60,
        "max_gap_after_hold_s": {"movement": 360, "staging": 600},
        "min_spacing_s": 45,
        "perceivable_window_s": 240,
        "unsolicited": {"staging": 0, "movement_per_s": 300, "contact": 0, "recovery": 1},
        "min_create_dist_m": 300,
        "urgent_casualties": 2, "urgent_window_s": 60,
        "prepared_max": 2, "prepared_max_expiry_s": 600,
    },
    # ---- the operation (owner, 2026-11-15): HQ intel is on by default; drone reports are not given when a
    # player has a drone of his own (UAV terminal or drone backpack), other sources still are.
    "operation": {
        "style": "relaxed",               # relaxed | realistic: tone for the model, no hard rule by itself
        "intel": {"enabled": True, "sources": ["drone", "intercepted radio", "spies", "locals"],
                  "no_drone_reports_when_players_have_drones": True},
    },
    # ---- P3b: the model (same provider and model as V020; no change without the owner)
    "mind": {
        "enabled": True,                  # used only when DEEPSEEK_API_KEY is set (start_v020p.bat)
        "model": "deepseek-flash",
        "reason_thinking": True, "fast_thinking": False,
        "deliberate_deadline_s": 25, "interpret_deadline_s": 4,
        "max_rounds": 2, "max_queries": 5,
        "max_tokens_deliberate": 2000, "max_tokens_interpret": 300,
        "interpret_confidence": 0.8,
        "standing_brief_file": "standing_brief.json",
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: Path | None = None) -> dict:
    path = path or (AGENT_DIR / "curator.json")
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg = _merge(DEFAULTS, json.loads(path.read_text(encoding="utf-8")))
    la = os.environ.get("LOCALAPPDATA", "")
    if not cfg["rpt_dir"] and la:
        cfg["rpt_dir"] = str(Path(la) / "Arma 3")
    if not cfg["lock_path"]:
        cfg["lock_path"] = str(Path(la) / "AIZeus" / "curator.lock") if la else str(AGENT_DIR / "curator.lock")
    if not cfg["agents_root"]:
        cfg["agents_root"] = str(AGENT_DIR.parent)
    jd = Path(cfg["journal_dir"])
    cfg["journal_dir"] = str(jd if jd.is_absolute() else AGENT_DIR / jd)
    return cfg
