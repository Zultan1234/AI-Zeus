# AI Zeus V011

An AI game master for Arma 3. V011 is V010 plus the fixes from the V010 playtest and the V011 ideas (location
knowledge, decoration v3, map drawing, attach anything). It pairs with the mission **AI_ZEUS_TEST_ALTIS_V011**.
The start order is the same as V010.

## Start order (important)
1. **Untick the old @AIZeus mod** in the Arma 3 Launcher. V010 doesn't need a mod.
2. Arma 3 Launcher: **BattlEye OFF**, keep `-filePatching`. **Close Arma.**
3. Start **start_v011.bat** (or the background version) FIRST. It copies `extension\aizeus_x64.dll` into the Arma 3
   folder and links `<Arma 3>\aizeus_cmd` to the command folder. (If it can't find the Arma 3 folder, put it in
   `config.json` -> `"arma_dir"`.)
4. Start Arma and host **AI_ZEUS_TEST_ALTIS_V011**. The console says `bridge: orders now arrive via the aizeus DLL`.

## What's new in V011
- **Location knowledge:** `find_spot` / `move_vehicle` put a vehicle where it fits, sized to it: in front of you, at
  the side of a road, on a free helipad, at the airfield, parked by a building, on open flat ground, or back where it
  was. Far spots are refused (the V010 helicopter that kept landing far away). Say "bring my heli here",
  "move my heli to the helipad" or "put the truck back where it was" on the radio or in global chat.
- **Decoration v3:** 27 preset compositions in `zeus11/presets.json` (edit freely). The decoration officer keeps a
  preset as it is, or removes optional items / adds up to 3 props. Every hostage site, garrisoned building, defended
  position and objective is dressed by code automatically, and a few guards play animations (they break out in combat).
- **Map drawing:** `draw_map` turns a short description into a few clean markers (objective yellow, LZ/extraction
  green, friendly blue, suspected enemy red). Max 6, no overlaps, no enemy numbers; suspected enemy areas only after
  you found intel, drawn broad and offset. Markers go when their task ends, the operation ends, what they mark moves,
  or you say "clear the map". Your own markers are never touched.
- **No exact enemy numbers:** HQ and Zeus say "enemies nearby", "a few to the north"; code blurs any number they write.
- **Greek civilians on Altis** (no more "Ya Allah"); Muslim phrases only on Takistan-type maps.
- **Attach anything:** any object or vehicle, upside down or on its side, on top / on the back / under a helicopter.
  Mass decides who can: one person up to 150 kg, two up to 400 kg, four (or a truck) up to 1500 kg, a repair truck or
  a helicopter up to 12 t. `*unstraps the quad*` takes it off again.
- **Surrender by talking:** tell an enemy to give up - his group surrenders when it is broken or outnumbered and
  under pressure (code decides, same situation = same answer).
- **V010 playtest fixes:** civilians/hostages board vehicles again (allowGetIn), script errors no longer reported as
  "paused", hostages and intel must use the real tools, set-up tasks are not called "cleared", enemy soldiers can
  answer you and don't know HQ's radio, respawns are recognised, long lines are trimmed instead of refused, the
  rulebook can't be bypassed with @zeus, destroy-to-delete fixed, startup gap warnings are one line.

## What's new in V010
- **No alt-tab (delivery):** a stateless, read-only DLL in the game folder (no mod, no PBO) + a game-folder link + an
  inbox file + the old mission files, all at once. The mission runs each order from whichever channel has it first;
  a missing order is skipped after 3 s and resent. The importer starts before anything else, so its heartbeat
  can't die because another module didn't load.
- **Chat from anywhere:** every player's chat is sent to the server (before, direct/vehicle chat from other players
  never reached the agent). People in your vehicle hear you; vehicle chat goes to your AI crew, else HQ.
- **Rescue flow:** hostages are obvious (blindfold, "Rescue <name>" task on the map, they call for help, a hint when
  you're next to them). A freed hostage follows you and gets in and out of your vehicle with you.
- **Consistent actions:** `*actions*` with a physical rule are decided by code from `actions.json` (people near you,
  engineer/medic/explosives/UAV traits, toolkit/medikit, vehicles and crates near you, weight). Same situation =
  same answer. Risky ones (defusing, surgery under fire) show the odds first. New wordings learned once are stored in
  `learned_actions.json`.
- **Checked shortcut:** simple requests on the radio (a car, a crate, resupply, a medic, engineers, a ride, soldiers
  to join you) are done by code in about a second, with per-player limits (`config.json` -> `limits`) and the
  Director's permission list (`set_permissions`). Anything else goes to HQ/the Director as before.
- **Tactics officer:** enemy groups near you rush, hunt, creep, clear buildings, flank and retreat (LAMBS when it's
  loaded, vanilla otherwise), with fairness limits (max 2 attack directions, never closing your last escape gap,
  a recovery window, HQ warns before big moves). `config.json` -> `tactics.difficulty` (0 = plain AI).
- **Decoration officer v2:** 12 new templates, every objective is dressed automatically, old dressing far from
  everyone is removed.
- **14 new skills:** convoy, road_ambush, ied, minefield, mortar_team, sniper_team, qrf, vehicle_patrol, hvt,
  downed_aircraft, defend_position, surrender, interrogate, civilian_life.

## How to run

1. Put your key(s) in **start_v011.bat** (only `DEEPSEEK_API_KEY` is required).
2. Start Arma 3 (with **-filePatching**) and host **AI_ZEUS_TEST_ALTIS_V011** on Altis.
3. Double-click **start_v011.bat**, wait for `mission connected`, then type orders in the console.
   Console orders are **god mode**: carried out literally, never blocked by the pacing limits.

**Background mode (nothing to keep in front, no alt-tab):** double-click **start_v011_background.bat** instead.
The AI runs with no window and keeps answering chat while you play. Open **zeus_console.bat** to type orders:
it opens a live log window, and what you type is passed on through `orders_inbox.txt`. It's a separate program,
so clicking it or leaving it can never freeze the AI. **stop_v011.bat** shuts it down. If it ever doesn't start,
see `logs\crash.log`. Only one AI Zeus should run at a time; it warns if it finds another.

`run_tests.bat` runs the offline tests (200+). New console commands: `/wishlist` (what the AI couldn't do)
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

- `zeus_v011.py`: agents, tools and app.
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
