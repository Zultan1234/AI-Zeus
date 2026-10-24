"""V008 model router: which provider / model / key / thinking-mode each AI role uses.

Keys come from start_v009b.bat (or the environment):
  DEEPSEEK_API_KEY    main key (required unless every role uses another provider)
  OPENROUTER_API_KEY  optional - roles with "provider": "openrouter" use it
  CODER_API_KEY       optional - the skill builder (SkillSmith) uses it; with CODER_PROVIDER
                      (anthropic | openrouter | deepseek) and CODER_MODEL. Missing -> main key.

config.json "models": {"default": {...}, "<role>": {...overrides}} - roles: director, consult, officer,
designer, hq, gm, npc, ambient, compress, coder.

All agents keep talking "Anthropic-style" messages (content blocks, tool_use / tool_result) internally;
the OpenAI-format client (DeepSeek, OpenRouter) converts both ways. DeepSeek's documented thinking switch
is {"thinking": {"type": "enabled"|"disabled"}} in the OpenAI format; in thinking mode with tools the
reasoning_content must be sent back, which the converter does.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

URLS = {
    "deepseek": "https://api.deepseek.com/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "anthropic": "https://api.anthropic.com/v1/messages",
    "deepseek_anthropic": "https://api.deepseek.com/anthropic/v1/messages",
}
KEY_NAMES = ["DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "CODER_API_KEY", "CODER_PROVIDER", "CODER_MODEL"]
ROLES = ["director", "consult", "officer", "designer", "hq", "gm", "npc", "ambient", "compress", "coder"]
DEFAULT_MODELS = {
    "default": {"provider": "deepseek", "model": "deepseek-flash", "thinking": False},
    "director": {"thinking": True},
    "designer": {"thinking": True},
}


def load_keys(root: Path, bat_name: str, secrets: set | None = None) -> dict:
    """Environment first, then `set "NAME=value"` lines in the agent's own start .bat file."""
    out = {}
    text = ""
    p = Path(root) / bat_name
    if p.exists():
        text = p.read_text(errors="replace")
    for name in KEY_NAMES:
        v = os.environ.get(name, "").strip()
        if not v and text:
            m = re.search(r'set\s+"?' + name + r'\s*=\s*"?([^"\r\n]*)"?', text, re.I)
            v = (m.group(1).strip() if m else "")
        if v and ("paste" in v.lower() or "put-your" in v.lower() or v.startswith("%")):
            v = ""
        if v:
            out[name] = v
            if secrets is not None and name.endswith("_KEY"):
                secrets.add(v)
    return out


def _redact(s, secrets):
    for k in secrets or ():
        s = s.replace(k, "***")
    return s


class _HTTP:
    def __init__(self, url, headers, secrets=None, timeout=120):
        self.url, self.headers, self.secrets, self.timeout = url, headers, secrets or set(), timeout

    def post(self, payload, timeout=None):
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(), headers=self.headers)
        last = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                last = f"API {e.code}: {_redact(e.read()[:400].decode(errors='replace'), self.secrets)}"
                if e.code < 500 and e.code != 429:
                    break
            except Exception as e:
                last = _redact(str(e), self.secrets)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(last)


# ===================================================================== format conversion
def to_openai(system, messages, tools, thinking):
    out = [{"role": "system", "content": system}]
    for m in messages:
        c = m["content"]
        if isinstance(c, str):
            out.append({"role": m["role"], "content": c})
            continue
        if m["role"] == "user":
            texts = [b.get("text", "") for b in c if b.get("type") == "text"]
            for b in c:
                if b.get("type") == "tool_result":
                    content = b.get("content")
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"],
                                "content": content if isinstance(content, str) else json.dumps(content)})
            if texts:
                out.append({"role": "user", "content": "\n".join(texts)})
            continue
        msg = {"role": "assistant", "content": "".join(b.get("text", "") for b in c if b.get("type") == "text") or None}
        calls = [{"id": b["id"], "type": "function",
                  "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})}} for b in c if b.get("type") == "tool_use"]
        if calls:
            msg["tool_calls"] = calls
        if thinking:
            msg["reasoning_content"] = "".join(b.get("thinking", "") for b in c if b.get("type") == "thinking")
        if msg["content"] is None and not calls:
            msg["content"] = ""
        out.append(msg)
    body_tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                    "parameters": t["input_schema"]}} for t in tools or []]
    return out, body_tools


def from_openai(r) -> dict:
    ch = (r.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    blocks = []
    if msg.get("reasoning_content"):
        blocks.append({"type": "thinking", "thinking": msg["reasoning_content"]})
    if msg.get("content"):
        blocks.append({"type": "text", "text": msg["content"]})
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_raw": fn.get("arguments")}
        blocks.append({"type": "tool_use", "id": tc.get("id") or f"call_{len(blocks)}", "name": fn.get("name"), "input": args})
    fr = ch.get("finish_reason")
    stop = {"tool_calls": "tool_use", "length": "max_tokens"}.get(fr, "end_turn")
    u = r.get("usage") or {}
    cached = u.get("prompt_cache_hit_tokens") or (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return {"content": blocks, "stop_reason": stop,
            "usage": {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                      "cache_read_input_tokens": cached}}


def parse_json_text(text: str):
    t = text.strip()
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


# ===================================================================== clients
class OpenAIChatClient:
    """DeepSeek / OpenRouter (OpenAI chat-completions format)."""

    def __init__(self, provider, key, secrets=None):
        self.provider = provider
        h = {"content-type": "application/json", "authorization": f"Bearer {key}"}
        if provider == "openrouter":
            h["x-title"] = "AI Zeus"
        self.http = _HTTP(os.environ.get(f"{provider.upper()}_API_URL", URLS[provider]), h, secrets)

    def _thinking(self, body, thinking):
        if thinking is None:
            return
        if self.provider == "deepseek":
            body["thinking"] = {"type": "enabled" if thinking else "disabled"}
        elif self.provider == "openrouter":
            body["reasoning"] = {"enabled": bool(thinking)}

    def create(self, model, max_tokens, system, messages, tools, temperature=None, thinking=None):
        msgs, ts = to_openai(system, messages, tools, bool(thinking))
        body = {"model": model, "max_tokens": max_tokens, "messages": msgs}
        if ts:
            body["tools"] = ts
        if temperature is not None and not thinking:
            body["temperature"] = float(temperature)
        self._thinking(body, thinking)
        r = from_openai(self.http.post(body))
        if r["stop_reason"] == "max_tokens" and not any(b["type"] == "tool_use" for b in r["content"]):
            body["max_tokens"] = min(16000, max_tokens * 2)
            r = from_openai(self.http.post(body))
        return r

    def json_call(self, model, system, payload, max_tokens, temperature=None, thinking=None):
        body = {"model": model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system + "\n\nReply with ONE JSON object inside a ```json code block."},
                             {"role": "user", "content": json.dumps(payload, default=str)}]}
        if temperature is not None and not thinking:
            body["temperature"] = float(temperature)
        self._thinking(body, thinking)
        for _ in range(2):
            r = from_openai(self.http.post(body, timeout=180))
            if r["stop_reason"] == "max_tokens" and body["max_tokens"] < 16000:
                body["max_tokens"] = min(16000, body["max_tokens"] * 2)
                continue
            text = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
            v = parse_json_text(text)
            if v is None:
                raise ValueError(f"reply was not a JSON object: {text[:160]!r}")
            return v, r["usage"]
        raise ValueError("reply truncated even at 16000 tokens")


class AnthropicClient:
    """Anthropic Messages format (Claude as the coder, or DeepSeek's Anthropic endpoint)."""

    def __init__(self, provider, key, secrets=None):
        url = URLS.get(provider, URLS["anthropic"])
        self.http = _HTTP(url, {"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"}, secrets)

    def create(self, model, max_tokens, system, messages, tools, temperature=None, thinking=None):
        body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages, "tools": tools}
        if temperature is not None and not thinking:
            body["temperature"] = float(temperature)
        if thinking:
            body["thinking"] = {"type": "enabled", "budget_tokens": max(1024, min(4000, max_tokens // 2))}
        return self.http.post(body)

    def json_call(self, model, system, payload, max_tokens, temperature=None, thinking=None):
        body = {"model": model, "max_tokens": max_tokens,
                "system": system + "\n\nReply with ONE JSON object inside a ```json code block.",
                "messages": [{"role": "user", "content": json.dumps(payload, default=str)}]}
        if temperature is not None:
            body["temperature"] = float(temperature)
        r = self.http.post(body, timeout=180)
        text = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
        v = parse_json_text(text)
        if v is None:
            raise ValueError(f"reply was not a JSON object: {text[:160]!r}")
        return v, r.get("usage", {})


# ===================================================================== router
class Router:
    """client.create("role:officer", ...) -> the officer's provider/model/key/thinking. A plain model name
    (no "role:") goes to the default provider - keeps old call sites working."""

    def __init__(self, cfg, keys, secrets=None, log=None):
        self.cfg, self.keys, self.secrets, self.log = cfg, keys, secrets or set(), log or (lambda *a: None)
        self._clients: dict = {}
        self.notes: list = []

    def _client(self, provider, key):
        k = (provider, key[-6:] if key else "")
        if k not in self._clients:
            self._clients[k] = (AnthropicClient if provider in ("anthropic", "deepseek_anthropic") else OpenAIChatClient)(provider, key, self.secrets)
        return self._clients[k]

    def spec(self, role) -> dict:
        models = self.cfg.get("models") or DEFAULT_MODELS
        s = dict(DEFAULT_MODELS["default"])
        s.update(models.get("default") or {})
        s.update(DEFAULT_MODELS.get(role, {}) if "models" not in self.cfg else {})
        s.update(models.get(role) or {})
        s["role"] = role
        if role == "coder" and self.keys.get("CODER_API_KEY"):
            prov = (self.keys.get("CODER_PROVIDER") or "anthropic").lower()
            model = self.keys.get("CODER_MODEL")
            if model:
                s.update({"provider": prov, "model": model, "key_name": "CODER_API_KEY"})
            else:
                self._note("CODER_API_KEY set but CODER_MODEL is empty - the coder uses the default model")
        s.setdefault("key_name", {"deepseek": "DEEPSEEK_API_KEY", "deepseek_anthropic": "DEEPSEEK_API_KEY",
                                  "openrouter": "OPENROUTER_API_KEY"}.get(s["provider"], "CODER_API_KEY"))
        if not self.keys.get(s["key_name"]):
            dflt = dict(DEFAULT_MODELS["default"])
            dflt.update(models.get("default") or {})
            if s["provider"] != dflt["provider"]:
                self._note(f"no {s['key_name']} - role '{role}' falls back to {dflt['provider']}/{dflt['model']}")
            s.update({"provider": dflt["provider"], "model": dflt["model"], "key_name": "DEEPSEEK_API_KEY"
                      if dflt["provider"].startswith("deepseek") else "OPENROUTER_API_KEY"})
        if s.get("temperature") is None:
            s["temperature"] = (self.cfg.get("temperatures") or {}).get(role)
        return s

    def _note(self, text):
        if text not in self.notes:
            self.notes.append(text)
            self.log("warn", text)

    def _resolve(self, model):
        role = model[5:] if isinstance(model, str) and model.startswith("role:") else None
        s = self.spec(role or "default")
        if not role and model:
            s["model"] = model
        key = self.keys.get(s["key_name"])
        if not key:
            raise RuntimeError(f"no API key for {s['provider']} ({s['key_name']}) - put it in the start .bat file")
        return s, self._client(s["provider"], key)

    def create(self, model, max_tokens, system, messages, tools, temperature=None):
        s, c = self._resolve(model)
        r = c.create(s["model"], max_tokens, system, messages, tools,
                     temperature if temperature is not None else s.get("temperature"), s.get("thinking"))
        r.setdefault("usage", {})["model"] = s["model"]
        return r

    def json_call(self, model, system, payload, max_tokens, temperature=None):
        s, c = self._resolve(model)
        v, usage = c.json_call(s["model"], system, payload, max_tokens,
                               temperature if temperature is not None else s.get("temperature"), s.get("thinking"))
        usage = dict(usage or {})
        usage["model"] = s["model"]
        return v, usage

    def describe(self) -> list:
        lines = []
        for r in ROLES:
            s = self.spec(r)
            lines.append(f"{r}: {s['provider']}/{s['model']}{' +thinking' if s.get('thinking') else ''}")
        return lines
