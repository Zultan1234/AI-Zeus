"""Voice Agent V002 offline tests: routing, word limits, mood parsing, caching, voice choice, key loading, streaming
playback alignment. No network, no sound card."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice import eleven as el  # noqa: E402
from voice import live  # noqa: E402
from voice import npc as npcmod  # noqa: E402
from voice import deepseek as dsmod  # noqa: E402

VOICES = [
    {"voice_id": "v_old_man", "name": "Bill", "labels": {"gender": "male", "age": "old", "accent": "american"}, "description": "gruff"},
    {"voice_id": "v_young_man", "name": "Liam", "labels": {"gender": "male", "age": "young", "accent": "american"}, "description": ""},
    {"voice_id": "v_woman", "name": "Lily", "labels": {"gender": "female", "age": "middle aged", "accent": "british"}, "description": "warm"},
    {"voice_id": "v_old_man2", "name": "George", "labels": {"gender": "male", "age": "middle aged", "accent": "british"}, "description": "raspy"},
]


class TestWords(unittest.TestCase):
    def test_cut_at_sentence(self):
        s = "Yes, I saw them. Two men with a grey case went into the fish warehouse near the docks, very late."
        out = npcmod.cut_words(s, 12)
        self.assertEqual(out, "Yes, I saw them.")
        self.assertLessEqual(len(npcmod.cut_words("one two three four five six seven eight nine ten eleven twelve thirteen", 12).split()), 12)

    def test_mood_line(self):
        self.assertEqual(npcmod.parse_reply("scared|They went that way! Please go.", 12), ("scared", "They went that way! Please go."))
        self.assertEqual(npcmod.parse_reply("Just a line, no mood", 12)[0], "friendly")
        self.assertEqual(npcmod.parse_reply("ecstatic|Hi", 12)[0], "friendly")
        self.assertNotIn("*", npcmod.parse_reply("nervous|*wipes hands* Fish? No fish today.", 12)[1])


class TestVoices(unittest.TestCase):
    def test_pick_by_persona(self):
        self.assertEqual(el.pick_voice(VOICES, "Kostas, an old Greek fisherman, gruff")["voice_id"], "v_old_man")
        self.assertEqual(el.pick_voice(VOICES, "Dora, a middle-aged woman who runs the fuel station")["voice_id"], "v_woman")
        self.assertEqual(el.pick_voice(VOICES, "Corporal Benny, a young soldier")["voice_id"], "v_young_man")
        # a second old man gets a different voice
        self.assertNotEqual(el.pick_voice(VOICES, "an old farmer", {"v_old_man"})["voice_id"], "v_old_man")

    def test_moods_are_free_settings(self):
        s = el.settings_for("scared")
        self.assertLess(s["stability"], el.settings_for("calm")["stability"])
        self.assertGreater(s["speed"], 1.0)
        self.assertEqual(el.settings_for("nonsense"), el.settings_for("friendly"))


class TestFreePlan(unittest.TestCase):
    def test_library_voices_are_skipped_on_free(self):
        vs = [dict(VOICES[0], category="professional"), dict(VOICES[3], category="premade")]
        self.assertEqual([v["voice_id"] for v in el.usable(vs, "free")], ["v_old_man2"])
        self.assertEqual(len(el.usable(vs, "starter")), 2)
        self.assertEqual(el.usable(vs, "free", {"v_old_man2"}), [])
        self.assertTrue(el.paid_only('HTTP 402: {"detail":{"code":"paid_plan_required"}}'))


class TestKeys(unittest.TestCase):
    def test_eleven_key_from_file(self):
        d = Path(tempfile.mkdtemp())
        (d / "KEY.txt").write_text("sk_abc123\n")
        old = os.environ.pop("ELEVENLABS_API_KEY", None)
        try:
            k, src = el.load_key(d / "sub", ["../KEY.txt"])
        finally:
            if old:
                os.environ["ELEVENLABS_API_KEY"] = old
        self.assertEqual(k, "sk_abc123")
        self.assertNotIn("sk_abc123", src)
        self.assertNotIn("sk_abc123", el.Eleven("sk_abc123")._err(Exception("bad sk_abc123")))


class FakeEl:
    def __init__(self):
        self.calls = 0

    def stream(self, voice_id, text, mood="friendly", on_chunk=None):
        self.calls += 1
        x = (np.sin(np.arange(16000) / 16000 * 2 * np.pi * 220) * 0.3 * 32767).astype("<i2").tobytes()
        for i in range(0, len(x), 3201):                 # odd sizes: the player must keep samples aligned
            if on_chunk:
                on_chunk(x[i:i + 3201])
        return {"pcm": x, "first_byte_s": 0.1, "seconds": 0.3, "chars": len(text)}


class FakeDS:
    def __init__(self):
        self.tts_calls = 0
        self.seen = []

    def tts(self, text, voice="tide"):
        self.tts_calls += 1
        x = (np.sin(np.arange(24000) / 24000 * 2 * np.pi * 150) * 0.3 * 32767).astype("<i2").tobytes()
        return {"pcm": x, "first_byte_s": 0.5, "seconds": 0.8, "chars": len(text)}


class FakePlayer:
    def __init__(self, rate):
        self.got = b""
        self.first_play = None
        self.p = live.Player.__new__(live.Player)
        self.p._rem = b""
        import queue
        self.p.q = queue.Queue()

    def feed(self, ch):
        live.Player.feed(self.p, ch)
        if self.first_play is None:
            import time
            self.first_play = time.perf_counter()

    def close(self):
        while not self.p.q.empty():
            self.got += self.p.q.get()


class TestSpeaker(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.ctx = {"cfg": {"max_words_npc": 12, "memory_turns": 3, "max_tokens": 50}, "root": self.root, "el": FakeEl(),
                    "ds": FakeDS()}

    def test_npc_goes_to_elevenlabs_and_repeats_are_free(self):
        pre = dict(npcmod.PRESETS["kostas"], voice_id="v_old_man")
        sp = npcmod.Speaker(self.ctx, "kostas", pre)
        players = []

        def pf(rate):
            p = FakePlayer(rate)
            players.append(p)
            return p
        r = sp.say("They went into the warehouse.", "scared", player_factory=pf)
        self.assertEqual(r["engine"], "elevenlabs")
        self.assertEqual(len(players[0].got), 32000)             # every sample, aligned
        r2 = sp.say("They went into the warehouse.", "scared", play=lambda x, sr: None)
        self.assertTrue(r2["cached"])
        self.assertEqual(self.ctx["el"].calls, 1)
        self.assertEqual(self.ctx["ds"].tts_calls, 0)

    def test_command_goes_to_deepseek_radio(self):
        sp = npcmod.Speaker(self.ctx, "overlord", npcmod.PRESETS["overlord"])
        got = []
        r = sp.say("Copy, proceed to the docks, out.", "calm", play=lambda x, sr: got.append((len(x), sr)))
        self.assertEqual(r["engine"], "deepseek+radio")
        self.assertEqual(self.ctx["el"].calls, 0)
        self.assertGreater(got[0][0], 24000)                       # the radio squelch tail
        self.assertEqual(got[0][1], 24000)

    def test_reply_is_short_and_memory_is_bounded(self):
        sent = []

        def fake_chat(client, model, messages, max_tokens=60, temperature=0.8):
            sent.append(messages)
            return ("nervous|Ah, soldiers! Yes yes, I saw them, two men, a grey case, they went into the fish warehouse by "
                    "the old pier last night, very late, I swear on my boat."), {"seconds": 0.4, "in": 120, "out": 40, "cached": 100}
        orig = npcmod.chat_text
        npcmod.chat_text = fake_chat
        try:
            sp = npcmod.Speaker(self.ctx, "kostas", dict(npcmod.PRESETS["kostas"], voice_id="v"))
            for i in range(6):
                mood, line, u = sp.reply(f"question {i}")
        finally:
            npcmod.chat_text = orig
        self.assertEqual(mood, "nervous")
        self.assertLessEqual(len(line.split()), 12)
        self.assertEqual(len(sent[-1]), 1 + 6 + 1)                 # system + last 3 exchanges + the new question
        self.assertEqual(sent[0][0]["content"], sent[-1][0]["content"])   # same prefix every time = DeepSeek cache hits
        self.assertEqual(sp.usage["cached"], 600)


class TestLive(unittest.TestCase):
    def test_trim_silence(self):
        x = np.zeros(16000 * 3, np.float32)
        x[16000:24000] = 0.3 * np.sin(np.arange(8000) / 16000 * 2 * np.pi * 200)
        y = live.trim_silence(x)
        self.assertLess(len(y), 16000)
        self.assertGreater(len(y), 8000)
        self.assertEqual(len(live.trim_silence(np.zeros(16000, np.float32))), 0)


class TestChatText(unittest.TestCase):
    def test_no_thinking_and_small_output(self):
        import json
        import urllib.request
        captured = {}

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"choices": [{"message": {"content": "calm|Hello."}}],
                                   "usage": {"prompt_tokens": 90, "completion_tokens": 5}}).encode()
        orig = urllib.request.urlopen

        def fake(req, timeout=None):
            captured["body"] = json.loads(req.data)
            return R()
        urllib.request.urlopen = fake
        try:
            txt, u = dsmod.chat_text(dsmod.DeepSeek("k"), "deepseek-flash", [{"role": "user", "content": "hi"}], 50)
        finally:
            urllib.request.urlopen = orig
        self.assertEqual(txt, "calm|Hello.")
        self.assertEqual(captured["body"]["thinking"], {"type": "disabled"})
        self.assertEqual(captured["body"]["max_tokens"], 50)
        self.assertEqual(u["in"], 90)


if __name__ == "__main__":
    unittest.main()
