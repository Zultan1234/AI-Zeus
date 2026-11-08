// AI ZEUS V015 - server additions (after V014): ground awareness - scene contents and standing spots, guards a human
// Zeus would post, every new unit checked after it spawns, whole-footprint placement, local area map (compound, sheds,
// walls), vehicle placement inside / under / along / exact, vehicle replace, R2T camera rig.
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ14_fnc_compPlace" && {!isNil "AIZ14_fnc_factionApply"} && {!isNil "AIZ10_fnc_truckClass"} && {!isNil "AIZEUS_fnc_infClasses"} };
{
    private _code = preprocessFileLineNumbers _x;
    if (_code isEqualTo "") then { diag_log format ["AIZ5_DIAG ERROR: %1 missing", _x] } else { call compile _code };
} forEach ["aizeus15.sqf"];
if (isNil "AIZ15_fnc_compPlace" || {isNil "AIZ15_fnc_areaMap"} || {isNil "AIZ15_fnc_placeVeh"} || {isNil "AIZ15_fnc_checkUnit"}) then {
    diag_log "AIZ5_DIAG ERROR: V015 functions did not compile - see the script error above";
};
diag_log "AIZ5_DIAG V015 loaded: scene contents, standing spots, unit checks, footprints, area map, vehicle placement, R2T rig";
