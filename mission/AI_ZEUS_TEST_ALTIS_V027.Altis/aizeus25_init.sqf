// V025: loaded after every other AI Zeus file (needs V005/V009/V013/V024 helpers).
waitUntil { sleep 1; !isNil "AIZ24_fnc_attach" && {!isNil "AIZ13_fnc_pickCls"} && {!isNil "AIZ5_fnc_key"} && {!isNil "AIZ3_fnc_visibleCount"} };
call compile preprocessFileLineNumbers "aizeus25.sqf";
systemChat "AI Zeus V025 helpers loaded";
