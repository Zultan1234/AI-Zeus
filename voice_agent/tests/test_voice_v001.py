"""Voice Agent V001 offline tests: effects on a synthetic voice, the tone agent's plan handling, the CLI paths with a
fake DeepSeek. No network."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice import audio, dsp, tone  # noqa: E402
from voice import deepseek as ds  # noqa: E402
import voice_agent_v001 as va  # noqa: E402

SR = 24000


def vowel(f0=140.0, secs=1.5, sr=SR):
    """A buzzy 'aah': harmonics of f0 shaped by two formants (700 Hz, 1200 Hz)."""
    t = np.arange(int(secs * sr)) / sr
    x = np.zeros_like(t)
    for h in range(1, int(5000 / f0)):
        f = h * f0
        amp = 1 / h * (np.exp(-((f - 700) / 180) ** 2) * 3 + np.exp(-((f - 1200) / 220) ** 2) * 2 + 0.15)
        x += amp * np.sin(2 * np.pi * f * t)
    return (x / np.max(np.abs(x)) * 0.8).astype(np.float32)


def f0_of(x, sr=SR):
    seg = x[len(x) // 4: len(x) // 4 + 4096].astype(np.float64)
    seg -= seg.mean()
    ac = np.correlate(seg, seg, "full")[len(seg) - 1:]
    lo, hi = int(sr / 500), int(sr / 60)
    return sr / (lo + int(np.argmax(ac[lo:hi])))


def centroid(x, sr=SR):
    m = np.abs(np.fft.rfft(x[: sr]))
    f = np.fft.rfftfreq(len(x[: sr]), 1 / sr)
    band = f < 4000
    return float((m[band] * f[band]).sum() / m[band].sum())


class TestDSP(unittest.TestCase):
    def test_speed_keeps_pitch(self):
        x = vowel()
        y = dsp.time_stretch(x, 1.25)
        self.assertAlmostEqual(len(y), len(x) / 1.25, delta=2)
        self.assertAlmostEqual(f0_of(y), 140, delta=8)

    def test_pitch_keeps_length(self):
        x = vowel()
        y = dsp.pitch_shift(x, 12)
        self.assertEqual(len(y), len(x))
        self.assertAlmostEqual(f0_of(y), 280, delta=15)
        self.assertAlmostEqual(f0_of(dsp.pitch_shift(x, -5)), 140 * 2 ** (-5 / 12), delta=8)

    def test_formant_moves_colour_not_pitch(self):
        x = vowel()
        y = dsp.formant_shift(x, 1.18)
        self.assertAlmostEqual(f0_of(y), 140, delta=8)
        self.assertGreater(centroid(y), centroid(x) * 1.05)
        self.assertLess(centroid(dsp.formant_shift(x, 0.85)), centroid(x))

    def test_radio_is_band_limited_and_has_squelch(self):
        x = vowel()
        y = dsp.apply(x, SR, {"channel": "radio"})
        self.assertGreater(len(y), len(x))                    # click + squelch tail
        m = np.abs(np.fft.rfft(y[2000: 2000 + SR // 2]))
        f = np.fft.rfftfreq(SR // 2, 1 / SR)
        self.assertLess(m[f > 6000].mean(), m[(f > 500) & (f < 2500)].mean() * 0.2)

    def test_full_chain_is_finite_and_peaks_right(self):
        w = {"pitch_semitones": -2, "formant": 0.9, "speed": 0.9, "bass_db": 3, "treble_db": -2, "rasp": 0.5, "breath": 0.3,
             "tremolo": 0.4, "vibrato": 0.4, "reverb": 0.5, "channel": "megaphone", "volume_db": -3}
        y = dsp.apply(vowel(), SR, w)
        self.assertTrue(np.isfinite(y).all())
        self.assertLessEqual(float(np.max(np.abs(y))), 10 ** (-4 / 20) + 1e-3)

    def test_clamp(self):
        w = dsp.clamp({"pitch_semitones": 40, "formant": 0.1, "channel": "walkie", "speed": "fast", "nonsense": 3})
        self.assertEqual(w["pitch_semitones"], 5.0)
        self.assertEqual(w["formant"], 0.82)
        self.assertEqual(w["channel"], "none")
        self.assertEqual(w["speed"], 1.0)
        self.assertNotIn("nonsense", w)


class TestTone(unittest.TestCase):
    def test_emotions_fill_what_the_agent_left_out(self):
        plan = tone.finish({"base_voice": "tide", "emotions": [{"name": "fear", "intensity": 1.0}],
                            "delivery_text": "Th- they went... that way!", "weights": {"formant": 0.9}}, "They went that way")
        w = plan["weights"]
        self.assertEqual(w["formant"], 0.9)                    # the agent's choice
        self.assertGreater(w["tremolo"], 0.3)                  # from fear
        self.assertGreater(w["speed"], 1.0)
        self.assertEqual(plan["delivery_text"], "Th- they went... that way!")

    def test_bad_agent_output_is_safe(self):
        plan = tone.finish({"base_voice": "robot", "emotions": [{"name": "rage-ish"}], "delivery_text": "x" * 500}, "Hello there")
        self.assertEqual(plan["base_voice"], "tide")
        self.assertEqual(plan["delivery_text"], "Hello there")
        self.assertEqual(plan["emotions"][0]["name"], "neutral")

    def test_prompt_lists_emotions(self):
        self.assertIn("panic", tone.system_prompt())


class TestKeys(unittest.TestCase):
    def test_key_from_the_agent_bat_not_copied(self):
        d = Path(tempfile.mkdtemp())
        (d / "start.bat").write_text('set "DEEPSEEK_API_KEY=sk-test123"\n')
        import os
        old = os.environ.pop("DEEPSEEK_API_KEY", None)
        try:
            k, src = ds.load_key(d, ["start.bat"])
        finally:
            if old:
                os.environ["DEEPSEEK_API_KEY"] = old
        self.assertEqual(k, "sk-test123")
        self.assertNotIn("sk-test123", src)

    def test_errors_hide_the_key(self):
        c = ds.DeepSeek("sk-secret")
        self.assertNotIn("sk-secret", c._err(Exception("bad key sk-secret")))


class TestFiles(unittest.TestCase):
    def test_float_and_extensible_wav(self):
        import struct
        x = vowel(secs=0.5, sr=48000)
        raw = x.astype("<f4").tobytes()
        fmt = struct.pack("<HHIIHH", 3, 1, 48000, 48000 * 4, 4, 32)
        wav = b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(raw)) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt \
            + b"data" + struct.pack("<I", len(raw)) + raw
        y, sr = audio.read_wav(wav)
        self.assertEqual(sr, 48000)
        self.assertTrue(np.allclose(y, x, atol=1e-6))
        st = np.stack([x, x], 1)
        raw2 = (st * 32767).astype("<i2").tobytes()
        ext = struct.pack("<HHIIHHHHI", 0xFFFE, 2, 48000, 48000 * 4, 4, 16, 22, 16, 3) + struct.pack("<H", 1) + b"\x00" * 14
        wav2 = b"RIFF" + struct.pack("<I", 4 + 8 + len(ext) + 8 + len(raw2)) + b"WAVE" + b"fmt " + struct.pack("<I", len(ext)) + ext \
            + b"data" + struct.pack("<I", len(raw2)) + raw2
        y2, _ = audio.read_wav(wav2)
        self.assertAlmostEqual(float(np.max(np.abs(y2 - x))), 0, delta=1e-3)

    def test_m4a_named_wav_is_converted(self):
        ff = audio.ffmpeg()
        if not ff:
            self.skipTest("no ffmpeg here")
        import subprocess
        d = Path(tempfile.mkdtemp())
        src = d / "src.wav"
        audio.write_wav(src, vowel(secs=1.0, sr=44100), 44100)
        fake = d / "Recording (4).wav"
        subprocess.run([ff, "-v", "error", "-y", "-i", str(src), "-c:a", "aac", "-f", "mp4", str(fake)], check=True)
        self.assertEqual(audio.sniff(fake), "m4a/mp4")
        x, sr, how = audio.load_any(fake)
        self.assertEqual(sr, 16000)
        self.assertAlmostEqual(len(x) / sr, 1.0, delta=0.1)
        self.assertIn("named .wav", how)


class FakeClient:
    def __init__(self):
        self.asr_calls = 0
        self.tts_calls = 0

    def asr(self, wav, filename="x.wav"):
        self.asr_calls += 1
        x, sr = audio.read_wav(wav)
        assert sr == 16000
        return {"text": f"part of {len(x) / sr:.0f} seconds", "seconds": 0.4}

    def tts(self, text, voice="tide"):
        self.tts_calls += 1
        x = vowel(secs=1.0)
        return {"pcm": (x * 32767).astype("<i2").tobytes(), "first_byte_s": 0.2, "seconds": 0.5, "chars": len(text)}

    def chat_json(self, model, system, user, max_tokens=700):
        return ({"base_voice": "tide", "emotions": [{"name": "nervous", "intensity": 0.7}],
                 "delivery_text": "Uh... hello, soldiers.", "weights": {"formant": 0.92, "rasp": 0.3}, "why": "old smoker"}, 0.3)


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.keep = va.ROOT
        va.ROOT = self.tmp

    def tearDown(self):
        va.ROOT = self.keep

    def test_transcribe_long_recording_in_parts(self):
        x = np.concatenate([vowel(secs=1.0, sr=44100)] * 150)           # 150 s at 44.1 kHz
        p = self.tmp / "long.wav"
        audio.write_wav(p, x, 44100)
        c = FakeClient()
        r = va.transcribe(c, {"asr_chunk_s": 110}, p)
        self.assertEqual(r["parts"], 2)
        self.assertEqual(c.asr_calls, 2)
        self.assertAlmostEqual(r["audio_s"], 150, delta=0.5)
        self.assertTrue(Path(r["saved"]).exists())
        self.assertTrue((self.tmp / "logs" / "voice_log.jsonl").exists())

    def test_speak_then_tweak_uses_the_cache(self):
        c = FakeClient()
        plan = tone.decide(c, "m", "Hello soldiers", "nervous old smoker")
        r = va.render(c, {}, plan, "nervous old smoker")
        self.assertTrue(r["out"].exists())
        self.assertEqual(c.tts_calls, 1)
        va.Last.plan = plan
        self.assertEqual(va.parse_tweaks("pitch_semitones=-3 channel=radio voice=stella", plan), ["pitch_semitones", "channel", "voice"])
        va.render(c, {}, plan, "tweak")                         # new voice -> one more speech call
        va.render(c, {}, plan, "tweak2")                        # same voice and text -> from the cache
        self.assertEqual(c.tts_calls, 2)
        x, sr = audio.read_wav(va.Last.out)
        self.assertEqual(sr, 24000)

    def test_paths_from_drag_and_drop(self):
        self.assertEqual(str(va.clean_path('"C:\\a b\\x.wav"')), "C:\\a b\\x.wav")
        self.assertEqual(str(va.clean_path("& 'C:\\a b\\x.wav'")), "C:\\a b\\x.wav")


if __name__ == "__main__":
    unittest.main()
