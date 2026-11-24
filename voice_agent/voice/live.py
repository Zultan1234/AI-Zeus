"""Microphone and speakers (sounddevice). Push-to-talk in a console: Enter starts, Enter stops."""
from __future__ import annotations

import queue
import threading
import time

import numpy as np

try:
    import sounddevice as sd
except Exception:                                          # noqa: BLE001
    sd = None


def available() -> str:
    if sd is None:
        return "sounddevice is not installed (start_voice_v002.bat installs it)"
    try:
        sd.query_devices(kind="input")
        sd.query_devices(kind="output")
    except Exception as e:                                 # noqa: BLE001
        return f"no microphone/speaker found: {e}"
    return ""


def record_until_enter(rate: int = 16000, max_s: float = 30.0, input_fn=input) -> tuple[np.ndarray, float]:
    """Records from the default microphone until Enter (or max_s). -> mono float32, seconds"""
    chunks: list = []

    def cb(indata, frames, t, status):                    # noqa: ARG001
        chunks.append(indata.copy())

    stop = threading.Event()
    t0 = time.perf_counter()
    with sd.InputStream(samplerate=rate, channels=1, dtype="float32", callback=cb):
        th = threading.Thread(target=lambda: (input_fn(), stop.set()), daemon=True)
        th.start()
        while not stop.is_set() and time.perf_counter() - t0 < max_s:
            time.sleep(0.03)
    x = np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, np.float32)
    return x.astype(np.float32), len(x) / rate


def trim_silence(x: np.ndarray, rate: int = 16000, thresh: float = 0.012) -> np.ndarray:
    """Cuts the quiet start and end (less audio to send = faster recognition)."""
    if len(x) == 0:
        return x
    win = int(0.02 * rate)
    e = np.convolve(np.abs(x), np.ones(win) / win, mode="same")
    loud = np.where(e > thresh)[0]
    if len(loud) == 0:
        return x[:0]
    a, b = max(0, loud[0] - int(0.15 * rate)), min(len(x), loud[-1] + int(0.25 * rate))
    return x[a:b]


class Player:
    """Plays raw 16-bit mono PCM as it arrives (streaming)."""

    def __init__(self, rate: int):
        self.rate = rate
        self.q: queue.Queue = queue.Queue()
        self.first_play = None
        self._rem = b""
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        with sd.RawOutputStream(samplerate=self.rate, channels=1, dtype="int16") as out:
            while True:
                ch = self.q.get()
                if ch is None:
                    break
                if self.first_play is None:
                    self.first_play = time.perf_counter()
                out.write(ch)

    def feed(self, ch: bytes):
        b = self._rem + (ch or b"")
        n = len(b) // 2 * 2
        self._rem = b[n:]                                  # a chunk can end half way through a sample
        if n:
            self.q.put(b[:n])

    def close(self):
        self.q.put(None)
        self._t.join(timeout=60)


def play_pcm(pcm: bytes, rate: int):
    p = Player(rate)
    p.feed(pcm)
    p.close()


def play_float(x: np.ndarray, rate: int):
    play_pcm((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes(), rate)
