"""Voice Agent V002 - talk to an NPC with your voice.

  1  Talk to an NPC (live)   Enter = start talking, Enter = stop. DeepSeek hears you, the NPC's brain answers in a few
                             words, ElevenLabs speaks it in that NPC's own voice (streamed). Overlord (HQ) answers over the
                             radio with DeepSeek's voice instead. Timings and costs after every answer.
  2  Say a line as an NPC    typed line -> that NPC's voice
  3  Command voice           typed line -> Zeus/HQ radio voice (DeepSeek)
  4  Transcribe a recording  (as V001)
  5  Voices                  see your ElevenLabs voices, give an NPC a different one
  6  Credits and usage
  0  Quit
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from voice import audio, live  # noqa: E402
from voice import eleven as el  # noqa: E402
from voice import npc as npcmod  # noqa: E402
from voice.deepseek import DeepSeek, asr_cost  # noqa: E402
from voice.deepseek import load_key as ds_key  # noqa: E402

VERSION = "V003 (NPC demo from V002)"


def ask(p: str) -> str:
    try:
        return input(p).strip()
    except EOFError:
        return "0"


def log(entry: dict):
    p = ROOT / "logs" / "voice_log.jsonl"
    p.parent.mkdir(exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(entry, t=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False, default=str) + "\n")


def player_fns():
    if live.available():
        return (lambda x, sr: audio.play(_tmp_wav(x, sr))), None
    return live.play_float, live.Player


def _tmp_wav(x, sr):
    p = ROOT / "out" / "last.wav"
    audio.write_wav(p, x, sr)
    return p


# ====================================================================== setup
def connect(cfg):
    dk, dsrc = ds_key(ROOT, cfg.get("deepseek_key_files") or [])
    ek, esrc = el.load_key(ROOT, cfg.get("eleven_key_files") or [])
    print(f"Voice Agent {VERSION}")
    print(f"  DeepSeek key: {'from ' + dsrc if dk else 'NOT FOUND'}")
    print(f"  ElevenLabs key: {'from ' + esrc if ek else 'NOT FOUND (put it in Voice_Agents/KEY.txt)'}")
    ctx = {"cfg": cfg, "root": ROOT, "ds": DeepSeek(dk, float(cfg.get("timeout_s", 60))) if dk else None,
           "el": el.Eleven(ek, cfg.get("eleven_model", "eleven_flash_v2_5")) if ek else None, "voices": None}
    if ctx["el"]:
        try:
            c = ctx["el"].credits()
            ctx["credits0"] = c
            print(f"  ElevenLabs credits: {c['left']:,} left of {c['limit']:,} ({c['tier']})")
        except Exception as e:                             # noqa: BLE001
            print(f"  ElevenLabs credits: can't read ({e})")
    why = live.available()
    print("  Microphone/speakers: " + ("ready" if not why else why))
    return ctx


def voices(ctx) -> list:
    if ctx["voices"] is None:
        p = ROOT / "cache" / "voices.json"
        if p.exists() and time.time() - p.stat().st_mtime < 86400:
            ctx["voices"] = json.loads(p.read_text(encoding="utf-8"))
        else:
            ctx["voices"] = ctx["el"].voices()
            p.parent.mkdir(exist_ok=True)
            p.write_text(json.dumps(ctx["voices"]), encoding="utf-8")
    return ctx["voices"]


def blocked() -> set:
    p = ROOT / "cache" / "blocked_voices.json"
    return set(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else set()


def block(voice_id: str):
    b = blocked() | {voice_id}
    p = ROOT / "cache" / "blocked_voices.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(sorted(b)), encoding="utf-8")


def usable_voices(ctx) -> list:
    return el.usable(voices(ctx), (ctx.get("credits0") or {}).get("tier"), blocked())


def make_speaker(ctx, npcs: dict, key: str) -> npcmod.Speaker:
    pre = npcs[key]
    if pre.get("kind", "npc") == "npc" and pre.get("voice_id") and ctx["el"]:
        if pre["voice_id"] not in {v.get("voice_id") for v in usable_voices(ctx)}:
            print(f"  {pre['name']}'s voice '{pre.get('voice_name')}' isn't usable on this plan - choosing another")
            pre.pop("voice_id", None)
    if pre.get("kind", "npc") == "npc" and not pre.get("voice_id"):
        taken = {v.get("voice_id") for k, v in npcs.items() if k != key and v.get("voice_id")}
        v = el.pick_voice(usable_voices(ctx), pre["persona"], taken)
        if v is None:
            raise RuntimeError("no ElevenLabs voice this plan can use (design one, or pick one in 5 Voices)")
        pre["voice_id"], pre["voice_name"] = v["voice_id"], v["name"]
        npcmod.save_npcs(ROOT, npcs)
        lab = ", ".join(f"{k} {x}" for k, x in (v.get("labels") or {}).items() if k in ("gender", "age", "accent"))
        print(f"  {pre['name']} gets the voice '{v['name']}' ({lab}) - change it in 5 Voices")
    return npcmod.Speaker(ctx, key, pre)


def choose_npc(ctx, npcs) -> str | None:
    keys = list(npcs)
    for i, k in enumerate(keys, 1):
        n = npcs[k]
        eng = "DeepSeek radio" if n.get("kind") == "command" else f"ElevenLabs: {n.get('voice_name') or 'voice picked on first use'}"
        print(f"  {i}. {n['name']:<10} ({eng}) - {n['persona'][:70]}...")
    print("  n. a new NPC (describe him/her)")
    s = ask("Who? ")
    if s.lower() == "n":
        name = ask("Name: ") or "Stranger"
        persona = ask("Who is he/she (one or two sentences: job, age, mood, what they know): ")
        k = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "npc"
        npcs[k] = {"name": name, "kind": "npc", "persona": f"{name}, {persona}"}
        npcmod.save_npcs(ROOT, npcs)
        return k
    if s.isdigit() and 1 <= int(s) <= len(keys):
        return keys[int(s) - 1]
    return None


# ====================================================================== 1 live
def talk(ctx, npcs):
    if not (ctx["ds"] and (ctx["el"] or True)):
        print("   needs the DeepSeek key")
        return
    k = choose_npc(ctx, npcs)
    if not k:
        return
    if npcs[k].get("kind", "npc") == "npc" and not ctx["el"]:
        print("   this NPC needs the ElevenLabs key")
        return
    sp = make_speaker(ctx, npcs, k)
    mic = not live.available()
    play, pf = player_fns()
    print(f"\nTalking to {sp.name}. " + ("[Enter] = start talking, [Enter] again = stop. " if mic else "") +
          "Or type a message. 'q' = back.")
    while True:
        s = ask("\n> " if not mic else "\n[Enter to talk] > ")
        if s.lower() in ("q", "quit", "back", "0"):
            break
        t_hear = 0.0
        if s:
            heard = s
        elif mic:
            print("   ● recording... [Enter] to stop")
            x, dur = live.record_until_enter()
            x = live.trim_silence(x)
            if len(x) < 0.3 * 16000:
                print("   (nothing heard)")
                continue
            t0 = time.perf_counter()
            try:
                r = ctx["ds"].asr(audio.wav_bytes(x, 16000))
            except Exception as e:                         # noqa: BLE001
                print(f"   hearing failed: {e}")
                continue
            t_hear = time.perf_counter() - t0
            heard = str(r.get("text") or "").strip()
            print(f"   You: {heard or '(nothing recognised)'}   [{len(x) / 16000:.1f} s of speech, heard in {t_hear:.2f} s]")
            if not heard:
                continue
        else:
            continue
        t1 = time.perf_counter()
        try:
            mood, line, u = sp.reply(heard)
        except Exception as e:                             # noqa: BLE001
            print(f"   thinking failed: {e}")
            continue
        t_think = time.perf_counter() - t1
        print(f"   {sp.name} ({mood}): {line}")
        try:
            r = say_retry(ctx, npcs, k, sp, line, mood, play, pf)
        except Exception as e:                             # noqa: BLE001
            print(f"   speaking failed: {e}")
            continue
        total = t_hear + t_think + r["first_audio_s"]
        cost = (f"{r['chars']} chars = {r['chars'] * 0.5:.0f} credits" if r["engine"] == "elevenlabs" else
                ("cache: free" if r["cached"] else f"{r['chars']} chars on DeepSeek"))
        print(f"   ⏱ you stopped -> {sp.name} talks: {total:.2f} s  (hear {t_hear:.2f} + think {t_think:.2f} + voice {r['first_audio_s']:.2f})"
              f" | tokens {u.get('in', 0)} in/{u.get('out', 0)} out | {cost}")
        log({"kind": "talk", "npc": sp.name, "heard": heard, "mood": mood, "line": line, "hear_s": round(t_hear, 3),
             "think_s": round(t_think, 3), "voice_first_s": round(r["first_audio_s"], 3), "engine": r["engine"],
             "chars": r["chars"], "tokens": u})
    us = sp.usage
    print(f"\n   {sp.name}: {us['lines']} new lines, {us['cache_hits']} from cache | DeepSeek tokens {us['in']} in "
          f"({us['cached']} cached) / {us['out']} out | ElevenLabs {us['el_chars']} chars (~{us['el_chars'] * 0.5:.0f} credits)")


def say_retry(ctx, npcs, k, sp, line, mood, play, pf):
    """A voice the plan can't use is swapped for one it can, once, and remembered."""
    try:
        return sp.say(line, mood, play=play, player_factory=pf)
    except RuntimeError as e:
        if sp.kind != "npc" or not el.paid_only(str(e)):
            raise
        print(f"   '{npcs[k].get('voice_name')}' needs a paid plan - choosing a free voice instead")
        block(sp.voice_id)
        npcs[k].pop("voice_id", None)
        new = make_speaker(ctx, npcs, k)
        sp.voice_id = new.voice_id
        return sp.say(line, mood, play=play, player_factory=pf)


# ====================================================================== 2 / 3 single lines
def say_line(ctx, npcs, command: bool):
    if command:
        k = "overlord"
    else:
        k = choose_npc(ctx, npcs)
        if not k:
            return
    sp = make_speaker(ctx, npcs, k)
    text = ask("Line: ")
    if not text:
        return
    mood = ask(f"Mood ({', '.join(el.MOODS)}) [friendly]: ") or "friendly"
    play, pf = player_fns()
    r = say_retry(ctx, npcs, k, sp, npcmod.cut_words(text, 40), mood, play, pf)
    print(f"   {r['engine']}: first audio {r['first_audio_s']:.2f} s, {r['chars']} chars | saved {r['out']}")


# ====================================================================== 4 transcribe
def transcribe(ctx):
    s = ask("Recording (drag it here): ").strip().strip('"').strip("'")
    if s.startswith("& "):
        s = s[2:].strip().strip("'").strip('"')
    p = Path(s)
    if not p.exists():
        print("   not found")
        return
    t0 = time.perf_counter()
    x, sr, how = audio.load_any(p)
    x16 = audio.to_rate(x, sr, 16000)
    texts = []
    for part in audio.chunks(x16, 16000, 110):
        texts.append(str(ctx["ds"].asr(audio.wav_bytes(part, 16000)).get("text") or ""))
    dur = len(x16) / 16000
    print(f"   TEXT: {' '.join(texts)}\n   {dur:.1f} s audio ({how}) in {time.perf_counter() - t0:.2f} s, ~${asr_cost(dur):.5f}")


# ====================================================================== 5 voices, 6 credits
def voices_menu(ctx, npcs):
    if not ctx["el"]:
        print("   needs the ElevenLabs key")
        return
    vs = usable_voices(ctx)
    print(f"   voices your plan can use ({(ctx.get('credits0') or {}).get('tier') or 'free'}):")
    for i, v in enumerate(vs, 1):
        lab = ", ".join(f"{x}" for k, x in (v.get("labels") or {}).items() if k in ("gender", "age", "accent", "description"))
        print(f"  {i:>2}. {v['name']:<14} {lab}")
    k = choose_npc(ctx, npcs)
    if not k or npcs[k].get("kind") == "command":
        return
    s = ask(f"Voice number for {npcs[k]['name']}: ")
    if s.isdigit() and 1 <= int(s) <= len(vs):
        npcs[k]["voice_id"], npcs[k]["voice_name"] = vs[int(s) - 1]["voice_id"], vs[int(s) - 1]["name"]
        npcmod.save_npcs(ROOT, npcs)
        print(f"   {npcs[k]['name']} now speaks with '{npcs[k]['voice_name']}'")


def credits(ctx):
    if not ctx["el"]:
        print("   no ElevenLabs key")
        return
    c = ctx["el"].credits()
    c0 = ctx.get("credits0") or c
    print(f"   ElevenLabs: {c['left']:,} credits left of {c['limit']:,} - this session used {c['used'] - c0['used']:,}")


# ====================================================================== main
def main():
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    ctx = connect(cfg)
    npcs = npcmod.load_npcs(ROOT)
    menu = {"1": lambda: talk(ctx, npcs), "2": lambda: say_line(ctx, npcs, False), "3": lambda: say_line(ctx, npcs, True),
            "4": lambda: transcribe(ctx), "5": lambda: voices_menu(ctx, npcs), "6": lambda: credits(ctx)}
    while True:
        print("\n1 Talk to an NPC (live)   2 Say a line as an NPC   3 Command voice (HQ)   4 Transcribe   5 Voices   "
              "6 Credits   0 Quit")
        c = ask("> ")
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
