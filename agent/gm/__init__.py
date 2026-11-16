"""AI Zeus V021 - the game-master agent (package `gm`).

Work packages WP0-WP8: the V020P Curator prototype moved into the layout of V021 D1 §9.1 (WP0), then the link to
the gate and read-only queries (WP1), the mission gate (WP2), the automatic in-game self-test and acting levels (WP3),
units and orders (WP4), HQ and Zeus speech (WP5), mod packs and voice adapter slots (WP6), the live Desk (WP7), and
creation and population (WP8). Zeus acts only at the level its self-test has licensed in the current mission run:
L1 link, L2 speak and direct existing groups, L3 create and populate. Operations (WP9-WP11) are not built yet.

Boundaries enforced by tests_gm/test_structure.py (ST-1 ... ST-11):
  * only gm.legacy_api imports V020 code; no legacy decider or store is imported or constructed;
  * only gm.mind.client uses the network;
  * no V020 store is opened; V020's Bridge is never constructed;
  * the API key is read from the environment only, and is never journaled or printed.
"""
VERSION = "V021.0"
STAGE = "WP8"
