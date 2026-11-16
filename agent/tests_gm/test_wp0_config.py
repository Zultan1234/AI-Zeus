"""[SIM] Configuration (D1 §10) and T0.6 (check_v021.bat runs and sends nothing)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gm import config  # noqa: E402

V020P = json.loads((HERE / "fixtures" / "v020p_defaults.json").read_text(encoding="utf-8"))["defaults"]
# keys whose value changed on purpose in V021, with the reason
CHANGED = {"mission_tag": "the V021 mission (D11 Q1)", "mind.standing_brief_file": "standing/hq_brief.json (D8 §4.1)",
           "mission_dir": "the V021 mission (zeus21.json); V020P's default was empty too"}


# keys V021 added (WP1-WP8) that V020P did not have
ADDED = {"desk.max_gm_units"}


# zeus21.json values the owner chose that differ from the built-in (V020P) defaults, with the reason
OWNER_SETTINGS = {
    "model.slots.reason.thinking": False,     # 2026-11-16: thinking on took ~25 s and 3,800 reasoning tokens per decision
    "mind.max_rounds": 0,                     # 2026-11-16: one answer per decision, no query rounds (first playtest)
    "mind.interpret_confidence": 0.6,
    "selftest.required": False,               # 2026-11-16 owner: the self-test reports; it no longer gates acting
    "selftest.auto_at_epoch": False,
    "v020_tools.enabled": True,               # 2026-11-16 owner: V020's own tools run inside V021          # 2026-11-16 owner: run it with /selftest when wanted         # 2026-11-16 session: short lines ("it's a bit far", 0.6) went unanswered
}


def flat(d, pre=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(flat(v, f"{pre}{k}."))
        else:
            out[f"{pre}{k}"] = v
    return out


class TestConfig(unittest.TestCase):
    def test_shipped_files_are_valid(self):
        cfg = config.load()
        self.assertEqual(cfg["sections"]["version"], "V021.0")
        self.assertEqual(cfg["mission_name"], "AI_ZEUS_TEST_ALTIS_V021")
        self.assertTrue(cfg["mission_dir"].endswith("AI_ZEUS_TEST_ALTIS_V021.Altis"))

    def test_same_values_as_v020p(self):
        """Every setting the moved code reads has V020P's default value, except the listed, intended changes."""
        got = flat({k: v for k, v in config.load(Path("/nonexistent/zeus21.json")).items()
                    if k not in ("sections", "standing", "version", "mission_name", "max_level", "bridge_dir")})
        ref = flat(V020P)
        for k in ("rpt_dir", "lock_path", "agents_root", "journal_dir"):       # resolved from the machine, as in V020P
            got.pop(k, None), ref.pop(k, None)
        for k in CHANGED:
            got.pop(k, None), ref.pop(k, None)
        for k in ADDED:                                   # V021 WP1-WP8 settings V020P's code never read
            self.assertIn(k, got)
            got.pop(k)
        self.assertEqual(got, ref)

    def test_shipped_zeus21_equals_defaults_except_paths(self):
        a = json.loads((ROOT / "zeus21.json").read_text(encoding="utf-8"))
        a.pop("_help")
        a["paths"] = config.DEFAULTS["paths"]
        want = json.loads(json.dumps(config.DEFAULTS))
        for path, value in OWNER_SETTINGS.items():
            d = want
            *head, last = path.split(".")
            for k in head:
                d = d[k]
            d[last] = value
        self.assertEqual(a, want)

    def test_unknown_key_refused(self):
        for bad in ({"desk": {"checkin": 3}}, {"surprise": 1}, {"mind": {"api_key": "x"}}, {"max_level": 9},
                    {"model": {"provider": "openai"}}):
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "zeus21.json"
                p.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(config.ConfigError, msg=bad):
                    config.load(p)

    def test_unknown_key_in_standing_file_refused(self):
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            (sd / "style.json").write_text(json.dumps({"stlye": "relaxed"}), encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load(Path("/nonexistent/zeus21.json"), standing_dir=sd)

    def test_start_refuses_on_a_bad_config(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "zeus21.json"
            p.write_text(json.dumps({"desk": {"chekin_s": {}}}), encoding="utf-8")
            r = subprocess.run([sys.executable, str(ROOT / "start_zeus.py"), "--config", str(p), "--check"],
                               capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(r.returncode, 3)
            self.assertIn("REFUSING TO START", r.stdout)

    def test_standing_defaults(self):
        cfg = config.load(Path("/nonexistent/zeus21.json"))
        st = cfg["standing"]
        self.assertEqual((st["style.json"]["style"], st["style.json"]["density"]), ("relaxed", "medium"))   # D11 Q5
        self.assertEqual(st["hq_brief.json"]["text"], "")                                              # D8 §4.1
        self.assertEqual(cfg["base"], {"pos": [15193, 17347], "radius_m": 400})
        self.assertTrue(cfg["lock_path"].endswith("zeus21.lock"))
        self.assertEqual(cfg["sections"]["model"]["model"], "deepseek-flash")                           # D11 Q9


class TestT06CheckSendsNothing(unittest.TestCase):
    def test_check_runs_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            la = td / "la"
            (la / "AIZeus" / "bridge").mkdir(parents=True)
            (la / "Arma 3").mkdir()
            code = textwrap.dedent(f"""
                import json, os, sys
                sys.path.insert(0, {str(ROOT)!r})
                ev = []
                def hook(e, a):
                    if e.startswith("socket.") or e in ("os.remove", "os.rename", "os.replace", "os.mkdir", "subprocess.Popen"):
                        ev.append([e, str(a[:1])])
                    elif e == "open" and len(a) > 1:
                        m, fl = str(a[1]), (a[2] if isinstance(a[2], int) else 0)
                        if (m not in ("", "None") and any(c in m for c in "wax+")) or fl & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                            ev.append([e, str(a[0])])
                sys.addaudithook(hook)
                from gm import app
                rc = app.main(["--check"])
                print("RESULT " + json.dumps({{"rc": rc, "ev": ev}}))
            """)
            env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
            env.update(LOCALAPPDATA=str(la), PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env=env)
            line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
            self.assertTrue(line, p.stdout[-1500:] + p.stderr[-1500:])
            res = json.loads(line[-1][7:])
            self.assertEqual(res["ev"], [])
            self.assertIn(res["rc"], (0, 1))          # 1 only if another controller is really running on this PC
            self.assertEqual(list((la / "AIZeus" / "bridge").iterdir()), [])
            self.assertFalse((la / "AIZeus" / "zeus21.lock").exists())


if __name__ == "__main__":
    unittest.main()
