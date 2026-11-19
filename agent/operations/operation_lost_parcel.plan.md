# The Courier's Laptop

Made 2026-11-20 00:04 from the briefing:

> Last night a NATO courier van carrying an encryption laptop went off the coast road near a fishing town. The driver, Corporal Benny Marsh, radioed that locals were helping him - then went silent. Intercepted radio says the insurgents want to sell the laptop off a boat leaving the harbour tonight. Go alone: find the van, follow the trail to the harbour, recover the laptop (or destroy it if you cannot carry it out) and come home. Weapons tight in town - there are civilians about. Unconfirmed chatter about 'a surprise' on the coast road.

**Area:** Kalithea  **Type:** rescue  **Minutes:** 40  **Insertion:** ground

## Story

A NATO courier van vanished on the coast road near the fishing port of Kalithea, and its driver, Corporal Benny Marsh, went silent after radioing that locals were helping him. Intercepted chatter says insurgents plan to sell the van's encryption laptop off a boat leaving the harbour tonight.

**Players' goal:** Recover or destroy the laptop, find out what happened to Corporal Marsh, and get him and the laptop home.

## Objectives

- **O1** (intel): Search the abandoned courier van off the coast road and recover Benny's notebook
- **O2** (meet, after O1): Meet Kostas at the edge of the docks to learn where the laptop is held
- **O3** (reach, after O2): Recover the grey case from the guarded fish warehouse on the piers
- **O4** (rescue, after O3): Rescue Corporal Marsh from the waterfront shed and extract with him to HQ

## People

- Kostas Varnalis (informant): edge of the docks, by his fishing boat
- Benny Marsh (hostage): a waterfront shed 200 m from the fish warehouse

## What HQ knows at the start

- Courier van went off the coast road 1-1.5 km before Kalithea; last radio from Corporal Benny Marsh said locals were helping him, then silence.
- Intercepted chatter: the laptop is to be sold off a boat leaving the Kalithea harbour tonight.
- Kostas Varnalis, a local fisherman, waits at the edge of the docks - he knows where the kit is held.
- Unconfirmed chatter about 'a surprise' on the coast road.
- Kalithea is a working fishing town: civilians about, weapons tight.

## Events and twists

| id | kind | when | what | telegraph | HQ learns |
|---|---|---|---|---|---|
| E1 | atmosphere | 4 min after the start | Place a civilian car broken down on the road ahead of the players, 200-300 m out, bonnet up, driver kicking a tyre and waving them down. Harmless - he just needs a push or a jump-start. Keep him friendly and chatty (npc_say) for one or two lines about the road east being 'full of men with guns today'. | - | - |
| E2 | information | only when Zeus decides | Between HQ and the van, a farmer flags the player down beside a broken donkey cart (one wheel off). Comic relief: the donkey is unimpressed. If helped (a spare wheel from spawn_vehicle or a push), he offers a tip via npc_say: 'men in a white van' went toward Kalithea earlier. Harmless diversion, no marker. | - | - |
| E3 | pressure | players within 400 m of Kalithea | On the coast road between the van and the town, place a suspicious parked car beside a large IED (ied). One of the two sentries from the operation walks the road nearby. The IED can be found, shot, or driven/walked around - do not detonate unless the player ignores every warning and drives straight at it. | HQ already flagged 'a surprise' in the briefing. At 500 m, a local (civ_react/npc_say) or an intercepted radio line confirms: 'something nasty by a parked car on the coast road'. | Overlord via intercepted radio: 'Word is there's something nasty by a parked car on the coast road - watch your step.' |
| E4 | information | when O1 is done | Between the van and the town, place a burning car by the road with nobody around (place_composition/set_environment smoke). Inside, a second clue: a receipt from the fish warehouse (place_intel). Marker '?' once HQ hears of the smoke. | Smoke visible from the road. | Overlord: 'Drone sees a column of smoke on the coast road ahead - might be worth a look.' |
| E5 | twist | when O3 is done | The grey case also holds Benny's ID tag - he is alive, held in a waterfront shed 150-300 m along the piers (hostage_situation, 1-2 guards). Spawn Benny (pilot, bound, stripped of radio) and the shed guards now. Mark the shed only once the player knows. HQ updates the briefing: 'Change of plan, we are not leaving Corporal Marsh behind.' Update objective to rescue + extract. | The ID tag is in the case the player just took - readable immediately. | Overlord: 'Change of plan - that tag means Marsh is alive. Find him and bring him home.' |
| E6 | pressure | after a fight ends | After the first shots at the harbour (or after the shed rescue), spawn an enemy technical with 3-4 men driving in from OUTSIDE the town along the coast road - never on ground already cleared. Have it stop and dismount, approach carefully. One sourced HQ warning first. | Overlord via intercepted radio: 'Intercepted radio: a technical heading your way from the coast road - you've got company.' | Overlord: 'Intercepted radio - a technical with four men is heading in from the coast road.' |
| E7 | relief | players within 400 m of Kalithea | Park an old fishing pickup with the keys in it out of sight 100-200 m from the shed, before the player reaches the shed (spawn_vehicle/transport). Kostas or Benny points to it: 'Kostas's cousin's truck. Don't tell Kostas.' | Pointed out by Kostas or Benny in person once the player is near. | - |
| E8 | endgame | when O4 is done | On the way home, place a small enemy patrol or a passing convoy at a junction ahead of the players (encounter/convoy) - avoidable if spotted. Overlord talks a bit more here: one steer ('Take the coast road back, it's quieter'), one 'well done', and a closing joke about the beer Benny owes. If Benny is alive at HQ, operation succeeds; laptop counts even if Benny dies. | Visible on the road ahead at the junction; HQ gives one steer. | Overlord: 'Well done. Benny owes you a beer - and the beer is real.' |

## Notes

A travel-heavy rescue: van -> coast road IED -> docks -> warehouse -> shed -> home. Keep one task visible at a time; diversions (E1/E2/E4) are colour, not chores. Watch the IED telegraph and the technical warning - both must land before they can hurt. Endgame is where Overlord talks most.
