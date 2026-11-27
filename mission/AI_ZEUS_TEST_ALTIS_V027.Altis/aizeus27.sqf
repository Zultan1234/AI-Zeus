/*
    AI Zeus V027 helpers (dashboard): the terrain map is drawn from the game once per terrain and cached by the agent.
      AIZ27_fnc_world        : [worldName, worldSize]
      AIZ27_fnc_terrainRow   : one row of terrain heights (ASL, metres; below 0 = sea) as "h,h,h,..."
      AIZ27_fnc_roadsCell    : the road pieces whose start lies in one square, as "x1 y1 x2 y2 t;..." (t: 1 main, 2 road, 3 track)
*/
AIZ27_fnc_world = { [worldName, worldSize] };

AIZ27_fnc_terrainRow = {
    params ["_y", "_step", "_n"];
    private _out = [];
    for "_i" from 0 to (_n - 1) do { _out pushBack (round (getTerrainHeightASL [_i * _step + _step / 2, _y])) };
    _out joinString ","
};

AIZ27_fnc_roadsCell = {
    params ["_x0", "_y0", "_size"];
    private _c = [_x0 + _size / 2, _y0 + _size / 2, 0];
    private _out = [];
    {
        private _i = getRoadInfo _x;
        private _t = toUpper (_i select 0);
        private _b = _i select 6; private _e = _i select 7;
        if ((count _b) >= 2 && {(count _e) >= 2}) then {
            if ((_b select 0) >= _x0 && {(_b select 0) < _x0 + _size} && {(_b select 1) >= _y0} && {(_b select 1) < _y0 + _size}) then {
                private _k = switch (true) do { case ((_t find "MAIN") >= 0): {1}; case ((_t find "TRACK") >= 0 || {(_t find "TRAIL") >= 0}): {3}; default {2} };
                _out pushBack format ["%1 %2 %3 %4 %5", round (_b select 0), round (_b select 1), round (_e select 0), round (_e select 1), _k];
            };
        };
    } forEach (_c nearRoads (_size * 0.72));
    _out joinString ";"
};

true
