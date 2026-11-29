"""Voice Agent V004 - the TeamSpeak voice of AI Zeus (works with agent V028; V027_SPUI too).

V004: an NPC is heard only by the players within 10 m of him (the agent says who; the bot whispers to exactly them -
nobody near, nothing is said), every line is spoken whole (the agent sends a short spoken line), and lines never overlap.


  1  TeamSpeak bot        the bot's TeamSpeak client (with the AI Zeus bridge plugin) hears each player ONLY while his
                          mic is open; the speech is transcribed (DeepSeek) and sent to the agent, which routes it:
                          "Overlord ..." -> HQ, near a civilian -> that NPC, other chatter -> a small summary for his
                          portfolio, "Zeus ..." -> ignored (Zeus is text only). Everything HQ and the NPCs say in game is
                          spoken into TeamSpeak: NPCs with ElevenLabs (a voice each), HQ with DeepSeek + radio.
  2  Local test           the same, without TeamSpeak: your mic (Enter = talk) and your speakers.
  3  NPC demo             V002's talk-to-an-NPC test bench (no agent needed).
  4  Transcribe   5  Voices   6  Credits   0  Quit

The dashboard (http://127.0.0.1:8765) shows this bot's status, credits and what it heard and said.
"""
from __future__ import annotations

import difflib
import json
import re
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import legacy_v002 as v2  # noqa: E402
from voice import audio, live  # noqa: E402
from voice import eleven as el  # noqa: E402
from voice import npc as npcmod  # noqa: E402
from voice.agentlink import Agent  # noqa: E402
from voice.deepseek import PRICES  # noqa: E402

VERSION = "V004"
v2.ROOT = ROOT


def log(entry: dict):
    v2.log(entry)


class Bot:
    def __init__(self, ctx, cfg, mode="ts"):
        self.ctx, self.cfg, self.mode = ctx, cfg, mode
        self.agent = Agent(cfg.get("agent_url", "http://127.0.0.1:8765"))
        self.speakers: dict = {}
        self.vmap_path = ROOT / "npc_voices.json"
        self.vmap = json.loads(self.vmap_path.read_text(encoding="utf-8")) if self.vmap_path.exists() else {}
        self.stats = {"asr_seconds": 0.0, "asr_calls": 0, "heard": 0, "dropped_echo": 0, "spoken": 0, "errors": 0}
        self.recent_said: list = []          # [(t, text)] - our own words coming back through someone's mic are ignored
        self.after = 0
        self.bridge = None
        self.credits = {}
        self._stop = threading.Event()
        self.speak_lock = threading.Lock()

    # ------------------------------------------------------------------ hearing
    def on_utterance(self, nick, x48, secs):
        if self.bridge is not None and nick and nick == self.bridge.me:
            return
        x16 = live.trim_silence(audio.to_rate(x48, 48000, 16000))
        if len(x16) < 0.4 * 16000:
            return
        t0 = time.perf_counter()
        try:
            r = self.ctx["ds"].asr(audio.wav_bytes(x16, 16000))
        except Exception as e:                             # noqa: BLE001
            self.stats["errors"] += 1
            print(f"   hearing failed ({nick}): {e}")
            return
        self.stats["asr_seconds"] += len(x16) / 16000
        self.stats["asr_calls"] += 1
        text = str(r.get("text") or "").strip()
        if not text or not re.search(r"\w", text):
            return
        if self.is_echo(text):
            self.stats["dropped_echo"] += 1
            return
        self.stats["heard"] += 1
        route = (self.agent.heard(nick, text, len(x16) / 16000) or {}).get("route", "agent not reachable")
        print(f"   🎙 {nick}: {text}   -> {route}   [{len(x16) / 16000:.1f} s, heard in {time.perf_counter() - t0:.2f} s]")
        log({"kind": "heard", "player": nick, "text": text, "route": route, "secs": round(len(x16) / 16000, 2),
             "asr_s": round(time.perf_counter() - t0, 3)})

    def is_echo(self, text) -> bool:
        now = time.time()
        self.recent_said = [(t, s) for t, s in self.recent_said if now - t < 45]
        a = text.lower()
        return any(difflib.SequenceMatcher(None, a, s.lower()).ratio() > 0.72 for _t, s in self.recent_said)

    # ------------------------------------------------------------------ speaking
    def speaker_for(self, item) -> npcmod.Speaker:
        kind = item.get("kind", "npc")
        name = str(item.get("speaker") or ("Overlord" if kind == "command" else "civilian"))
        k = (kind, name.lower())
        if k in self.speakers:
            return self.speakers[k]
        pre = {"name": name, "kind": kind, "persona": str(item.get("persona") or name)}
        if kind == "npc" and not self.ctx.get("el"):
            pre["kind"] = "command"                        # no ElevenLabs key: NPCs use DeepSeek too
        elif kind == "npc":
            vm = self.vmap.get(name.lower())
            usable = {v.get("voice_id") for v in v2.usable_voices(self.ctx)}
            if not vm or vm.get("voice_id") not in usable:
                taken = {x.get("voice_id") for x in self.vmap.values()}
                v = el.pick_voice(v2.usable_voices(self.ctx), pre["persona"], taken)
                if v is None:
                    raise RuntimeError("no ElevenLabs voice this plan can use")
                vm = {"voice_id": v["voice_id"], "voice_name": v["name"]}
                self.vmap[name.lower()] = vm
                self.vmap_path.write_text(json.dumps(self.vmap, indent=2, ensure_ascii=False), encoding="utf-8")
                print(f"   {name} gets the voice '{v['name']}'")
            pre["voice_id"] = vm["voice_id"]
        sp = npcmod.Speaker(self.ctx, f"{kind}_{name.lower()}", pre)
        sp.name = name
        self.speakers[k] = sp
        return sp

    def out_play(self):
        if self.mode == "ts":
            from voice.tsbridge import TSStream  # noqa: PLC0415
            return (lambda x, sr: self.bridge.say(x, sr)), (lambda rate: TSStream(self.bridge, rate))
        return v2.player_fns()

    def speak(self, item):
        if time.time() - float(item.get("t") or time.time()) > 25:
            return                                         # too late to say it
        text = str(item.get("text") or "").strip()
        if not text:
            return
        sp = self.speaker_for(item)
        mood = str(item.get("mood") or ("urgent" if text.endswith("!") else "friendly" if sp.kind == "npc" else "calm"))
        play, pf = self.out_play()
        t0 = time.perf_counter()
        to = [str(x) for x in (item.get("to") or []) if x]
        with self.speak_lock:
            if self.mode == "ts":
                self.bridge.wait_idle()                    # the line before has played: lines never overlap
                if to:
                    n = self.bridge.whisper(to)
                    if n == 0:
                        print(f"   (not said: nobody of {', '.join(to)} found in TeamSpeak - check v027.ts_names)")
                        return
                else:
                    self.bridge.to_channel()
            elif to:
                print(f"   (heard only by {', '.join(to)})")
            try:
                r = sp.say(text, mood, play=play, player_factory=pf)
            except RuntimeError as e:
                if sp.kind == "npc" and el.paid_only(str(e)):
                    v2.block(sp.voice_id)
                    self.vmap.pop(str(item.get("speaker") or "").lower(), None)
                    self.speakers.pop((sp.kind, sp.name.lower()), None)
                    r = self.speaker_for(item).say(text, mood, play=play, player_factory=pf)
                else:
                    raise
        self.recent_said.append((time.time(), text))
        self.stats["spoken"] += 1
        print(f"   🔊 {sp.name}: {text}   [{r['engine']}, first audio {r['first_audio_s']:.2f} s"
              f"{', from cache' if r.get('cached') else ''}]")
        log({"kind": "spoken", "speaker": sp.name, "engine": r["engine"], "text": text, "first_s": round(time.perf_counter() - t0, 3),
             "chars": r["chars"]})

    def pull_loop(self):
        warned = False
        while not self._stop.is_set():
            items = self.agent.next(self.after, 20)
            if not self.agent.ok:
                if not warned:
                    print("   waiting for the agent (start AI Zeus V028) ...")
                    warned = True
                self._stop.wait(3)
                continue
            if warned:
                print("   agent connected")
                warned = False
                self.after = 0                             # the agent may have restarted (its line numbers start again)
            for it in items:
                self.after = max(self.after, int(it.get("id") or 0))
                try:
                    self.speak(it)
                except Exception as e:                     # noqa: BLE001
                    self.stats["errors"] += 1
                    print(f"   speaking failed: {e}")

    # ------------------------------------------------------------------ status for the dashboard
    def usage(self) -> dict:
        el_chars = sum(s.usage["el_chars"] for s in self.speakers.values())
        ds_chars = sum(s.usage["ds_chars"] for s in self.speakers.values())
        return {"version": VERSION, "mode": self.mode, "ts_connected": bool(self.bridge and self.bridge.connected and self.bridge.plugin_seen),
                "ts_plugin": bool(self.bridge and self.bridge.plugin_seen), "ts_name": self.bridge.me if self.bridge else "",
                "ts_users": self.bridge.users_talking() if self.bridge else None,
                "credits_left": self.credits.get("left"), "credits_limit": self.credits.get("limit"),
                "asr_seconds": round(self.stats["asr_seconds"], 1), "asr_usd": round(self.stats["asr_seconds"] / 3600 * PRICES["asr_per_hour"], 5),
                "el_chars": el_chars, "ds_chars": ds_chars, "heard": self.stats["heard"], "spoken": self.stats["spoken"],
                "echo_dropped": self.stats["dropped_echo"], "errors": self.stats["errors"]}

    def status_loop(self):
        last_c = 0.0
        while not self._stop.is_set():
            if self.ctx.get("el") and time.time() - last_c > 60:
                try:
                    self.credits = self.ctx["el"].credits()
                except Exception:                          # noqa: BLE001
                    pass
                last_c = time.time()
            self.agent.status(self.usage())
            self._stop.wait(5)

    # ------------------------------------------------------------------ run
    def run(self):
        threading.Thread(target=self.pull_loop, daemon=True).start()
        threading.Thread(target=self.status_loop, daemon=True).start()
        if self.mode == "ts":
            from voice.tsbridge import TSBridge  # noqa: PLC0415
            try:
                self.bridge = TSBridge(self.on_utterance, log=lambda m: print("   " + m))
            except OSError as e:
                print(f"   can't open the bridge port 40571 ({e}) - is another Voice Agent running?")
                self._stop.set()
                return
            print("\nTeamSpeak bot running. Start the bot's TeamSpeak client (with the AI Zeus bridge plugin) and join the "
                  "channel. Press Enter here to stop.")
            t0 = time.time()
            th = threading.Thread(target=input, daemon=True)
            th.start()
            while th.is_alive():
                time.sleep(0.5)
                if time.time() - t0 > 8 and not self.bridge.plugin_seen and int(time.time() - t0) % 20 == 0:
                    print("   no word from the TeamSpeak plugin yet - is the bot's TeamSpeak client running with the plugin enabled?")
            self.bridge.close()
        else:
            if live.available():
                print(f"   no microphone: {live.available()}")
                self._stop.set()
                return
            who = self.cfg.get("local_player") or "mahdi"
            print(f"\nLocal test as '{who}'. [Enter] = start talking, [Enter] = stop, 'q' + Enter = back.")
            while True:
                s = v2.ask("[Enter to talk] > ")
                if s.lower() in ("q", "0", "quit", "back"):
                    break
                if s:
                    route = (self.agent.heard(who, s, 0) or {}).get("route", "agent not reachable")
                    print(f"   (typed) -> {route}")
                    continue
                print("   ● recording... [Enter] to stop")
                x, _d = live.record_until_enter()
                self.on_utterance(who, audio.to_rate(x, 16000, 48000), len(x) / 16000)
        self._stop.set()
        print(f"   stopped. {json.dumps(self.usage())}")


def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    ctx = v2.connect(cfg)
    npcs = npcmod.load_npcs(ROOT)
    if not ctx["ds"]:
        print("A DeepSeek key is needed (config deepseek_key_files).")
    menu = {"1": lambda: Bot(ctx, cfg, "ts").run(), "2": lambda: Bot(ctx, cfg, "local").run(),
            "3": lambda: v2.talk(ctx, npcs), "4": lambda: v2.transcribe(ctx), "5": lambda: v2.voices_menu(ctx, npcs),
            "6": lambda: v2.credits(ctx)}
    while True:
        print(f"\nVoice Agent {VERSION}:  1 TeamSpeak bot   2 Local test (mic + speakers)   3 NPC demo   4 Transcribe   "
              "5 Voices   6 Credits   0 Quit")
        c = v2.ask("> ")
        if c in ("0", "q", "quit"):
            break
        fn = menu.get(c)
        if fn is None:
            continue
        try:
            fn()
        except KeyboardInterrupt:
            print("   (stopped)")
        except Exception as e:                             # noqa: BLE001
            print(f"   ERROR: {e}")


if __name__ == "__main__":
    main()
