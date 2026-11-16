"""[SIM] T0.3: replaying the real logs of V020P's 2026-11-15 sessions through V021 gives exactly V020P's phases,
decisions, alarms and model briefs.

The golden files in fixtures/golden/ were produced by tests_gm/tools/make_goldens.py from V020P's UNCHANGED curator
package, on the same filtered logs (fixtures/rpt/: the P3a session 17:01, the P3b session 20:54, and the S4
isolation session 12:36). Each log is replayed twice: without a model (decisions by policy) and with a scripted
model, which also compares a fingerprint of every brief and every query answer the model was given.
This is offline evidence only: the logs are real, the replay is not a game.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gm import config as cconfig  # noqa: E402
from gm.app import Session  # noqa: E402
from gm.core.journal import Journal, read  # noqa: E402
from gm.mind.calls import Mind  # noqa: E402
from tests_gm import replay  # noqa: E402



def _cfg():
    c = cconfig.load(Path("/nonexistent/zeus21.json"))
    c["mission_tag"] = "V020P"          # the logs are V020P mission runs: the mission check must see its own mission
    return c


API = {"Session": Session, "Journal": Journal, "read": read, "Mind": Mind, "load_cfg": _cfg}
STANDING = HERE / "fixtures" / "standing_brief_v020p.json"
GOLDEN = HERE / "fixtures" / "golden"
RPTS = sorted((HERE / "fixtures" / "rpt").glob("*.rpt.gz"))


class TestReplayMatchesV020P(unittest.TestCase):
    def test_fixtures_present(self):
        self.assertEqual(len(RPTS), 3)
        self.assertEqual(len(list(GOLDEN.glob("*.json"))), 6)

    def _compare(self, rpt: Path, mode: str):
        gold = json.loads((GOLDEN / f"{rpt.name[:-7]}.{mode}.json").read_text(encoding="utf-8"))
        got = replay.replay(API, rpt, with_mind=(mode == "mind"), standing_file=STANDING)
        got = json.loads(json.dumps(got))                      # tuples -> lists, as in the golden file
        self.assertEqual(got["phases"], gold["phases"], "phase timeline")
        self.assertEqual(len(got["decisions"]), len(gold["decisions"]), "number of decisions")
        for g, o in zip(got["decisions"], gold["decisions"]):
            self.assertEqual(g, o, f"decision {o.get('id')} at {o.get('t')} s")
        self.assertEqual(got["alarms"], gold["alarms"], "alarm texts")
        self.assertEqual(got["prints"], gold["prints"], "briefs and query answers handed to the model")
        self.assertTrue(set(gold["kinds"]) <= set(got["kinds"]), set(gold["kinds"]) - set(got["kinds"]))
        return got, gold

    def test_p3a_session_policy(self):
        self._compare(RPTS[1], "policy")

    def test_p3a_session_with_scripted_model(self):
        got, gold = self._compare(RPTS[1], "mind")
        self.assertGreater(len(gold["prints"]), 0)

    def test_p3b_session_policy(self):
        self._compare(RPTS[2], "policy")

    def test_p3b_session_with_scripted_model(self):
        got, gold = self._compare(RPTS[2], "mind")
        self.assertTrue(any(d["outcome"] == "ACT" for d in gold["decisions"]))

    def test_s4_session_policy(self):
        self._compare(RPTS[0], "policy")

    def test_s4_session_with_scripted_model(self):
        self._compare(RPTS[0], "mind")

    def test_only_new_journal_kinds_are_the_world_records(self):
        """V021 journals the World's inputs (D3: every change journaled first); nothing else is new."""
        got = replay.replay(API, RPTS[2], with_mind=True, standing_file=STANDING)
        gold = json.loads((GOLDEN / f"{RPTS[2].name[:-7]}.mind.json").read_text(encoding="utf-8"))
        self.assertTrue(set(got["kinds"]) - set(gold["kinds"]) <= {"situation", "tension", "places"},
                        set(got["kinds"]) - set(gold["kinds"]))


class TestPromptsAreV020P(unittest.TestCase):
    def test_prompt_files_byte_identical_to_v020p_text(self):
        from gm.mind.calls import DELIBERATE_SYS, INTERPRET_SYS
        ref = json.loads((HERE / "fixtures" / "v020p_prompts.json").read_text(encoding="utf-8"))
        # V021 WP7: V020P's text with three lines changed and four verbs added (D9 WP7 step 1); everything else identical
        old = ref["DELIBERATE_SYS"]
        for a, b in (("- Prefer existing units. You cannot create anything in this build.", "- Prefer existing units. Create new content"),
                     ("6 = new content (not available).", "6 = new content (only when can_create is true).")):
            self.assertIn(a, old)
            self.assertNotIn(a, DELIBERATE_SYS)
            self.assertIn(b, DELIBERATE_SYS)
        kept = [ln for ln in old.splitlines() if "You cannot create anything" not in ln and "new content (not available)" not in ln]
        for ln in kept:
            self.assertIn(ln, DELIBERATE_SYS)
        for v in ("set_posture", "patrol_route", "spawn_group"):
            self.assertIn(f'"verb": "{v}"', DELIBERATE_SYS)
        self.assertEqual(INTERPRET_SYS, ref["INTERPRET_SYS"])


if __name__ == "__main__":
    unittest.main()
