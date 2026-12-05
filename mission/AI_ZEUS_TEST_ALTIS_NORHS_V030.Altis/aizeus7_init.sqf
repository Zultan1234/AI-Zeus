// AI ZEUS V007 - server additions (after V6)
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ6_loaded" && {!isNil "AIZ5_fnc_context"} };
call compile preprocessFileLineNumbers "aizeus7.sqf";
diag_log "AIZ7_INIT";
