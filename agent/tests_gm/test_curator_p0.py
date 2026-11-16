"""Moved from V020P tests/test_curator_p0.py (stage P0): isolation (AT-9), lock, journal, sensing, control report,
mission files. Imports point at the new `gm` modules; the few other changes are marked "V021:" below.

Run:  python -m unittest tests_gm.test_curator_p0 -v      (or run_tests.bat)
These tests use temporary folders only. They never touch the game, the bridge folder or any V020 file.
"""
from __future__ import annotations

import ast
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
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent

from gm import config as cconfig  # noqa: E402
from gm.core import journal as cjournal  # noqa: E402
from gm.world.control import BAD, UNKNOWN, ControlPlane
from gm.world.census import diff_census  # noqa: E402
from gm.core.lock import ControllerLock, LockError  # noqa: E402
from gm.sense.sensing import Sensing  # noqa: E402

CURATOR_FILES = sorted((ROOT / "gm").rglob("*.py")) + [ROOT / "start_zeus.py"]     # V021: the whole gm package


def _mission_dir():
    try:
        md = Path(json.loads((ROOT / "zeus21.json").read_text(encoding="utf-8")).get("paths", {}).get("mission_dir", ""))
        if md.name and md.is_dir():
            return md
    except (OSError, ValueError):
        pass
    p = ROOT.parent / "AI_ZEUS_TEST_ALTIS_V021.Altis"
    return p if p.is_dir() else None


def chunk_lines(tag: str, seq: int, obj: dict, size: int = 700) -> list:
    """What AIZ3_fnc_emitChunked writes (after RptTail removed the timestamp and quotes)."""
    js = json.dumps(obj)
    n = max(1, -(-len(js) // size))
    return [f"{tag} {seq} {i} {n} {js[i * size:(i + 1) * size]}" for i in range(n)]


def good_status(seq=1, epoch="E1-1", **over) -> dict:
    s = {"seq": seq, "epoch": epoch, "controller": "", "time": 30 + seq * 10, "mission": "AI_ZEUS_TEST_ALTIS_V021",
         "world": "Altis", "switches": {"digIn": False, "unitCheck": False, "autoCleanup": False, "legacyImport": False},
         "lists": {"playGroups": 0, "puppets": 0, "townsWithLife": 0, "objectives": 0, "ledgerEntries": 0, "aiz3Busy": ""},
         "players": 1, "units": 12, "groups": 3, "census": 1}
    s.update(over)
    return s


def census(seq, groups, vehicles=(), epoch="E1-1") -> dict:
    return {"seq": seq, "epoch": epoch, "time": seq * 60, "groups": list(groups), "vehicles": [list(v) for v in vehicles]}


G1 = {"id": "2:1", "side": "EAST", "key": "", "alive": 4, "wps": 2, "pos": [100, 100], "play": "", "units": ["2:10", "2:11", "2:12", "2:13"]}
G2 = {"id": "2:2", "side": "EAST", "key": "", "alive": 8, "wps": 0, "pos": [500, 500], "play": "", "units": ["2:20", "2:21"]}


# =================================================================== AT-9: structure
class TestAT9Static(unittest.TestCase):
    """No legacy decider, no V020 store, no sender, no API key - checked in the source of every prototype file."""
    FORBIDDEN_MODULE_PREFIXES = ("handrun", "zeus_v020", "zeus6", "zeus8", "zeus9", "zeus10", "zeus11", "zeus12", "zeus13", "zeus14",
                                 "zeus15", "zeus16", "zeus17", "zeus18", "sqlite3", "urllib", "http", "requests", "socket")
    ALLOWED_FROM_RUNTIME = {"RptTail", "Assembler", "STRIP_TS", "MODEL_PRICE"}
    NETWORK_FILE = "client.py"                # V021: gm/mind/client.py, the one module allowed to use the network
    FORBIDDEN_NAMES = {"Bridge", "load_keys", "load_api_key", "Router", "DeepSeekClient", "run_sqf", "send", "query",
                       "delivery", "Memory", "Memory12", "OpStore", "Registry", "connect"}

    def _trees(self):
        for f in CURATOR_FILES:
            yield f, ast.parse(f.read_text(encoding="utf-8"), filename=str(f))

    def test_no_forbidden_imports(self):
        for f, tree in self._trees():
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods = [node.module]
                    if node.module == "zeus5.runtime":
                        self.assertTrue({a.name for a in node.names} <= self.ALLOWED_FROM_RUNTIME,
                                        f"{f.name}: zeus5.runtime import limited to {self.ALLOWED_FROM_RUNTIME}")
                for m in mods:
                    if m == "socket" and f.name == "lock.py":
                        continue                       # socket.gethostname() only, for the lock record
                    if m.startswith("urllib") and f.name == self.NETWORK_FILE and f.parent.name == "mind":
                        continue                       # the model client: text in, text out, nothing reaches the game
                    self.assertFalse(m.startswith(self.FORBIDDEN_MODULE_PREFIXES), f"{f.name} imports {m}")
                    if m.startswith("zeus5"):
                        self.assertEqual(m, "zeus5.runtime", f"{f.name} imports {m}")
                        self.assertEqual(f.parent.name, "legacy_api", f"V021: only gm/legacy_api may import {m} ({f})")

    def test_hand_run_tools_are_outside_the_prototype(self):
        """Owner rule (2026-11-15): the shadow AI must be unable to issue commands. V021: the hand-run sender of
        V020P (handrun/) is not carried at all (D8 §4.1); no gm file mentions it."""
        self.assertFalse(any("handrun" in f.read_text(encoding="utf-8").split('"""', 2)[-1] for f in CURATOR_FILES))
        self.assertFalse((ROOT / "handrun").exists())

    def test_no_sender_store_or_key_names(self):
        for f, tree in self._trees():
            if f.parent.name == "v020tools":
                continue                     # owner 2026-11-16: V020's own tool layer, with its Bridge and Router
            for node in ast.walk(tree):
                name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
                if name == "connect" and f.name == "lock.py":
                    continue
                # V021 WP1+: the acting side sends and queries by design; only its own packages may name these
                if name in ("send", "query", "delivery") and (f.parent.name in ("act", "speak", "sim") or f.name in ("outbound.py", "sqf.py")):
                    continue
                self.assertNotIn(name, self.FORBIDDEN_NAMES, f"{f.name} line {getattr(node, 'lineno', '?')}: {name}")

    def test_network_only_in_the_model_client(self):
        for f, tree in self._trees():
            if f.name == self.NETWORK_FILE and f.parent.name == "mind":
                continue
            src = f.read_text(encoding="utf-8")
            self.assertNotIn("urllib", src.split('"""', 2)[-1], f.name)
            # V021: only app.py (live run, model check) builds the client
            self.assertNotIn("ModelClient(", src if f.name != "app.py" else "", f.name)

    def test_the_model_gets_no_sender(self):
        """The Mind returns data; it is never handed the bridge, the hand-run tool or a send function."""
        for f in sorted((ROOT / "gm" / "mind").glob("*.py")):          # V021: the mind package
            src = f.read_text(encoding="utf-8")
            for bad in ("Bridge", "handrun", ".send(", "run_sqf(", "callExtension"):
                self.assertNotIn(bad, src, f.name)

    def test_no_database_file_names(self):
        for f, tree in self._trees():
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and " " not in node.value:
                    self.assertFalse(re.search(r"\.db\b", node.value), f"{f.name}: database name {node.value!r}")

    def test_start_script_is_the_curator(self):
        src = (ROOT / "start_zeus.py").read_text(encoding="utf-8")
        self.assertIn("from gm.app import main", src)
        self.assertNotIn("zeus_v020", src.split('"""', 2)[-1])
        bat = (ROOT / "start_v021.bat").read_text(encoding="utf-8")
        self.assertIn("start_zeus.py", bat)
        # P3b: exactly one key, DeepSeek's, and nothing else secret. Messages never show the file (it holds the key).
        keys = [ln for ln in bat.splitlines() if re.search(r"(?i)^\s*set\s+\"?[A-Z_]*(KEY|TOKEN|SECRET)", ln)]
        self.assertTrue(len(keys) == 1 and "DEEPSEEK_API_KEY" in keys[0], "start_v021.bat must set only DEEPSEEK_API_KEY")

    def test_the_key_is_only_in_the_start_file(self):
        """The owner's rule: the API key lives only in the start .bat. Scans every file of this agent folder,
        journals included. A failure names the file and never prints the key."""
        bat = (ROOT / "start_v021.bat").read_text(encoding="utf-8")
        m = re.search(r'(?im)^\s*set\s+"?DEEPSEEK_API_KEY=([^"\r\n]*)', bat)
        value = (m.group(1).strip() if m else "")
        if len(value) < 12 or value.upper().startswith(("PASTE", "YOUR")):        # V021: the shipped placeholder
            self.skipTest("no key in start_v021.bat on this machine")
        needle = value.encode()
        for f in ROOT.rglob("*"):
            if not f.is_file() or "__pycache__" in f.parts or f.name.lower().startswith("start_") and f.suffix == ".bat":
                continue
            try:
                data = f.read_bytes()
            except OSError:
                continue
            self.assertFalse(needle in data, f"the API key appears in {f.relative_to(ROOT)}")


class TestAT9Runtime(unittest.TestCase):
    """Starts the real runner in a separate Python, feeds it a fake .rpt, and watches every file it opens."""

    def test_live_run_opens_only_its_journal_and_lock(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rpt_dir, jdir, agents = td / "rpt", td / "journal", td / "agents"
            for d in (rpt_dir, jdir, agents):
                d.mkdir()
            (rpt_dir / "Arma3_x64_test.rpt").write_text("start\n", encoding="utf-8")
            cfgp = td / "zeus21.json"                      # V021: zeus21.json sections (D1 §10)
            cfgp.write_text(json.dumps({"paths": {"rpt_dir": str(rpt_dir), "mission_dir": str(td / "mission"),
                                                  "agents_root": str(agents), "lock_path": str(td / "lock" / "zeus21.lock"),
                                                  "journal_dir": str(jdir)},
                                        "control": {"rescan_controllers_s": 0.2}}), encoding="utf-8")
            st = good_status()
            feed = (["AIZ12_MISSION AI_ZEUS_TEST_ALTIS_V021 Altis", "AIZP_EPOCH E1-1 2"]
                    + chunk_lines("AIZP_STATUS", 1, st) + chunk_lines("AIZP_CENSUS", 1, census(1, [G1])))
            harness = textwrap.dedent(f"""
                import io, json, sys, threading, time
                sys.path.insert(0, {str(ROOT)!r})
                opened = []
                def hook(ev, args):
                    if ev == "open":
                        opened.append((str(args[0]), str(args[1]), int(args[2] or 0)))
                    elif ev == "os.system" and args and args[0] in ("", b""):
                        pass                                # os.system("") only switches on console colours (Windows)
                    elif ev in ("socket.connect", "subprocess.Popen", "os.system"):
                        opened.append((ev, str(args[:1]), 0))
                sys.addaudithook(hook)
                r, w = __import__("os").pipe()
                sys.stdin = open(r, "r")
                from gm import app, config
                cfg = config.load(__import__("pathlib").Path({str(cfgp)!r}))
                def driver():
                    time.sleep(6.0)                         # RptTail looks for the newest .rpt every 5 s
                    with open({str(rpt_dir / "Arma3_x64_test.rpt")!r}, "a", encoding="utf-8") as fh:
                        for ln in {feed!r}:
                            fh.write('12:00:00 "' + ln.replace('"', '""') + '"\\n')
                    time.sleep(1.5)
                    import os
                    os.write(w, b"/status\\n/census\\n/quit\\n")
                threading.Thread(target=driver, daemon=True).start()
                rc = app.run(cfg)
                from gm.world.control import legacy_modules, legacy_threads, bridge_instances
                print("RESULT " + json.dumps({{"rc": rc, "opened": opened, "legacy_modules": legacy_modules(),
                       "legacy_threads": legacy_threads(), "bridges": bridge_instances(),
                       "modules": sorted(m for m in sys.modules if m.startswith("zeus"))}}))
            """)
            env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}   # model off: no network
            p = subprocess.run([sys.executable, "-c", harness], capture_output=True, text=True, timeout=60,
                               env={**env, "PYTHONDONTWRITEBYTECODE": "1"})
            line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
            self.assertTrue(line, p.stdout[-2000:] + p.stderr[-2000:])
            res = json.loads(line[-1][7:])
            self.assertEqual(res["rc"], 0)
            self.assertEqual(res["legacy_modules"], [])
            self.assertEqual(res["legacy_threads"], [])
            self.assertEqual(res["bridges"], 0)
            self.assertEqual(res["modules"], ["zeus5", "zeus5.runtime"])
            for path, mode, flags in res["opened"]:
                self.assertNotIn(path, ("socket.connect", "subprocess.Popen", "os.system"), f"{path} {mode}")
                self.assertFalse(path.lower().endswith((".db", ".db-wal", ".db-shm", ".bat")), f"opened {path}")
                writes = (mode != "None" and any(c in mode for c in "wax+")) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
                if writes and path != str(rpt_dir / "Arma3_x64_test.rpt"):      # the test itself writes the fake log
                    self.assertTrue(path.startswith((str(jdir), str(td / "lock"))) or path.isdigit(),
                                    f"wrote outside journal/lock: {path} ({mode})")
            # the journal recorded the run, the verdict and the final report; the report saw the mission
            jfile = next(jdir.glob("session_*.jsonl"))
            recs = cjournal.read(jfile)
            kinds = [r["kind"] for r in recs]
            for k in ("session_start", "component", "mission", "epoch", "status", "census", "final_report", "session_end"):
                self.assertIn(k, kinds)
            self.assertIn("AI_ZEUS_TEST_ALTIS_V021", p.stdout)
            self.assertFalse((td / "lock" / "zeus21.lock").exists(), "lock released at exit")


# =================================================================== lock
def fake_proc(table):
    return lambda pid: table.get(pid, (False, ""))


class TestLock(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.t = Path(self.td.name)
        (self.t / "agents" / "Agent_V020").mkdir(parents=True)
        self.lockp = self.t / "lk" / "curator.lock"

    def tearDown(self):
        self.td.cleanup()

    def mk(self, cid="C1", table=None):
        return ControllerLock(self.lockp, self.t / "agents", cid, self.t / "agents" / "Agent_V020P", proc=fake_proc(table or {}))

    def test_running_v020_refuses_start(self):
        (self.t / "agents" / "Agent_V020" / "zeus.pid").write_text("4242")
        with self.assertRaises(LockError) as cm:
            self.mk(table={4242: (True, "python.exe")}).acquire()
        self.assertIn("Agent_V020 is running", str(cm.exception))
        self.assertFalse(self.lockp.exists())

    def test_stale_or_foreign_pid_does_not_block(self):
        (self.t / "agents" / "Agent_V020" / "zeus.pid").write_text("4242")
        self.mk(table={}).acquire()                                    # dead pid
        self.mk("C2", table={4242: (True, "chrome.exe")})              # reused by another program: not an agent
        lk = self.mk("C3", table={4242: (True, "chrome.exe")})        # C1's holder (this pid) is "dead" here
        lk.acquire()
        self.assertTrue(lk.still_ours())
        lk.release()

    def test_unknown_program_name_counts_as_agent(self):
        (self.t / "agents" / "Agent_V020" / "zeus.pid").write_text("4242")
        with self.assertRaises(LockError):
            self.mk(table={4242: (True, "")}).acquire()

    def test_second_prototype_refused_and_stale_lock_replaced(self):
        a = self.mk("C1", table={os.getpid(): (True, "python.exe")})
        a.acquire()
        self.assertTrue(a.still_ours())
        rec = json.loads(self.lockp.read_text())
        rec["pid"] = 777
        self.lockp.write_text(json.dumps(rec))                         # pretend another live process holds it
        b = self.mk("C2", table={777: (True, "pythonw.exe")})
        with self.assertRaises(LockError) as cm:
            b.acquire()
        self.assertIn("another Curator prototype", str(cm.exception))
        c = self.mk("C3", table={})                                    # holder 777 is dead -> lock is stale
        c.acquire()
        self.assertTrue(c.still_ours())
        self.assertFalse(a.still_ours())
        c.release()
        self.assertFalse(self.lockp.exists())

    def test_stale_pid_reused_by_the_watcher_does_not_block(self):
        """In game 2026-11-15: V020's old zeus.pid (32604) was reused by the watcher; the hand-run tool refused.
        V021 (D8 M10): the stale zeus.pid is still not counted as a running V020, but a live holder of ANY lock in the
        scan list now blocks. V020P let its hand-run tool start beside the watcher; V021 has no hand-run tool, and a
        running V020P watcher must stop V021 from starting."""
        (self.t / "agents" / "Agent_V020" / "zeus.pid").write_text("32604")
        watcher = self.mk("CW", table={32604: (True, "python.exe")})
        watcher.lock_path.parent.mkdir(parents=True, exist_ok=True)
        watcher.lock_path.write_text(json.dumps({"controller": "CW", "pid": 32604}))
        tool = ControllerLock(self.lockp.with_name("zeus21.lock"), self.t / "agents", "CH",
                              self.t / "agents" / "Agent_V021", proc=fake_proc({32604: (True, "python.exe")}))
        self.assertEqual(tool.other_agents(), [])                     # the reused pid is not "Agent_V020 is running"
        with self.assertRaises(LockError) as cm:
            tool.acquire()
        self.assertEqual(len(cm.exception.conflicts), 1)              # one conflict (the watcher), not two
        self.assertIn("curator.lock", str(cm.exception))
        self.assertFalse(self.lockp.with_name("zeus21.lock").exists())
        watcher.lock_path.write_text(json.dumps({"controller": "CW", "pid": 1}))      # the watcher has exited
        tool.proc = fake_proc({})
        tool.acquire()
        tool.release()

    def test_v021_and_v020p_refuse_each_other(self):
        """V021 (D8 M10): the scan list keeps every older lock name, so V021 sees V020P's curator.lock, and a second
        V021 sees the first one's zeus21.lock."""
        self.lockp.parent.mkdir(parents=True, exist_ok=True)
        z = self.lockp.with_name("zeus21.lock")
        first = ControllerLock(z, self.t / "agents", "V1", self.t / "agents" / "Agent_V021",
                               proc=fake_proc({os.getpid(): (True, "python.exe")}))
        first.acquire()
        second = ControllerLock(z, self.t / "agents", "V2", self.t / "agents" / "Agent_V021",
                                proc=fake_proc({os.getpid(): (True, "python.exe")}))
        with self.assertRaises(LockError):
            second.acquire()
        first.release()
        self.lockp.write_text(json.dumps({"controller": "CW", "pid": 555, "agent_dir": "Agent_V020P"}))
        third = ControllerLock(z, self.t / "agents", "V3", self.t / "agents" / "Agent_V021",
                               proc=fake_proc({555: (True, "python.exe")}))
        with self.assertRaises(LockError) as cm:
            third.acquire()
        self.assertIn("Agent_V020P", str(cm.exception))

    def test_real_v020_still_blocks_beside_the_watcher(self):
        (self.t / "agents" / "Agent_V020" / "zeus.pid").write_text("4242")
        self.lockp.parent.mkdir(parents=True, exist_ok=True)
        self.lockp.write_text(json.dumps({"controller": "CW", "pid": 32604}))
        tool = ControllerLock(self.lockp.with_name("curator_handrun.lock"), self.t / "agents", "CH",
                              self.t / "agents" / "Agent_V020P",
                              proc=fake_proc({32604: (True, "python.exe"), 4242: (True, "python.exe")}))
        with self.assertRaises(LockError):
            tool.acquire()

    def test_release_never_removes_someone_elses_lock(self):
        a = self.mk("C1")
        a.acquire()
        self.lockp.write_text(json.dumps({"controller": "OTHER", "pid": 1}))
        a.release()
        self.assertTrue(self.lockp.exists())


# =================================================================== journal
class TestJournal(unittest.TestCase):
    def test_written_before_return_and_redacted(self):
        with tempfile.TemporaryDirectory() as td:
            j = cjournal.Journal(Path(td), cjournal.new_controller_id())
            j.write("note", text="key sk-abcdefghijklmnopqrstu and DEEPSEEK_API_KEY=sk-zzzzzzzzzzzzzzzz",
                    cfg={"api_key": "plain-secret-value", "nested": ["set DEEPSEEK_API_KEY=abc123xyz"]})
            recs = cjournal.read(j.path)                               # read while still open: already on disk
            self.assertEqual(recs[-1]["kind"], "note")
            self.assertNotIn("sk-abc", j.path.read_text())
            self.assertNotIn("sk-zzz", j.path.read_text())
            self.assertNotIn("abc123xyz", j.path.read_text())
            self.assertNotIn("plain-secret-value", j.path.read_text())
            j.close()

    def test_controller_ids_unique(self):
        ids = {cjournal.new_controller_id() for _ in range(200)}
        self.assertEqual(len(ids), 200)


# =================================================================== sensing
class TestSensing(unittest.TestCase):
    def setUp(self):
        self.s = Sensing()

    def test_regexes_identical_to_v020(self):
        """RD14: the callout filter and chat parsing are V020's, unchanged. (Imports zeus_v020 only inside this test.)"""
        try:
            import zeus_v020 as z
        except Exception as e:                                          # pragma: no cover
            self.skipTest(f"zeus_v020 not importable here: {e}")
        from gm.link import lines as cs
        for name in ("CHUNKED", "AIZ_CHUNK", "MARK_RE", "HB_RE", "BRIDGE_RE", "GAP_RE", "CHAT_RE", "CALLOUT_RE", "SCRIPT_ERR"):
            self.assertEqual(getattr(cs, name).pattern, getattr(z, name).pattern, name)
            self.assertEqual(getattr(cs, name).flags, getattr(z, name).flags, name)
        self.assertEqual(cs.CHANNELS, z.CHANNELS)

    def test_chat_channel_and_callouts(self):
        o = self.s.feed("AIZEUS_CHAT mahdi|anything behind us?|1|0|1|0")[0]
        self.assertEqual((o["type"], o["channel"], o["is_player"]), ("chat", "side", True))
        self.assertEqual(self.s.feed("AIZEUS_CHAT mahdi|lol|0|0|1|1")[0]["channel"], "global")
        for callout in ("Contact - infantry - 100m - Left", "2 - Regroup", "Injured", "Reloading", "Roger"):
            o = self.s.feed(f"AIZEUS_CHAT Hunter 1|{callout}|3|0|0|0")[0]
            self.assertEqual((o["type"], o["reason"]), ("chat_ignored", "engine callout"), callout)
        self.assertEqual(self.s.feed("AIZEUS_CHAT mahdi|hi")[0]["reason"], "server copy without channel")
        cba = "AIZEUS_CHAT |CH View Distance: CBA Keybindings activated. Press <Ctrl + Backslash> to open settings.|0|0|0|0"
        self.assertEqual(self.s.feed(cba)[0]["reason"], "system message (no sender)")   # seen in game 2026-11-14

    def test_status_census_epoch_and_switch_lines(self):
        st = good_status(lists={"playGroups": 0, "puppets": 0, "townsWithLife": 0, "aiz3Busy": "", "pad": "x" * 1600})
        lines = chunk_lines("AIZP_STATUS", 7, st)
        self.assertGreater(len(lines), 2)
        out = []
        for ln in lines:
            out += self.s.feed(ln)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "status")
        self.assertEqual(out[0]["data"]["switches"]["digIn"], False)
        self.assertEqual(self.s.feed("AIZP_EPOCH E123-456 3")[0]["epoch"], "E123-456")
        sw = self.s.feed("AIZP_SWITCHES digIn=false unitCheck=false autoCleanup=false legacyImport=false")[0]
        self.assertEqual(sw["values"]["unitCheck"], "false")
        c = self.s.feed(chunk_lines("AIZP_CENSUS", 1, census(1, [G1]))[0])[0]
        self.assertEqual(c["type"], "census")

    def test_foreign_command_traffic(self):
        for ln in ("AIZ5_BEGIN 12", "AIZ5_DONE 12", "AIZ5_GAP 9", "AIZ3_RX 4", "AIZEUS_ACT spawned 3 men"):
            self.assertEqual(self.s.feed(ln)[0]["type"], "foreign_command", ln)
        res = chunk_lines("AIZ5_RES", 0, {"ok": True})[0].replace("AIZ5_RES 0", "AIZ5_RES q17")
        self.assertEqual(self.s.feed(res)[0]["type"], "foreign_command")

    def test_heartbeats_are_not_commands(self):
        self.assertEqual(self.s.feed("AIZ5_HB 31 dll")[0], {"type": "heartbeat", "seq": 31, "mode": "dll"})
        self.assertEqual(self.s.feed("AIZ3_HB 1 340 -")[0]["type"], "aiz3_heartbeat")

    def test_mission_actor_events(self):
        ev = {"seq": 3, "t": 50, "type": "play", "data": {"group": "P3", "play": "dig_in", "stage": "in_cover"}}
        o = self.s.feed(chunk_lines("AIZ5_EVT", 3, ev)[0])[0]
        self.assertIn("dig-in", o["actor"])
        ev = {"seq": 4, "t": 51, "type": "unit_fixed", "data": {"group": "P3"}}
        self.assertIn("unit check", self.s.feed(chunk_lines("AIZ5_EVT", 4, ev)[0])[0]["actor"])
        ev = {"seq": 5, "t": 52, "type": "killed", "data": {"name": "x"}}
        self.assertNotIn("actor", self.s.feed(chunk_lines("AIZ5_EVT", 5, ev)[0])[0])


# =================================================================== control report
class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TestControlPlane(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.cfg = cconfig.load(Path("/nonexistent/zeus21.json"))
        # the live probes look at this whole Python process, where other test files import V020 modules; the real
        # probes are exercised in TestAT9Runtime (separate process) and in test_probes_report_legacy below
        self.p = ControlPlane(self.cfg, None, clock=self.clock,
                              probes={"threads": list, "modules": list, "bridges": lambda: 0})
        self.p.set_conflicts([], True)

    def feed_ok(self):
        self.p.observe({"type": "mission", "name": "AI_ZEUS_TEST_ALTIS_V021", "world": "Altis"})
        self.p.observe({"type": "heartbeat", "seq": 1, "mode": "dll"})
        self.p.observe({"type": "census", "data": census(1, [G1, G2])})
        self.p.observe({"type": "census", "data": census(2, [G1, G2])})
        self.p.observe({"type": "status", "data": good_status()})

    def states(self):
        return {r["name"]: r["state"] for r in self.p.rows()}

    def test_nothing_known_is_never_isolated(self):
        v, why = self.p.verdict()
        self.assertTrue(v.startswith("UNKNOWN"), v)
        self.assertEqual(self.states()["switch digIn"], UNKNOWN)
        self.assertEqual(self.states()["switch unitCheck"], UNKNOWN)

    def test_all_evidence_good_is_isolated(self):
        self.feed_ok()
        v, why = self.p.verdict()
        self.assertTrue(v.startswith("ISOLATED"), (v, why))
        self.assertIn("UNOBSERVABLE", self.p.render())

    def test_switch_on_is_not_isolated_and_alarms(self):
        self.feed_ok()
        self.p.take_alarms()
        st = good_status(seq=2)
        st["switches"]["digIn"] = True
        self.p.observe({"type": "status", "data": st})
        self.assertEqual(self.states()["switch digIn"], BAD)
        self.assertEqual(self.p.verdict()[0], "NOT ISOLATED")
        self.assertTrue(any("switch digIn" in a for a in self.p.take_alarms()))

    def test_missing_variable_is_unknown_not_off(self):
        self.feed_ok()
        st = good_status(seq=2)
        st["switches"]["unitCheck"] = "missing"
        self.p.observe({"type": "status", "data": st})
        self.assertEqual(self.states()["switch unitCheck"], UNKNOWN)
        self.assertTrue(self.p.verdict()[0].startswith("UNKNOWN"))

    def test_stale_report_becomes_unknown(self):
        self.feed_ok()
        self.clock.t += 21
        self.assertEqual(self.states()["switch digIn"], UNKNOWN)
        self.assertTrue(self.p.verdict()[0].startswith("UNKNOWN"))

    def test_wrong_mission(self):
        self.feed_ok()
        self.p.observe({"type": "mission", "name": "AI_ZEUS_TEST_ALTIS_V020", "world": "Altis"})
        self.assertEqual(self.states()["mission"], BAD)
        self.assertTrue(any("NOT the prototype mission" in a for a in self.p.take_alarms()))

    def test_play_groups_in_use_is_flagged(self):
        self.feed_ok()
        st = good_status(seq=2)
        st["lists"]["playGroups"] = 1
        self.p.observe({"type": "status", "data": st})
        self.assertEqual(self.states()["loop list playGroups"], BAD)

    def test_foreign_command_and_actor(self):
        self.feed_ok()
        self.p.observe({"type": "foreign_command", "what": "AIZ5_BEGIN 4", "detail": "batch marker"})
        self.assertEqual(self.states()["command traffic not sent by us"], BAD)
        self.p.observe({"type": "event", "event": "play", "actor": "dig-in loop (AIZ13_fnc_digInTick)", "data": {}})
        self.assertEqual(self.states()["mission systems that acted"], BAD)

    def test_other_controller_and_lost_lock(self):
        self.feed_ok()
        self.p.set_conflicts([{"text": "Agent_V020 is running (pid 5)", "source": "x", "pid": 5}], False)
        self.assertEqual(self.states()["other controllers"], BAD)
        self.assertEqual(self.states()["controller lock"], BAD)
        self.assertTrue(any("ANOTHER CONTROLLER" in a for a in self.p.take_alarms()))

    def test_epoch_change_alarms_and_resets_census(self):
        self.feed_ok()
        self.p.take_alarms()
        self.p.observe({"type": "epoch_line", "epoch": "E2-9", "time": 1})
        self.assertTrue(any("MISSION RESTARTED" in a for a in self.p.take_alarms()))
        self.assertEqual(self.states()["unattributed units/groups/vehicles"], UNKNOWN)
        self.assertEqual(self.p.epochs, ["E1-1", "E2-9"])

    def test_census_finds_unattributed_changes(self):
        self.feed_ok()
        g1b = dict(G1, units=["2:10", "2:11", "2:12", "2:99"])           # one unit replaced
        g3 = {"id": "2:3", "side": "GUER", "key": "", "alive": 3, "wps": 1, "pos": [0, 0], "play": "", "units": ["2:30"]}
        self.p.observe({"type": "census", "data": census(3, [g1b, G2, g3], vehicles=[["1:5", "O_MRAP_02_F"]])})
        kinds = {d["kind"] for d in self.p.unattributed}
        self.assertEqual(kinds, {"units_added", "group_appeared", "vehicle_appeared"})
        self.assertEqual(self.states()["unattributed units/groups/vehicles"], BAD)

    def test_probes_report_legacy(self):
        p = ControlPlane(self.cfg, None, clock=self.clock,
                         probes={"threads": lambda: ["Commander"], "modules": lambda: ["zeus12.commander"], "bridges": lambda: 1})
        st = {r["name"]: r["state"] for r in p.rows()}
        self.assertEqual((st["legacy deciders running"], st["legacy modules loaded"], st["senders (V020 Bridge objects)"]),
                         (BAD, BAD, BAD))
        self.assertEqual(p.verdict()[0], "NOT ISOLATED")

    def test_real_bridge_object_is_counted(self):
        import threading as th
        from zeus5 import runtime as rt
        from gm.world.control import bridge_instances
        before = bridge_instances()
        b = object.__new__(rt.Bridge)            # never run __init__: it would write to the shared bridge folder
        self.assertEqual(bridge_instances(), before + 1)
        del b
        self.assertFalse(any(type(t).__name__ == "Commander" for t in th.enumerate()))

    def test_own_script_error_is_not_isolated(self):
        self.feed_ok()
        self.p.take_alarms()
        self.p.observe({"type": "script_error", "text": "Error in expression <rDefault [\"level\", \"none\"]) != \"none\" } count _towns"})
        self.p.observe({"type": "script_error", "text": "File C:\\Users\\m\\mpmissions\\AI_ZEUS_TEST_ALTIS_V021.Altis\\aizeus20p.sqf..., line 60"})
        self.assertEqual(self.states()["prototype mission script errors"], BAD)
        self.assertEqual(self.p.verdict()[0], "NOT ISOLATED")
        self.assertTrue(any("SCRIPT ERROR" in a and "count _towns" in a for a in self.p.take_alarms()))
        self.p.observe({"type": "epoch_line", "epoch": "E2-2", "time": 1})        # a fixed mission, restarted
        self.assertEqual(self.states()["prototype mission script errors"], "OK")

    def test_v020_script_errors_are_info_only(self):
        self.feed_ok()
        self.p.observe({"type": "script_error", "text": "Error in expression <_x setPos>"})
        self.p.observe({"type": "script_error", "text": "File C:\\m\\aizeus15.sqf..., line 366"})
        self.assertEqual(self.states()["prototype mission script errors"], "OK")
        self.assertTrue(self.p.verdict()[0].startswith("ISOLATED"))

    def test_never_received_says_no_report_yet(self):
        rows = {r["name"]: r for r in self.p.rows()}
        self.assertEqual(rows["switch digIn"]["actual"], "no report yet")

    def test_deaths_are_not_unattributed(self):
        d = diff_census(census(1, [G1, G2]), census(2, [dict(G1, units=["2:10"], alive=1)]))
        self.assertEqual({x["kind"] for x in d}, {"units_gone", "group_gone"})

    def test_census_texts_carry_callsign(self):
        g = dict(G1, id="2:9", name="E3")
        d = diff_census(census(1, []), census(2, [g]))
        self.assertIn("'E3'", d[0]["text"])

    def test_waypoint_change_is_unattributed(self):
        d = diff_census(census(1, [G1]), census(2, [dict(G1, wps=3)]))
        self.assertEqual(d[0]["kind"], "orders_changed")


# =================================================================== replay of a log file
class TestReplay(unittest.TestCase):
    def test_replay_prints_report(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rpt = td / "x.rpt"
            lines = ["AIZ12_MISSION AI_ZEUS_TEST_ALTIS_V020 Altis"] + chunk_lines("AIZP_STATUS", 1, good_status())
            rpt.write_text("".join(f' 1:02:03 "{ln.replace(chr(34), chr(34) * 2)}"\n' for ln in lines), encoding="utf-8")
            cfgp = td / "c.json"
            cfgp.write_text(json.dumps({"paths": {"journal_dir": str(td / "j"), "lock_path": str(td / "l"),
                                                  "agents_root": str(td)}}))
            p = subprocess.run([sys.executable, str(ROOT / "start_zeus.py"), "--config", str(cfgp), "--replay", str(rpt)],
                               capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("NOT the prototype mission", p.stdout)
            self.assertIn("CONTROL REPORT", p.stdout)
            self.assertFalse((td / "l").exists(), "replay takes no lock")


# =================================================================== mission files
class TestMissionP0(unittest.TestCase):
    WORLD_CHANGING = ("createUnit", "createVehicle", "createGroup", "deleteVehicle", "deleteGroup", "setPos", "doMove",
                      "addWaypoint", "remoteExec", "hint", "sideChat", "globalChat", "systemChat", "titleText", "setDamage",
                      "moveIn", "joinSilent", "setBehaviour", "setCombatMode", "enableAI", "disableAI", "execVM", "spawn")

    def setUp(self):
        self.md = _mission_dir()
        if self.md is None:
            self.skipTest("V021 mission folder not found (zeus21.json paths.mission_dir or sibling folder)")

    def read(self, f):
        return (self.md / f).read_text(encoding="utf-8")

    @staticmethod
    def code_only(s: str) -> str:
        s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
        s = re.sub(r"//[^\n]*", "", s)
        return re.sub(r'"(?:[^"]|"")*"', '""', s)

    def test_loaded_last_and_dig_in_off_first(self):
        init = self.read("init.sqf")
        # V021 WP1: aizeus21_init.sqf is loaded last, after V020P's control plane
        self.assertTrue(init.rstrip().endswith('[] execVM "aizeus21_init.sqf";'))
        self.assertLess(init.index('execVM "aizeus20p_init.sqf"'), init.index('execVM "aizeus21_init.sqf"'))
        self.assertLess(init.index("AIZ13_digIn = false;"), init.index('execVM "aizeus13_init.sqf"'))
        self.assertIn("AIZ12_legacyImport = false;", init)

    def test_switches_set_after_their_defaults(self):
        s = self.read("aizeus20p_init.sqf")
        wait = s.index("waitUntil")
        for sw in ("AIZ15_checkOn = false;", "AIZEUS_autoCleanup = false;", "AIZ13_digIn = false;"):
            self.assertGreater(s.index(sw), wait, sw)
        self.assertIn('!isNil "AIZ15_fnc_checkLoop"', s[wait:s.index(";", wait)])

    def test_reporter_is_read_only(self):
        code = self.code_only(self.read("aizeus20p.sqf"))
        for tok in self.WORLD_CHANGING:
            self.assertIsNone(re.search(rf"\b{tok}\b", code), f"aizeus20p.sqf uses {tok}")
        init = self.code_only(self.read("aizeus20p_init.sqf"))
        for tok in self.WORLD_CHANGING:
            if tok == "spawn":                       # only the loop and the prototype's own report functions
                for m in re.finditer(r"\]\s*spawn\s*(\S+)", init):
                    self.assertIn(m.group(1).rstrip(";"), ("{", "AIZP_fnc_status", "AIZP_fnc_census", "AIZP_fnc_situation"),
                                  m.group(0))
                continue
            self.assertIsNone(re.search(rf"\b{tok}\b", init), f"aizeus20p_init.sqf uses {tok}")

    def test_no_conditional_count_on_hashmaps(self):
        """In-game bug 2026-11-14: `{..} count _towns` on a HashMap is a script error. Walk HashMaps with forEach."""
        code = self.code_only(self.read("aizeus20p.sqf"))
        self.assertNotRegex(code, r"\}\s*count\s+_towns")
        self.assertNotRegex(code, r"\}\s*count\s+_(ob|lg)\b")

    def test_reports_survive_a_script_error(self):
        init = self.code_only(self.read("aizeus20p_init.sqf"))
        self.assertNotRegex(init, r"\bcall\s+AIZP_fnc_(status|census)")   # a called error would end the loop
        self.assertRegex(init, r"\[\]\s*spawn\s+AIZP_fnc_status")

    def test_reports_every_switch_and_list(self):
        s = self.read("aizeus20p.sqf")
        for key in ('["name", groupId _g]', '"digIn"', '"unitCheck"', '"autoCleanup"', '"legacyImport"', '"playGroups"', '"puppets"',
                    '"townsWithLife"', '"aiz3Busy"', '"epoch"', "AIZP_STATUS", "AIZP_CENSUS", "AIZP_EPOCH", "AIZP_SITUATION",
                    '"knows"', '"seen"', '"upright"', '"air"', '"vkind"'):
            self.assertIn(key, s)
        self.assertIn('"missing"', s)          # an unreadable value is reported as missing, never as off

    def test_brackets_balanced(self):
        for f in ("aizeus20p.sqf", "aizeus20p_init.sqf", "init.sqf"):
            code = self.code_only(self.read(f))
            for a, b in ("()", "[]", "{}"):
                self.assertEqual(code.count(a), code.count(b), f"{f} {a}{b}")

    def test_other_files_identical_to_v020(self):
        v020 = self.md.parent / "AI_ZEUS_TEST_ALTIS_V020.Altis"
        if not v020.is_dir():
            self.skipTest("V020 mission not next to the prototype mission")
        import hashlib
        changed = []
        # mission.sqm is not compared: the owner placed the scenario (E1-E4, Hunter, quad, motor_pool) on 2026-11-15
        for f in sorted(v020.glob("*.sqf")):
            if f.name == "init.sqf":
                continue
            mine = self.md / f.name
            if not mine.exists() or hashlib.md5(mine.read_bytes()).digest() != hashlib.md5(f.read_bytes()).digest():
                changed.append(f.name)
        self.assertEqual(changed, [], "only init.sqf may differ from V020 among the scripts (plus the new aizeus20p files)")


if __name__ == "__main__":
    unittest.main()
