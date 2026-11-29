# Final playtest: V030, 29 November 2026 (4 players, 82 minutes)

- **Players:** mahdi (host), ranee and SnowFox; Face joined at 21:33.
- **Mission and mods:** `AI_ZEUS_TEST_ALTIS_V030`, with RHS, ACE (no ACE medical) and TFAR.
- **Times:** the agent ran 20:52–22:14. The operation ran 21:02–21:54 and ended in debrief success. The last 20 minutes were free play with Zeus as a sandbox game master.
- **Cost:** $0.24 on the DeepSeek bill for the hour of the mission. The agent made 201 model calls, and 87% of its input tokens came from the prompt cache.
- **Voice:** 150 lines spoken, with a median of 1.2 s to the first audio.
- **Stability:** no crash, and the decision loop worked all session.

## What happened
1. **At base:**
   - On request, Zeus gave the players RHS kits and two RHS Humvees.
   - The duplicate guard pointed them to the existing ACE Arsenal instead of making a second one.
2. **Briefing:**
   - The plan was "for 4 players (normal): building 13, QRF 10, road home 6".
   - General Harlan briefed the squad in the barracks; the players chose "now, loud" and said "move out".
3. **The van lead:**
   - The 6 guards were killed at 230–330 m, and the players took the papers from the van.
   - The second lead was not visited.
4. **The hunt:**
   - There were three possible places in Kalithea, and the real one was a metal shed.
   - HQ's QRF warning came when the players reached it.
   - They cleared the shed (7 defenders).
5. **QRF:** one truck got stuck; the other was destroyed by the players.
6. **The buyer (where it went wrong):**
   - The plan had no buyer, so the AI invented one at the docks, and a player shot him.
   - On an operator nudge it invented a second man. Both denied being the buyer, and the players were confused.
7. **Home:**
   - HQ reported a checkpoint on the road home, and the players cleared it.
   - A signposted IED was placed but not announced.
   - The players brought the buyer back, and the debrief reported success.
8. **Sandbox:**
   - Push-ups and a "court martial".
   - Apaches and an A-10.
   - Every vanilla vehicle at base swapped for an RHS one.
   - Three Mk19s attached inside the UH-1's gunner doors.
   - The feedback round.

## Results
- **Player ratings:** 8–9, 7 and 8.5 out of 10, an average of about 8.0.
- **Combat:** 35 enemies killed and 0 players killed by the enemy, so it was too easy.
- **V030 goals:** 3 passed, 5 partial, 1 failed and 2 not triggered (see README, section 1).

## What went well
- **Sandbox Zeus:** kits, vehicles, aircraft, attachments with camera checks, teleporting a late player in, and the jokes.
- **Operation structure:** briefing → lead → hunt → close quarters → QRF → road home → debrief, lasting 52 minutes (the previous version's ended in about 15).
- **Guards:**
  - no second commander;
  - no duplicate arsenal;
  - nothing appeared where players could see it;
  - HQ only said what it could know.

## What went wrong
1. The previous game's story leaked back through the chat brain's memory.
2. The plan and the live model both wrote the story, so a person was invented, twice.
3. The live model's own markers and bearings undid "find it yourselves".
4. It was too easy.
5. The QRF came from the players' side, and a truck got stuck.
6. The IED was not announced.
7. Three dashboard orders arrived with their text cut off. The prompt has a size cap, and in a busy operation the cut landed on the orders list.
8. Voice:
   - NPC replies queued up when several players talked at once;
   - speech recognition sometimes chose the wrong language;
   - one NPC had a female voice;
   - the general talked too much.
