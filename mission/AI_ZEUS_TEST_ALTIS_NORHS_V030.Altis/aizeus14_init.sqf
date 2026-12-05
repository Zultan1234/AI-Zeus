// AI ZEUS V014 - server additions (after V013): composition placement (fit / verify / repair), site scanner,
// measured buildings, faction packs, passive enemies, race courses, screen projection, puppet unstick.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ13_fnc_clearSpot" && {!isNil "AIZ13_fnc_life"} && {!isNil "AIZ12_fnc_sideClass"} && {!isNil "AIZ8_fnc_findClass"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus14.sqf"];
if (isNil "AIZ14_fnc_compPlace" || {isNil "AIZ14_fnc_siteScan"} || {isNil "AIZ14_fnc_factionApply"}) then {
    diag_log "AIZ5_DIAG ERROR: V014 functions did not compile - see the script error above";
};
diag_log "AIZ5_DIAG V014 loaded: compositions, sites, factions, passive enemies, courses, screen";
