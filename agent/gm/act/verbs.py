"""Verb registry (D4 §4): one admission contract per verb in gm/catalog/verbs/<verb>.json, validated against
gm/schemas/verb.schema.json. A verb without a valid contract does not exist. A contract with "enabled": false is
known but never dispatched (its confirm items failed)."""
from __future__ import annotations

import json
from pathlib import Path

from gm.core import schema

HERE = Path(__file__).resolve().parent.parent
CATALOG = HERE / "catalog" / "verbs"
SCHEMA = HERE / "schemas" / "verb.schema.json"


class VerbError(Exception):
    pass


class VerbRegistry:
    def __init__(self, folder: Path | None = None):
        self.verbs: dict = {}
        self.load(folder or CATALOG)

    def load(self, folder: Path):
        sch = json.loads(SCHEMA.read_text(encoding="utf-8"))
        for f in sorted(Path(folder).glob("*.json")):
            c = json.loads(f.read_text(encoding="utf-8"))
            errs = schema.errors(c, sch)
            if errs:
                raise VerbError(f"{f.name}: {errs[0]}")
            if c["verb"] != f.stem:
                raise VerbError(f"{f.name}: verb name {c['verb']!r} differs from the file name")
            self.verbs[c["verb"]] = c

    def get(self, verb: str) -> dict:
        c = self.verbs.get(verb)
        if c is None:
            raise VerbError(f"no contract for verb {verb!r}")
        return c

    def enabled(self, verb: str) -> bool:
        c = self.verbs.get(verb)
        return bool(c and c["enabled"])

    def cards(self, level: int, lane: str = "deliberate") -> list:
        """The verbs a model may name at this level and lane, as one-line cards for the brief."""
        return [{"verb": c["verb"], "does": c["card"]["does"], "params": c["card"]["params"]}
                for c in self.verbs.values()
                if c["enabled"] and c["model_facing"] and c["level"] <= level and lane in c["lanes"]]
