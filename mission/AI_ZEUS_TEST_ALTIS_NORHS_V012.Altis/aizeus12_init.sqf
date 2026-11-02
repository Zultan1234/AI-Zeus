// AI ZEUS V012 - server additions (after V011): puppets, poses, sets with people, eyes (journal, sitrep, catalog,
// placement), commander plays. aizeus9.sqf / aizeus5 / aizeus8 fixes are in those files.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ11_loaded" && {!isNil "AIZ10_fnc_escort"} && {!isNil "AIZ9_fnc_bcat"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus12.sqf", "aizeus12_eyes.sqf", "aizeus12_cmd.sqf"];
if (isNil "AIZ12_fnc_puppet" || {isNil "AIZ12_fnc_sitrep"} || {isNil "AIZ12_fnc_play"}) then {
    diag_log "AIZ5_DIAG ERROR: V012 functions did not compile - see the script error above";
};
diag_log format ["AIZ12_MISSION %1 %2", missionName, worldName];
diag_log "AIZ5_DIAG V012 loaded: puppets, poses, sets, eyes, commander";
diag_log "AIZ12_INIT";
