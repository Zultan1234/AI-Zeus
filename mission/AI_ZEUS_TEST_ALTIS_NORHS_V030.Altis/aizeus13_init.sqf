// AI ZEUS V013 - server additions (after V012): sets on clear ground, scattered props, travel helpers, vehicle state,
// teleport / nearby-help fixes, enemies using cover, town life.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ12_fnc_buildSet" && {!isNil "AIZ12_fnc_playTick"} && {!isNil "AIZ12_fnc_poseUnit"} && {!isNil "AIZ9_fnc_soundLocal"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus13.sqf", "aizeus13_life.sqf"];
if (isNil "AIZ13_fnc_clearSpot" || {isNil "AIZ13_fnc_scatter"} || {isNil "AIZ13_fnc_life"}) then {
    diag_log "AIZ5_DIAG ERROR: V013 functions did not compile - see the script error above";
};
diag_log "AIZ5_DIAG V013 loaded: clear-ground sets, scatter, town life, travel twists, cover";
