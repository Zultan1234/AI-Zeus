"""Voice Agent V001 - a command-line test bench for AI Zeus voices.

  1  Transcribe a recording   any WAV (or mp3/m4a/ogg/flac with ffmpeg) -> text, with timings and cost
  2  Speak a line            text + tone -> the tone agent picks voice, emotions, delivery and effect weights ->
                              DeepSeek speaks the line -> the effects are applied -> plays and saves the WAV
  3  Tweak the last line     change any weight by hand ("pitch_semitones=2 rasp=0.4 channel=radio"), re-render
  4  Play the last line again
  5  Compare                 the plain base voice, then the finished one
  6  Settings
  0  Quit

Files: out/ (finished WAVs and transcripts), cache/ (plain base voices, so re-tuning costs nothing), logs/voice_log.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from voice import audio, dsp, tone  # noqa: E402
from voice.deepseek import DeepSeek, asr_cost, load_key, tts_cost  # noqa: E402

VERSION = "V001"
TTS_RATE = 24000


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def log(entry: dict):
    p = ROOT / "logs" / "voice_log.jsonl"
    p.parent.mkdir(exist_ok=True)
    entry = dict(entry, t=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def slug(s: str, n: int = 32) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:n] or "line"


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return "0"


def clean_path(s: str) -> Path:
    s = s.strip().strip('"').strip("'")
    if s.startswith("& "):                                   # PowerShell drag and drop
        s = s[2:].strip().strip("'").strip('"')
    return Path(s)


# ====================================================================== 1 transcribe
def transcribe(client: DeepSeek, cfg: dict, path: Path) -> dict:
    t0 = time.perf_counter()
    x, sr, how = audio.load_any(path)
    x16 = audio.to_rate(x, sr, 16000)
    conv_s = time.perf_counter() - t0
    dur = len(x16) / 16000
    parts = audio.chunks(x16, 16000, float(cfg.get("asr_chunk_s", 110)))
    texts, net = [], 0.0
    for i, part in enumerate(parts):
        wav = audio.wav_bytes(part, 16000)
        if len(parts) > 1:
            print(f"   part {i + 1}/{len(parts)} ({len(part) / 16000:.1f} s) ...")
        r = client.asr(wav, f"part{i + 1}.wav")
        net += r["seconds"]
        texts.append(str(r.get("text") or "").strip())
    text = " ".join(t for t in texts if t)
    total = time.perf_counter() - t0
    res = {"file": str(path), "read_as": how, "audio_s": round(dur, 2), "parts": len(parts), "convert_s": round(conv_s, 3),
           "recognition_s": round(net, 3), "total_s": round(total, 3), "realtime_factor": round(net / dur, 3) if dur else None,
           "cost_usd": round(asr_cost(dur), 6), "text": text}
    out = ROOT / "out" / "transcripts" / f"{time.strftime('%Y%m%d_%H%M%S')}_{slug(path.stem)}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    res["saved"] = str(out)
    log(dict(res, kind="transcribe"))
    return res


def menu_transcribe(client, cfg, s: str = ""):
    s = s or ask("Recording file (drag it here, or type the path; a folder = every audio file in it): ")
    if not s:
        return
    p = clean_path(s)
    files = sorted(f for f in p.iterdir() if f.suffix.lower() in (".wav", ".mp3", ".m4a", ".ogg", ".opus", ".flac")) if p.is_dir() else [p]
    if not files or not files[0].exists():
        print(f"   not found: {p}")
        return
    rows = []
    for f in files:
        print(f"\n-> {f.name}")
        try:
            r = transcribe(client, cfg, f)
        except Exception as e:                             # noqa: BLE001
            print(f"   FAILED: {e}")
            continue
        rows.append(r)
        print(f"   TEXT: {r['text'] or '(nothing recognised)'}")
        print(f"   audio {r['audio_s']} s ({r['read_as']}) | recognition {r['recognition_s']} s "
              f"(x{r['realtime_factor']} of real time) | total {r['total_s']} s | ~${r['cost_usd']:.5f}")
    if len(rows) > 1:
        avg = sum(r["recognition_s"] for r in rows) / len(rows)
        print(f"\n{len(rows)} files: average recognition {avg:.2f} s, slowest {max(r['recognition_s'] for r in rows):.2f} s")


# ====================================================================== 2 speak
class Last:
    plan: dict | None = None
    text: str = ""
    tone: str = ""
    base: Path | None = None
    out: Path | None = None


def base_voice(client: DeepSeek, voice: str, text: str) -> tuple[Path, dict]:
    key = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
    p = ROOT / "cache" / f"{voice}_{key}.wav"
    if p.exists():
        return p, {"cached": True, "first_byte_s": 0.0, "seconds": 0.0, "chars": 0}
    r = client.tts(text, voice)
    x = audio.pcm16_to_float(r["pcm"])
    audio.write_wav(p, x, TTS_RATE)
    return p, {"cached": False, "first_byte_s": r["first_byte_s"], "seconds": r["seconds"], "chars": r["chars"]}


def render(client: DeepSeek, cfg: dict, plan: dict, label: str) -> dict:
    bp, t = base_voice(client, plan["base_voice"], plan["delivery_text"])
    x, sr = audio.read_wav(bp)
    t0 = time.perf_counter()
    y = dsp.apply(x, sr, plan["weights"], seed=int(hashlib.sha1(label.encode()).hexdigest()[:6], 16))
    fx_s = time.perf_counter() - t0
    out = ROOT / "out" / f"{time.strftime('%Y%m%d_%H%M%S')}_{slug(label)}.wav"
    audio.write_wav(out, y, sr)
    Last.base, Last.out = bp, out
    return {"base": bp, "out": out, "tts": t, "effects_s": fx_s, "audio_s": len(y) / sr}


def show_plan(plan: dict):
    emos = ", ".join(f"{e['name']} {float(e.get('intensity', 0)):.1f}" for e in plan["emotions"])
    print(f"   voice: {plan['base_voice']} | emotions: {emos}")
    print(f"   says:  {plan['delivery_text']}")
    w = plan["weights"]
    keys = [k for k in dsp.DEFAULTS if w[k] != dsp.DEFAULTS[k]]
    print("   weights: " + (", ".join(f"{k}={w[k]:+.2f}" if isinstance(w[k], float) else f"{k}={w[k]}" for k in keys) or "all neutral"))
    if plan.get("why"):
        print(f"   why:   {plan['why']}")


def show_render(plan, r):
    t = r["tts"]
    tts = "base voice from cache" if t["cached"] else (f"speech {t['seconds']:.2f} s (first audio after {t['first_byte_s']:.2f} s, "
                                                       f"{t['chars']} chars, ~${tts_cost(t['chars']):.5f})")
    print(f"   timing: agent {plan.get('agent_s', 0):.2f} s | {tts} | effects {r['effects_s']:.2f} s | line {r['audio_s']:.1f} s long")
    print(f"   saved: {r['out']}")


def menu_speak(client, cfg):
    text = ask("Line to say: ")
    if not text:
        return
    tn = ask("Tone (who / how, e.g. 'nervous old fisherman, scared of the soldiers'): ")
    t0 = time.perf_counter()
    try:
        plan = tone.decide(client, cfg.get("tone_model", "deepseek-flash"), text, tn)
    except Exception as e:                                 # noqa: BLE001
        print(f"   the tone agent failed ({e}) - using a plain voice")
        plan = tone.finish({}, text)
    show_plan(plan)
    try:
        r = render(client, cfg, plan, tn or text)
    except Exception as e:                                 # noqa: BLE001
        print(f"   FAILED: {e}")
        return
    Last.plan, Last.text, Last.tone = plan, text, tn
    show_render(plan, r)
    print(f"   total {time.perf_counter() - t0:.2f} s")
    log({"kind": "speak", "text": text, "tone": tn, "plan": {k: v for k, v in plan.items() if k != "from_emotions"},
         "tts": r["tts"], "effects_s": round(r["effects_s"], 3), "out": str(r["out"])})
    if cfg.get("autoplay", True):
        print("   " + audio.play(r["out"]))


# ====================================================================== 3 tweak, 4 replay, 5 compare
def parse_tweaks(s: str, plan: dict) -> list:
    changed = []
    for k, v in re.findall(r"([a-z_]+)\s*=\s*(\"[^\"]*\"|\S+)", s):
        v = v.strip('"')
        if k in ("voice", "base_voice"):
            plan["base_voice"] = "stella" if v.lower().startswith("s") else "tide"
        elif k in ("text", "delivery_text"):
            plan["delivery_text"] = v
        elif k in dsp.DEFAULTS:
            plan["weights"][k] = v
        else:
            continue
        changed.append(k)
    plan["weights"] = dsp.clamp(plan["weights"])
    return changed


def menu_tweak(client, cfg):
    if not Last.plan:
        print("   speak a line first (option 2)")
        return
    show_plan(Last.plan)
    print("   names: voice, text, " + ", ".join(dsp.DEFAULTS) + f"  (channel: {'/'.join(dsp.CHANNELS)})")
    s = ask("Changes (e.g. pitch_semitones=-2 formant=0.9 rasp=0.5 text=\"Hey... soldier\"): ")
    if not s:
        return
    ch = parse_tweaks(s, Last.plan)
    if not ch:
        print("   nothing recognised")
        return
    r = render(client, cfg, Last.plan, (Last.tone or Last.text) + "_tweak")
    show_plan(Last.plan)
    show_render(Last.plan, r)
    log({"kind": "tweak", "changes": s, "plan": {k: v for k, v in Last.plan.items() if k != "from_emotions"}, "out": str(r["out"])})
    if cfg.get("autoplay", True):
        print("   " + audio.play(r["out"]))


def menu_replay():
    if Last.out:
        print("   " + audio.play(Last.out))
    else:
        print("   nothing yet")


def menu_compare():
    if not (Last.base and Last.out):
        print("   nothing yet")
        return
    print("   plain base voice ...")
    print("   " + audio.play(Last.base))
    print("   finished ...")
    print("   " + audio.play(Last.out))


# ====================================================================== main
def main():
    cfg = load_config()
    key, src = load_key(ROOT, cfg.get("key_files") or [])
    print(f"Voice Agent {VERSION} - DeepSeek speech to text / text to speech + voice effects")
    if not key:
        print("No DeepSeek API key found. Set DEEPSEEK_API_KEY, or point config.json key_files at the AI Zeus start .bat.")
        input("Enter to close")
        return
    print(f"API key: from {src}")
    client = DeepSeek(key, float(cfg.get("timeout_s", 90)))
    menu = {"1": lambda: menu_transcribe(client, cfg), "2": lambda: menu_speak(client, cfg), "3": lambda: menu_tweak(client, cfg),
            "4": menu_replay, "5": menu_compare,
            "6": lambda: print(json.dumps({k: v for k, v in cfg.items() if not k.startswith("_")}, indent=2))}
    while True:
        print("\n1 Transcribe a recording   2 Speak a line   3 Tweak the last line   4 Play again   5 Compare plain/finished"
              "   6 Settings   0 Quit")
        c = ask("> ")
        if c in ("0", "q", "quit", "exit"):
            break
        fn = menu.get(c)
        if fn is None and c and clean_path(c).exists():
            fn = (lambda path=c: menu_transcribe(client, cfg, path))      # a file dropped straight on the menu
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
