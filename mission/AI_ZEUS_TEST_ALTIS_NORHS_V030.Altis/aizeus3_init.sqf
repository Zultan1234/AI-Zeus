/*
    AI ZEUS V3 - MISSION ENTRY POINT
    Started from init.sqf:   [] execVM "aizeus3_init.sqf";
    Requirements: Arma 3 launched with -filePatching (already in your launch
    line), mission hosted locally (listen server / editor MP preview) so the
    server's diag_log output lands in YOUR .rpt, which the agent tails.
*/
if (!isServer) exitWith {};

private _load = {
    params ["_file"];
    private _code = preprocessFileLineNumbers _file;
    if (_code isEqualTo "") exitWith { diag_log format ["AIZ3_FATAL cannot load %1", _file]; false };
    call compile _code;
    true
};

private _ok = true;
{ if (!([_x] call _load)) then { _ok = false } } forEach [
    "aizeus3_core.sqf", "aizeus3_primitives.sqf", "aizeus3_telemetry.sqf"
];
if (!_ok) exitWith { diag_log "AIZ3_FATAL V3 not started" };

if ((loadFile (AIZ3_dir + "probe.sqf")) isEqualTo "") then {
    diag_log "AIZ3_PROBE_FAILED cannot read aizeus3\probe.sqf - is the folder present and File Patching ON?";
} else {
    diag_log "AIZ3_PROBE_OK";
};

call AIZ3_fnc_startImporter;
call AIZ3_fnc_startTelemetry;
diag_log format ["AIZ3_INIT %1 %2", AIZ3_apiVersion, worldName];
