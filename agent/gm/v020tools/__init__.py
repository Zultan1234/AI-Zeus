"""V020's own tools inside V021 (owner decision 2026-11-16: "give it access to all the tools that V020 had").

V020's tool code runs unchanged from the agent folder's frozen copy (zeus_v020.py, zeus5 ... zeus18); its run-time files
go to `v020_state/`, so neither V020's folder nor a frozen file of this agent is ever written.
Its game commands go out through V021's Outbound (one numbering, one writer). Its world state is fed from the same
.rpt lines V021 reads. An order is carried out by V020's own tool loop (run_llm with the Director's tools), the way an
`@zeus` order was in V020, and the result comes back as text for V021's voice and player memory.
"""
from gm.v020tools.adapter import V020Tools, LEGACY_LINE

__all__ = ["V020Tools", "LEGACY_LINE"]
