// AI ZEUS V020P - Curator prototype, stage P0 (loaded last from init.sqf). See aizeus20p.sqf for what it does.
if (!isServer) exitWith {};
// the switches are assigned AFTER the files that set their defaults: aizeus15.sqf assigns AIZ15_checkOn = true when
// it loads, aizeus_init.sqf assigns AIZEUS_autoCleanup = true. Setting them earlier would be overwritten.
waitUntil { !isNil "AIZ18_fnc_roster" && {!isNil "AIZ15_fnc_checkLoop"} && {!isNil "AIZ13_fnc_digInTick"} && {!isNil "AIZ3_fnc_json"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus20p.sqf"];
if (isNil "AIZP_fnc_status" || {isNil "AIZP_fnc_census"}) exitWith {
    diag_log "AIZ5_DIAG ERROR: V020P control plane did not compile - see the script error above";
};

// handoff M8: loop switches, set once at mission start
AIZ13_digIn = false;
AIZ15_checkOn = false;
AIZEUS_autoCleanup = false;
diag_log format ["AIZP_SWITCHES digIn=%1 unitCheck=%2 autoCleanup=%3 legacyImport=%4",
    missionNamespace getVariable ["AIZ13_digIn", true], AIZ15_checkOn, AIZEUS_autoCleanup,
    missionNamespace getVariable ["AIZ12_legacyImport", true]];
diag_log "AIZ5_DIAG V020P loaded: epoch, loop switches, status every 10 s, census every 60 s (read-only)";

// Each report runs as its own short script: a script error kills only that one report (and shows in the .rpt every
// 10 s), never the loop. Python treats a missing report as UNKNOWN and an error in these files as NOT ISOLATED.
[] spawn {
    [] spawn AIZP_fnc_census;
    private _lastCensus = time;
    while { true } do {
        [] spawn AIZP_fnc_status;
        [] spawn AIZP_fnc_situation;
        if (time - _lastCensus >= AIZP_censusEvery) then { [] spawn AIZP_fnc_census; _lastCensus = time };
        sleep AIZP_statusEvery;
    };
};
