"""V027 token tally: every model call the agent makes (Router.create / Router.json_call) is counted per role, with an
estimated cost from zeus5.runtime.MODEL_PRICE. Nothing about the calls changes."""
from __future__ import annotations

import threading
import time

LOCK = threading.Lock()
TALLY: dict = {"since": time.time(), "calls": 0, "in": 0, "out": 0, "cached": 0, "usd": 0.0, "by_role": {}}


def price(model: str) -> tuple:
    try:
        from zeus5.runtime import MODEL_PRICE  # noqa: PLC0415
    except Exception:                                      # noqa: BLE001
        MODEL_PRICE = {}
    for k, v in MODEL_PRICE.items():
        if k in str(model or ""):
            return v
    return (0.30, 1.20, 0.006)


def add(role: str, model: str, usage: dict):
    u = usage or {}
    tin = int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
    tout = int(u.get("output_tokens") or u.get("completion_tokens") or 0)
    cached = int(u.get("cache_read_input_tokens") or u.get("prompt_cache_hit_tokens") or 0)
    p_in, p_out, p_hit = price(model or u.get("model", ""))
    usd = ((tin - cached) * p_in + cached * p_hit + tout * p_out) / 1e6
    with LOCK:
        TALLY["calls"] += 1
        TALLY["in"] += tin
        TALLY["out"] += tout
        TALLY["cached"] += cached
        TALLY["usd"] += usd
        r = TALLY["by_role"].setdefault(str(role or "?"), {"calls": 0, "in": 0, "out": 0, "cached": 0, "usd": 0.0})
        r["calls"] += 1
        r["in"] += tin
        r["out"] += tout
        r["cached"] += cached
        r["usd"] += usd


def snapshot() -> dict:
    with LOCK:
        d = {k: (dict(v) if isinstance(v, dict) else v) for k, v in TALLY.items()}
        d["by_role"] = {k: dict(v) for k, v in TALLY["by_role"].items()}
    d["usd"] = round(d["usd"], 4)
    for v in d["by_role"].values():
        v["usd"] = round(v["usd"], 4)
    return d


def install():
    from zeus8 import models  # noqa: PLC0415
    R = models.Router
    if getattr(R, "_v027", False):
        return
    oc, oj = R.create, R.json_call

    def create(self, model, max_tokens, system, messages, tools, temperature=None):
        r = oc(self, model, max_tokens, system, messages, tools, temperature)
        try:
            u = (r or {}).get("usage") or {}
            add(model, u.get("model", model), u)
        except Exception:                                  # noqa: BLE001
            pass
        return r

    def json_call(self, model, system, payload, max_tokens, temperature=None):
        v, usage = oj(self, model, system, payload, max_tokens, temperature)
        try:
            add(model, (usage or {}).get("model", model), usage or {})
        except Exception:                                  # noqa: BLE001
            pass
        return v, usage

    R.create, R.json_call, R._v027 = create, json_call, True
