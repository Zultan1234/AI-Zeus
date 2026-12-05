// V030: group-sized operations (unit limits); loaded last (server only).
if (!isServer) exitWith {};
waitUntil { sleep 1; !isNil "AIZ29_fnc_status" };
call compile preprocessFileLineNumbers "aizeus30.sqf";
systemChat "AI Zeus V030 helpers loaded";
