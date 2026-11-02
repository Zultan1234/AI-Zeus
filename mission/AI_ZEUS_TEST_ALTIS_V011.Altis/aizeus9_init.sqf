// AI ZEUS V009 - server additions (after V8): buildings, ambience, default skill library
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ8_loaded" };
call compile preprocessFileLineNumbers "aizeus9.sqf";
diag_log "AIZ9_INIT";
