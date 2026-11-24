"""Voice effects, numpy + scipy only (no compiled audio libraries to install).

Everything works on mono float32 arrays in [-1, 1] at one sample rate (DeepSeek TTS gives 24 kHz).

    pitch_shift   higher / lower voice, same length
    formant_shift bigger / smaller "head" (the strongest cue for a different person), same pitch
    speed         faster / slower, same pitch (phase vocoder)
    eq            bass / treble in dB
    rasp          throat roughness (soft saturation + a little grit)
    breath        breathy / whispery air
    tremolo       shaky loudness (fear, cold, old age)
    vibrato       shaky pitch
    reverb        a room around the voice
    channel       none | radio | phone | megaphone  (radio adds hiss and the squelch at the end)
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

N_FFT = 1024
HOP = 256


# ---------------------------------------------------------------------- STFT
def stft(x: np.ndarray) -> np.ndarray:
    w = np.hanning(N_FFT).astype(np.float32)
    pad = np.pad(x, (N_FFT // 2, N_FFT // 2))
    n = 1 + max(0, (len(pad) - N_FFT) // HOP)
    frames = np.lib.stride_tricks.as_strided(pad, shape=(n, N_FFT), strides=(pad.strides[0] * HOP, pad.strides[0]))
    return np.fft.rfft(frames * w, axis=1).T                      # (bins, frames)


def istft(S: np.ndarray, length: int | None = None) -> np.ndarray:
    w = np.hanning(N_FFT).astype(np.float32)
    frames = np.fft.irfft(S.T, n=N_FFT, axis=1) * w
    n = frames.shape[0]
    out = np.zeros(N_FFT + HOP * (n - 1), dtype=np.float64)
    norm = np.zeros_like(out)
    for i in range(n):
        out[i * HOP:i * HOP + N_FFT] += frames[i]
        norm[i * HOP:i * HOP + N_FFT] += w ** 2
    out = out / np.maximum(norm, 1e-6)
    out = out[N_FFT // 2:]
    if length is not None:
        out = out[:length] if len(out) >= length else np.pad(out, (0, length - len(out)))
    return out.astype(np.float32)


# ---------------------------------------------------------------------- time and pitch
def time_stretch(x: np.ndarray, rate: float) -> np.ndarray:
    """rate > 1 = faster (shorter), pitch unchanged. Phase vocoder."""
    if abs(rate - 1.0) < 1e-3 or len(x) < N_FFT:
        return x.astype(np.float32)
    S = stft(x)
    steps = np.arange(0, S.shape[1] - 1, rate)
    omega = np.linspace(0, math.pi * HOP, S.shape[0])             # expected phase advance per hop
    phase = np.angle(S[:, 0])
    out = np.zeros((S.shape[0], len(steps)), dtype=np.complex64)
    for t, step in enumerate(steps):
        i = int(step)
        a = step - i
        c0, c1 = S[:, i], S[:, i + 1]
        mag = (1 - a) * np.abs(c0) + a * np.abs(c1)
        out[:, t] = mag * np.exp(1j * phase)
        dphi = np.angle(c1) - np.angle(c0) - omega
        dphi = dphi - 2 * math.pi * np.round(dphi / (2 * math.pi))
        phase = phase + omega + dphi
    return istft(out, int(round(len(x) / rate)))


def resample(x: np.ndarray, new_len: int) -> np.ndarray:
    if new_len == len(x) or new_len < 2:
        return x.astype(np.float32)
    return signal.resample(x, new_len).astype(np.float32)


def envelope_cepstral(mag: np.ndarray, lifter: int = 36) -> np.ndarray:
    """Smooth spectral envelope of each frame (bins, frames)."""
    logm = np.log(np.maximum(mag, 1e-7))
    cep = np.fft.irfft(logm, axis=0)
    cep[lifter:-lifter or None, :] = 0
    return np.exp(np.fft.rfft(cep, axis=0).real)


def formant_shift(x: np.ndarray, factor: float) -> np.ndarray:
    """factor > 1 = smaller head (younger / lighter), < 1 = bigger (heavier). Pitch unchanged."""
    if abs(factor - 1.0) < 1e-3 or len(x) < N_FFT:
        return x.astype(np.float32)
    S = stft(x)
    mag, ph = np.abs(S), np.angle(S)
    env = envelope_cepstral(mag)
    k = np.arange(mag.shape[0], dtype=np.float64)
    src = np.clip(k / factor, 0, mag.shape[0] - 1)
    new_env = np.empty_like(env)
    for f in range(env.shape[1]):
        new_env[:, f] = np.interp(src, k, env[:, f])
    gain = np.clip(new_env / np.maximum(env, 1e-7), 0.05, 20.0)
    return istft(mag * gain * np.exp(1j * ph), len(x))


def pitch_shift(x: np.ndarray, semitones: float, keep_formants: bool = True) -> np.ndarray:
    if abs(semitones) < 0.05:
        return x.astype(np.float32)
    r = 2 ** (semitones / 12.0)
    y = resample(time_stretch(x, 1.0 / r), len(x))               # stretch longer, then squeeze = higher pitch
    if keep_formants:
        y = formant_shift(y, 1.0 / r)                            # undo the "chipmunk" formant move
    return y


# ---------------------------------------------------------------------- colour
def _sos(kind, f, sr, order=2):
    nyq = sr / 2
    if kind == "band":
        return signal.butter(order, [max(20, f[0]) / nyq, min(nyq * 0.98, f[1]) / nyq], btype="band", output="sos")
    return signal.butter(order, min(f, nyq * 0.98) / nyq, btype=kind, output="sos")


def eq(x, sr, bass_db=0.0, treble_db=0.0):
    y = x.astype(np.float64)
    if abs(bass_db) > 0.1:
        y = y + (10 ** (bass_db / 20) - 1) * signal.sosfilt(_sos("low", 250, sr), x)
    if abs(treble_db) > 0.1:
        y = y + (10 ** (treble_db / 20) - 1) * signal.sosfilt(_sos("high", 3000, sr), x)
    return y.astype(np.float32)


def _env(x, sr, ms=15):
    n = max(1, int(sr * ms / 1000))
    return np.convolve(np.abs(x), np.ones(n) / n, mode="same")


def rasp(x, sr, amount, rng):
    if amount <= 0.01:
        return x
    d = 1 + 6 * amount
    sat = np.tanh(x * d) / math.tanh(d)
    grit = signal.sosfilt(_sos("band", (900, 4000), sr), rng.standard_normal(len(x))) * _env(x, sr) * 0.6 * amount
    return ((1 - amount * 0.7) * x + amount * 0.7 * sat + grit).astype(np.float32)


def breath(x, sr, amount, rng):
    if amount <= 0.01:
        return x
    air = signal.sosfilt(_sos("high", 2500, sr), rng.standard_normal(len(x))) * _env(x, sr, 30)
    return (x * (1 - 0.3 * amount) + air * 0.8 * amount).astype(np.float32)


def tremolo(x, sr, amount, rate=6.0):
    if amount <= 0.01:
        return x
    t = np.arange(len(x)) / sr
    return (x * (1 - 0.45 * amount * (0.5 + 0.5 * np.sin(2 * math.pi * rate * t)))).astype(np.float32)


def vibrato(x, sr, amount, rate=5.5):
    if amount <= 0.01:
        return x
    t = np.arange(len(x))
    depth = 0.0009 * sr * amount                                  # up to ~0.9 ms of delay swing (a fraction of a semitone)
    d = depth * (1 + np.sin(2 * math.pi * rate * t / sr))
    return np.interp(t - d, t, x).astype(np.float32)


def reverb(x, sr, amount):
    if amount <= 0.01:
        return x
    wet = np.zeros(len(x) + int(sr * 0.6), dtype=np.float64)
    xin = np.pad(x.astype(np.float64), (0, len(wet) - len(x)))
    for ms, g in ((29.7, 0.77), (37.1, 0.74), (41.1, 0.72), (43.7, 0.70)):
        D = int(sr * ms / 1000)
        a = np.zeros(D + 1)
        a[0], a[D] = 1, -g
        wet += signal.lfilter([1.0], a, xin)
    for ms, g in ((5.0, 0.7), (1.7, 0.7)):
        D = int(sr * ms / 1000)
        b = np.zeros(D + 1)
        b[0], b[D] = -g, 1
        a = np.zeros(D + 1)
        a[0], a[D] = 1, -g
        wet = signal.lfilter(b, a, wet)
    wet = wet / max(1e-6, np.max(np.abs(wet))) * max(1e-6, np.max(np.abs(x)))
    mix = 0.4 * amount
    return ((1 - mix) * xin + mix * wet).astype(np.float32)


def channel(x, sr, kind, rng):
    if kind in ("", "none", None):
        return x
    if kind == "radio":
        y = signal.sosfilt(_sos("band", (320, 3000), sr, 4), x)
        y = np.tanh(y * 2.2) / math.tanh(2.2)
        y = y + rng.standard_normal(len(y)) * 0.012
        click = (rng.standard_normal(int(sr * 0.012)) * 0.3)
        sq = signal.sosfilt(_sos("band", (600, 5000), sr), rng.standard_normal(int(sr * 0.18))) * 0.25
        sq *= np.linspace(1, 0, len(sq))
        return np.concatenate([click, y, sq]).astype(np.float32)
    if kind == "phone":
        y = signal.sosfilt(_sos("band", (300, 3400), sr, 4), x)
        return (np.tanh(y * 1.5) / math.tanh(1.5)).astype(np.float32)
    if kind == "megaphone":
        y = signal.sosfilt(_sos("band", (500, 4000), sr, 4), x)
        y = np.tanh(y * 4.0) / math.tanh(4.0)
        return reverb(y.astype(np.float32), sr, 0.4)
    return x


def normalise(x, peak_db=-1.0, volume_db=0.0):
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    if m < 1e-6:
        return x
    g = 10 ** ((peak_db + min(0.0, volume_db)) / 20) / m
    return np.clip(x * g, -1, 1).astype(np.float32)


# ---------------------------------------------------------------------- the whole chain
DEFAULTS = {"pitch_semitones": 0.0, "formant": 1.0, "speed": 1.0, "bass_db": 0.0, "treble_db": 0.0, "rasp": 0.0, "breath": 0.0,
            "tremolo": 0.0, "vibrato": 0.0, "reverb": 0.0, "channel": "none", "volume_db": 0.0}
LIMITS = {"pitch_semitones": (-5.0, 5.0), "formant": (0.82, 1.2), "speed": (0.75, 1.35), "bass_db": (-8.0, 8.0),
          "treble_db": (-8.0, 8.0), "rasp": (0.0, 1.0), "breath": (0.0, 1.0), "tremolo": (0.0, 1.0), "vibrato": (0.0, 1.0),
          "reverb": (0.0, 1.0), "volume_db": (-12.0, 0.0)}
CHANNELS = ("none", "radio", "phone", "megaphone")


def clamp(w: dict) -> dict:
    out = dict(DEFAULTS)
    for k, v in (w or {}).items():
        if k == "channel":
            out[k] = str(v).lower() if str(v).lower() in CHANNELS else "none"
        elif k in LIMITS:
            try:
                lo, hi = LIMITS[k]
                out[k] = float(min(hi, max(lo, float(v))))
            except (TypeError, ValueError):
                pass
    return out


def apply(x: np.ndarray, sr: int, weights: dict, seed: int = 7) -> np.ndarray:
    w = clamp(weights)
    rng = np.random.default_rng(seed)
    y = x.astype(np.float32)
    y = time_stretch(y, w["speed"])
    y = pitch_shift(y, w["pitch_semitones"])
    y = formant_shift(y, w["formant"])
    y = eq(y, sr, w["bass_db"], w["treble_db"])
    y = rasp(y, sr, w["rasp"], rng)
    y = breath(y, sr, w["breath"], rng)
    y = vibrato(y, sr, w["vibrato"])
    y = tremolo(y, sr, w["tremolo"])
    y = reverb(y, sr, w["reverb"])
    y = channel(y, sr, w["channel"], rng)
    return normalise(y, -1.0, w["volume_db"])
