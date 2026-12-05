// V029: the commander in the barracks, the hunt's getaway car, TFAR radio events, ACE support; loaded last (server only).
if (!isServer) exitWith {};
waitUntil { sleep 1; !isNil "AIZ28_fnc_hearers" && {!isNil "AIZ11_fnc_objOf"} && {!isNil "AIZ9_fnc_addHold"} };
call compile preprocessFileLineNumbers "aizeus29.sqf";
call compile preprocessFileLineNumbers "aizeus29_ace.sqf";
systemChat format ["AI Zeus V029 helpers loaded (TFAR %1, ACE %2)", AIZ29_tfar, AIZ29_ace];
