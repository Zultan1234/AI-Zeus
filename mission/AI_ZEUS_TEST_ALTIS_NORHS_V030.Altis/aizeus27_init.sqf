// V027: dashboard helpers; loaded after every other AI Zeus file.
waitUntil { sleep 1; !isNil "AIZ26_fnc_skill" };
call compile preprocessFileLineNumbers "aizeus27.sqf";
