// V026: loaded after every other AI Zeus file (needs V005/V011/V024/V025 helpers).
waitUntil { sleep 1; !isNil "AIZ25_fnc_mapJanitor" && {!isNil "AIZ24_fnc_place"} && {!isNil "AIZ11_fnc_mapDraw"} };
call compile preprocessFileLineNumbers "aizeus26.sqf";
systemChat "AI Zeus V026 helpers loaded";
