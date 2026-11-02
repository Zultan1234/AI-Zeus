// AI ZEUS V006 - server additions (after V2, V3 runtime, V4 chat helper and V5)
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ5_fnc_placeGroup" && {!isNil "AIZ5_fnc_transport"} && {!isNil "AIZ5_comp"} };
call compile preprocessFileLineNumbers "aizeus6.sqf";
diag_log "AIZ6_INIT";
