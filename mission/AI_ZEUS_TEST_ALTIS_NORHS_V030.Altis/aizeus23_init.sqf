// V023: loaded after every other AI Zeus file (it wraps V014's passive function).
waitUntil { sleep 1; !isNil "AIZ14_fnc_passive" && {!isNil "AIZ11_fnc_objOf"} && {!isNil "AIZ5_fnc_event"} };
call compile preprocessFileLineNumbers "aizeus23.sqf";
systemChat "AI Zeus V023 helpers loaded";
