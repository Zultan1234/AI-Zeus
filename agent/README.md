# AI Zeus V009b

An AI game master for Arma 3. V009 is V008 plus the notes from the V008 playtest (6/10: the enemy layout was
good, but locations and immersion were weak). It pairs with the mission **AI_ZEUS_TEST_ALTIS_V009b**.


## V009b: no more alt-tab (the @AIZeus mod)
The playtests showed it wasn't the console. Arma did not see the agent's new command files while the game had
focus ("mission did not read the command"). V009b adds a tiny Arma extension, **@AIZeus** (`aizeus_x64.dll`),
that reads the commands with normal Windows file access instead.
1. Arma 3 Launcher -> MODS -> More (...) -> Add local mod -> pick the **@AIZeus** folder (`Agents\@AIZeus`, next to the agent folders). Tick it.
2. BattlEye **off** (it blocks unsigned extensions). Keep `-filePatching`.
3. Host **AI_ZEUS_TEST_ALTIS_V009b**, then start **start_v009b.bat** (or the background version).
4. The console should say `bridge: @AIZeus extension`. If it says `bridge: mission files`, the mod isn't loaded.
   Everything still works the old way then (with the alt-tab problem).

Only the host needs the mod. Players joining mid-game don't, and they get the hold actions, sounds and everything
else as before. Commands go to `%LOCALAPPDATA%\AIZeus\bridge`. Until the mission says which way it reads, the agent
writes each command to both places; the mission only ever reads one of them, so nothing runs twice.

## How to run

1. Put your key(s) in **start_v009b.bat** (only `DEEPSEEK_API_KEY` is required).
2. Start Arma 3 (with **-filePatching**) and host **AI_ZEUS_TEST_ALTIS_V009b** on Altis.
3. Double-click **start_v009b.bat**, wait for `mission connected`, then type orders in the console.
   Console orders are **god mode**: carried out literally, never blocked by the pacing limits.

**Background mode (nothing to keep in front, no alt-tab):** double-click **start_v009b_background.bat** instead.
The AI runs with no window and keeps answering chat while you play. Open **zeus_console.bat** to type orders:
it opens a live log window, and what you type is passed on through `orders_inbox.txt`. It's a separate program,
so clicking it or leaving it can never freeze the AI. **stop_v009b.bat** shuts it down. If it ever doesn't start,
see `logs\crash.log`. Only one AI Zeus should run at a time; it warns if it finds another.

`run_tests.bat` runs the offline tests (123). New console commands: `/wishlist` (what the AI couldn't do)
and `/ambience` (what the ambience officer placed).

## What changed from V008 (playtest notes)

| Note | V009 |
|---|---|
| "Commander base" in the middle of a field | **Buildings first.** `find_building` (military, barracks, tower, house, church, mosque, industrial, office), `garrison_building` puts a group *inside* one building. Bases and checkpoints are refused in open fields (checked by code). The mission designer has a `stronghold` element |
| Immersion, decorations | **Ambience officer.** The Director says *what* ("occupied town, level 2"). The officer surveys the real area and picks *where*. Code builds templates: FOB, command post, checkpoint, barricade, burning tyres, burning wreck, campfire, camp, market, trash, supply dump, sandbag nest, medical point. It also adds guard/sit/briefing animations and radio chatter |
| Don't overdo it | Limits per level (1-3), at most 4 calls per 30 min, a 10-minute cooldown per area, a cap of 160 objects, one item per anchor, no repeats nearby. Without a model answer it falls back to a small default |
| Mosque sounds, not everywhere and not all the time | `prayer_call` only on maps set as muslim in `map_culture` (Altis is christian: church bells instead). Played only near prayer times, once per time, only if a player is within 2.5 km. You supply the .ogg (see the mission's `sounds\README.txt`) |
| Hostages, intel, space-bar actions | `hostage_situation` puts the hostage in the room farthest from the players, with guards. **Hold space to free** them; they then join your group and get into vehicles with you (the V008 Maria problem). `place_intel` puts an item on a table: **hold space to take** it, which gives a hint, a map marker and an event. `hold_action` works on anything (search a body, use a radio, disarm) |
| Bigger default skill library | Built-in tools: `set_pylons`, `set_environment` (time/night/weather), `player_state` (heal, revive, respawn, stamina off/on, give/take Zeus), `arsenal_box`, `civilian_order` (get in/out, follow, join), `sound` (music, chatter, alarm), `ambient_anim` |
| Skill builder refused pylons/curator/clock (BUILTIN_EXISTS) | It now matches on the skill **name** only and points to the right new tool. Coder told never to use send_message. It gets 2 attempts instead of 3 |
| Replace tasks that take too many resources | Each order is charged what its Director and skill-builder calls cost. Over **$0.02**: "OVER BUDGET - do the nearest cheap equivalent". Over **$0.045**: the order is closed honestly, HQ is told, and it goes to `wishlist.json`. Only **one** failed create_skill per order. Running operations are not charged |
| Optimise: same cost, more useful output | **Thinking only for new orders and escalations.** Quiet follow-ups use `director_fast` (no thinking) and 2 rounds. A follow-up is **skipped** when nothing changed (orders, tasks, events, objectives, players), with a re-check every 3 min. Fixed: a duplicate `gm_say` |

## Settings (config.json)

New in V009:

- `map_culture`: world name, then muslim, christian or none.
- `ambience`: limits.
- `order_cost_soft_usd` (0.02) and `order_cost_hard_usd` (0.045).
- `skill_fail_limit` (1).
- `idle_recheck_s` (180).
- `followup_rounds` (2).
- New `models` roles: `director_fast` and `ambience`.
- New `features`: `ambience`, `buildings`, `cost_rules`, `skip_idle`, `thinking_on_demand`. Each can be switched off.

## Files

- `zeus_v009b.py`: agents, tools and app.
- `zeus9\`:
  - `tools9.py`: buildings, hostages, intel, hold actions, compositions, default library.
  - `ambience.py`: the officer and the culture-sound timing.
  - `budget.py`: order cost, wishlist, idle fingerprint.
  - `voices.py`: prompts.
- `zeus8\`, `zeus6\`, `zeus5\`: registry, router, task board, verifier, governor, designer, runtime.
- Mission:
  - `aizeus9.sqf` and `aizeus9_init.sqf`.
  - `sounds\README.txt`.
  - `aizeus8.sqf`: `delete_object` also removes composition parts.
