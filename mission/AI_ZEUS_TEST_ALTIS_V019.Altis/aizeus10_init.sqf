// AI ZEUS V010 - server additions (after V9): chat relay, rescue flow, action facts, tactics (LAMBS), new skills
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ9_loaded" };
call compile preprocessFileLineNumbers "aizeus10.sqf";
diag_log "AIZ10_INIT";
