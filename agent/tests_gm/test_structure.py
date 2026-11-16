"""[SIM] Structural tests ST-1 ... ST-11 of V021 D1 §11. They exist from WP0 and are never weakened, skipped or
special-cased (D9 §1 rule 3). ST-12 (level gate) is added in WP3.

Where a guarantee needs a part that later packages build (the command writer of WP1, actions of WP2, speech of WP5,
intents of WP7), the WP0 test proves the stronger statement that the part does not exist yet; the package that adds
the part replaces that guard with the full test. Each such guard says so in its docstring.
"""
from __future__ import annotations

import ast
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

V020_TOOLS = "gm/v020tools/"      # owner 2026-11-16: V020's own tools run inside V021 (one module)
GM_FILES = sorted((ROOT / "gm").rglob("*.py"))
ENTRY = ROOT / "start_zeus.py"
LEGACY_TOP = {"zeus_v020"} | {f"zeus{n}" for n in range(5, 19)}
LEGACY_ALLOWED = {"zeus5.runtime": {"RptTail", "Assembler", "STRIP_TS", "MODEL_PRICE"}}
NETWORK_MODULES = ("urllib", "http", "socket", "requests", "ssl", "ftplib", "smtplib", "websocket", "asyncio")


def code_only(src: str) -> str:
    """Python source without docstrings/long strings and comments (so that documentation can name things)."""
    src = re.sub(r'(?s)("""|\'\'\').*?\1', '""', src)
    return re.sub(r"#[^\n]*", "", src)


def rel(f: Path) -> str:
    return f.relative_to(ROOT).as_posix()


def imports(f: Path):
    tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, set(), node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module, {a.name for a in node.names}, node.lineno


def mission_dir():
    try:
        md = Path(json.loads((ROOT / "zeus21.json").read_text(encoding="utf-8"))["paths"]["mission_dir"])
        if md.name and md.is_dir():
            return md
    except (OSError, ValueError, KeyError):
        pass
    p = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V021.Altis"
    return p if p.is_dir() else None


def run_py(code: str, env: dict | None = None, timeout: int = 90) -> dict:
    """Run `code` in a fresh Python; it must print one line 'RESULT <json>'."""
    e = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
    e.update(env or {})
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=timeout, env=e)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
    if not line:
        raise AssertionError("no RESULT line\n" + p.stdout[-3000:] + "\n" + p.stderr[-3000:])
    return json.loads(line[-1][7:])


# ===================================================================================================== ST-1
class TestST1ImportAudit(unittest.TestCase):
    """Only gm.legacy_api imports zeus5 ... zeus18 or zeus_v020; nothing in gm imports a legacy decider or store."""

    def test_only_legacy_api_imports_v020(self):
        for f in GM_FILES + [ENTRY]:
            for mod, names, line in imports(f):
                top = mod.split(".")[0]
                if top not in LEGACY_TOP:
                    continue
                self.assertTrue(rel(f).startswith("gm/legacy_api/"), f"{rel(f)}:{line} imports {mod}")
                self.assertIn(mod, LEGACY_ALLOWED, f"{rel(f)}:{line} imports {mod} (not on the reviewed list)")
                self.assertTrue(names and names <= LEGACY_ALLOWED[mod], f"{rel(f)}:{line} imports {names} from {mod}")

    def test_no_dynamic_imports(self):
        for f in GM_FILES + [ENTRY]:
            if rel(f).startswith(V020_TOOLS):
                continue                         # owner 2026-11-16: loads V020's own tool code on purpose
            src = f.read_text(encoding="utf-8")
            for bad in ("__import__(", "importlib", "exec(", "eval(", "runpy"):
                self.assertNotIn(bad, src, f"{rel(f)} uses {bad}")

    def test_no_legacy_decider_or_store_class_named(self):
        from gm.world.control import LEGACY_CLASSES
        names = LEGACY_CLASSES | {"Bridge", "Memory", "Memory12", "OpStore", "Registry", "LiveSync", "Director",
                                  "DirectorAgent", "Router"}
        for f in GM_FILES + [ENTRY]:
            if rel(f) == "gm/world/control.py" or rel(f).startswith(V020_TOOLS):
                continue                         # control lists the names to detect them; v020tools runs them (owner)
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                n = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
                self.assertNotIn(n, names, f"{rel(f)}:{getattr(node, 'lineno', '?')} names {n}")


# ===================================================================================================== ST-2
class TestST2NetworkAudit(unittest.TestCase):
    """Only gm.mind.client opens a socket (statically, and at runtime under an audit hook)."""

    def test_static(self):
        for f in GM_FILES + [ENTRY]:
            for mod, names, line in imports(f):
                if mod.split(".")[0] not in NETWORK_MODULES:
                    continue
                if rel(f) == "gm/mind/client.py" and mod.startswith("urllib"):
                    continue
                if rel(f) == "gm/core/lock.py" and mod == "socket":
                    src = f.read_text(encoding="utf-8")
                    used = set(re.findall(r"\bsocket\.(\w+)", src))
                    self.assertEqual(used, {"gethostname"}, "lock.py may use socket.gethostname() only")
                    continue
                self.fail(f"{rel(f)}:{line} imports {mod}")

    def test_runtime(self):
        res = runtime_probe()
        connects = [e for e in res["events"] if e[0] == "socket.connect"]
        self.assertTrue(connects, "the probe's own model call must show up (proves the hook works)")
        for ev, path, stack in connects:
            self.assertIn("gm.mind.client", stack, f"socket opened outside gm.mind.client: {stack}")


_PROBE = None


def runtime_probe() -> dict:
    """One subprocess for ST-2, ST-3 and ST-7: --check, a replay of a real log with a scripted model, a short live
    run, and one real model-client call to a closed local port, all under an audit hook."""
    global _PROBE
    if _PROBE is not None:
        return _PROBE
    td = Path(tempfile.mkdtemp(prefix="v021_st_"))
    la = td / "LocalAppData"
    bridge = la / "AIZeus" / "bridge"
    bridge.mkdir(parents=True)
    (bridge / "c_5.sqf").write_text("hint 'old command';", encoding="utf-8")
    (bridge / "inbox.sqf").write_text("[]", encoding="utf-8")
    rptd = la / "Arma 3"
    rptd.mkdir()
    (rptd / "Arma3_x64_live.rpt").write_text("start\n", encoding="utf-8")
    src_rpt = HERE / "fixtures" / "rpt" / "Arma3_x64_2026-11-15_20-54-54.rpt.gz"
    replay_rpt = td / "replay.rpt"
    replay_rpt.write_bytes(gzip.decompress(src_rpt.read_bytes()))
    jdir = td / "journal"
    cfgp = td / "zeus21.json"
    cfgp.write_text(json.dumps({"paths": {"rpt_dir": str(rptd), "journal_dir": str(jdir), "agents_root": str(td / "agents"),
                                          "mission_dir": str(td / "mission")},
                                "control": {"rescan_controllers_s": 0.3}}), encoding="utf-8")
    (td / "agents").mkdir()
    before = {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in bridge.iterdir()}
    code = textwrap.dedent(f"""
        import json, os, sys, threading, time, traceback
        sys.path.insert(0, {str(ROOT)!r}); sys.path.insert(0, {str(HERE)!r})
        events = []
        WATCH = ("open", "socket.connect", "os.remove", "os.rename", "os.replace", "os.unlink", "os.rmdir",
                 "shutil.rmtree", "shutil.move", "shutil.copyfile", "sqlite3.connect", "subprocess.Popen")
        def hook(ev, args):
            if ev not in WATCH:
                return
            mods = []
            f = sys._getframe(1)
            while f is not None:
                mods.append(f.f_globals.get("__name__", "?"))
                f = f.f_back
            a0 = str(args[0]) if args else ""
            mode = str(args[1]) if ev == "open" and len(args) > 1 else ""
            flags = int(args[2] or 0) if ev == "open" and len(args) > 2 and isinstance(args[2], int) else 0
            events.append([ev, a0 + "|" + mode + "|" + str(flags), " ".join(dict.fromkeys(mods))])
        from gm import app, config
        from gm.core.journal import Journal
        import replay as rp
        cfg = config.load(__import__("pathlib").Path({str(cfgp)!r}))
        sys.addaudithook(hook)
        app.check(cfg)
        # a replay with the scripted model (inline), as tests_gm/replay.py drives it
        api = {{"Session": app.Session, "Journal": Journal, "read": __import__("gm.core.journal", fromlist=["read"]).read,
               "Mind": __import__("gm.mind.calls", fromlist=["Mind"]).Mind, "load_cfg": lambda: cfg}}
        def replay_job():
            rp.replay(api, __import__("pathlib").Path({str(replay_rpt)!r}), with_mind=True)
        replay_job()
        # a short live run
        r, w = os.pipe()
        sys.stdin = open(r, "r")
        def driver():
            time.sleep(1.5)
            os.write(w, b"/status\\n/fun\\n/funend\\n/note hello\\n/quit\\n")
        threading.Thread(target=driver, daemon=True).start()
        rc = app.run(cfg)
        # one real model call to a closed port: the only socket of the whole probe
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-0000000000000000"
        from gm.mind.client import ModelClient, ModelError
        try:
            ModelClient(url="http://127.0.0.1:9/never").json_call("s", [{{"role": "user", "content": "x"}}], 10, 2.0, False)
        except ModelError:
            pass
        print("RESULT " + json.dumps({{"rc": rc, "events": events, "sqlite": "sqlite3" in sys.modules}}))
    """)
    res = run_py(code, env={"LOCALAPPDATA": str(la)}, timeout=120)
    res["bridge"], res["before"] = str(bridge), before
    res["after"] = {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in bridge.iterdir()}
    res["jdir"], res["la"], res["td"], res["rpt"] = str(jdir), str(la), str(td), str(rptd)
    _PROBE = res
    return res


def _is_write(detail: str) -> bool:
    path, mode, flags = detail.split("|")
    return (mode not in ("", "None") and any(c in mode for c in "wax+")) or bool(int(flags) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))


# ===================================================================================================== ST-3
class TestST3SenderAudit(unittest.TestCase):
    """Only gm.link.outbound writes into the bridge folder; only gm.act.executor, gm.act.reconcile, gm.act.selftest,
    gm.act.envelopes and gm.mind.queries call it (WP1 replaced the WP0 guard)."""

    CALLERS = {"gm/act/executor.py", "gm/act/reconcile.py", "gm/act/selftest.py", "gm/act/envelopes.py", "gm/mind/queries.py"}

    def test_only_outbound_writes_command_files(self):
        for f in GM_FILES:
            code = code_only(f.read_text(encoding="utf-8"))
            if rel(f) != "gm/link/outbound.py":
                self.assertIsNone(re.search(r"c_\{?\w*\}?\.sqf", code), f"{rel(f)} names a command file")

    def test_only_the_listed_modules_call_outbound(self):
        for f in GM_FILES:
            code = code_only(f.read_text(encoding="utf-8"))
            for m in re.finditer(r"\.(send_gate|send_query|send_text)\(", code):
                self.assertIn(rel(f), self.CALLERS | {"gm/link/outbound.py"}, f"{rel(f)} calls {m.group(1)}")

    def test_runtime_bridge_untouched(self):
        res = runtime_probe()
        self.assertEqual(res["rc"], 0)
        self.assertEqual(res["before"], res["after"], "a bridge file changed")
        for ev, detail, stack in res["events"]:
            path = detail.split("|")[0]
            if path.startswith(res["bridge"]):
                self.assertTrue(ev == "open" and not _is_write(detail), f"{ev} {detail}")

    def test_runtime_writes_only_journal_and_lock(self):
        res = runtime_probe()
        lockdir = str(Path(res["la"]) / "AIZeus")
        for ev, detail, stack in res["events"]:
            path = detail.split("|")[0]
            if ev == "open" and _is_write(detail) and not path.isdigit():
                ok = path.startswith((res["jdir"], lockdir, tempfile.gettempdir()))
                self.assertTrue(ok, f"wrote {path} ({stack[:120]})")
            if ev in ("os.remove", "os.unlink", "os.rename", "os.replace"):
                if "tempfile" in stack.split():
                    continue                     # a TemporaryDirectory of the replay harness cleaning up after itself
                self.assertTrue(path.startswith((lockdir, tempfile.gettempdir())), f"{ev} {path}")


# ===================================================================================================== ST-4
class TestST4CommandGrammar(unittest.TestCase):
    """Every command file holds one of the two fixed forms of D1 §8; fuzzed arguments cannot break out of the literal."""

    def test_fuzz_roundtrip(self):
        import random
        from gm.link import sqf
        rng = random.Random(4)
        alphabet = 'ab"[];{}call compile execVM hint ""\' 0123456789,.-_/\\'
        for _ in range(2000):
            words = ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 30))) for _ in range(rng.randint(0, 4))]
            args = [w for w in words] + [rng.randint(-5000, 5000), rng.random() * 1000, [words[:2], True]]
            text = sqf.gate_command(f"a-x{rng.randint(0, 9)}-1", "E1-2", "v021-abc", 12.5, "spawn_object", args)
            self.assertIsNotNone(sqf.GATE_RE.match(text), text)
            back = sqf.parse_command(text)
            self.assertEqual(back["args"][:len(words)], words)
            self.assertEqual(back["verb"], "spawn_object")
            outside = re.sub(r'"(?:[^"]|"")*"', '""', text)
            self.assertEqual(outside.count("call"), 1, text)
            self.assertTrue(outside.endswith("call AIZ21_fnc_gate;"))
            q = sqf.query_command("q-x-1", "E1", "ping", args)
            self.assertIsNotNone(sqf.QUERY_RE.match(q))

    def test_refusals(self):
        from gm.link import sqf
        for bad in (float("nan"), float("inf"), "a\nb", "tab\there", {"a": 1}, object(), [[[[[[1]]]]]], 10 ** 12, "x" * 5000):
            with self.assertRaises(sqf.EncodeError, msg=repr(bad)[:40]):
                sqf.encode(bad)

    def test_no_other_command_text_anywhere(self):
        for f in GM_FILES + [ENTRY]:
            code = code_only(f.read_text(encoding="utf-8"))
            for pat in (r"\bcallExtension\b", r"inbox\.sqf", r"\bcall compile\b"):
                self.assertIsNone(re.search(pat, code), f"{rel(f)} matches {pat}")
            if rel(f) != "gm/link/sqf.py":
                self.assertIsNone(re.search(r"AIZ21_fnc_(gate|query)", code), f"{rel(f)} writes a call form itself")


# ===================================================================================================== ST-5
class TestST5SpeechPath(unittest.TestCase):
    """Only gm.speak.outbox creates a `speak` action (WP5 replaced the WP0 guard)."""

    def test_only_the_outbox_makes_speak_intents(self):
        for f in GM_FILES:
            code = code_only(f.read_text(encoding="utf-8"))
            if rel(f) == "gm/speak/outbox.py":
                self.assertIn('intents.make("speak"', code)
                continue
            self.assertIsNone(re.search(r"""make\(\s*["']speak["']""", code), rel(f))


# ===================================================================================================== ST-6
class TestST6IntentOrigin(unittest.TestCase):
    """Only gm.desk constructs Intent objects: the class lives in gm/desk/intents.py behind a token (WP7)."""

    def test_class_and_token_live_in_the_desk(self):
        for f in GM_FILES:
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name == "Intent":
                    self.assertEqual(rel(f), "gm/desk/intents.py")
            if rel(f) != "gm/desk/intents.py":
                self.assertNotIn("_TOKEN", code_only(f.read_text(encoding="utf-8")), rel(f))

    def test_constructor_refuses_without_the_token(self):
        from gm.desk.intents import Intent, make
        with self.assertRaises(PermissionError):
            Intent("move_group", "p", "deliberate")
        self.assertEqual(make("move_group", "p", "deliberate", group="E2").verb, "move_group")


# ===================================================================================================== ST-7
class TestST7StoreAudit(unittest.TestCase):
    """No V020 store is opened: *_v020*.db, op_record.json, memory.json (and no database at all)."""

    def test_runtime(self):
        res = runtime_probe()
        self.assertFalse(res["sqlite"], "sqlite3 was imported")
        for ev, detail, stack in res["events"]:
            name = Path(detail.split("|")[0]).name.lower()
            self.assertFalse(re.match(r".*_v020.*\.db", name) or name in ("op_record.json", "memory.json")
                             or name.endswith((".db", ".db-wal", ".db-shm")) or ev == "sqlite3.connect", detail)

    def test_static(self):
        for f in GM_FILES + [ENTRY]:
            src = code_only(f.read_text(encoding="utf-8"))
            for bad in ("op_record.json", "memory.json"):
                self.assertFalse(bad in src, f"{rel(f)} names {bad}")
            self.assertIsNone(re.search(r"[\w\-]+\.db\b", src), rel(f))
            for mod, names, line in imports(f):
                self.assertNotEqual(mod.split(".")[0], "sqlite3", f"{rel(f)}:{line} imports sqlite3")


# ===================================================================================================== ST-8
class TestST8KeyHygiene(unittest.TestCase):
    """The key appears in no file except start_v021.bat; no journal line contains it; errors never show it."""

    def _key(self):
        bat = (ROOT / "start_v021.bat").read_text(encoding="utf-8", errors="replace")
        m = re.search(r'(?im)^\s*set\s+"?DEEPSEEK_API_KEY=([^"\r\n]*)', bat)
        v = m.group(1).strip() if m else ""
        return "" if len(v) < 12 or v.upper().startswith(("PASTE", "YOUR")) else v

    def test_one_key_line_in_the_start_file(self):
        bat = (ROOT / "start_v021.bat").read_text(encoding="utf-8", errors="replace")
        lines = [ln for ln in bat.splitlines() if re.search(r"(?i)^\s*set\s+\"?[A-Z_]*(KEY|TOKEN|SECRET)", ln)]
        self.assertEqual(len(lines), 1)
        self.assertIn("DEEPSEEK_API_KEY", lines[0])

    def test_key_in_no_other_file(self):
        key = self._key()
        if not key:
            self.skipTest("no key in start_v021.bat on this machine (the placeholder is shipped)")
        needle = key.encode()
        hits = [rel(f) for f in ROOT.rglob("*") if f.is_file() and f.name != "start_v021.bat"
                and "__pycache__" not in f.parts and needle in f.read_bytes()]
        self.assertEqual(hits, [], "the key appears in these files (the key itself is not shown)")

    def test_journal_redacts_a_pasted_key(self):
        from gm.core.journal import Journal, read
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td), "C1-key000")
            j.write("chat", who="x", text="my key is sk-abcdefghijklmnop1234 lol", channel="global", is_player=True)
            j.close()
            self.assertNotIn("sk-abcdefghijklmnop1234", Path(j.path).read_text(encoding="utf-8"))
            self.assertEqual(read(j.path)[0]["kind"], "chat")

    def test_config_holds_no_key(self):
        for f in [ROOT / "zeus21.json"] + sorted((ROOT / "standing").glob("*.json")):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"(?i)(api[_-]?key|sk-[A-Za-z0-9]{8,})", rel(f))


# ===================================================================================================== ST-9
class TestST9ByteIdentity(unittest.TestCase):
    """Every frozen V020 file in the agent and the mission has the md5 recorded in migrate/manifest.json."""

    def setUp(self):
        mp = ROOT / "migrate" / "manifest.json"
        if not mp.exists():
            self.skipTest("no migrate/manifest.json: this is not a deployed agent folder")
        self.m = json.loads(mp.read_text(encoding="utf-8"))

    def test_agent_frozen_files(self):
        bad = [r for r, md5 in self.m["frozen"]["agent_files"].items()
               if not (ROOT / r).is_file() or hashlib.md5((ROOT / r).read_bytes()).hexdigest() != md5]
        self.assertEqual(bad, [])
        self.assertGreater(len(self.m["frozen"]["agent_files"]), 100)

    def test_mission_frozen_files(self):
        md = mission_dir()
        if md is None:
            self.skipTest("V021 mission folder not found")
        bad = [r for r, md5 in self.m["frozen"]["mission_files"].items()
               if not (md / r).is_file() or hashlib.md5((md / r).read_bytes()).hexdigest() != md5]
        self.assertEqual(bad, [])
        self.assertIn("mission.sqm", self.m["frozen"]["mission_files"])


# ===================================================================================================== ST-10
FORBIDDEN_SQF = ("createUnit", "createVehicle", "createGroup", "deleteVehicle", "deleteGroup", "setPos", "doMove",
                 "addWaypoint", "remoteExec", "hint", "sideChat", "globalChat", "systemChat", "titleText", "setDamage",
                 "moveIn", "joinSilent", "setBehaviour", "setCombatMode", "enableAI", "disableAI", "execVM", "spawn",
                 "createMarker", "deleteMarker", "setWaypointPosition", "deleteWaypoint", "createSimpleObject",
                 "createAgent", "setDir", "setVelocity", "attachTo", "setFuel", "setUnitPos", "publicVariable")
READ_ONLY_SQF = ("aizeus20p.sqf", "aizeus21_query.sqf", "aizeus21_sense.sqf", "aizeus21_packs.sqf")


class TestST10ReadOnlySqf(unittest.TestCase):
    """The read-only mission files contain no command from the forbidden list."""

    @staticmethod
    def code_only(s: str) -> str:
        s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
        s = re.sub(r"//[^\n]*", "", s)
        return re.sub(r'"(?:[^"]|"")*"', '""', s)

    def test_read_only_files(self):
        md = mission_dir()
        if md is None:
            self.skipTest("V021 mission folder not found")
        present = [n for n in READ_ONLY_SQF if (md / n).exists()]
        self.assertIn("aizeus20p.sqf", present)
        for n in present:
            code = self.code_only((md / n).read_text(encoding="utf-8"))
            for tok in FORBIDDEN_SQF:
                self.assertIsNone(re.search(rf"\b{tok}\b", code), f"{n} uses {tok}")


# ===================================================================================================== ST-11
class TestST11LegacyPurity(unittest.TestCase):
    """Each legacy_api wrapper, imported and exercised, opens no network connection and writes no file."""

    EXERCISES = {
        "gm.legacy_api": "pass",
        "gm.legacy_api.rpt": textwrap.dedent("""
            from gm.legacy_api.rpt import Assembler, STRIP_TS, RptTail
            a = Assembler(); assert a.feed(("K", 1), 0, 2, '{"a":') is None; assert a.feed(("K", 1), 1, 2, ' 1}') == {"a": 1}
            assert STRIP_TS.sub("", " 1:02:03 x") == "x"
            import queue, time
            q = queue.Queue(); t = RptTail(RPTDIR, q); t.start(); time.sleep(0.6)
        """),
        "gm.legacy_api.prices": "from gm.legacy_api.prices import MODEL_PRICE; assert MODEL_PRICE['deepseek-flash'][0] > 0",
    }

    def test_every_wrapper_has_an_exercise(self):
        found = {"gm.legacy_api" + ("" if f.stem == "__init__" else "." + f.stem)
                 for f in (ROOT / "gm" / "legacy_api").glob("*.py")}
        self.assertEqual(found, set(self.EXERCISES), "a new legacy_api wrapper needs a purity exercise here")

    def test_pure_under_audit_hook(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "Arma3_x64_x.rpt").write_text("x\n", encoding="utf-8")
            for mod, body in self.EXERCISES.items():
                code = textwrap.dedent(f"""
                    import json, os, sys
                    sys.path.insert(0, {str(ROOT)!r})
                    RPTDIR = {td!r}
                    bad = []
                    def hook(ev, args):
                        if ev.startswith("socket.") or ev in ("subprocess.Popen", "os.remove", "os.rename", "os.replace",
                                                               "os.unlink", "os.mkdir", "os.rmdir", "shutil.rmtree"):
                            bad.append([ev, str(args[:1])])
                        elif ev == "open" and len(args) > 1:
                            mode, flags = str(args[1]), int(args[2] or 0) if isinstance(args[2], int) else 0
                            if (mode not in ("", "None") and any(c in mode for c in "wax+")) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                                bad.append([ev, str(args[0])])
                    sys.addaudithook(hook)
                    import importlib
                    importlib.import_module({mod!r})
                """) + textwrap.dedent(body) + "\nprint('RESULT ' + json.dumps(bad))\n"
                bad = run_py(code)
                self.assertEqual(bad, [], f"{mod}: {bad}")


if __name__ == "__main__":
    unittest.main()
