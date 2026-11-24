"""Reading, writing, converting and playing audio files."""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy import signal


def read_wav(path_or_bytes) -> tuple[np.ndarray, int]:
    """Any WAV: PCM 8/16/24/32-bit, float 32/64, WAVE_FORMAT_EXTENSIBLE, mono or multi-channel -> mono float32, rate.
    (Our own RIFF reader: Python's wave module refuses float and some extensible files.)"""
    data = bytes(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else Path(path_or_bytes).read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            tag, ch, sr = int.from_bytes(body[0:2], "little"), int.from_bytes(body[2:4], "little"), int.from_bytes(body[4:8], "little")
            bits = int.from_bytes(body[14:16], "little")
            if tag == 0xFFFE and len(body) >= 26:
                tag = int.from_bytes(body[24:26], "little")          # the sub-format GUID starts with the real tag
            fmt = (tag, ch, sr, bits)
        elif cid == b"data":
            raw = body
            break
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError("WAV without fmt/data")
    tag, ch, sr, bits = fmt
    if tag == 3:
        x = np.frombuffer(raw[: len(raw) // (bits // 8) * (bits // 8)], "<f4" if bits == 32 else "<f8").astype(np.float32)
    elif tag == 1:
        if bits == 8:
            x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
        elif bits == 16:
            x = np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768
        elif bits == 24:
            b = np.frombuffer(raw[: len(raw) // 3 * 3], np.uint8).reshape(-1, 3)
            v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
            v = np.where(v & 0x800000, v - 0x1000000, v)
            x = v.astype(np.float32) / 8388608
        else:
            x = np.frombuffer(raw[: len(raw) // 4 * 4], "<i4").astype(np.float32) / 2147483648
    else:
        raise ValueError(f"WAV encoding {tag} (compressed) - needs converting")
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.clip(x, -1, 1).astype(np.float32), sr


def sniff(path) -> str:
    """What the file REALLY is, whatever its name says."""
    h = Path(path).read_bytes()[:16]
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return "wav"
    if h[4:8] == b"ftyp":
        return "m4a/mp4"
    if h[:3] == b"ID3" or h[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "mp3"
    if h[:4] == b"OggS":
        return "ogg"
    if h[:4] == b"fLaC":
        return "flac"
    return "unknown"


def pcm16_to_float(raw: bytes) -> np.ndarray:
    return np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768


def wav_bytes(x: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def write_wav(path, x: np.ndarray, sr: int):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(wav_bytes(x, sr))


def to_rate(x: np.ndarray, sr: int, new_sr: int) -> np.ndarray:
    if sr == new_sr:
        return x
    g = np.gcd(int(sr), int(new_sr))
    return signal.resample_poly(x, new_sr // g, sr // g).astype(np.float32)


def ffmpeg() -> str | None:
    """ffmpeg on PATH, else the copy that comes with the imageio-ffmpeg package (the .bat installs it)."""
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg  # noqa: PLC0415
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:                                      # noqa: BLE001
        return None


def load_any(path: Path) -> tuple[np.ndarray, int, str]:
    """By what the file really is: WAV directly; m4a/mp3/ogg/flac (or a WAV we can't read) through ffmpeg."""
    p = Path(path)
    kind = sniff(p)
    if kind == "wav":
        try:
            x, sr = read_wav(p)
            return x, sr, "wav"
        except ValueError:
            pass
    ff = ffmpeg()
    named = p.suffix.lower().lstrip(".")
    real = f"{kind} (named .{named})" if kind not in ("unknown", named) and not (kind == "m4a/mp4" and named in ("m4a", "mp4")) else kind
    if not ff:
        raise RuntimeError(f"{p.name} is really {real}; converting it needs ffmpeg. Run start_voice_v001.bat again "
                           "(it installs imageio-ffmpeg), or: python -m pip install imageio-ffmpeg")
    r = subprocess.run([ff, "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "wav", "-"], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read {p.name} ({real}): {r.stderr.decode(errors='replace')[:300]}")
    x, sr = read_wav(r.stdout)
    return x, sr, f"{real} via ffmpeg"


def chunks(x: np.ndarray, sr: int, max_s: float = 110.0) -> list:
    """Split long audio at the quietest moment near each limit (DeepSeek takes at most 120 s per request)."""
    out, start, n = [], 0, int(max_s * sr)
    while len(x) - start > n:
        lo, hi = start + int(n * 0.8), start + n
        win = max(1, int(0.05 * sr))
        e = np.convolve(np.abs(x[lo:hi]), np.ones(win) / win, mode="same")
        cut = lo + int(np.argmin(e))
        out.append(x[start:cut])
        start = cut
    out.append(x[start:])
    return out


def play(path) -> str:
    """Play a WAV and wait. Windows: winsound; elsewhere: say where it is."""
    if sys.platform.startswith("win"):
        import winsound  # noqa: PLC0415
        winsound.PlaySound(str(path), winsound.SND_FILENAME)
        return "played"
    return f"saved (no player on this system): {path}"
