// AI ZEUS V018 - server additions (after V016): operation-controller helpers.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ16_fnc_camShow" && {!isNil "AIZ5_fnc_obj"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus18.sqf"];
if (isNil "AIZ18_fnc_landmarks" || {isNil "AIZ18_fnc_roster"}) then {
    diag_log "AIZ5_DIAG ERROR: V018 functions did not compile - see the script error above";
};
diag_log "AIZ5_DIAG V018 loaded: operation controller helpers";
