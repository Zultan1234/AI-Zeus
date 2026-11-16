"""[SIM] T0.4: every journal record of a simulated session validates against its schema in gm/schemas/journal/.

The simulated session (tests_gm/sim_session.py) replays the three real logs with a scripted model, adds the lines
and console commands the logs lacked, a failing model, the model check, a short live run and a refused start.
V020P's two real journals of 2026-11-15 must validate too: the schemas describe what V020P really wrote.
"""
from __future__ import annotations

import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from gm.core import schema  # noqa: E402
from gm.core.journal import Journal, read  # noqa: E402
from gm.world.state import EMIT, TRANSITIONAL  # noqa: E402
from tests_gm import sim_session  # noqa: E402

SCHEMAS = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "gm" / "schemas" / "journal").glob("*.json")}
_RECS = None


def recs():
    global _RECS
    if _RECS is None:
        _RECS = sim_session.records()
    return _RECS


class TestJournalSchemas(unittest.TestCase):
    def test_every_record_of_a_simulated_session_validates(self):
        bad = []
        for r in recs():
            sch = SCHEMAS.get(r["kind"])
            if sch is None:
                bad.append(f"no schema for kind {r['kind']}")
                continue
            for e in schema.errors(r, sch):
                bad.append(f"{r['kind']} #{r.get('seq')}: {e}")
        self.assertEqual(sorted(set(bad))[:20], [])

    def test_the_simulated_session_writes_every_kind_that_has_a_schema(self):
        self.assertEqual(set(SCHEMAS), {r["kind"] for r in recs()})

    def test_v020p_real_journals_validate(self):
        bad = []
        for f in sorted((HERE / "fixtures" / "journal").glob("*.jsonl.gz")):
            for ln in gzip.decompress(f.read_bytes()).decode("utf-8").splitlines():
                if not ln.strip():
                    continue
                r = json.loads(ln)
                for e in schema.errors(r, SCHEMAS.get(r["kind"], {"const": "no schema"})):
                    bad.append(f"{f.name} {r['kind']}: {e}")
        self.assertEqual(bad[:20], [])

    def test_every_schema_kind_is_in_the_emit_map(self):
        allowed = set().union(*EMIT.values(), *TRANSITIONAL.values())
        self.assertEqual(set(SCHEMAS) - allowed, set())

    def test_schemas_refuse_unknown_fields(self):
        for kind, sch in SCHEMAS.items():
            self.assertIs(sch.get("additionalProperties"), False, kind)
            self.assertTrue({"seq", "t", "kind"} <= set(sch["required"]), kind)

    def test_a_wrong_record_is_caught(self):
        r = {"seq": 1, "t": 1.0, "kind": "decision", "id": "D1"}
        self.assertTrue(schema.errors(r, SCHEMAS["decision"]))
        good = [x for x in recs() if x["kind"] == "decision"][0]
        self.assertEqual(schema.errors(good, SCHEMAS["decision"]), [])
        self.assertTrue(schema.errors(dict(good, surprise=1), SCHEMAS["decision"]))
        self.assertTrue(schema.errors(dict(good, outcome="MAYBE"), SCHEMAS["decision"]))

    def test_durable_write_is_on_disk_before_return(self):
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td), "C1-dur000")
            j.write("decision", id="D1")
            self.assertEqual(read(j.path)[-1]["id"], "D1")       # read while still open
            j.close()


class TestSchemaValidator(unittest.TestCase):
    def test_subset(self):
        s = {"type": "object", "required": ["a"], "additionalProperties": False,
             "properties": {"a": {"type": "integer", "minimum": 1}, "b": {"enum": ["x", None]},
                            "c": {"type": "array", "maxItems": 1, "items": {"type": "string", "maxLength": 2}},
                            "d": {"oneOf": [{"type": "string"}, {"type": "integer"}]}, "e": {"$ref": "#/$defs/e"}},
             "$defs": {"e": {"const": 3}}}
        self.assertEqual(schema.errors({"a": 2, "b": None, "c": ["ok"], "d": 1, "e": 3}, s), [])
        for bad in ({}, {"a": 0}, {"a": True}, {"a": 1, "z": 1}, {"a": 1, "b": "y"}, {"a": 1, "c": ["a", "b"]},
                    {"a": 1, "c": ["abc"]}, {"a": 1, "d": 1.5}, {"a": 1, "e": 4}):
            self.assertTrue(schema.errors(bad, s), bad)

    def test_unsupported_keyword_is_an_error_not_a_pass(self):
        with self.assertRaises(schema.SchemaError):
            schema.errors(1, {"pattern": "x"})


if __name__ == "__main__":
    unittest.main()
