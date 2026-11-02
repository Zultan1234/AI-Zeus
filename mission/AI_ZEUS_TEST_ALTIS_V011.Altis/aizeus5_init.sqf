// AI ZEUS V5 - server additions (after V2, the V3 runtime and the V4 chat helper)
// V010: the command importer starts FIRST. In V009b it waited for V2/V3/V4 to load; if one of them never
// loaded, the importer (and its heartbeat) never started at all.
if (!isServer) exitWith {};
diag_log "AIZ5_DIAG V5 init: loading core + starting the importer";
call compile preprocessFileLineNumbers "aizeus5_core.sqf";
if (isNil "AIZ5_fnc_startImporter") then { diag_log "AIZ5_DIAG ERROR: aizeus5_core.sqf did not compile (see the error above)" } else {
    call AIZ5_fnc_startImporter;
};
private _t0 = diag_tickTime;
waitUntil {
    sleep 0.5;
    (!isNil "AIZ3_loaded" && {!isNil "AIZEUS_loaded"} && {!isNil "AIZ4_fnc_chat"}) || {diag_tickTime - _t0 > 90}
};
if (isNil "AIZ3_loaded" || {isNil "AIZEUS_loaded"} || {isNil "AIZ4_fnc_chat"}) then {
    diag_log format ["AIZ5_DIAG WARNING: still missing after 90 s: %1 - see the script errors above",
        [["V2 (aizeus_init.sqf)", isNil "AIZEUS_loaded"], ["V3 (aizeus3_init.sqf)", isNil "AIZ3_loaded"], ["V4 (aizeus4_init.sqf)", isNil "AIZ4_fnc_chat"]]
        select { _x select 1 } apply { _x select 0 }];
};
diag_log "AIZ5_DIAG V5 init: loading effects + forces";
{ call compile preprocessFileLineNumbers _x } forEach ["aizeus5_effects.sqf", "aizeus5_forces.sqf"];
AIZEUS_autoCleanup = false;     // V2 used to delete agent-placed units it considered "distant"
[] spawn { waitUntil { sleep 2; (count (allPlayers select { alive _x })) > 0 }; sleep 3; call AIZ5_fnc_base };
diag_log "AIZ5_INIT";
