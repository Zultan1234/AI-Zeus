"""Intents (D1 §0, ST-6): a request to use a verb, with references and parameters. Only the Desk creates them.

The constructor needs a token that lives in this module; `make` is the only way to get one. The self-test, the
voice and the console ask for intents through `make`, which keeps every intent's origin in gm.desk.
"""
from __future__ import annotations

from dataclasses import dataclass, field

_TOKEN = object()
LANES = ("reflex", "reply", "admin", "deliberate", "prep", "selftest")


@dataclass
class Intent:
    verb: str
    purpose: str
    lane: str
    params: dict = field(default_factory=dict)
    decision: str = ""                 # the decision record that granted it
    by: str = "desk"
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if self._token is not _TOKEN:
            raise PermissionError("only gm.desk creates intents (use gm.desk.intents.make)")
        if self.lane not in LANES:
            raise ValueError(f"unknown lane {self.lane!r}")


def make(verb: str, purpose: str, lane: str, decision: str = "", by: str = "desk", **params) -> Intent:
    return Intent(verb=verb, purpose=purpose, lane=lane, params=params, decision=decision, by=by, _token=_TOKEN)
