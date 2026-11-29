# Note for AI assistants (Claude, etc.) helping with this package

Read `docs/PROJECT_HISTORY.md` first: it explains every version, the architecture and the known problems.
The latest working set is **`agent/`** + **`mission/AI_ZEUS_TEST_ALTIS_V030.Altis`** +
**`voice_agent/`**. The agent is layered (`zeus_v030.py` → V029 → … → V022 → `zeus_v020.py`); new
code for a new version goes in a new `zeus<NN>/` package and a new `aizeus<NN>.sqf`, loaded last from `init.sqf`.

## IMPORTANT: users who do NOT use RHS

The latest mission is built for RHS (`mission.sqm` places RHS units and vehicles at HQ). A user who doesn't have
the RHS mods (RHSAFRF, RHSUSAF, RHSGREF, RHSSAF) **needs you to generate a no-RHS version of the latest agent and
mission** before they can play. Do it like this:

1. **Make new folders; never edit the originals.** The convention is one agent folder and one matching mission
   folder per version:
   - `agent/` → copy to `agent_norhs/` (rename `zeus_v030.py`, `start_v030.bat` and the db
     names in `config.json` only if you need both to coexist);
   - `AI_ZEUS_TEST_ALTIS_V030.Altis` → copy to `AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis`.
2. **Mission:** only `mission.sqm` differs between an RHS and a no-RHS mission; every `aizeus*.sqf` is the same.
   - Older no-RHS missions exist up to `AI_ZEUS_TEST_ALTIS_NORHS_V020.Altis`. Its `mission.sqm` has 0 RHS classes,
     but the V030 `mission.sqm` was changed after V020 (the files differ), so don't just copy the old one blindly.
   - Best: take the V030 `mission.sqm` and replace every `rhs*` class (units, vehicles, crates; check `type=` and
     `addons[]`) with a vanilla equivalent (BLUFOR NATO `B_*`, OPFOR CSAT `O_*`, INDFOR AAF `I_*`, vanilla vehicles).
     Remove the RHS entries from `addons[]` and `AddonsMetaData`, or Arma will refuse to load the mission. Keep
     player slots, markers, the HQ position and object names unchanged. If the `.sqm` is binarized, ask the user to
     open and re-save it unbinarized in the Eden editor first.
   - Check: `grep -ci rhs mission.sqm` must give 0.
   - Don't copy the runtime files `aizeus5/c_*.sqf` or `inbox.sqf`.
3. **Agent:** the agent detects loaded mods. RHS factions and classes are used only when RHS is present
   (`zeus14/factions.py`, `zeus18/controller.py` `prefer_rhs`). In the copy's `config.json`:
   - set `operations.prefer_rhs` to `false`;
   - point `mission_dir` at the new no-RHS mission folder.
   Search the copy for hard-coded RHS class names (`grep -rn "rhs" --include=*.py --include=*.json`) and give each
   use a vanilla fallback. Look especially at prompts and examples that name RHS kits or vehicles, and at
   `zeus14/factions.py`. Tests that mention RHS (`tests/test_v015.py`, `tests/test_v025.py`) may need a vanilla case.
4. **Test** with `python -m unittest discover -s tests -p "test_v0[23]*.py"`, then a short solo session in Arma
   without RHS loaded. The console line `faction: east now uses ...` should name a vanilla faction.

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
