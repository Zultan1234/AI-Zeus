"""AI Zeus Curator prototype (V020P).

Stage P0, "copy and isolate": the prototype watches the mission and proves what is running. It sends NOTHING to the
game and calls no model. See P0_NOTES.md in the agent folder.

Boundaries enforced by tests (tests/test_curator_p0.py, AT-9):
  * no legacy decider is imported or constructed (Director, ChatAgent, OperationController, Commander, twists,
    TownLife, officers, quick path, verifier, vision);
  * no V020 store is opened (zeus_v020.db, world_v020.db, ops_v020.db or any other .db);
  * no sender exists: V020's Bridge is never constructed, because its constructor already writes to the shared
    delivery folder (it deletes waiting command files and rewrites inbox.sqf);
  * nothing reads an API key.
"""
VERSION = "V020P"
STAGE = "P3b"
