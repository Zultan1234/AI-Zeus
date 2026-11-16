/*
    AI ZEUS V021 (server) - loaded LAST from init.sqf. Loads the V021 files in order and starts two small loops:
    the gate heartbeat AIZG_HB every 2 s and the tag report AIZG_TAGS every 30 s. Emits AIZG_PACKS once.

    Nothing here changes the world. The world changes only through AIZ21_fnc_gate, called by the agent's command
    files with the current epoch and the claiming controller id.
*/
if (!isServer) exitWith {};
waitUntil { !isNil "AIZP_fnc_status" && {!isNil "AIZP_epoch"} && {!isNil "AIZ3_fnc_emitChunked"} && {!isNil "AIZ5_fnc_placeGroup"}
            && {!isNil "AIZ6_fnc_moveGroup"} && {!isNil "AIZ8_fnc_spawnVehicle"} && {!isNil "AIZ14_fnc_factionApply"}
            && {!isNil "AIZ5_fnc_radio"} && {!isNil "AIZ5_fnc_gm"} && {!isNil "AIZ18_fnc_roster"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus21_gate.sqf", "aizeus21_verbs.sqf", "aizeus21_query.sqf", "aizeus21_sense.sqf", "aizeus21_packs.sqf"];
if (isNil "AIZ21_fnc_gate" || {isNil "AIZ21_fnc_query"} || {isNil "AIZ21_verbs"} || {isNil "AIZ21_fnc_tags"}) exitWith {
    diag_log "AIZ5_DIAG ERROR: V021 gate did not compile - see the script error above";
};
call AIZ21_fnc_packs;
diag_log format ["AIZ5_DIAG V021 ready: epoch %1, %2 verbs", AIZP_epoch, count AIZ21_verbs];
[] spawn {
    private _lastTags = time;
    while { true } do {
        call AIZ21_fnc_heartbeat;
        if (time - _lastTags >= 30) then { _lastTags = time; call AIZ21_fnc_tags };
        sleep 2;
    };
};
