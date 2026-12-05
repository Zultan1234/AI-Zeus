// AI ZEUS V008 - server additions (after V7)
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ7_loaded" && {!isNil "AIZ6_loaded"} };
call compile preprocessFileLineNumbers "aizeus8.sqf";
diag_log "AIZ8_INIT";
