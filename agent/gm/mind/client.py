"""The ONLY module of V021 allowed to use the network (moved from V020P curator/mind_client.py, unchanged): one JSON request to the model, with a hard deadline.

Same provider plumbing as V020 (zeus8/models.py): DeepSeek's OpenAI-format endpoint, model `deepseek-flash`, the
thinking switch `{"thinking": {"type": "enabled"|"disabled"}}`, key from the environment variable DEEPSEEK_API_KEY,
which start_v021.bat sets. Differences from V020, on purpose:
  * one attempt per call and a hard deadline (handoff 5.3: 4 s for Interpret, 25 s for Deliberate); a late or broken
    answer is the caller's HOLD, never a retry storm;
  * the key is never logged, never put in an error text, never returned.
The model can only return text. Nothing here can reach the game.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from gm.legacy_api.prices import MODEL_PRICE

URL = os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com/chat/completions")
KEY_ENV = "DEEPSEEK_API_KEY"


class ModelError(RuntimeError):
    pass


def have_key() -> bool:
    k = os.environ.get(KEY_ENV, "").strip()
    return bool(k) and not k.upper().startswith(("PASTE", "YOUR"))


def parse_json_text(text: str):
    """The JSON object in a reply (a ```json block or the first {...}); None if there is none (as V020)."""
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    t = t[i:j + 1]
    for cand in (t, re.sub(r",\s*([}\]])", r"\1", t)):
        try:
            v = json.loads(cand)
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            continue
    return None


def cost_usd(model: str, usage: dict) -> float:
    pi, po, pc = MODEL_PRICE.get(model, MODEL_PRICE["deepseek-flash"])
    tin = int(usage.get("prompt_tokens") or 0)
    cached = min(int(usage.get("prompt_cache_hit_tokens") or 0), tin)
    tout = int(usage.get("completion_tokens") or 0)
    return round(((tin - cached) * pi + cached * pc + tout * po) / 1_000_000, 6)


class ModelClient:
    def __init__(self, model: str = "deepseek-flash", url: str = URL):
        self.model, self.url = model, url

    def json_call(self, system: str, messages: list, max_tokens: int, deadline_s: float, thinking: bool) -> dict:
        """-> {"obj": dict|None, "text": str, "usage": {...}, "latency_s": float, "cost_usd": float}.
        Raises ModelError on a transport problem or when the deadline passes."""
        key = os.environ.get(KEY_ENV, "").strip()
        if not key:
            raise ModelError("no DEEPSEEK_API_KEY in the environment (set it in start_v021.bat)")
        body = {"model": self.model, "max_tokens": int(max_tokens),
                "messages": [{"role": "system", "content": system}] + list(messages),
                "thinking": {"type": "enabled" if thinking else "disabled"}}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json", "authorization": f"Bearer {key}"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=max(1.0, float(deadline_s))) as resp:
                r = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode(errors="replace").replace(key, "***")
            raise ModelError(f"API {e.code}: {detail}") from None
        except Exception as e:                                   # timeout, DNS, connection reset...
            raise ModelError(f"{type(e).__name__}: {str(e).replace(key, '***')[:200]}") from None
        latency = time.time() - t0
        if latency > deadline_s:
            raise ModelError(f"late: {latency:.1f} s > {deadline_s} s")
        ch = (r.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        text = msg.get("content") or ""
        usage = r.get("usage") or {}
        return {"obj": parse_json_text(text), "text": text[:4000], "usage": usage, "latency_s": round(latency, 2),
                "cost_usd": cost_usd(self.model, usage), "finish": ch.get("finish_reason"),
                "reasoning_chars": len(msg.get("reasoning_content") or "")}
