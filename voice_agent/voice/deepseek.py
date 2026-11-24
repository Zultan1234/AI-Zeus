"""DeepSeek: speech to text, text to speech, and the small chat call for the tone agent. Standard library only.

The API key is read at run time from the environment or from the AI Zeus start .bat (config "key_files"); it is never
copied, printed or written anywhere."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ASR_URL = "https://api.deepseek.com/v1/tools/asr"
TTS_URL = "https://api.deepseek.com/v1/tools/tts"
CHAT_URL = "https://api.deepseek.com/chat/completions"
PRICES = {"asr_per_hour": 0.116, "tts_per_10k_chars": 0.45}      # list prices (DeepSeek docs, Nov 2026)


def load_key(root: Path, key_files: list) -> tuple[str | None, str]:
    v = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if v:
        return v, "environment variable DEEPSEEK_API_KEY"
    for rel in key_files or []:
        p = (Path(root) / rel).resolve()
        if not p.exists():
            continue
        m = re.search(r'set\s+"?DEEPSEEK_API_KEY\s*=\s*"?([^"\r\n]*)"?', p.read_text(errors="replace"), re.I)
        k = (m.group(1).strip() if m else "")
        if k and "paste" not in k.lower() and "put-your" not in k.lower():
            return k, f"{p.name} (read at run time, not copied)"
    return None, "not found"


class DeepSeek:
    def __init__(self, key: str, timeout: float = 90):
        self._key = key
        self.timeout = timeout

    def _err(self, e) -> str:
        s = str(e)
        if isinstance(e, urllib.error.HTTPError):
            try:
                s = f"HTTP {e.code}: {e.read()[:300].decode(errors='replace')}"
            except Exception:                              # noqa: BLE001
                s = f"HTTP {e.code}"
        return s.replace(self._key, "***") if self._key else s

    # ------------------------------------------------------------------ speech to text
    def asr(self, wav: bytes, filename="speech.wav") -> dict:
        """-> {"text", "duration_ms", "seconds"(round trip), "request_id"}"""
        b = uuid.uuid4().hex
        body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                f"Content-Type: audio/wav\r\n\r\n").encode() + wav + f"\r\n--{b}--\r\n".encode()
        req = urllib.request.Request(ASR_URL, data=body, method="POST", headers={
            "Authorization": f"Bearer {self._key}", "Content-Type": f"multipart/form-data; boundary={b}"})
        t0 = time.perf_counter()
        last = ""
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    out = json.loads(r.read())
                out["seconds"] = time.perf_counter() - t0
                return out
            except urllib.error.HTTPError as e:
                last = self._err(e)
                if e.code not in (429, 503, 504):
                    break
            except Exception as e:                         # noqa: BLE001
                last = self._err(e)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"speech to text failed: {last}")

    # ------------------------------------------------------------------ text to speech
    def tts(self, text: str, voice: str = "tide") -> dict:
        """-> {"pcm": bytes (16-bit mono 24 kHz), "first_byte_s", "seconds", "chars"}"""
        payload = {"text": text, "voice_id": voice, "format": "pcm", "filter_markdown": True}
        req = urllib.request.Request(TTS_URL, data=json.dumps(payload).encode(), method="POST", headers={
            "Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        t0 = time.perf_counter()
        last = ""
        for attempt in range(3):
            try:
                first = None
                buf = bytearray()
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    while True:
                        chunk = r.read(8192)
                        if not chunk:
                            break
                        if first is None:
                            first = time.perf_counter() - t0
                        buf += chunk
                if not buf:
                    raise RuntimeError("empty audio")
                return {"pcm": bytes(buf), "first_byte_s": first or 0.0, "seconds": time.perf_counter() - t0,
                        "chars": billed_chars(text)}
            except urllib.error.HTTPError as e:
                last = self._err(e)
                if e.code not in (429, 503, 504):
                    break
            except Exception as e:                         # noqa: BLE001
                last = self._err(e)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"text to speech failed: {last}")

    # ------------------------------------------------------------------ the tone agent's model call
    def chat_json(self, model: str, system: str, user: str, max_tokens: int = 700) -> tuple[dict, float]:
        body = {"model": model, "max_tokens": max_tokens, "temperature": 0.6, "response_format": {"type": "json_object"},
                "thinking": {"type": "disabled"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(CHAT_URL, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        t0 = time.perf_counter()
        last = ""
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    out = json.loads(r.read())
                txt = out["choices"][0]["message"]["content"] or "{}"
                txt = re.sub(r"^```(?:json)?|```$", "", txt.strip()).strip()
                return json.loads(txt), time.perf_counter() - t0
            except urllib.error.HTTPError as e:
                last = self._err(e)
                if e.code not in (429, 500, 502, 503, 504):
                    break
            except Exception as e:                         # noqa: BLE001
                last = self._err(e)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"tone agent failed: {last}")


def chat_text(client: "DeepSeek", model: str, messages: list, max_tokens: int = 60, temperature: float = 0.8) -> tuple[str, dict]:
    """A short plain-text reply (no JSON, no thinking: the fewest tokens). -> text, {"seconds", "in", "out"}"""
    body = {"model": model, "max_tokens": max_tokens, "temperature": temperature, "thinking": {"type": "disabled"},
            "messages": messages}
    req = urllib.request.Request(CHAT_URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {client._key}", "Content-Type": "application/json"})
    t0 = time.perf_counter()
    last = ""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=client.timeout) as r:
                out = json.loads(r.read())
            u = out.get("usage") or {}
            return (str(out["choices"][0]["message"]["content"] or "").strip(),
                    {"seconds": time.perf_counter() - t0, "in": u.get("prompt_tokens", 0), "out": u.get("completion_tokens", 0),
                     "cached": u.get("prompt_cache_hit_tokens", 0)})
        except urllib.error.HTTPError as e:
            last = client._err(e)
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:                             # noqa: BLE001
            last = client._err(e)
        time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"chat failed: {last}")


def billed_chars(text: str) -> int:
    return sum(2 if "一" <= ch <= "鿿" else 1 for ch in text)


def asr_cost(seconds: float) -> float:
    return math_ceil(seconds) / 3600 * PRICES["asr_per_hour"]


def tts_cost(chars: int) -> float:
    return chars / 10000 * PRICES["tts_per_10k_chars"]


def math_ceil(x: float) -> int:
    i = int(x)
    return i if i == x else i + 1
