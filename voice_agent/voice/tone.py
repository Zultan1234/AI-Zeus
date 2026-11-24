"""The tone agent: (text, tone) -> base voice, emotions, the line as it should be SAID, and the effect weights.

DeepSeek TTS has no emotion setting, so emotion goes in two ways:
  1. the words: the agent rewrites the line for delivery - pauses (...), stammers ("I- I"), breaks, emphasis (!), a
     sigh or "uh" - without changing what is said;
  2. the sound: each emotion pulls the effects its way (fear: faster, higher, shaky; anger: lower, rougher, louder...).
The agent chooses the weights itself; any it leaves out come from the emotions below, scaled by their intensity.
"""
from __future__ import annotations

from voice import dsp

EMOTIONS = {
    # emotion: weight changes at intensity 1.0 (added to neutral)
    "neutral": {},
    "calm": {"speed": -0.08, "reverb": 0.05},
    "happy": {"pitch_semitones": 1.2, "speed": 0.08, "treble_db": 1.5},
    "excited": {"pitch_semitones": 2.0, "speed": 0.16, "treble_db": 2.0},
    "sad": {"pitch_semitones": -1.5, "speed": -0.15, "treble_db": -2.5, "breath": 0.25},
    "fear": {"pitch_semitones": 1.5, "speed": 0.14, "tremolo": 0.45, "vibrato": 0.35, "breath": 0.3},
    "panic": {"pitch_semitones": 2.5, "speed": 0.25, "tremolo": 0.5, "vibrato": 0.45, "breath": 0.35},
    "anger": {"pitch_semitones": -1.0, "speed": 0.06, "rasp": 0.45, "bass_db": 2.0, "treble_db": 1.5},
    "contempt": {"pitch_semitones": -0.8, "speed": -0.06, "rasp": 0.15},
    "tired": {"pitch_semitones": -1.2, "speed": -0.18, "breath": 0.3, "treble_db": -2.0},
    "pain": {"pitch_semitones": 0.8, "tremolo": 0.4, "rasp": 0.3, "breath": 0.35},
    "drunk": {"speed": -0.14, "vibrato": 0.3, "rasp": 0.2},
    "nervous": {"pitch_semitones": 0.8, "speed": 0.1, "tremolo": 0.25, "vibrato": 0.2},
    "confident": {"pitch_semitones": -0.5, "speed": -0.03, "bass_db": 1.5},
    "whisper": {"breath": 0.8, "treble_db": 2.0, "volume_db": -6.0},
    "sarcastic": {"speed": -0.05, "pitch_semitones": 0.4},
}

SYSTEM = """You are the voice director of a military game (Arma 3). You get a LINE that a character will say and the
TONE the user wants (who is speaking, how, in what state). You decide how the line is voiced.

Return ONLY a JSON object:
{
  "base_voice": "tide" (male) or "stella" (female) - pick the one that matches the speaker,
  "emotions": [{"name": one of %s, "intensity": 0.0-1.0}],   (1-3 of them; the strongest first)
  "delivery_text": the SAME line rewritten to be SPOKEN with those emotions: pauses as "...", a stammer like "I- I",
                   a short sigh/"uh"/"hey" where natural, "!" for force, breaks with commas. Keep the meaning and the
                   language; no stage directions in brackets, no emojis, no markdown. Do not make it much longer.
  "weights": {
    "pitch_semitones": -5..5 (0 = the base voice; +2 younger/lighter/tense, -2 older/heavier/calm),
    "formant": 0.82..1.2 (head size: 0.88 big heavy man, 1.0 normal, 1.1 small/young, 1.15 teenager),
    "speed": 0.75..1.35 (1 = normal; nervous/excited faster, old/tired/sad slower),
    "bass_db": -8..8, "treble_db": -8..8,
    "rasp": 0..1 (smoker, angry shout, old age, wounded),
    "breath": 0..1 (whisper, exhausted, scared),
    "tremolo": 0..1 (shaking voice: fear, cold, crying, very old),
    "vibrato": 0..1 (wavering pitch: fear, drunk, very old),
    "reverb": 0..1 (indoors / big room / hall; 0 outdoors),
    "channel": "none" | "radio" (HQ, any radio call) | "phone" | "megaphone",
    "volume_db": -12..0 (whisper -6..-10)
  },
  "why": one short sentence
}
Be subtle: most real voices sit near 0 on most weights. Two characters that differ should differ in formant and pitch
first, then speed and colour."""


def system_prompt() -> str:
    return SYSTEM % ", ".join(EMOTIONS)


def emotion_weights(emotions: list) -> dict:
    """Weights the emotions imply (neutral = 0 / 1.0 multipliers)."""
    w = dict(dsp.DEFAULTS)
    for e in emotions or []:
        name = str(e.get("name") or "").lower()
        k = max(0.0, min(1.0, float(e.get("intensity", 0.6) or 0)))
        for key, val in EMOTIONS.get(name, {}).items():
            w[key] = w[key] + val * k
    return w


def decide(client, model: str, text: str, tone: str) -> dict:
    """Ask the agent; fill gaps from the emotions; clamp. -> plan dict (+ 'agent_s')"""
    plan, secs = client.chat_json(model, system_prompt(), f"LINE: {text}\nTONE: {tone or 'neutral, plain'}")
    return finish(plan, text, secs)


def finish(plan: dict, text: str, secs: float = 0.0) -> dict:
    emos = [e for e in (plan.get("emotions") or []) if isinstance(e, dict) and str(e.get("name", "")).lower() in EMOTIONS][:3]
    if not emos:
        emos = [{"name": "neutral", "intensity": 0.0}]
    from_emotions = emotion_weights(emos)
    given = plan.get("weights") if isinstance(plan.get("weights"), dict) else {}
    w = dict(from_emotions)
    w.update({k: v for k, v in given.items() if k in dsp.DEFAULTS})
    voice = str(plan.get("base_voice") or "tide").lower()
    if voice not in ("tide", "stella"):
        voice = "tide"
    delivery = str(plan.get("delivery_text") or "").strip() or text
    if len(delivery) > max(40, int(len(text) * 1.8)):
        delivery = text                                        # the agent padded it - keep the user's words
    return {"base_voice": voice, "emotions": emos, "delivery_text": delivery, "weights": dsp.clamp(w),
            "from_emotions": dsp.clamp(from_emotions), "why": str(plan.get("why") or "")[:200], "agent_s": secs}
