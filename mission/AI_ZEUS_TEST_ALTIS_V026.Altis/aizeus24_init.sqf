// V024: loaded after every other AI Zeus file (it wraps V010/V013 functions and replaces V005's transport).
waitUntil { sleep 1; !isNil "AIZ23_fnc_attach" && {!isNil "AIZ13_fnc_clearSpot"} && {!isNil "AIZ10_fnc_hostageMark"} && {!isNil "AIZ5_fnc_transport"} };
call compile preprocessFileLineNumbers "aizeus24.sqf";
systemChat "AI Zeus V024 helpers loaded";
