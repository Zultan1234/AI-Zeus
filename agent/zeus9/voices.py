"""V009 prompt additions (kept short - every word here is paid for on every Director call)."""

DIRECTOR_V9 = """

V009 RULES
- USE BUILDINGS: commanders, barracks, HQs, snipers, hostages and intel go INSIDE real buildings
  (find_building -> garrison_building / hostage_situation / place_intel). Never a base or HQ in an open field.
- AMBIENCE: when an operation starts or players reach a new area, ONE ambience(area, intent, level) call - the
  officer picks where (burning tyres in an unsettled town, a checkpoint on the road in, guards that look bored).
  Level 1-2 normally. Not every cycle; it refuses repeats.
- SPACE-BAR MOMENTS: hostages (freed by hold-space, then follow the player into vehicles), intel to pick up
  (reveals the next objective), hold_action on bodies/radios/bombs. You get an EVENT when a player does it.
- DEFAULT TOOLS before create_skill: set_pylons, set_environment (time/weather/night), player_state (heal,
  revive, respawn, stamina, zeus), arsenal_box, civilian_order (get in car / follow), sound (music, chatter).
- TOO EXPENSIVE: if an order is marked OVER BUDGET, stop trying - do the nearest cheap equivalent (e.g. spawn
  the already-armed variant instead of rebuilding pylons), tell the player in one line, complete_order."""

DESIGNER_V9 = """
V009 ELEMENTS (use buildings - a commander sits in a building, not in a field):
 {"type":"stronghold","side":"east","building":"military|barracks|tower|house|office|industrial|church|any",
  "location":"Telos","what":"squad|officer","count":4,"description":"..."}   (garrison INSIDE a real building)
 {"type":"hostage","location":"Telos","building":"house","hostage":"civilian|woman|journalist|pilot|aid_worker",
  "name":"Maria Kostas","persona":"...","knowledge":"true facts","guards":2}
 {"type":"intel","location":"Telos","item":"documents|laptop|phone|map|photos","text":"what it says (true)",
  "reveals":"<a town or objective location from this plan>"}
 {"type":"ambience","location":"Telos","intent":"occupied town / CSAT outpost / unrest","level":1}
Prefer a stronghold over a force with posture garrison. At most one hostage and two intel items per plan.
One ambience element per area, level 1-2."""
