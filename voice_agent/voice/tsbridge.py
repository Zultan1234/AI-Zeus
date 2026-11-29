"""The Python side of the TeamSpeak bridge plugin (ts_plugin/aizeus_tsbridge.c), over localhost UDP.

    plugin -> us  127.0.0.1:40571   per-client voice frames (48 kHz mono) only while that client transmits,
                                    talk start/stop, hello/heartbeat
    us -> plugin  127.0.0.1:40572   48 kHz mono pcm16 to say in TeamSpeak ("AZV1" 10 ...), or "AZV1" 11 = stop now
                                    V004: "AZV1" 12 + nicknames = whisper the next line only to them (answer: type 5,
                                    a = how many were found); "AZV1" 13 = back to the channel

Utterances: a client's frames are collected while he talks; the utterance ends when TeamSpeak says he stopped (or after
0.8 s without frames). Nothing is recorded or sent anywhere while nobody transmits."""
from __future__ import annotations

import socket
import struct
import threading
import time

import numpy as np

from voice import audio

PORT_IN, PORT_OUT = 40571, 40572
RATE = 48000


def parse(pkt: bytes):
    """-> (type, a, client_id, n, nick, pcm or None)"""
    if len(pkt) < 42 or pkt[:4] != b"AZV1":
        return None
    t, a = pkt[4], pkt[5]
    cid, n = struct.unpack_from("<HH", pkt, 6)
    nick = pkt[10:42].split(b"\0", 1)[0].decode("utf-8", "replace")
    pcm = np.frombuffer(pkt[42:42 + 2 * n], "<i2") if t == 1 else None
    return t, a, cid, n, nick, pcm


def header(t, a, cid, n, nick=""):
    return b"AZV1" + bytes([t, a]) + struct.pack("<HH", cid, n) + nick.encode()[:31].ljust(32, b"\0")


class Utterances:
    """Per-client collection of voice frames into finished utterances."""

    def __init__(self, on_utterance, gap_s=0.8, min_s=0.45, max_s=28.0):
        self.on, self.gap, self.min, self.max = on_utterance, gap_s, min_s, max_s
        self.buf: dict = {}                 # cid -> {"nick", "frames", "first", "last"}
        self.lock = threading.Lock()
        self.talking: set = set()

    def frame(self, cid, nick, pcm, now=None):
        now = now or time.time()
        with self.lock:
            b = self.buf.setdefault(cid, {"nick": nick, "frames": [], "first": now, "last": now})
            b["frames"].append(pcm.copy())
            b["last"] = now
            b["nick"] = nick or b["nick"]
            if sum(len(f) for f in b["frames"]) >= self.max * RATE:
                self._flush(cid)

    def talk(self, cid, nick, talking: bool):
        with self.lock:
            if talking:
                self.talking.add(cid)
            else:
                self.talking.discard(cid)
                if cid in self.buf:
                    self.buf[cid]["stop"] = time.time()

    def sweep(self, now=None):
        now = now or time.time()
        with self.lock:
            for cid, b in list(self.buf.items()):
                if now - b["last"] > self.gap or (b.get("stop") and now - b["stop"] > 0.15):
                    self._flush(cid)

    def _flush(self, cid):
        b = self.buf.pop(cid, None)
        if not b or not b["frames"]:
            return
        x = np.concatenate(b["frames"]).astype(np.float32) / 32768.0
        if len(x) >= self.min * RATE:
            threading.Thread(target=self.on, args=(b["nick"], x, len(x) / RATE), daemon=True).start()


class TSBridge:
    def __init__(self, on_utterance, log=print):
        self.log = log
        self.utt = Utterances(on_utterance)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self.rx.bind(("127.0.0.1", PORT_IN))
        self.rx.settimeout(0.2)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.alive_t = 0.0
        self.connected = False
        self.me = ""
        self.frames = 0
        self._stop = threading.Event()
        self.speaking_until = 0.0
        self._ack = threading.Event()
        self._ack_n = 0
        threading.Thread(target=self._rx, daemon=True, name="ts-rx").start()

    def _rx(self):
        last_sweep = time.time()
        while not self._stop.is_set():
            try:
                pkt = self.rx.recv(65536)
            except socket.timeout:
                pkt = None
            except OSError:
                break
            if pkt:
                p = parse(pkt)
                if p:
                    t, a, cid, n, nick, pcm = p
                    self.alive_t = time.time()
                    if t == 1 and pcm is not None:
                        self.frames += 1
                        self.utt.frame(cid, nick, pcm)
                    elif t == 2:
                        self.utt.talk(cid, nick, bool(a))
                    elif t == 5:
                        self._ack_n = int(a)
                        self._ack.set()
                    elif t in (3, 4):
                        was = self.connected
                        self.connected, self.me = bool(a), nick
                        if self.connected != was:
                            self.log(f"TeamSpeak: {'connected as ' + nick if self.connected else 'not connected to a server'}")
            if time.time() - last_sweep > 0.1:
                self.utt.sweep()
                last_sweep = time.time()

    @property
    def plugin_seen(self) -> bool:
        return time.time() - self.alive_t < 6

    def say(self, x: np.ndarray, sr: int):
        """Plays float audio into TeamSpeak (resampled to 48 kHz)."""
        y = audio.to_rate(np.asarray(x, np.float32), sr, RATE)
        pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
        step = 960                                      # 20 ms a packet
        for i in range(0, len(pcm), step):
            ch = pcm[i:i + step]
            self.tx.sendto(header(10, 0, 0, len(ch)) [:10] + ch.tobytes(), ("127.0.0.1", PORT_OUT))
            if i // step % 25 == 24:
                time.sleep(0.25)                        # 2x real time: the plugin never has to drop anything
        self.speaking_until = max(time.time(), self.speaking_until) + len(pcm) / RATE

    def wait_idle(self, max_s: float = 30.0):
        """Until the line before has played (so a whisper list never covers someone else's line)."""
        end = time.time() + max_s
        while time.time() < min(end, self.speaking_until + 0.35):
            time.sleep(0.05)

    def whisper(self, nicks: list, timeout: float = 0.8) -> int:
        """The next line goes only to these TeamSpeak nicknames. -> how many of them the plugin found."""
        self._ack.clear()
        body = "\n".join(str(n) for n in nicks if n).encode("utf-8")[:1800]
        self.tx.sendto(b"AZV1" + bytes([12, 0]) + b"\0" * 4 + body, ("127.0.0.1", PORT_OUT))
        return self._ack_n if self._ack.wait(timeout) else -1

    def to_channel(self):
        self.tx.sendto(b"AZV1" + bytes([13, 0]) + b"\0" * 4, ("127.0.0.1", PORT_OUT))

    def stop_talking(self):
        self.tx.sendto(b"AZV1" + bytes([11, 0]) + b"\0" * 4, ("127.0.0.1", PORT_OUT))

    def users_talking(self) -> int:
        return len(self.utt.talking)

    def close(self):
        self._stop.set()
        self.rx.close()


class TSStream:
    """A streaming 'player' for ElevenLabs chunks that goes into TeamSpeak instead of the speakers."""

    def __init__(self, bridge: TSBridge, rate: int):
        self.b, self.rate = bridge, rate
        self.first_play = None
        self._rem = b""
        self._pending = []

    def feed(self, ch: bytes):
        b = self._rem + (ch or b"")
        n = len(b) // 2 * 2
        self._rem = b[n:]
        if n:
            self._pending.append(np.frombuffer(b[:n], "<i2").astype(np.float32) / 32768.0)
            if sum(len(p) for p in self._pending) >= self.rate * 0.25:   # send in 0.25 s pieces
                self._send()

    def _send(self):
        if not self._pending:
            return
        x = np.concatenate(self._pending)
        self._pending = []
        if self.first_play is None:
            self.first_play = time.perf_counter()
        self.b.say(x, self.rate)

    def close(self):
        self._send()
