// V028: briefing page, time of day, stealth, undercover, NPC hearers; loaded last (server only).
if (!isServer) exitWith {};
waitUntil { sleep 1; !isNil "AIZ27_fnc_world" && {!isNil "AIZ26_fnc_skill"} && {!isNil "AIZ11_fnc_objOf"} };
call compile preprocessFileLineNumbers "aizeus28.sqf";
systemChat "AI Zeus V028 helpers loaded";
