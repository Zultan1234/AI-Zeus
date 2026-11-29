"""Voice Agent V004 tests - no network, no TeamSpeak: a fake plugin talks UDP to the bridge, and (when the agent folder is
next to this one) the real V027_SPUI dashboard server runs on the fake game from its own tests."""
from __future__ import annotations

import json
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from voice import tsbridge  # noqa: E402
from voice.agentlink import Agent  # noqa: E402

AGENT = ROOT.parents[1] / "Agents" / "Agent_V028"


def tone(secs, f=220.0, rate=48000):
    t = np.arange(int(secs * rate)) / rate
    return (0.3 * np.sin(2 * np.pi * f * t) * 32767).astype("<i2")


def plugin_voice(sock, cid, nick, pcm, port=tsbridge.PORT_IN):
    for i in range(0, len(pcm), 960):
        ch = pcm[i:i + 960]
        sock.sendto(tsbridge.header(1, 1, cid, len(ch), nick) + ch.tobytes(), ("127.0.0.1", port))


def free_ports():
    try:
        for p in (tsbridge.PORT_IN, tsbridge.PORT_OUT):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", p))
            s.close()
        return True
    except OSError:
        return False


class TestPackets(unittest.TestCase):
    def test_header_roundtrip(self):
        pcm = tone(0.02)
        p = tsbridge.parse(tsbridge.header(1, 2, 7, len(pcm), "mahdi [TFAR]") + pcm.tobytes())
        t, a, cid, n, nick, x = p
        self.assertEqual((t, a, cid, n, nick), (1, 2, 7, 960, "mahdi [TFAR]"))
        self.assertTrue(np.array_equal(x, pcm))
        self.assertIsNone(tsbridge.parse(b"junk" * 20))

    def test_c_plugin_uses_the_same_layout(self):
        src = (ROOT / "ts_plugin" / "aizeus_tsbridge.c").read_text()
        self.assertIn("#define PORT_OUT 40571", src)          # plugin's OUT = our IN
        self.assertIn("#define PORT_IN 40572", src)
        self.assertIn("buf[4] == 10", src)
        self.assertIn("b + 42", src)
        self.assertTrue((ROOT / "ts_plugin" / "aizeus_tsbridge_api24_win64.dll").exists())


class TestUtterances(unittest.TestCase):
    def test_talk_stop_flushes_one_utterance_per_player(self):
        got = []
        u = tsbridge.Utterances(lambda nick, x, secs: got.append((nick, round(secs, 2))))
        now = time.time()
        for i in range(50):                                     # 1 s of mahdi, 0.3 s of amsid (too short)
            u.frame(1, "mahdi", tone(0.02), now)
            if i < 15:
                u.frame(2, "amsid", tone(0.02), now)
        u.talk(1, "mahdi", False)
        time.sleep(0.2)
        u.sweep(now + 0.1)
        u.sweep(now + 2)
        time.sleep(0.2)
        self.assertEqual(got, [("mahdi", 1.0)])

    def test_long_speech_is_split(self):
        got = []
        u = tsbridge.Utterances(lambda nick, x, secs: got.append(secs), max_s=2.0)
        for _ in range(150):
            u.frame(1, "mahdi", tone(0.02))
        time.sleep(0.2)
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(got[0], 2.0, places=1)


@unittest.skipUnless(free_ports(), "UDP 40571/40572 busy")
class TestBridgeUDP(unittest.TestCase):
    def test_hear_and_say_through_udp(self):
        heard = []
        b = tsbridge.TSBridge(lambda nick, x, secs: heard.append((nick, secs)), log=lambda m: None)
        plug_in = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)       # the plugin's TTS port
        plug_in.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        plug_in.bind(("127.0.0.1", tsbridge.PORT_OUT))
        plug_in.settimeout(1)
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            out.sendto(tsbridge.header(3, 1, 5, 0, "AI Zeus Radio"), ("127.0.0.1", tsbridge.PORT_IN))
            out.sendto(tsbridge.header(2, 1, 9, 0, "mahdi"), ("127.0.0.1", tsbridge.PORT_IN))
            plugin_voice(out, 9, "mahdi", tone(1.2))
            out.sendto(tsbridge.header(2, 0, 9, 0, "mahdi"), ("127.0.0.1", tsbridge.PORT_IN))
            for _ in range(30):
                if heard:
                    break
                time.sleep(0.1)
            self.assertTrue(b.plugin_seen and b.connected)
            self.assertEqual(b.me, "AI Zeus Radio")
            self.assertEqual(heard[0][0], "mahdi")
            self.assertAlmostEqual(heard[0][1], 1.2, delta=0.05)
            b.say(np.zeros(16000, np.float32), 16000)                       # 1 s at 16 kHz -> 48000 samples
            n = 0
            while n < 48000:
                pkt = plug_in.recv(65536)
                self.assertEqual(pkt[:5], b"AZV1\x0a")
                n += (len(pkt) - 10) // 2
            self.assertEqual(n, 48000)
        finally:
            b.close()
            plug_in.close()
            out.close()


@unittest.skipUnless(free_ports(), "UDP 40571/40572 busy")
class TestWhisperUDP(unittest.TestCase):
    def test_whisper_asks_the_plugin_and_reads_the_answer(self):
        b = tsbridge.TSBridge(lambda *a: None, log=lambda m: None)
        plug_in = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        plug_in.bind(("127.0.0.1", tsbridge.PORT_OUT))
        plug_in.settimeout(2)
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        got = {}

        def plugin():
            pkt = plug_in.recv(65536)
            got["pkt"] = pkt
            out.sendto(tsbridge.header(5, 1, 0, 1), ("127.0.0.1", tsbridge.PORT_IN))

        try:
            th = threading.Thread(target=plugin, daemon=True)
            th.start()
            n = b.whisper(["mahdi", "amsid"])
            th.join(2)
            self.assertEqual(n, 1)
            self.assertEqual(got["pkt"][:5], b"AZV1\x0c")
            self.assertEqual(got["pkt"][10:].decode(), "mahdi\namsid")
            b.to_channel()
            self.assertEqual(plug_in.recv(100)[:5], b"AZV1\x0d")
        finally:
            b.close()
            plug_in.close()
            out.close()

    def test_c_plugin_whispers(self):
        src = (ROOT / "ts_plugin" / "aizeus_tsbridge.c").read_text()
        for needle in ("buf[4] == 12", "buf[4] == 13", "requestClientSetWhisperList(sch, 0, NULL, want, NULL)", "whisper_clear()"):
            self.assertIn(needle, src)


class FakeBridge:
    def __init__(self, found):
        self.found, self.calls = found, []

    def wait_idle(self):
        self.calls.append("idle")

    def whisper(self, nicks):
        self.calls.append(("whisper", list(nicks)))
        return self.found

    def to_channel(self):
        self.calls.append("channel")


class TestBotWhisper(unittest.TestCase):
    def _bot(self, found):
        bot, made = make_bot()
        bot.mode = "ts"
        bot.bridge = FakeBridge(found)
        return bot, made

    def test_npc_line_only_to_the_near_players(self):
        bot, made = self._bot(1)
        bot.speak({"kind": "npc", "speaker": "Kostas", "text": "They took him north.", "to": ["mahdi"], "t": time.time()})
        self.assertEqual(bot.bridge.calls, ["idle", ("whisper", ["mahdi"])])
        self.assertEqual(made[("npc", "Kostas")].said[0][0], "They took him north.")

    def test_nobody_found_nothing_said(self):
        bot, made = self._bot(0)
        bot.speak({"kind": "npc", "speaker": "Kostas", "text": "They took him north.", "to": ["ghost"], "t": time.time()})
        self.assertNotIn(("npc", "Kostas"), {k for k, v in made.items() if v.said})

    def test_hq_to_the_whole_channel(self):
        bot, made = self._bot(1)
        bot.speak({"kind": "command", "speaker": "Overlord", "text": "Copy, push on.", "t": time.time()})
        self.assertEqual(bot.bridge.calls, ["idle", "channel"])


class FakeSpeaker:
    def __init__(self, name, kind):
        self.name, self.kind, self.voice_id = name, kind, "v1"
        self.usage = {"el_chars": 0, "ds_chars": 0}
        self.said = []

    def say(self, text, mood, play=None, player_factory=None):
        self.said.append((text, mood))
        self.usage["el_chars" if self.kind == "npc" else "ds_chars"] += len(text)
        return {"engine": "fake", "first_audio_s": 0.1, "chars": len(text)}


class FakeDS:
    def __init__(self, text):
        self.text = text

    def asr(self, wav):
        return {"text": self.text}


def make_bot(text="Overlord, we are at the van."):
    import voice_agent_v004 as v3  # noqa: PLC0415
    tmp = Path(tempfile.mkdtemp())
    v3.v2.ROOT = tmp
    v3.ROOT = tmp
    ctx = {"cfg": {}, "root": tmp, "ds": FakeDS(text), "el": None, "voices": []}
    bot = v3.Bot(ctx, {"agent_url": "http://127.0.0.1:9"}, mode="local")
    bot.vmap_path = tmp / "npc_voices.json"
    bot.out_play = lambda: (None, None)
    made = {}

    def speaker_for(item):
        k = (item.get("kind"), item.get("speaker"))
        made.setdefault(k, FakeSpeaker(item.get("speaker"), item.get("kind")))
        bot.speakers[k] = made[k]
        return made[k]
    bot.speaker_for = speaker_for
    return bot, made


class TestBot(unittest.TestCase):
    def test_speaks_fresh_lines_skips_stale_ones(self):
        bot, made = make_bot()
        bot.speak({"kind": "npc", "speaker": "Kostas", "text": "They took the case.", "t": time.time()})
        bot.speak({"kind": "command", "speaker": "Overlord", "text": "Copy, push on!", "t": time.time()})
        bot.speak({"kind": "npc", "speaker": "Kostas", "text": "Old news.", "t": time.time() - 60})
        self.assertEqual(made[("npc", "Kostas")].said, [("They took the case.", "friendly")])
        self.assertEqual(made[("command", "Overlord")].said, [("Copy, push on!", "urgent")])
        u = bot.usage()
        self.assertEqual((u["el_chars"], u["ds_chars"], u["spoken"]), (19, 14, 2))

    def test_echo_of_our_own_words_is_dropped(self):
        bot, _ = make_bot("they took the case")
        bot.speak({"kind": "npc", "speaker": "Kostas", "text": "They took the case.", "t": time.time()})
        bot.on_utterance("mahdi", tone(1.5).astype(np.float32) / 32768, 1.5)
        self.assertEqual(bot.stats["dropped_echo"], 1)
        self.assertEqual(bot.stats["heard"], 0)

    def test_silence_is_never_sent_for_transcription(self):
        bot, _ = make_bot()
        bot.on_utterance("mahdi", np.zeros(48000 * 2, np.float32), 2.0)
        self.assertEqual(bot.stats["asr_calls"], 0)

    def test_heard_speech_reaches_the_agent_route(self):
        bot, _ = make_bot()
        bot.agent.heard = lambda p, t, s: {"route": "hq"}
        bot.on_utterance("mahdi", tone(1.5).astype(np.float32) / 32768, 1.5)
        self.assertEqual(bot.stats["heard"], 1)
        self.assertGreater(bot.stats["asr_seconds"], 1.0)


@unittest.skipUnless((AGENT / "zeus27" / "dash27.py").exists(), "agent V027_SPUI not next to this folder")
class TestWithTheAgent(unittest.TestCase):
    """The real V027 dashboard server + voice link on the fake game: heard -> routed; agent lines -> spoken."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(AGENT))
        sys.path.insert(0, str(AGENT / "tests"))
        import test_v027  # noqa: PLC0415
        from zeus27 import dash27  # noqa: PLC0415
        c, link = test_v027.make_link()
        c["mapmaker"] = None
        cls.ctx, cls.link = c, link
        cls.srv = dash27.start(c, {"v027": {"dashboard_port": 0, "open_browser": False}})
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_round_trip(self):
        bot, made = make_bot("Overlord, we found the van, moving to the docks.")
        bot.agent = Agent(self.url)
        bot.agent.status(bot.usage())
        with urllib_open(self.url + "/api/state") as s:
            self.assertTrue(s["voice"]["up"])
        bot.on_utterance("mahdi", tone(2.0).astype(np.float32) / 32768, 2.0)
        self.assertEqual(bot.stats["heard"], 1)
        self.assertEqual(self.ctx["chat"].got[-1][2], "side")             # went to HQ, as the player's words
        self.link.publish("npc", "Kostas Vlachos", "The grey case went north on a fishing boat at dawn, I swear it.",
                          persona="nervous fisherman")
        th = threading.Thread(target=bot.pull_loop, daemon=True)
        th.start()
        for _ in range(40):
            if ("npc", "Kostas Vlachos") in made and made[("npc", "Kostas Vlachos")].said:
                break
            time.sleep(0.1)
        bot._stop.set()
        said = made[("npc", "Kostas Vlachos")].said[0][0]
        self.assertTrue(said.startswith("The grey case went north"))
        self.assertLessEqual(len(said.split()), 14)


def urllib_open(url):
    import contextlib  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    @contextlib.contextmanager
    def cm():
        with urllib.request.urlopen(url, timeout=5) as r:
            yield json.loads(r.read())
    return cm()


if __name__ == "__main__":
    unittest.main(verbosity=2)
