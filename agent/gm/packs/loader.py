"""Pack loader (D7): validates every gm/packs/<id>/pack.json against gm/schemas/pack.schema.json, and switches a pack
on when it is enabled in zeus21.json and every mod it requires is in the mission's AIZG_PACKS report."""
from __future__ import annotations

import json
from pathlib import Path

from gm.core import schema

HERE = Path(__file__).resolve().parent
SCHEMA = HERE.parent / "schemas" / "pack.schema.json"


class PackError(Exception):
    pass


class Packs:
    def __init__(self, enabled=("base", "rhs"), folder: Path | None = None):
        self.enabled = list(enabled)
        self.all: dict = {}
        self.active: list = []
        self.mods: list = []
        sch = json.loads(SCHEMA.read_text(encoding="utf-8"))
        for f in sorted((folder or HERE).glob("*/pack.json")):
            p = json.loads(f.read_text(encoding="utf-8"))
            errs = schema.errors(p, sch)
            if errs:
                raise PackError(f"{f.parent.name}: {errs[0]}")
            self.all[p["id"]] = p
        self.on_mods([])

    def on_mods(self, mods: list):
        """The mission's AIZG_PACKS list -> the active packs, highest priority first."""
        self.mods = [str(m) for m in mods or []]
        act = [p for i, p in self.all.items() if i in self.enabled and all(r in self.mods for r in p["requires"])]
        self.active = sorted(act, key=lambda p: -p["priority"])
        return [p["id"] for p in self.active]

    def class_for_words(self, words: str, side: str = "west") -> str | None:
        w = str(words or "").lower()
        for p in self.active:
            table = (p["vehicles"].get(side) or {})
            for k, cls in table.items():
                if k in w:
                    return cls
        return None

    def faction(self, side: str, wanted: str = "") -> str | None:
        """The faction to apply for a side: the wanted one if an active pack offers it, else none (vanilla presets)."""
        for p in self.active:
            names = p["factions"].get(side) or []
            if wanted and wanted in names:
                return wanted
        return None

    def notes(self) -> list:
        return [n for p in self.active for n in p.get("notes") or []]
