"""Configuration: zeus21.json and standing/*.json (moved from V020P curator/config.py; V021 D1 §10).

zeus21.json has one section per component (D1 §10). It is merged over the defaults below, validated against
gm/schemas/config.schema.json, and refused on any unknown key. The owner-editable standing files are
standing/style.json (operation style and intel sources), standing/base.json (the base) and standing/hq_brief.json
(HQ's standing knowledge; empty by default).

`load()` returns the runtime settings the moved V020P code reads (the same keys and the same values as V020P's
curator.json defaults), so behaviour in WP0 is exactly V020P's. Later packages read their own sections directly.
No API key belongs in any of these files; the key is read from the environment only (gm.mind.client).
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from gm.core import schema

AGENT_DIR = Path(__file__).resolve().parent.parent
SCHEMA = Path(__file__).resolve().parent / "schemas" / "config.schema.json"

DEFAULTS = {
    "version": "V021.0",
    "mission_name": "AI_ZEUS_TEST_ALTIS_V021",
    "paths": {
        "rpt_dir": "",              # "" = %LOCALAPPDATA%\Arma 3
        "bridge_dir": "",           # "" = %LOCALAPPDATA%\AIZeus\bridge (used from WP1; nothing is written in WP0)
        "journal_dir": "journal",
        "mission_dir": "",
        "agents_root": "",          # "" = the folder that holds this agent folder
        "lock_path": "",            # "" = %LOCALAPPDATA%\AIZeus\zeus21.lock
    },
    "max_level": 3,                 # highest acting level allowed; the self-test licenses it per epoch (D1 §6.4)
    "core": {"resume_max_age_s": 1800},
    # owner 2026-11-16: V020's own tools inside V021 (gm/v020tools); off in tests, on in the owner's zeus21.json
    "v020_tools": {"enabled": False, "mission_dir": "", "state_dir": "", "admins": [], "fallback_for_requests": True},
    "selftest": {"required": True, "auto_at_epoch": True, "min_distance_m": 3000, "abort_distance_m": 1500},
    "model": {"provider": "deepseek", "model": "deepseek-flash",
              "slots": {"fast": {"thinking": False}, "reason": {"thinking": True}}},
    "link": {"status_stale_s": 20, "heartbeat_stale_s": 25, "blind_gap_s": 20, "hb_expected_s": 2},
    "control": {
        "mission_tag": "V021",      # the running mission's name must contain this
        "expected_switches": {"digIn": False, "unitCheck": False, "autoCleanup": False, "legacyImport": False},
        "expected_lists": {"playGroups": 0, "puppets": 0, "townsWithLife": 0},
        "rescan_controllers_s": 10,
        "report_every_s": 60,
    },
    "assess": {
        "contact_decay_s": 45, "recovery_floor_s": 90, "awareness_knows": 1.5, "awareness_dist_m": 500,
        "hostile_near_m": 500, "moving_kmh": 3, "drought_s": 300, "standdown_onset_s": 30,
        "standdown_release_s": 60, "standdown_max_mind_s": 300,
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
        "max_gm_units": 60,         # V021: units this agent may have alive at once (placeGroup's own cap does not count them)
    },
    "mind": {
        "enabled": True,            # used only when DEEPSEEK_API_KEY is set (start_v021.bat)
        "deliberate_deadline_s": 25, "interpret_deadline_s": 4,
        "max_rounds": 2, "max_queries": 5,
        "max_tokens_deliberate": 2000, "max_tokens_interpret": 300,
        "interpret_confidence": 0.8,
    },
    "act": {"ack_wait_s": 5, "status_first_s": 5, "status_max_s": 30, "order_spacing_s": 25, "expiry_s_default": 20,
            "lease_renew_s": 20, "lease_span_s": 60},
    "speak": {"same_line_s": 600, "max_words": 30, "unsolicited_per_10min": 3, "hq_callsign": "Overlord",
              "zeus_banter_model": False},
    "build": {"min_build_dist_m": 600, "home_area_km": 3.5, "population": True, "max_gm_units": 60,
              "max_items_per_epoch": 12},
    "packs": {"enabled": ["base", "rhs"]},
    "transport": {"enabled": False},
    "vision": {"enabled": False},
}

STANDING_DEFAULTS = {
    "style.json": {"style": "relaxed",
                   "intel": {"enabled": True, "sources": ["drone", "intercepted radio", "spies", "locals"]},
                   "density": "medium", "offer_operation": True, "confirm_operations": True,
                   "open_requests": True, "admins": [],
                   "factions": {"enemy_side": "east", "enemy": "rhs_faction_msv", "player_side": "west"}},
    "personas.json": {},
    "base.json": {"pos": [15193, 17347], "radius_m": 400, "motor_pool": [], "selftest_sites": []},
    "hq_brief.json": {"text": "", "entries": []},
}


class ConfigError(ValueError):
    pass


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _schemas() -> dict:
    return schema.load(SCHEMA)


def _check(name: str, value: dict, sch: dict):
    problems = schema.errors(value, sch)
    if problems:
        raise ConfigError(f"{name}: " + "; ".join(problems[:8]))


def load_files(path: Path | None = None, standing_dir: Path | None = None) -> tuple[dict, dict]:
    """-> (zeus21 settings merged over the defaults, {standing file name: content}). Validated; raises ConfigError."""
    path = Path(path) if path is not None else AGENT_DIR / "zeus21.json"
    sd = Path(standing_dir) if standing_dir is not None else AGENT_DIR / "standing"
    sch = _schemas()
    over = {}
    if path.exists():
        try:
            over = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ConfigError(f"{path.name} is not valid JSON: {e}") from None
        _check(path.name, over, sch["zeus21_file"])
    cfg = _merge(copy.deepcopy(DEFAULTS), over)
    _check(path.name + " (with defaults)", cfg, sch["zeus21_file"])
    standing = {}
    for name, default in STANDING_DEFAULTS.items():
        p = sd / name
        val = copy.deepcopy(default)
        if p.exists():
            try:
                val = _merge(val, json.loads(p.read_text(encoding="utf-8")))
            except ValueError as e:
                raise ConfigError(f"standing/{name} is not valid JSON: {e}") from None
        _check(f"standing/{name}", val, sch["standing"][name])
        standing[name] = val
    standing["_dir"] = str(sd)
    return cfg, standing


def runtime(cfg: dict, standing: dict) -> dict:
    """The settings the moved V020P code reads, under V020P's key names (values as in V020P's defaults)."""
    p, c, m = cfg["paths"], cfg["control"], cfg["model"]
    style = standing["style.json"]
    base = standing["base.json"]
    out = {
        "version": cfg["version"], "mission_name": cfg["mission_name"], "max_level": cfg["max_level"],
        "rpt_dir": p["rpt_dir"], "mission_dir": p["mission_dir"], "mission_tag": c["mission_tag"],
        "agents_root": p["agents_root"], "lock_path": p["lock_path"], "journal_dir": p["journal_dir"],
        "bridge_dir": p["bridge_dir"],
        "expected_switches": dict(c["expected_switches"]), "expected_lists": dict(c["expected_lists"]),
        "status_stale_s": cfg["link"]["status_stale_s"], "heartbeat_stale_s": cfg["link"]["heartbeat_stale_s"],
        "rescan_controllers_s": c["rescan_controllers_s"], "report_every_s": c["report_every_s"],
        "base": {"pos": list(base["pos"]), "radius_m": base["radius_m"]},
        "assess": copy.deepcopy(cfg["assess"]),
        "desk": copy.deepcopy(cfg["desk"]),
        "operation": {"style": style["style"],
                      "intel": {"enabled": style["intel"]["enabled"], "sources": list(style["intel"]["sources"]),
                                "no_drone_reports_when_players_have_drones": True}},   # owner rule, always on
        "mind": dict(cfg["mind"], model=m["model"], reason_thinking=m["slots"]["reason"]["thinking"],
                     fast_thinking=m["slots"]["fast"]["thinking"],
                     standing_brief_file=str(Path(standing["_dir"]) / "hq_brief.json")),
        "sections": cfg, "standing": standing,
    }
    la = os.environ.get("LOCALAPPDATA", "")
    if not out["rpt_dir"] and la:
        out["rpt_dir"] = str(Path(la) / "Arma 3")
    if not out["bridge_dir"] and la:
        out["bridge_dir"] = str(Path(la) / "AIZeus" / "bridge")
    if not out["lock_path"]:
        out["lock_path"] = str(Path(la) / "AIZeus" / "zeus21.lock") if la else str(AGENT_DIR / "zeus21.lock")
    if not out["agents_root"]:
        out["agents_root"] = str(AGENT_DIR.parent)
    jd = Path(out["journal_dir"])
    out["journal_dir"] = str(jd if jd.is_absolute() else AGENT_DIR / jd)
    return out


def load(path: Path | None = None, standing_dir: Path | None = None) -> dict:
    cfg, standing = load_files(path, standing_dir)
    return runtime(cfg, standing)
