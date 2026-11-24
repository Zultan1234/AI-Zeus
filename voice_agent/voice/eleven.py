"""ElevenLabs, as cheap as it can be: Flash v2.5 (half a credit per character), 16 kHz PCM (allowed on the free plan),
streamed so the first words play while the rest is still coming, and every line cached so nothing is paid for twice.
Standard library only. The key is read from ../KEY.txt (or ELEVENLABS_API_KEY) and never printed."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.elevenlabs.io"
RATE = 16000                                        # pcm_16000: raw 16-bit mono


def load_key(root: Path, files: list) -> tuple[str | None, str]:
    v = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if v:
        return v, "environment variable ELEVENLABS_API_KEY"
    for rel in files or []:
        p = (Path(root) / rel).resolve()
        if p.exists():
            for line in p.read_text(errors="replace").splitlines():
                t = line.strip().split("=", 1)[-1].strip().strip('"').strip("'")
                if t.startswith("sk_"):
                    return t, f"{p.name} (read at run time, not copied)"
    return None, "not found"


# what a mood does to Flash's voice settings (Flash has no emotion tags; these are free - no extra characters)
MOODS = {
    "calm": {"stability": 0.6, "speed": 0.97},
    "friendly": {"stability": 0.5, "speed": 1.0},
    "happy": {"stability": 0.4, "speed": 1.05},
    "nervous": {"stability": 0.3, "speed": 1.08},
    "scared": {"stability": 0.25, "speed": 1.12},
    "angry": {"stability": 0.3, "speed": 1.05},
    "sad": {"stability": 0.5, "speed": 0.9},
    "tired": {"stability": 0.6, "speed": 0.88},
    "suspicious": {"stability": 0.45, "speed": 0.95},
    "urgent": {"stability": 0.35, "speed": 1.12},
}


def settings_for(mood: str) -> dict:
    m = MOODS.get(str(mood or "").lower().strip(), MOODS["friendly"])
    return {"stability": m["stability"], "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": False,
            "speed": m["speed"]}


class Eleven:
    def __init__(self, key: str, model: str = "eleven_flash_v2_5", timeout: float = 60):
        self._key, self.model, self.timeout = key, model, timeout

    def _err(self, e) -> str:
        s = str(e)
        if isinstance(e, urllib.error.HTTPError):
            try:
                s = f"HTTP {e.code}: {e.read()[:300].decode(errors='replace')}"
            except Exception:                              # noqa: BLE001
                s = f"HTTP {e.code}"
        return s.replace(self._key, "***")

    def _get(self, path: str) -> dict:
        req = urllib.request.Request(API + path, headers={"xi-api-key": self._key})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except Exception as e:                             # noqa: BLE001
            raise RuntimeError(self._err(e)) from None

    # ------------------------------------------------------------------ account
    def credits(self) -> dict:
        """-> {"used", "limit", "left"} (needs the key's User permission)"""
        d = self._get("/v1/user/subscription")
        used, lim = int(d.get("character_count") or 0), int(d.get("character_limit") or 0)
        return {"used": used, "limit": lim, "left": lim - used, "tier": d.get("tier")}

    def voices(self) -> list:
        """The account's voices (premade ones cost no slot). -> [{voice_id, name, labels, description, category}]"""
        d = self._get("/v2/voices?page_size=100")
        out = []
        for v in d.get("voices") or []:
            out.append({"voice_id": v.get("voice_id"), "name": v.get("name"), "labels": v.get("labels") or {},
                        "description": v.get("description") or "", "category": v.get("category") or ""})
        return out

    # ------------------------------------------------------------------ speech
    def stream(self, voice_id: str, text: str, mood: str = "friendly", on_chunk=None) -> dict:
        """Streams raw 16 kHz PCM; on_chunk(bytes) is called as audio arrives (play it right away).
        -> {"pcm", "first_byte_s", "seconds", "chars"}"""
        q = urllib.parse.urlencode({"output_format": f"pcm_{RATE}"})
        body = {"text": text, "model_id": self.model, "voice_settings": settings_for(mood)}
        req = urllib.request.Request(f"{API}/v1/text-to-speech/{voice_id}/stream?{q}", data=json.dumps(body).encode(),
                                     method="POST", headers={"xi-api-key": self._key, "Content-Type": "application/json"})
        t0 = time.perf_counter()
        first = None
        buf = bytearray()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                while True:
                    ch = r.read(3200)                        # 0.1 s of audio
                    if not ch:
                        break
                    if first is None:
                        first = time.perf_counter() - t0
                    buf += ch
                    if on_chunk:
                        on_chunk(ch)
        except Exception as e:                             # noqa: BLE001
            raise RuntimeError(f"ElevenLabs: {self._err(e)}") from None
        return {"pcm": bytes(buf), "first_byte_s": first or 0.0, "seconds": time.perf_counter() - t0, "chars": len(text)}


FREE_OK = ("premade", "generated", "cloned")             # the free plan can't use library ("professional") voices by API


def usable(voices: list, tier: str | None, blocked: set | None = None) -> list:
    """Voices this account can really use through the API."""
    blocked = blocked or set()
    out = [v for v in voices if v.get("voice_id") not in blocked]
    if str(tier or "free").lower() == "free":
        out = [v for v in out if str(v.get("category") or "").lower() in FREE_OK]
    return out


def paid_only(err: str) -> bool:
    return "paid_plan_required" in err or "library voices" in err or "HTTP 402" in err


def pick_voice(voices: list, persona: str, taken: set | None = None) -> dict | None:
    """Zero-token voice choice: score each voice's labels against the persona's words."""
    p = persona.lower()
    female = any(w in p for w in ("woman", "female", "girl", "she ", "her ", "mother", "wife", "lady", "grandmother", "daughter"))
    old = any(w in p for w in ("old", "elderly", "grand", "aged", "veteran", "retired", "captain", "commander", "colonel",
                                "sergeant", "officer"))
    young = any(w in p for w in ("young", "teen", "boy", "girl", "kid", "student"))
    taken = taken or set()
    best, score = None, -1e9
    for v in voices:
        lab = {k: str(x).lower() for k, x in (v.get("labels") or {}).items()}
        blob = " ".join(lab.values()) + " " + str(v.get("description") or "").lower() + " " + str(v.get("name") or "").lower()
        s = 0.0
        g = lab.get("gender", "")
        s += 3 if (g == "female") == female and g else (-3 if g else 0)
        age = lab.get("age", "")
        if old:
            s += 2 if ("old" in age or "middle" in age) else -1
        if young:
            s += 2 if "young" in age else -1
        for w in set(re_words(p)):
            if len(w) > 3 and w in blob:
                s += 0.7
        if v.get("voice_id") in taken:
            s -= 2.5                                     # different people, different voices
        if s > score:
            best, score = v, s
    return best


def re_words(s: str) -> list:
    import re  # noqa: PLC0415
    return re.findall(r"[a-z]+", s.lower())
