"""Who says what, with which engine - and as few tokens and characters as possible.

  NPC dialogue  -> ElevenLabs Flash v2.5 (a real, different voice per NPC; half a credit per character)
  command voice -> DeepSeek TTS + radio filter (Zeus, HQ: they talk most, the radio hides the rest)

Saving rules:
  * the NPC's brain is DeepSeek with a tiny prompt, the last 6 turns only, no thinking, max 50 output tokens;
  * it answers as "mood|line" - the mood sets ElevenLabs' voice settings for free (no tags, no extra characters);
  * every line is cut to `max_words` words at a sentence end (12 = about 4 s of speech);
  * every spoken line is cached on disk by voice + text + mood: a repeat costs nothing and plays at once;
  * short stock lines ("Copy.", "Don't shoot!") are always taken from the cache when they exist.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import numpy as np

from voice import audio, dsp
from voice import eleven as el
from voice.deepseek import chat_text

PRESETS = {
    "kostas": {"name": "Kostas", "kind": "npc",
               "persona": "Kostas, an old Greek fisherman in Kalithea. Nervous, talkative, a bit funny, smells of fish. Saw armed "
                          "men take a grey case into the fish warehouse last night. Scared of them, but likes NATO soldiers who are "
                          "polite. Wants his boat engine fixed."},
    "dora": {"name": "Dora", "kind": "npc",
             "persona": "Dora, a middle-aged woman who runs the fuel station outside Kalithea. Sharp, suspicious, sarcastic. Knows "
                        "the smugglers' blue van fills up every Tuesday. Only talks if someone buys something."},
    "benny": {"name": "Benny", "kind": "npc",
              "persona": "Corporal Benny Marsh, young NATO courier, wounded in the leg, hiding in a shed. Scared, in pain, relieved "
                         "to see friendly soldiers. Knows the laptop is in the grey case."},
    "overlord": {"name": "Overlord", "kind": "command",
                 "persona": "Overlord, NATO HQ radio operator. Calm, professional, radio procedure. Gives orders and confirms "
                            "reports. Ends with 'over' or 'out'."},
}

SYSTEM = ("You are {persona}\nA player soldier talks to you in an Arma 3 mission. Answer IN CHARACTER, spoken words only, "
          "at most {words} words, key fact first. No narration, no stage directions. If you don't know, say so in character.\n"
          "Format exactly: mood|line   (mood is one of: {moods})")


def cut_words(text: str, n: int) -> str:
    """At most n words, ending at a sentence end when possible."""
    t = re.sub(r"\s+", " ", re.sub(r"[*_#\[\]()]", "", text)).strip().strip('"')
    w = t.split(" ")
    if len(w) <= n:
        return t
    short = " ".join(w[:n])
    m = [x for x in re.finditer(r"[.!?…](?=\s|$)", short) if len(short[: x.end()].split()) >= 3]
    if m:
        return short[: m[-1].end()]                       # a whole sentence beats a cut-off one
    c = [x for x in re.finditer(r"[,;:—-](?=\s)", short) if len(short[: x.start()].split()) >= 4]
    if c:
        return short[: c[-1].start()] + "."
    return short.rstrip(",;:-") + "."


def parse_reply(raw: str, words: int) -> tuple[str, str]:
    mood, line = "friendly", raw.strip()
    m = re.match(r"^\s*([A-Za-z]+)\s*\|\s*(.+)$", raw.strip(), re.S)
    if m:
        mood, line = m.group(1).lower(), m.group(2)
    if mood not in el.MOODS:
        mood = "friendly"
    return mood, cut_words(line, words)


class Speaker:
    """One NPC (or a command voice): its persona, its voice, its short memory."""

    def __init__(self, ctx: dict, key: str, preset: dict):
        self.ctx, self.key = ctx, key
        self.name, self.kind, self.persona = preset["name"], preset.get("kind", "npc"), preset["persona"]
        self.voice_id = preset.get("voice_id")
        self.turns: list = []
        self.usage = {"in": 0, "out": 0, "cached": 0, "el_chars": 0, "ds_chars": 0, "lines": 0, "cache_hits": 0}

    # ------------------------------------------------------------------ thinking
    def reply(self, heard: str) -> tuple[str, str, dict]:
        cfg = self.ctx["cfg"]
        words = int(cfg.get("max_words_command" if self.kind == "command" else "max_words_npc", 12))
        sys_msg = SYSTEM.format(persona=self.persona, words=words, moods=", ".join(el.MOODS))
        msgs = [{"role": "system", "content": sys_msg}] + self.turns[-2 * int(cfg.get("memory_turns", 3)):] + \
               [{"role": "user", "content": heard}]
        raw, u = chat_text(self.ctx["ds"], cfg.get("brain_model", "deepseek-flash"), msgs, int(cfg.get("max_tokens", 50)))
        mood, line = parse_reply(raw, words)
        self.turns += [{"role": "user", "content": heard}, {"role": "assistant", "content": f"{mood}|{line}"}]
        for k in ("in", "out", "cached"):
            self.usage[k] += int(u.get(k) or 0)
        return mood, line, u

    # ------------------------------------------------------------------ speaking
    def _cache_path(self, text: str, mood: str) -> Path:
        h = hashlib.sha1(f"{self.kind}|{self.voice_id}|{mood}|{text.lower().strip()}".encode()).hexdigest()[:16]
        return self.ctx["root"] / "cache" / f"{self.name.lower()}_{h}.wav"

    def say(self, text: str, mood: str = "friendly", play=None, player_factory=None) -> dict:
        """Speaks `text` (cache -> engine). play(x, rate) plays a finished clip; player_factory(rate) -> streaming player.
        -> {"engine", "cached", "first_audio_s", "seconds", "chars", "out"}"""
        p = self._cache_path(text, mood)
        t0 = time.perf_counter()
        if p.exists():
            x, sr = audio.read_wav(p)
            if play:
                play(x, sr)
            self.usage["cache_hits"] += 1
            return {"engine": "cache", "cached": True, "first_audio_s": time.perf_counter() - t0, "seconds": 0.0, "chars": 0, "out": p}
        self.usage["lines"] += 1
        if self.kind == "npc":
            pl = player_factory(el.RATE) if player_factory else None
            r = self.ctx["el"].stream(self.voice_id, text, mood, on_chunk=pl.feed if pl else None)
            if pl:
                pl.close()
            x = audio.pcm16_to_float(r["pcm"])
            audio.write_wav(p, x, el.RATE)
            self.usage["el_chars"] += r["chars"]
            first = ((pl.first_play - t0) if pl and pl.first_play else r["first_byte_s"])
            if play and not pl:
                play(x, el.RATE)
            return {"engine": "elevenlabs", "cached": False, "first_audio_s": first, "seconds": r["seconds"], "chars": r["chars"],
                    "out": p}
        # command voice: DeepSeek + radio
        r = self.ctx["ds"].tts(text, self.ctx["cfg"].get("command_voice", "tide"))
        x = audio.pcm16_to_float(r["pcm"])
        y = dsp.apply(x, 24000, {"channel": "radio", "speed": 1.05 if mood in ("urgent", "angry") else 1.0})
        audio.write_wav(p, y, 24000)
        self.usage["ds_chars"] += r["chars"]
        first = time.perf_counter() - t0
        if play:
            play(y, 24000)
        return {"engine": "deepseek+radio", "cached": False, "first_audio_s": first, "seconds": r["seconds"], "chars": r["chars"], "out": p}


def load_npcs(root: Path) -> dict:
    p = root / "npcs.json"
    out = {k: dict(v) for k, v in PRESETS.items()}
    if p.exists():
        for k, v in json.loads(p.read_text(encoding="utf-8")).items():
            out.setdefault(k, {}).update(v)
    return out


def save_npcs(root: Path, npcs: dict):
    keep = {k: {kk: vv for kk, vv in v.items()} for k, v in npcs.items()}
    (root / "npcs.json").write_text(json.dumps(keep, indent=2, ensure_ascii=False), encoding="utf-8")


def float_to_pcm(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
