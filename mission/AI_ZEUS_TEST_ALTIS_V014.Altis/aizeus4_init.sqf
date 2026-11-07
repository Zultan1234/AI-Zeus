// AI ZEUS V4 - server additions (loaded after V2 and the V3 skill runtime)
if (!isServer) exitWith {};
waitUntil { !isNil "AIZ3_loaded" && {!isNil "AIZEUS_loaded"} };
call compile preprocessFileLineNumbers "aizeus4_chat.sqf";
diag_log "AIZ4_INIT";
