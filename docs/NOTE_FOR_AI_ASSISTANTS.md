# Note for AI assistants (Claude, etc.) helping with this package

Read `docs/PROJECT_HISTORY.md` first: it explains every version, the architecture and the known problems.
Then `docs/DEVELOPER_NOTES.md` (code map, pitfalls) and `docs/DESIGN.md` (the rules every change should keep).
The latest working set is **`agent/`** + **`mission/AI_ZEUS_TEST_ALTIS_V030.Altis`** (RHS) or **`mission/AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis`** (vanilla) +
**`voice_agent/`**. The agent is layered (`zeus_v030.py` → V029 → … → V022 → `zeus_v020.py`); new
code for a new version goes in a new `zeus<NN>/` package and a new `aizeus<NN>.sqf`, loaded last from `init.sqf`.

## Users who do NOT use RHS

A vanilla mission ships with the repo: **`mission/AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis`** (no mods needed). Point
`mission_dir` in `agent/config.json` at it; the agent detects that RHS is missing and uses vanilla factions
(`zeus14/factions.py`; `operations.prefer_rhs` can also be set to `false`).

If someone needs a no-RHS (or no-mod) version of a **newer** mission:
1. Make new folders; never edit the originals.
2. Only `mission.sqm` differs between the RHS and no-RHS missions; every `aizeus*.sqf` is the same.
3. In `mission.sqm` (it must be unbinarized text; Arma accepts text), replace every `rhs*` class in `type=` with a
   vanilla one, and remove the mod entries from `addons[]`, `AddonsMetaData` (renumber the items) and `dlcs[]`.
   Keep player slots, markers, the HQ position and object names. Check: `grep -ci rhs mission.sqm` gives 0.
4. Don't copy the runtime files `aizeus5/c_*.sqf` or `inbox.sqf`.
5. Test with a short solo session without the mods loaded: the player must spawn at HQ, not at the map corner.

## Rules the owner always wanted followed
- **API keys** live only in `keys.local.bat` in the repository root (git-ignored; template `keys.example.bat`).
  Never print them, copy them into other files or logs, or put them on GitHub.
- Use light DeepSeek models (`deepseek-flash`); thinking only for the director.
- When the user says "just analyse" or "don't build yet", don't change code: write notes.
- Never edit an old version in place; make a new version folder.
- Low clutter, everything verified as existing in the game, nothing duplicated, no exact markers for targets, and
  don't tune the code for one test operation.

## Known problems in V030 (good first fixes)
From the final playtest (see the history document, section 11):
1. Old stories leak back through the chat brain's memory.
2. The live model can place markers and exact bearings that spoil the hunt.
3. The plan sometimes lacks the story's key person, so the brain invents one.
4. The enemy is too easy (AI accuracy 0.18).
5. The QRF can come from the players' side, and a truck can get stuck.
6. The IED is not announced by code.
7. Dashboard orders sometimes arrive empty.
