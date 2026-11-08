// AI ZEUS V016 - server additions (after V015): the AI camera as a small framed picture the agent crops from a screenshot.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ15_fnc_placeVeh" && {!isNil "AIZ5_fnc_obj"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus16.sqf"];
if (isNil "AIZ16_fnc_camShow" || {isNil "AIZ16_fnc_keyInfo"}) then {
    diag_log "AIZ5_DIAG ERROR: V016 functions did not compile - see the script error above";
};
diag_log "AIZ5_DIAG V016 loaded: AI camera panel (crop capture)";
