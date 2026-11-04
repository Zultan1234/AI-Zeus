AI ZEUS V009 - optional ambient sound files
===========================================
Arma 3 has no call to prayer or church bells built in. Put your own .ogg files here
with exactly these names and the ambience officer can use them:

  prayer_call.ogg   - call to prayer (only used on maps set as "muslim" in the agent's config.json "map_culture",
                      only near a mosque/town, only around prayer times, at most once per ~2 game hours)
  church_bells.ogg  - church bells (maps set as "christian", e.g. Altis, around 09:00 / 12:00 / 18:00 game time)
  generator.ogg     - generator hum for bases (optional)

Radio chatter and alarms come from the base game and need no files.
If a file is missing the agent is told NO_SOUND_FILE and skips it.

V013 - town life sounds (optional; played at the RIGHT spot, now and then, only when a player is within ~200 m)
------------------------------------------------------------------------------------------------------------
  market.ogg      - market crowd / chatter (at the market stalls)
  cafe_radio.ogg  - a radio playing music (at the cafe table)
  hammer.ogg      - hammering / workshop (at the mechanic and the workers)
  dog.ogg         - a dog barking (where the dogs are)
  chickens.ogg    - hens (by the hens)
  goats.ogg       - goats / sheep bells (at the herd outside town)
  town.ogg        - general town ambience
If a file is missing, the mission looks for a game sound file whose name matches (crowd, hammer, dog, goat...).
The .rpt says what it found at start: "V013 town sounds found (kind:files) market:0 dog:3 ...".
Short mono .ogg files (5-20 s) work best.
