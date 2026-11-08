# AI Zeus V020

V020 = V019 with one hotfix from its first run (9 Nov 2026, 00:25): the operation hung in PLANNING with
`TypeError: int() ... NoneType` every 2.5 s. Cause: an optional plan part (an enemy "force") got the flag
`required = None`, which the store could not save. Fixed, and any step that crashes 3 times in a row now FAILS the
operation with a message ("say 'retry'") instead of looping silently. Pairs with **AI_ZEUS_TEST_ALTIS_V020** /
**..._NORHS_V020**; operations in `ops_v020.db`.

---

# AI Zeus V019

V019 = V018 with the fixes from its first session (9 Nov 2026, `Agent_V018\logs\console_20261108_235225.log`).
Pairs with **AI_ZEUS_TEST_ALTIS_V019** (RHS) or **..._NORHS_V019**. Operations are stored in `ops_v019.db`.
- A **bakery / shop / back room** is now an ordinary house dressed for the story. Only real map landmarks (church,
  mosque, school, factory, water tower...) can be required - V018 failed twice on "the story needs bakery".
- The model-call limit is **per operation** (V018 counted the whole session, so every op after the second failed at once
  with "too many model calls while drafting").
- After a failed op, an approver can say **retry** or describe the change ("use an existing house in Gravia") - it
  starts again from the last idea. Asking command about it does the same (V018: command "approved" a bakery nobody built).
- **Status questions** ("is the op ready?", "status check on the operation") answer the real state; they no longer start a new
  operation, and the status is never empty.
- Zeus's queued messages are no longer dropped as "duplicates".

---

# AI Zeus V018

V018 = V017 plus an **operation controller**: operations are one durable, checked workflow instead of a model's
best effort. Pairs with **AI_ZEUS_TEST_ALTIS_V018** (RHS) or **AI_ZEUS_TEST_ALTIS_NORHS_V018**. Not tested in Arma yet.

## Start
1. Close Arma. Run `start_v018.bat` (same API key setup as V017 - it was copied on the PC, never through chat).
2. Start Arma (Windowed/Borderless, picture-in-picture on, BattlEye off for the host), host `AI_ZEUS_TEST_ALTIS_V018`.
3. The console shows `mission: V018 loaded: operation controller helpers`.

## Operations, the new way
- Ask in any chat: "make us an op", "can you create a mission with a rescue". You get an answer at once (it is saved first).
- Zeus shows a short **idea**. An approver (the host, the console, or names in `operations.admins`) says **go** / **yes**,
  or asks for a change ("make it at night"). Nothing is built before that.
- The controller then plans, ties every place and person to the real map, builds each part as a tracked job, checks it
  (people exist with the right names, objectives are where they should be, markers really exist), and only then briefs you.
- Status at any time: ask "is the op ready?" in chat, or `/op` in the console.
- Console: `/op` status | `/op approve` | `/op go` | `/op cancel` | `/op list` | `/op load general_rescue` (files in `operations\`)
  | `/op jobs` | `/op messages` | `/op requests`.
- Everything is in `ops_v018.db` (SQLite); a restarted agent continues the operation where it was.

## Other changes
- Helicopter pickups: if the LZ is far, you are told how far and which way; the aircraft waits while you walk to it; a
  ride that came back unused is sent again instead of a second helicopter.
- "Marked on your map", "landed", "the op is ready" are refused unless the game confirms it.
- Camera checks answer PASS / FAIL / UNKNOWN; UNKNOWN is never taken as "it isn't there". Pictures are bigger (360 px)
  while an operation is being set up, 280 px while you play.
- The Director sees ~45 tools for orders and ~25 otherwise (was ~100); old overlapping tools are hidden (`tools.legacy: true` restores them).

---

# AI Zeus V017

V017 = V016 plus fixes from the V016 test (8 Nov 2026). Pairs with **AI_ZEUS_TEST_ALTIS_V017** (RHS) or **..._NORHS_V017**.
- **Zeus is friendly now:** a fun, laid-back mate who teases, hypes good plays and says yes; no more "testing my
  patience" or excuses about budgets / cycles (`zeus17/voice17.py`, `config.json` -> `persona`).
- **Replies always reach the game:** an answer written after `ask_director` is sent; if a chat role used all its
  rounds on tools without answering, one short extra call makes it answer (console: `final answer round`).
- **Locations understand keys:** `V2` (a vehicle), `C5` (a scene), `A4` (from area_map) and bare grids `161172`
  ("park the HEMTT next to the Marshall" failed on `unknown location 'V2'`).
- **Camera:** one player request allows two looks; narrower lens and closer framing for scenes.

---

# AI Zeus V016

V016 is V015 plus **the AI camera that actually works** (8 Nov 2026). The V015 R2T read-back never delivered a picture,
but the camera itself always rendered. So now the mission shows that camera's picture for about a second in a **small
framed box in the bottom-right corner** (280 px - about a fifth of a 1440p screen's height), the agent screenshots the
Arma window, finds the frame by its colour (magenta / cyan, alternating per shot) and cuts out the inside for the
vision model. Your own view never moves. Pairs with **AI_ZEUS_TEST_ALTIS_V016** (RHS) or **AI_ZEUS_TEST_ALTIS_NORHS_V016**.

**Needs:** Arma in Windowed or Borderless, in front, **picture-in-picture ON** (Options > Video), `pip install mss pillow`.

**When the camera is used**
- **Setting up** (the place is 300 m+ from every player, or an operation is being built and nobody is near yet): new
  scenes and placements are checked freely.
- **While you play**: only after a placement you asked for ("park the car next to the other one" -> place_vehicle ->
  CAMERA CHECK), never in a fight, at most one automatic look every 90 s and 8 per hour.
- **When a player asks** ("can you see if...", "check the car", "does it look right", "did it work"): Zeus / HQ may look.
- Console: `/cam [place or key]` (a test picture in 6 s), `/campolicy` (what was used). Crops are saved in `shots\cam_N.jpg`;
  when the box was not found, the whole screen is saved as `shots\cam_fail_N.jpg`.
- Settings: `config.json` -> `vision.cam` (mode auto | off, size_px, hold_s, budgets, play_gap_s, far_m).

---

# AI Zeus V015

An AI game master for Arma 3. V015 is V014 plus **ground awareness**, from the V014 playtest (8 Nov 2026): Zeus knows
what is inside every scene it builds (water tower, bunker with 2 floors, barracks...), where a man can stand, posts
guards the way a human Zeus would, checks every new AI unit after it spawns, only builds where a scene's whole footprint
is clear, reads a compound at compound scale (walls, sandbag lines, sheds, gates), and parks vehicles inside / under /
along / exactly where an old one stood. Pairs with **AI_ZEUS_TEST_ALTIS_V015** (RHS) or **AI_ZEUS_TEST_ALTIS_NORHS_V015**.

## Start order
Same as V014: untick the old @AIZeus mod, BattlEye OFF (host), start **start_v015.bat** first, then host
**AI_ZEUS_TEST_ALTIS_V015**. The console says `mission: V015 loaded: scene contents, standing spots, ...`.

## What's new in V015
**Every scene knows what is in it** (`aizeus15.sqf`, `zeus15/ground.py`, tool `scene_detail`)
- After a scene is built the mission lists its structures by meaning and side ("#3 water tower (west side) - top
  platform 2 spots, NOBODY UP THERE"), measures floors from the building positions and probes roofs / tower platforms
  with ray casts. The build answer and the Director's SCENES lines show it.
- `move_to_spot(group, scene, object, top / floor N)`: "put the snipers on the water tower", "bunker guards on floor 2".

**Guards a human Zeus would post** - gunners on the guns, marksmen on tower tops, bunker men on the top floor, then
gates, then the rest. People are placed after the scene has settled (V014: guards created in the same frame fell
through the barracks floor).

**Every new AI unit is checked 3 s after it spawns** - off its spot / fallen -> put back (then another spot); standing
under a floor -> lifted onto it; wrong faction (an old spawn path with vanilla classes while the side uses RHS) ->
swapped for the same role of the faction, same group, same place. The fixes show up as `unit check:` lines.

**Whole-footprint placement** - the best 10 poses of a scene get a full test of every building / wall / barrier
(horizontal rays along each edge at knee and chest height + vertical rays over the footprint). Nothing clips, or the
scene doesn't go there (V014 let 15% clip: Telos). An "MG nest" asks for a small scene, and a smaller one is tried
before giving up.

**Compound-scale map** (tool `area_map`) - wall and sandbag lines, sheds with their roof height, gates, helipads,
buildings with floors, vehicles - ids A1, A2... - and whether the walls close a compound (size, free floor).

**Vehicles placed precisely** (tools `place_vehicle`, `replace_vehicle`)
- `place_vehicle(V11, inside, near HQ)` / `under` a shed / `along` a wall / `exact` - tested with the vehicle's real
  size against walls, roofs and other vehicles; DOES_NOT_FIT is said, not hidden.
- `replace_vehicle(V25, "M1078")`: the new one takes the old one's exact spot and heading, the old one is removed.
- Every spawned / moved vehicle is checked for clipping and moved clear.

**Honest lookups** - "not registered" is no longer "doesn't exist": scene contents and nearby map objects are searched
first ("NOT A REGISTERED ENTITY, BUT IT EXISTS: water tower at grid 160174").

**Factions** - `set_faction(..., convert_near=HQ)` converts the units already standing there; a complaint that units
"are vanilla" no longer switches the side to vanilla.

**Vision: the AI's own camera** (`extension/aizeus_r2t_x64.dll`, source `mod_src/aizeus_r2t.c`)
- A look needs a target. The mission points a separate camera at it (overhead / approach / close), renders it into the
  texture `aizeus_r2t` (Arma 3 2.22 render-to-texture), and the R2T extension copies that picture to a file. The
  host's view never moves, and new scenes are checked right away instead of waiting for the host to walk by.
- The agent installs the DLL next to arma3_x64.exe like the bridge DLL (start the agent BEFORE Arma). It is separate
  from the bridge: if it misbehaves, set `vision.r2t` to `off` in config.json and delete `aizeus_r2t_x64.dll` from the
  Arma 3 folder - nothing else changes.
- Needs **Picture-in-Picture enabled** (Options > Video > PiP) and Arma 2.22+. The console says
  `vision: AI camera (AIZeusR2T 1.0 lock:1 r2t:1)` on the first look. `/r2t HQ` takes a test picture.
- Without it (or if it fails): a screenshot only when the target is on the host's screen - no budget spent on the sky.

**Fixes** - the operation designer no longer crashes when the model leaves out the story / briefing (V014: TypeError
twice, no brief), and every operation gets a briefing.

**Console:** `/scene [key]  /area [place]  /r2t [place]` (plus the V014 commands).

## What's new in V014 (still in V015)
**Hand-made scenes (compositions)** - `zeus14/library.py`, `zeus14/compositions.json`, tool `build_scene`
- 2,461 scenes from the **ZEC "Zeus and Eden Templates"** by 2600K (Steam Workshop 642912021), as shipped in ALiVE
  (GPL-2): checkpoints, camps, outposts, mortar pits, HQs, field hospitals, caches, roadblocks, AA sites... in urban,
  desert, woodland and pacific styles. Altis picks urban/desert.
- Your own scenes too: any Eden composition you save or subscribe to on the Workshop (`composition.sqe` folders under
  the folders in config `compositions.dirs`) is read at start.
- `build_scene(want, at)`: picks a scene, tries up to 3 scenes x 3 measured spots, turns and shifts it to fit (no houses,
  walls or steep ground inside), refuses spots the players can see, spawns it, puts each object back on the ground,
  and puts guards in towers, at gates and behind static guns. A failed scene says why (DOES_NOT_FIT, VISIBLE_TO_PLAYERS).
- The designer can put scenes in operations (`{"type": "composition", "want": "mortar pit", "at": "site:X12"}`).

**Measured places (site database)** - `zeus14/sites.py`, tool `sites`
- The mission measures the ground around towns (open ground, clearings, courtyards, road shoulders, junctions, hill
  tops, buildings, landing zones): free radius, slope, road width and heading, distance to houses. Kept per map in
  `sites/`, measured in the background near the players. Zeus picks `site:X..` places instead of inventing coordinates.

**Screenshots without touching your camera** - `zeus14/vision.py`, tool `look`
- Takes a picture of the Arma window with mss/Pillow (a normal screen capture - your view is never moved). Only when you
  are within ~250 m of a new scene and Arma is in front. Objects get numbers on the picture; DeepSeek Flash (images) is
  asked what is floating, clipping or broken, and code repairs up to 6 objects. Also when a player says "floating",
  "stuck in the wall"... Max 10 looks per hour (config `vision`). `/look` in the console.

**One operation record** - `zeus14/oprecord.py`
- Every element of an operation is planned / LIVE / FAILED; what the players were told and what was promised is kept.
  The promise check now allows things that are planned (V013 refused the planned stage-2 hostage) and refuses things
  that failed. The Director, officers and NPCs read the same record.
- Operations always go through `design_operation`: an immediate "planning it now" radio, then phase 1 and a briefing.

**Fixes from the V013 playtest**
- A player joining is no longer counted as a death.
- Buildings are described from measured facts (storeys, size) - no "big white house" from a class name.
- NPC claims become real: "take my cousin's pickup" parks a real pickup nearby (code, max 3 per hour).
- Puppets that are stuck get unstuck and retried; "Hunter" no longer spawns a man (vehicle look-ups skip men).
- Mod factions on request: `set_faction(east, "rhs russian")` (RHS etc. when loaded).
- Officers get 8 rounds and a look-up budget (V013: one officer spent all its rounds on find_class).
- Objectives are read live (V013's verifier saw a stale list); LiveSync no longer marks objectives "gone".
- Passive enemies: `passive(group, passive|parley|hostile)` - they hold fire, lower weapons and can talk; the
  commander leaves them alone.
- Kart / race courses: `build_course`.

**Pacing and actions**
- Pacing (quiet / steady / push) from fights, chat and the operation: quiet = hold. Twists follow it, and on the road
  at most one per 15 minutes.
- Every world-changing call gets an action id and is checked in the game ~8 s later; failures are shown to the Director
  as "ACTIONS FAILED" so it never reports them done.

**Console:** `/sites [purpose]  /comps <words>  /record  /look [question]  /factions  /pacing  /actions`

**Credits:** compositions from ZEC - Zeus and Eden Templates by 2600K, distributed in ALiVE (GPL-2,
github.com/ALiVEOS/ALiVE.OS). Converted with `tools/convert_compositions.py`.

## What's new in V013 (still in V014)
**Placement that looks hand-made**
- **Sets on clear ground:** the mission checks a set's whole footprint against houses, ruins, walls, fences (and trees,
  rocks, bushes for camps) and moves it to the nearest clear, flat spot - up to 70 m, or along the road for checkpoints.
  Pieces that still don't fit are left out; people step out of walls. (V012: the captives' camp was built into a ruined
  house, because `place_for hostage` returns the house itself.) The answer says "moved 23 m to clear ground".
- **Scattered props:** every set gets single objects and small piles spread 2-30 m around it (crates, barrel piles,
  tyres, a sandbag pair, garbage, firewood, sleeping bags...) - themes military / camp / civil / farm / junk, per set in
  `zeus12/sets.json` ("scatter"). The decoration officer scatters too, and `scatter_props` does it anywhere.
- Enemies stay **600 m from HQ** now (V012's 1200 m blocked a whole op near Gravia, 1 km from HQ).

**Living towns** (`zeus13/life.py`, `aizeus13_life.sqf`, config `life`)
- Towns near the players live by default (low, calm). An operation sets its towns (designer "towns", or `town_life`):
  level none / low / normal / busy, mood calm / tense / fearful, police, market, parked cars.
- Walkers doing errands, two men talking, a market with sellers behind their stalls and buyers, a cafe table, a beggar
  by a wall, a mechanic at a car, workers, police by their car (gendarmerie uniforms when installed), parked civilian
  cars (locked or an empty tank - a few can be taken), dogs, hens, a herd of goats outside town.
- Sounds at the right spots (market, cafe, workshop, animals): from the mission's `sounds` folder (see
  `sounds\README.txt`) or matching game sound files - the .rpt lists what it found.
- Shooting nearby: poses end, people run into houses and get down; calm returns after a few minutes. Killed civilians are
  remembered: the town comes back emptier and fearful, and the Director sees "2 CIVILIANS KILLED".
- Built only while a player is within ~1.1 km, removed when everyone is 1.7 km away and can't see it - cheap.
- Console: `/life` (status), `/life Kavala busy calm`.

**Twists on the way** (`zeus13/twists13.py`, config `twists`)
- A drive or flight is a trip: after ~45 s there is a chance every 20 s that something happens ON THE WAY (one per trip,
  at least 7 min after the last twist). It's placed on the road AHEAD (the mission follows the road network, out of sight):
  a hostile checkpoint (sometimes the drone warns you), an ambush team beside the road, an IED, a stranded civilian with a
  broken-down car (sometimes bait), goats crossing with their shepherd, a burnt-out wreck, a flat tyre (rare,
  `flat_tire: false` to disable), an MG nest firing under a helicopter's path, an AA site on the route.
- The designer can put a twist "on": "travel" into a plan - it waits until you're moving.

**Quick requests vs. a running operation** (`zeus13/quick.py`, config `quick`)
- Before an operation, at HQ (600 m) or just for fun: as before.
- During an operation away from HQ: no new vehicles or soldiers ("nothing spare out there" - with a real alternative,
  like a parked civilian car in a town nearby), your own vehicle only if it's close, ammo as a **supply drop in a few
  minutes** (one per 20 min), transport goes to HQ / the Director as part of the op, at most 3 quick answers per op for
  the team. Admins / god mode skip it. `/quick` shows the state.
- "An attack little bird / heli with rockets" gives the armed one (AH-9 Pawnee).

**Truth and promises**
- **Promise check:** HQ, Zeus and the Director can't say "two captives are held at the camp", "the mortar pit wakes up",
  "our informant" or "a convoy" when nothing like that exists in the game. They must create it first or not say it.
  (V012: the players searched 10 min for captives that were never made.)
- Hostages only through `hostage_situation`; a "mortar pit" / "roadblock" / "AA site" / "MG nest" of plain units is
  refused until the set exists (V012's "mortar pit" was two riflemen).
- **One story person = one person:** a second "Dimitris" is refused - use the one that exists.
- `spawn_units` side civilian works and takes names (V012 made an independent soldier "Angelos" instead).
- **Damage reports:** `lookup` shows a vehicle's live state - can't move, weapons out, wheels shot, crew got out
  (V012: "no damage" for two disabled Ifrits).
- Truth gate fixed: "nothing hostile near you" is not a claim; "the camp crew's down" is checked against the crew, not
  the camp objects.
- Chat answers written as plain text (no speech tool) are sent anyway (V012: "facing south" never reached the players).

**Enemies use cover** (`aizeus13.sqf`, `zeus13/commander13.py`)
- Defenders that become aware of you take cover behind trees, rocks and walls facing you, crouched or prone.
- "bound" moves from cover to cover; a group in a plain fight takes cover and suppresses; 3 men don't bound.

**Smaller fixes**
- Teleporting a person / group moves the people (out of any vehicle), never the vehicle they sit in (V012 teleported the
  crewed Ghost Hawk).
- Nearby help never sends a civilian, hostage or captive as the medic (V012: "Dimitris: On it. Stay down.").
- Clean-up keeps dressing the story still uses (open tasks, the op area, sets with living crews).
- Operator / god-mode orders can repeat ("10 lightning bolts" = 10).
- Objectives, LZs and extractions are always drawn on the map, even close together.
- Task checks: a clear task passes when the group is gone (`group_cleared`; V012 counted it as a failure); a ride is
  checked against where it was meant to drop you.

## What's new in V012
**Eyes (Zeus sees what really happens)**
- **Sitreps:** every 8 s, one mission call gives the truth about each player: town / distance, inside which building,
  vehicle and seat, stance, what he is doing (running, driving, flying, in a firefight), what he looks at, health and
  ammo, the enemies he knows and the ones he doesn't, who can see whom, and the vehicles around him - **empty vehicles
  are "parked", never enemies** (V011 called the motor pool "hostiles left and right").
- **Combat journal:** every kill with weapon, range, headshot, whether the victim saw it coming, shot from a building /
  prone; players hit and from which direction; how much each player shoots and with what. Zeus and HQ see HOW you fight.
- **Map knowledge:** `survey` (helipads, airfields, checkpoint-ready roads, hilltops, open ground, tables indoors) and
  `place_for` (aa / sniper / overwatch / checkpoint / roadblock / ambush / lz / mortar / intel / camp / hostage) - code
  judges the spot and reports it ("AA on a ridge 2.1 km from HQ, out of the players' sight").
- **Truth check:** HQ, Zeus and the hint box can't say "enemy behind you" without a real enemy within 300 m, "wheels
  down" while the helicopter hovers, or "the AA team is down" while it lives. Gut-feeling hints only when a real enemy
  you haven't seen is within 150 m (max once per 10 min) - otherwise mood lines or nothing.
- Enemies stay **1200 m from HQ** (V013: 600 m; config `placement.hq_exclusion_m`) unless the order is an attack on the base; an AA
  team ordered near HQ is moved to a ridge away from it.

**Direct control**
- **Puppet controller** for civilians, hostages, freed prisoners and surrendering soldiers: follow (boards and leaves
  vehicles with you), lead (walks ahead, waits for you), goto, board, disembark, hands up, captive, kneel, cower, flee,
  sit, talk, pose, release. Arma's group AI no longer moves them; one mission loop does, with clean transitions (no
  stuck surrender animations), stuck detection and quiet catching-up. An NPC may only say "I'll walk ahead" after the
  controller confirms he is MOVING.
- **Commander:** enemy groups near you get PLAYS from what they KNOW (never where you really are): bound, flank,
  ambush (hold fire until close), hunt (your last seen position), fall back (heavy losses), sniper relocate, suppress,
  clear building. Human aim and reaction, max 2 groups attacking at once, a recovery window when you're hurt.
  `config.json` -> `commander`. (The V010 tactics officer runs only if the commander is off.)

**Sets: compositions with people, where they belong** (`zeus12/sets.json`, edit freely)
- checkpoint (bar gate, concrete chicane, sandbag bunker, manned MG, guards checking traffic - across a real road),
  roadblock, aa_site (ridge, manned launcher, spotter), mortar_pit (behind cover), mg_nest, observation_post,
  command_post (officer briefing), camp (men around a fire), supply_cache, field_helipad, medical_point, market_life.
- Decoration controls animations: `pose` (guard, watch, sit on a chair / the ground / at a table, lean, briefing,
  listen, kneel, repair, wounded, medic treating, civilians idling / sitting...), and the decoration officer can add a
  few posed people. Helicopters for players go on a real helipad, or a field helipad is built.

**Story and structure**
- People are **named when they spawn** (`place_units names=["Yannis"]`) - the NPC, HQ and the map use the same name.
- Operations have a type (raid, rescue, hvt, convoy_ambush, defend, recon, sabotage, csar) and an arc; the designer's
  answer is short (no more cut-offs); every objective gets something physical at it (content check).
- **Twist deck:** an AA team on your flight route, a QRF, mortars, an IED ahead, a sniper, a radio intercept, a downed
  pilot, a convoy, the weather turning, a defector... about one every 15 min in the field (`/twists off|low|normal|high`).
- Intel goes on a table indoors / into a building / next to a body - never the street.
- One transport per pickup; helicopters really land (retry every 20 s, pilot pinned while you board) and the pilot only
  says "skids on the ground" when they are.
- Every game starts with **clean memory** (last session is one line marked as the past) - no more "Amir?". Zeus
  answers only your newest message and drops topics that came up empty twice.
- Fixes: the building search (aizeus9.sqf line 34 - buildings, garrisons and decoration work again), group keys for
  people (aizeus5_effects.sqf line 59, the "Kyle Wood" rename), the old file importers (10,000 "script not found"
  warnings per session) are off.

New console commands: `/eyes` (live sitreps), `/journal`, `/plays` (commander), `/twists [level]`.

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

1. Put your key(s) in **start_v015.bat** (only `DEEPSEEK_API_KEY` is required).
2. Start Arma 3 (with **-filePatching**) and host **AI_ZEUS_TEST_ALTIS_V015** on Altis.
3. Double-click **start_v015.bat**, wait for `mission connected`, then type orders in the console.
   Console orders are **god mode**: carried out literally, never blocked by the pacing limits.

**Background mode (nothing to keep in front, no alt-tab):** double-click **start_v013_background.bat** instead.
The AI runs with no window and keeps answering chat while you play. Open **zeus_console.bat** to type orders:
it opens a live log window, and what you type is passed on through `orders_inbox.txt`. It's a separate program,
so clicking it or leaving it can never freeze the AI. **stop_v013.bat** shuts it down. If it ever doesn't start,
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

- `zeus_v015.py`: agents, tools and app.
- `zeus15\` (V015): `tools15.py` (scene_detail, move_to_spot, area_map, place_vehicle, replace_vehicle, honest lookup,
  faction guard, clip check), `ground.py` (scene manifests, area text), `vision15.py` (AI camera / gated screenshots).
- `zeus14\` (V014):
  - `tools14.py`: build_scene, sites, compositions, look, passive, set_faction, build_course, describe_building;
    measured buildings, claims, record hooks, design_operation rewrite.
  - `library.py` + `compositions.json`: the scene library (ZEC/ALiVE); `sqe.py`: Eden/Workshop composition import;
    `cfgparse.py`: config parser used by `tools/convert_compositions.py`.
  - `sites.py`: measured places. `oprecord.py`: operation record + promise check. `claims.py`: NPC claims made real.
  - `vision.py`: screenshots + repair. `pacing.py`, `actions.py`, `creative.py`, `factions.py`, `ops14.py`, `twists14.py`.
- `zeus13\` (V013):
  - `tools13.py`: build_set on clear ground + scatter, scatter_props, town_life, promise check in tools, guards
    (hostages, set pieces, one person), civilian spawns, vehicle state in lookup, god-mode repeats.
  - `quick.py`: quick requests during an operation, the armed helicopter.
  - `twists13.py`: twists on the way (trips, road ahead).
  - `life.py`: which towns live and how.
  - `truth13.py`: truth gate fixes and the promise check.
  - `commander13.py`, `decor13.py`, `ops13.py`: cover first, scattered dressing + safe clean-up, plans with towns.
- `zeus12\`: eyes, sets (`sets.json`), puppets, commander, twist deck, structured ops (V012).
- `zeus9\`:
  - `tools9.py`: buildings, hostages, intel, hold actions, compositions, default library.
  - `ambience.py`: the officer and the culture-sound timing.
  - `budget.py`: order cost, wishlist, idle fingerprint.
  - `voices.py`: prompts.
- `zeus8\`, `zeus6\`, `zeus5\`: registry, router, task board, verifier, governor, designer, runtime.
- Mission:
  - `aizeus15.sqf`, `aizeus15_init.sqf` (V015: scene contents, standing spots, guard posting, unit checks, footprints, area map, vehicle placement, R2T rig).
  - `aizeus14.sqf`, `aizeus14_init.sqf` (V014: sites, scene placement + repair, factions, passive, course, buildings).
  - `aizeus13.sqf`, `aizeus13_life.sqf`, `aizeus13_init.sqf` (V013).
  - `aizeus12*.sqf` (V012).
  - `aizeus9.sqf` and `aizeus9_init.sqf`.
  - `sounds\README.txt`.
  - `aizeus8.sqf`: `delete_object` also removes composition parts.
