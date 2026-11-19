// AI ZEUS V011 - server additions (after V10): location knowledge, decoration v3, map drawing, attach anything, surrender
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ10_loaded" && {!isNil "AIZ10_fnc_civilianLife"} };
call compile preprocessFileLineNumbers "aizeus11.sqf";
diag_log "AIZ11_INIT";
