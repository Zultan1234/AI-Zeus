// AI ZEUS V5 - server additions (after V2, the V3 runtime and the V4 chat helper)
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ3_loaded" && {!isNil "AIZEUS_loaded"} && {!isNil "AIZ4_fnc_chat"} };
{ call compile preprocessFileLineNumbers _x } forEach ["aizeus5_core.sqf", "aizeus5_effects.sqf", "aizeus5_forces.sqf"];
AIZEUS_autoCleanup = false;     // V2 used to delete agent-placed units it considered "distant"
call AIZ5_fnc_startImporter;
[] spawn { waitUntil { sleep 2; (count (allPlayers select { alive _x })) > 0 }; sleep 3; call AIZ5_fnc_base };
diag_log "AIZ5_INIT";
