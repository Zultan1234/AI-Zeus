"""Write gm/schemas/journal/<kind>.json for every journal kind WP0 writes (D9 WP0 step 4).

V020P never wrote its record shapes down, so they are taken from what the code really writes: the simulated session
of tests_gm/sim_session.py plus V020P's two real journals of 2026-11-15. Each schema lists the record's top-level
fields with their JSON types, marks the fields every record has as required, and refuses any other field
(additionalProperties false). Nested objects are typed but not opened (WP0 keeps V020P's record shapes; the typed
records of D3 §6.2 replace them kind by kind in later packages, each with its own hand-written schema).

usage:  python tests_gm/tools/make_journal_schemas.py        (from the agent folder; run once, then review the files)
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

TYPES = {dict: "object", list: "array", str: "string", bool: "boolean", type(None): "null", int: "integer", float: "number"}
ENVELOPE = {"seq": "integer", "t": "number", "kind": "string"}
PHASES = ["staging", "movement", "contact", "recovery", "unknown"]
ENUMS = {("decision", "outcome"): ["HOLD", "ACT", "SPEAK"], ("assessment", "phase"): PHASES,
         ("decision", "phase"): PHASES, ("decision_pending", "phase"): PHASES,
         ("host_marker", "marker"): ["fun", "funend", "boring", "good", "bad"],
         ("chat", "channel"): ["global", "side", "command", "group", "vehicle", "direct", "unknown"],
         ("model_call", "call"): ["deliberate", "interpret"], ("model_unavailable", "call"): ["deliberate", "interpret"]}
NULLABLE = {("host_marker", "phase")}        # a marker typed before the first situation report has no phase


def jtype(v) -> str:
    return TYPES[type(v)]


def real_v020p_records() -> list:
    out = []
    for f in sorted((HERE / "fixtures" / "journal").glob("*.jsonl.gz")):
        for ln in gzip.decompress(f.read_bytes()).decode("utf-8").splitlines():
            if ln.strip():
                out.append(json.loads(ln))
    return out


def infer(records: list) -> dict:
    kinds: dict = {}
    for r in records:
        k = kinds.setdefault(r["kind"], {"n": 0, "fields": {}})
        k["n"] += 1
        for f, v in r.items():
            k["fields"].setdefault(f, {"types": set(), "n": 0})
            k["fields"][f]["types"].add(jtype(v))
            k["fields"][f]["n"] += 1
    out = {}
    for kind, k in sorted(kinds.items()):
        props, req = {}, []
        for f, info in sorted(k["fields"].items()):
            ts = sorted(info["types"])
            if "integer" in ts and "number" in ts:
                ts.remove("integer")
            if (kind, f) in NULLABLE and "null" not in ts:
                ts.append("null")
            if f in ENVELOPE:
                ts = ["number"] if f == "t" else [ENVELOPE[f]]
            props[f] = {"type": ts[0] if len(ts) == 1 else ts}
            if f == "kind":
                props[f] = {"const": kind}
            if (kind, f) in ENUMS:
                props[f]["enum"] = ENUMS[(kind, f)] + ([None] if "null" in ts else [])
            if info["n"] == k["n"]:
                req.append(f)
        out[kind] = {"$comment": f"WP0: V020P's '{kind}' record as written by the moved code (D3 §6.2 shape later)",
                     "type": "object", "required": req, "additionalProperties": False, "properties": props}
    return out


def main() -> int:
    from tests_gm import sim_session
    recs = sim_session.records() + real_v020p_records()
    schemas = infer(recs)
    d = ROOT / "gm" / "schemas" / "journal"
    d.mkdir(parents=True, exist_ok=True)
    for kind, sch in schemas.items():
        (d / f"{kind}.json").write_text(json.dumps(sch, indent=1) + "\n", encoding="utf-8")
    print(f"{len(schemas)} kinds: {', '.join(schemas)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
