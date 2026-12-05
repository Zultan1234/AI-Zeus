// AI ZEUS V014 - server additions (after V013):
//   * COMPOSITIONS: hand-made scenes (ZEC / ALiVE library, Eden / workshop .sqe) are FITTED to a site (rotation +
//     small shifts scored against buildings, walls, trees, roads and slope), spawned, VERIFIED (floating / buried /
//     inside a building) and REPAIRED - or rejected with a reason. Guards go into the towers, gates and guns.
//   * SITES: a scanner that measures an area once (open ground, clearings, courtyards, road segments with width and
//     shoulders, junctions, hills, landing zones, buildings with real size and floors); the agent caches it per map.
//   * BUILDINGS described by measurement (size, storeys, positions) - never "big white house" from a class name.
//   * FACTIONS: any loaded faction (RHS, 3CB, Project OPFOR...) can replace a side's soldiers and vehicles.
//   * PASSIVE enemies (hold fire, weapons lowered, talk), RACE COURSES, SCREEN projection for screenshots,
//     puppet unstick, vehicle-only class search.
if (!isServer) exitWith {};
AIZ14_loaded = true;

AIZ14_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ14_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

// ================================================================== BLOCKER GRID (fast "is something solid here")
// [center, radius] -> grid hashmap "cx_cy" -> [[obj, extent, soft]...]  (20 m cells)
AIZ14_fnc_grid = {
    params ["_c", "_r"];
    private _bl = [_c, _r] call AIZ13_fnc_blockers;
    private _g = createHashMap;
    {
        private _soft = _forEachIndex == 1;
        {
            _x params ["_o", "_e"];
            private _p = getPosATL _o;
            private _k = format ["%1_%2", floor ((_p select 0) / 20), floor ((_p select 1) / 20)];
            private _l = _g getOrDefault [_k, []];
            _l pushBack [_o, _e, _soft];
            _g set [_k, _l];
        } forEach _x;
    } forEach _bl;
    _g
};
// [grid, [x,y], reach] -> [hard, soft] lists near the point
AIZ14_fnc_gridNear = {
    params ["_g", "_p", ["_reach", 30]];
    private _hard = []; private _soft = [];
    private _cx = floor ((_p select 0) / 20); private _cy = floor ((_p select 1) / 20);
    private _n = ceil (_reach / 20);
    for "_i" from (_cx - _n) to (_cx + _n) do {
        for "_j" from (_cy - _n) to (_cy + _n) do {
            { if (_x select 2) then { _soft pushBack [_x select 0, _x select 1] } else { _hard pushBack [_x select 0, _x select 1] } } forEach (_g getOrDefault [format ["%1_%2", _i, _j], []]);
        };
    };
    [_hard, _soft]
};
// [grid, [x,y], free radius, soft too] -> true when nothing solid within the circle (17 sample points)
AIZ14_fnc_freeAt = {
    params ["_g", "_p", "_r", ["_softToo", true]];
    if (surfaceIsWater [_p select 0, _p select 1]) exitWith { false };
    private _near = [_g, _p, _r + 25] call AIZ14_fnc_gridNear;
    if (!_softToo) then { _near set [1, []] };
    [[_p select 0, _p select 1], _r, _near, false] call AIZ13_fnc_spotClear
};

// ================================================================== BUILDINGS, MEASURED
// [building] -> [displayName, sizeClass, [w, l, h], storeys, positions, exits, kind, ruin]
AIZ14_fnc_bldInfo = {
    params ["_b"];
    if (isNull _b) exitWith { [] };
    private _bb = boundingBoxReal _b;
    private _a = _bb select 0; private _c = _bb select 1;
    private _w = round (abs ((_c select 0) - (_a select 0))); private _l = round (abs ((_c select 1) - (_a select 1)));
    private _h = round (abs ((_c select 2) - (_a select 2)));
    private _bp = _b buildingPos -1;
    private _base = (getPosATL _b) select 2;
    private _levels = [];
    { private _lv = round ((((_b worldToModel _x) select 2) - ((_a select 2))) / 3); if !(_lv in _levels) then { _levels pushBack _lv } } forEach _bp;
    private _storeys = (count _levels) max 1;
    private _exits = 0;
    for "_i" from 0 to 12 do { if (((_b buildingExit _i) isNotEqualTo [0, 0, 0])) then { _exits = _exits + 1 } };
    private _area = _w * _l;
    private _size = if (_area < 70) then { "small" } else { if (_area < 170) then { "medium" } else { "large" } };
    private _t = toLower (typeOf _b);
    private _kind = switch (true) do {
        case ((["cargo", "mil_", "barracks", "bunker", "tower", "hbarrier"] findIf { (_t find _x) >= 0 }) >= 0): { "military" };
        case ((["shop", "store", "kiosk", "market"] findIf { (_t find _x) >= 0 }) >= 0): { "shop" };
        case ((["church", "chapel", "mosque"] findIf { (_t find _x) >= 0 }) >= 0): { "religious" };
        case ((["shed", "garage", "barn", "stable", "warehouse", "factory", "hangar"] findIf { (_t find _x) >= 0 }) >= 0): { "shed/industrial" };
        case ((["slum", "shack"] findIf { (_t find _x) >= 0 }) >= 0): { "shack" };
        default { "house" };
    };
    [getText (configFile >> "CfgVehicles" >> typeOf _b >> "displayName"), _size, [_w, _l, _h], _storeys, count _bp, _exits, _kind,
     (_t find "ruin") >= 0 || {damage _b > 0.6}]
};
// [key or [x,y]] -> {ok, info, text} : one honest line about the building
AIZ14_fnc_bldText = {
    params ["_k"];
    private _b = objNull;
    if (_k isEqualType "") then { _b = [_k] call AIZ5_fnc_obj; if (isNil "_b" || {!(_b isEqualType objNull)}) then { _b = objNull } };
    if (_k isEqualType []) then { _b = nearestBuilding [_k select 0, _k select 1, 0] };
    if (isNull _b) exitWith { ["NO_BUILDING"] call AIZ14_fnc_fail };
    private _i = [_b] call AIZ14_fnc_bldInfo;
    _i params ["_dn", "_size", "_dims", "_st", "_np", "_ex", "_kind", "_ruin"];
    private _txt = format ["%1-storey %2 %3, %4 x %5 m%6", _st, _size, _kind, (_dims select 0) max (_dims select 1), (_dims select 0) min (_dims select 1),
        if (_ruin) then { ", damaged / ruined" } else { "" }];
    createHashMapFromArray [["ok", true], ["text", _txt], ["storeys", _st], ["size", _size], ["pos", [getPosATL _b] call AIZ14_fnc_xy]]
};
// [object key] -> {ok, floor, of}: which storey an object (intel, hostage) is on
AIZ14_fnc_floorOf = {
    params ["_k"];
    private _o = [_k] call AIZ5_fnc_obj;
    if (isNil "_o" || {!(_o isEqualType objNull)} || {isNull _o}) exitWith { ["NOT_FOUND"] call AIZ14_fnc_fail };
    private _b = nearestBuilding _o;
    if (isNull _b || {(_b distance2D _o) > 25}) exitWith { createHashMapFromArray [["ok", true], ["floor", 0], ["of", 0], ["text", "outside, not in a building"]] };
    private _i = [_b] call AIZ14_fnc_bldInfo;
    private _bb = boundingBoxReal _b;
    private _z = ((_b worldToModel (ASLToAGL getPosASL _o)) select 2) - (((_bb select 0) select 2));
    private _fl = ((floor (_z / 3)) + 1) max 1;
    private _of = _i select 3;
    _fl = _fl min _of;
    private _word = if (_of <= 1) then { "ground floor (single storey)" } else { if (_fl == 1) then { "ground floor" } else { if (_fl == _of) then { format ["floor %1 of %2 (top floor)", _fl, _of] } else { format ["floor %1 of %2", _fl, _of] } } };
    createHashMapFromArray [["ok", true], ["floor", _fl], ["of", _of], ["text", _word]]
};

// ================================================================== SITES (measured once, cached by the agent)
// [center, radius, kinds] -> [[kind, [x,y], freeR, slope%, roadDist, roadWidth, dir, nearHouse, extra], ...]
AIZ14_fnc_siteScan = {
    params ["_c", ["_r", 400], ["_kinds", ["open", "courtyard", "clearing", "road", "junction", "hill", "lz", "building"]]];
    private _c2 = [_c select 0, _c select 1, 0];
    private _g = [_c2, _r] call AIZ14_fnc_grid;
    private _out = [];
    private _houses = (nearestObjects [_c2, ["House"], _r]) select { count (_x buildingPos -1) >= 1 };
    private _hDist = { params ["_p"]; private _d = 999; { _d = _d min ((_x distance2D _p) - ((sizeOf typeOf _x) / 2)) } forEach (_houses select { (_x distance2D _p) < 80 }); round (_d max 0) };
    private _slope = { params ["_p"]; private _n = surfaceNormal _p; round ((tan (acos ((_n select 2) min 1))) * 100) };
    private _road = { params ["_p"]; private _rs = _p nearRoads 120; if (_rs isEqualTo []) then { [999, 0] } else {
        private _best = _rs select 0; { if ((_x distance2D _p) < (_best distance2D _p)) then { _best = _x } } forEach _rs;
        private _ri = getRoadInfo _best; [round (_best distance2D _p), round (_ri select 1)] } };
    // open ground / courtyards / clearings / LZs: sampled points, the largest free circle at each
    if ((["open", "courtyard", "clearing", "lz"] findIf { _x in _kinds }) >= 0) then {
        private _n = 140;
        for "_i" from 1 to _n do {
            private _p = _c2 getPos [sqrt (random 1) * _r, random 360];
            if (!surfaceIsWater _p) then {
                private _fr = 0;
                { if (_fr == 0 && {[_g, _p, _x, true] call AIZ14_fnc_freeAt}) then { _fr = _x } } forEach [24, 16, 10, 7];
                if (_fr > 0 && {!isOnRoad _p}) then {
                    private _sl = [_p] call _slope;
                    private _hd = [_p] call _hDist;
                    private _rd = [_p] call _road;
                    private _hn = { (_x distance2D _p) < (_fr + 22) } count _houses;
                    private _trees = count (nearestTerrainObjects [_p, ["TREE", "SMALL TREE"], _fr + 18, false, true]);
                    private _kind = switch (true) do {
                        case (_hn >= 3 && {_fr <= 16}): { "courtyard" };
                        case (_trees >= 8 && {_hd > 60}): { "clearing" };
                        case (_fr >= 16 && {_sl <= 8}): { "lz" };
                        default { "open" };
                    };
                    if (_kind in _kinds || {"open" in _kinds}) then {
                        _out pushBack [_kind, [_p] call AIZ14_fnc_xy, _fr, _sl, _rd select 0, _rd select 1, 0, _hd, _trees];
                    };
                };
            };
        };
    };
    // road segments: width, straightness, free shoulders, bridges skipped; junctions
    if ("road" in _kinds || {"junction" in _kinds}) then {
        private _rs = _c2 nearRoads _r;
        private _taken = [];
        {
            private _rd = _x;
            private _ri = getRoadInfo _rd;
            private _p = getPosATL _rd;
            if (!(_ri select 8) && {!(_ri select 2)} && {(_taken findIf { (_x distance2D _p) < 60 }) < 0}) then {
                private _con = roadsConnectedTo _rd;
                private _dir = ((_ri select 6) getDir (_ri select 7));
                if (count _con >= 3 && {"junction" in _kinds}) then {
                    _taken pushBack _p;
                    _out pushBack ["junction", [_p] call AIZ14_fnc_xy, 0, [_p] call _slope, 0, round (_ri select 1), round _dir, [_p] call _hDist, count _con];
                } else {
                    if ("road" in _kinds && {count _con == 2}) then {
                        private _d1 = _rd getDir (_con select 0); private _d2 = _rd getDir (_con select 1);
                        private _straight = (abs ((((_d1 - _d2) + 540) mod 360) - 180)) > 150;
                        private _w = (_ri select 1) max 4;
                        private _left = [_g, _p getPos [_w / 2 + 4, _dir - 90], 4, false] call AIZ14_fnc_freeAt;
                        private _right = [_g, _p getPos [_w / 2 + 4, _dir + 90], 4, false] call AIZ14_fnc_freeAt;
                        if (_straight && {_left || _right}) then {
                            _taken pushBack _p;
                            _out pushBack ["road", [_p] call AIZ14_fnc_xy, 0, [_p] call _slope, 0, round _w, round _dir, [_p] call _hDist,
                                (if (_left) then { 1 } else { 0 }) + (if (_right) then { 2 } else { 0 })];
                        };
                    };
                };
            };
        } forEach _rs;
    };
    if ("hill" in _kinds) then {
        {
            private _p = _x select 0;
            _out pushBack ["hill", [_p] call AIZ14_fnc_xy, 0, [_p] call _slope, ([_p] call _road) select 0, 0, 0, [_p] call _hDist, round (getTerrainHeightASL _p)];
        } forEach (selectBestPlaces [_c2, _r, "hills - houses - (2 * sea)", 60, 4]);
    };
    if ("building" in _kinds) then {
        {
            private _i = [_x] call AIZ14_fnc_bldInfo;
            _out pushBack ["building", [getPosATL _x] call AIZ14_fnc_xy, 0, 0, ([getPosATL _x] call _road) select 0, 0, round getDir _x, 0,
                [_i select 1, _i select 2, _i select 3, _i select 4, _i select 5, _i select 6, _i select 7, typeOf _x]];
        } forEach (_houses select [0, 60]);
    };
    _out
};

// ================================================================== COMPOSITION PLACEMENT
AIZ14_upright = ["house", "cargo", "tower", "bunker", "shelter", "tent", "hangar", "container", "building", "shed", "toilet", "medevac",
    "watchtower", "flag", "antenna", "mast", "tank_", "fuelstation", "radar", "lamp", "light"];
AIZ14_guardSpots = ["tower", "bagbunker", "bunker", "bargate", "cargo_patrol", "hbarriertower", "watchtower", "checkpoint", "cargo_hq"];
AIZ14_compSeq = 0;
// rotate (dx, dy) by dir around the anchor
AIZ14_fnc_rot = { params ["_dx", "_dy", "_d"]; private _cs = cos _d; private _sn = sin _d; [_dx * _cs + _dy * _sn, -_dx * _sn + _dy * _cs] };

// [objects, anchor, dir, grid, road mode] -> [score (lower is better), blockedMajor, blockedMinor, onRoadMajor, slopeMax]
AIZ14_fnc_compScore = {
    params ["_objs", "_p", "_d", "_g", "_roadMode"];
    private _bm = 0; private _bn = 0; private _onRoad = 0; private _zs = [];
    {
        _x params ["_cls", "_dx", "_dy"];
        private _o = [_dx, _dy, _d] call AIZ14_fnc_rot;
        private _w = [(_p select 0) + (_o select 0), (_p select 1) + (_o select 1)];
        private _major = ((AIZ14_upright findIf { ((toLower _cls) find _x) >= 0 }) >= 0) || {((toLower _cls) find "hbarrier") >= 0} || {((toLower _cls) find "wall") >= 0};
        if (surfaceIsWater _w) then { _bm = _bm + 3 } else {
            private _near = [_g, _w, 30] call AIZ14_fnc_gridNear;
            if ([_w, [_near select 0, if (_major) then { _near select 1 } else { [] }], 0.5] call AIZ13_fnc_pointBlocked) then {
                if (_major) then { _bm = _bm + 1 } else { _bn = _bn + 1 };
            };
            if (_major && {!_roadMode} && {isOnRoad (_w + [0])}) then { _onRoad = _onRoad + 1 };
            _zs pushBack (getTerrainHeightASL _w);
        };
    } forEach _objs;
    private _dz = if (_zs isEqualTo []) then { 0 } else { (selectMax _zs) - (selectMin _zs) };
    [_bm * 10 + _bn * 2 + _onRoad * 4 + (_dz * 1.5), _bm, _bn, _onRoad, _dz]
};

// [name, objects [[cls,dx,dy,dz,dir(,side)]...], [x,y], dir (-1 = choose), mode (road|open|any), sideName, force,
//  people (-1 auto, 0 none, n), max shift m] -> {ok, key, pos, dir, placed, dropped, fixed, guards, group, shift, why}
AIZ14_fnc_compPlace = {
    params ["_name", "_objs", "_pos", ["_dir", -1], ["_mode", "open"], ["_sideName", "east"], ["_force", false], ["_people", -1], ["_maxShift", 40]];
    _objs = _objs select { isClass (configFile >> "CfgVehicles" >> (_x select 0)) && {!((_x select 0) isKindOf "CAManBase")} };
    if (_objs isEqualTo []) exitWith { ["NO_CLASSES: none of the composition's objects exist with the loaded mods"] call AIZ14_fnc_fail };
    private _side = if (toLower _sideName == "civilian") then { civilian } else { [_sideName] call AIZ5_fnc_sideOf };
    private _rad = 3;
    { _rad = _rad max ((sqrt (((_x select 1) ^ 2) + ((_x select 2) ^ 2))) + 1.5) } forEach _objs;
    private _p0 = [_pos select 0, _pos select 1, 0];
    private _roadMode = _mode == "road";
    private _g = [_p0, _rad + _maxShift] call AIZ14_fnc_grid;
    // FIT: rotations x small shifts, scored against buildings / walls / trees / roads / slope
    private _dirs = [];
    if (_dir >= 0) then { _dirs = [_dir, _dir + 180] } else { _dirs = [0, 45, 90, 135, 180, 225, 270, 315] };
    if (_roadMode) then {
        private _rs = _p0 nearRoads 30;
        if (_rs isNotEqualTo []) then {
            private _ri = getRoadInfo (_rs select 0);
            private _rd = (_ri select 6) getDir (_ri select 7);
            _dirs = [_rd, _rd + 90, _rd + 180, _rd + 270];
        };
    };
    private _shifts = [[0, 0]];
    { private _s = _x; { _shifts pushBack [_s, _x] } forEach [0, 60, 120, 180, 240, 300] } forEach ([8, 16, 26, 38] select { _x <= _maxShift });
    if (_roadMode) then { _shifts = [[0, 0], [8, 0], [8, 180], [16, 0], [16, 180]] };
    private _best = []; private _bestS = 1e9;
    {
        private _sh = _x;
        private _p = if ((_sh select 0) == 0) then { _p0 } else {
            if (_roadMode && {(_dirs select 0) >= 0}) then { _p0 getPos [_sh select 0, (_dirs select 0) + (_sh select 1)] } else { _p0 getPos [_sh select 0, _sh select 1] } };
        {
            private _s = [_objs, _p, _x, _g, _roadMode] call AIZ14_fnc_compScore;
            private _tot = (_s select 0) + (_sh select 0) * 0.15;
            if (_tot < _bestS) then { _bestS = _tot; _best = [_p, _x, _s] };
        } forEach _dirs;
        if (_bestS < 0.5) exitWith {};
    } forEach _shifts;
    if (_best isEqualTo []) exitWith { ["NO_FIT"] call AIZ14_fnc_fail };
    _best params ["_pp", "_dd", "_sc"];
    private _majors = { private _c = toLower (_x select 0); ((AIZ14_upright findIf { (_c find _x) >= 0 }) >= 0) || {(_c find "hbarrier") >= 0} || {(_c find "wall") >= 0} } count _objs;
    if ((_sc select 1) > ((_majors * 0.15) max 1) || {(_sc select 4) > (_rad * 0.45 + 2)}) exitWith {
        [format ["DOES_NOT_FIT: best spot still puts %1 buildings / barriers into houses, walls or trees (slope %2 m) - try another site",
            _sc select 1, round (_sc select 4)], [["score", round _bestS]]] call AIZ14_fnc_fail
    };
    if (!_force && {_side != civilian} && {(_side getFriend (call AIZ12_fnc_playersSide)) < 0.6} && {([_pp] call AIZ3_fnc_visibleCount) > 0}) exitWith {
        ["VISIBLE_TO_PLAYERS: hostile scenes are built out of sight - pick another site"] call AIZ14_fnc_fail
    };
    // SPAWN
    private _spawned = []; private _dropped = 0;
    {
        _x params ["_cls", "_dx", "_dy", ["_dz", 0], ["_odir", 0]];
        private _o2 = [_dx, _dy, _dd] call AIZ14_fnc_rot;
        private _w = [(_pp select 0) + (_o2 select 0), (_pp select 1) + (_o2 select 1), _dz];
        private _c = toLower _cls;
        private _major = ((AIZ14_upright findIf { (_c find _x) >= 0 }) >= 0) || {(_c find "hbarrier") >= 0} || {(_c find "wall") >= 0};
        private _near = [_g, _w, 30] call AIZ14_fnc_gridNear;
        if (!_major && {[_w, [_near select 0, []], 0.3] call AIZ13_fnc_pointBlocked}) then { _dropped = _dropped + 1 } else {
            private _o = createVehicle [_cls, _w, [], 0, "CAN_COLLIDE"];
            _o setDir (_odir + _dd);
            _o setPosATL _w;
            if (!_major && {!(_o isKindOf "AllVehicles")}) then { _o setVectorUp (surfaceNormal _w) };
            if (!(_o isKindOf "AllVehicles") && {!(_o isKindOf "StaticWeapon")} && {(_c find "fire") < 0} && {(_c find "lamp") < 0} && {(_c find "light") < 0}) then {
                _o enableSimulationGlobal false;
            };
            _o setVariable ["AIZ13_prop", true];
            _o setVariable ["AIZ14_comp", true];
            _spawned pushBack _o;
        };
    } forEach _objs;
    if (_spawned isEqualTo []) exitWith { ["NOTHING_PLACED"] call AIZ14_fnc_fail };
    // VERIFY + REPAIR: buried / floating objects back to the ground, small things inside houses removed
    private _fixed = 0;
    {
        private _o = _x;
        private _z = (getPosATL _o) select 2;
        private _want = 0;
        { if (toLower (typeOf _o) == toLower (_x select 0)) exitWith { _want = (_x select 3) } } forEach _objs;
        if (abs (_z - _want) > 0.7 && {_want < 0.3}) then { _o setPosATL [(getPosATL _o) select 0, (getPosATL _o) select 1, 0]; _fixed = _fixed + 1 };
    } forEach _spawned;
    // the main object holds the rest (one key deletes the whole scene)
    private _main = _spawned select 0;
    { if (((toLower typeOf _x) find "bargate") >= 0 || {((toLower typeOf _x) find "tower") >= 0} || {((toLower typeOf _x) find "cargo") >= 0}) exitWith { _main = _x } } forEach _spawned;
    _main setVariable ["AIZ9_objs", _spawned - [_main]];
    _main setVariable ["AIZ14_name", _name];
    private _key = [_main, "C"] call AIZ5_fnc_key;
    { _x addCuratorEditableObjects [_spawned, true] } forEach allCurators;
    // PEOPLE: guards in towers / bunkers / at gates, gunners on the static guns, a few more idling at the scene
    private _grp = grpNull; private _guards = 0;
    if (_side != civilian && {_people != 0}) then {
        _grp = createGroup [_side, true];
        private _want = if (_people > 0) then { _people } else { (2 + floor ((count _spawned) / 12)) min 8 };
        {
            private _o = _x;
            if (_guards < _want) then {
                if (_o isKindOf "StaticWeapon") then {
                    private _u = _grp createUnit [["%GUNNER", _side] call AIZ12_fnc_sideClass, getPosATL _o, [], 0, "CAN_COLLIDE"];
                    _u moveInGunner _o; _guards = _guards + 1;
                } else {
                    private _t = toLower typeOf _o;
                    if ((AIZ14_guardSpots findIf { (_t find _x) >= 0 }) >= 0) then {
                        private _bp = _o buildingPos -1;
                        private _spot = if (_bp isNotEqualTo []) then { private _hi = _bp select 0; { if ((_x select 2) > (_hi select 2)) then { _hi = _x } } forEach _bp; _hi }
                            else { (getPosATL _o) getPos [2.5, getDir _o + 180] };
                        private _u = _grp createUnit [["%MAN", _side] call AIZ12_fnc_sideClass, _spot, [], 0, "CAN_COLLIDE"];
                        _u setPosATL _spot; _u setDir (getDir _o);
                        _u disableAI "PATH";
                        if (_bp isEqualTo []) then { [_u] spawn { params ["_u"]; sleep 1; [_u, "guard"] call AIZ12_fnc_poseUnit } };
                        _guards = _guards + 1;
                    };
                };
            };
        } forEach _spawned;
        while { _guards < (_want min 3) } do {
            private _q = [_pp getPos [random (_rad * 0.6), random 360], 0.8, 8, -1, false, false] call AIZ13_fnc_clearSpot;
            if (_q isEqualTo []) exitWith {};
            private _u = _grp createUnit [["%MAN", _side] call AIZ12_fnc_sideClass, _q, [], 0, "CAN_COLLIDE"];
            [_u] spawn { params ["_u"]; sleep 1; [_u, selectRandom ["guard", "watch", "sit_ground", "civ_idle"]] call AIZ12_fnc_poseUnit };
            _guards = _guards + 1;
        };
        { _x setVariable ["AIZ5_owned", true] } forEach (units _grp);
        _grp setBehaviour "SAFE";
        { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    };
    AIZ14_compSeq = AIZ14_compSeq + 1;
    ["set_built", [["key", _key], ["name", _name], ["pos", [_pp] call AIZ14_fnc_xy], ["objects", count _spawned], ["guards", _guards]]] call AIZ12_fnc_ev;
    createHashMapFromArray [["ok", true], ["key", _key], ["pos", [_pp] call AIZ14_fnc_xy], ["dir", round _dd], ["placed", count _spawned],
        ["dropped", _dropped], ["fixed", _fixed], ["guards", _guards], ["group", if (isNull _grp) then { "" } else { [_grp, "P"] call AIZ5_fnc_key }],
        ["shift", round (_p0 distance2D _pp)], ["score", round _bestS], ["radius", round _rad]]
};

// [key, [[index, action, arg]...]] -> {ok, done}: repairs from a screenshot check (delete | ground | raise m | rotate deg | move [dx,dy])
AIZ14_fnc_compRepair = {
    params ["_key", "_ops"];
    private _main = [_key] call AIZ5_fnc_obj;
    if (isNil "_main" || {!(_main isEqualType objNull)} || {isNull _main}) exitWith { ["NOT_FOUND"] call AIZ14_fnc_fail };
    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
    private _done = 0;
    {
        _x params ["_i", "_act", ["_arg", 0]];
        if (_i >= 0 && {_i < count _all}) then {
            private _o = _all select _i;
            if (!isNull _o) then {
                switch (_act) do {
                    case "delete": { deleteVehicle _o };
                    case "ground": { _o setPosATL [(getPosATL _o) select 0, (getPosATL _o) select 1, 0]; _o setVectorUp (surfaceNormal getPosATL _o) };
                    case "raise": { _o setPosATL ((getPosATL _o) vectorAdd [0, 0, _arg]) };
                    case "rotate": { _o setDir ((getDir _o) + _arg) };
                    case "move": { _o setPosATL ((getPosATL _o) vectorAdd [_arg select 0, _arg select 1, 0]) };
                };
                _done = _done + 1;
            };
        };
    } forEach _ops;
    _main setVariable ["AIZ9_objs", (_main getVariable ["AIZ9_objs", []]) select { !isNull _x }];
    createHashMapFromArray [["ok", true], ["done", _done]]
};

// ================================================================== SCREEN (for screenshots: what is where on the host's screen)
// [[x,y] centre, radius, keys] -> {ok, cam, dir, objects [[index, key, class, sx, sy, dist]...]} (sx, sy 0..1 of the screen)
AIZ14_fnc_screenObjs = {
    params ["_c", ["_r", 60], ["_key", ""]];
    if (!hasInterface) exitWith { ["NO_INTERFACE: the server has no screen (dedicated)"] call AIZ14_fnc_fail };
    private _objs = [];
    if (_key isNotEqualTo "") then {
        private _m = [_key] call AIZ5_fnc_obj;
        if (!isNil "_m" && {_m isEqualType objNull} && {!isNull _m}) then { _objs = [_m] + (_m getVariable ["AIZ9_objs", []]) };
    } else { _objs = nearestObjects [[_c select 0, _c select 1, 0], ["All"], _r] select { !(_x isKindOf "Logic") } };
    private _out = [];
    {
        if (!isNull _x) then {
            private _s = worldToScreen (ASLToAGL ((getPosASL _x) vectorAdd [0, 0, 0.5]));
            if (_s isNotEqualTo []) then {
                private _sx = ((_s select 0) - safeZoneX) / safeZoneW; private _sy = ((_s select 1) - safeZoneY) / safeZoneH;
                if (_sx > 0 && {_sx < 1} && {_sy > 0} && {_sy < 1}) then {
                    _out pushBack [_forEachIndex, if (_key isEqualTo "") then { "" } else { _key }, typeOf _x, (round (_sx * 1000)) / 1000, (round (_sy * 1000)) / 1000,
                        round (_x distance (positionCameraToWorld [0, 0, 0]))];
                };
            };
        };
    } forEach (_objs select [0, 80]);
    createHashMapFromArray [["ok", true], ["cam", [positionCameraToWorld [0, 0, 0]] call AIZ14_fnc_xy], ["objects", _out],
        ["dir", round ((positionCameraToWorld [0, 0, 0]) getDir (positionCameraToWorld [0, 0, 10]))], ["menu", !isNull (findDisplay 49)]]
};

// ================================================================== FACTIONS
// [] -> [[sideName, factionClass, displayName, men], ...]  (factions with 6+ soldiers)
AIZ14_fnc_factions = {
    private _count = createHashMap;
    {
        private _f = getText (_x >> "faction");
        if (_f isNotEqualTo "" && {configName _x isKindOf "CAManBase"} && {getNumber (_x >> "side") in [0, 1, 2]}) then {
            _count set [_f, (_count getOrDefault [_f, 0]) + 1];
        };
    } forEach ("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles"));
    private _out = [];
    {
        private _cfg = configFile >> "CfgFactionClasses" >> _x;
        if (_y >= 6 && {isClass _cfg}) then {
            private _sd = ["east", "west", "independent"] select (([0, 1, 2] find (getNumber (_cfg >> "side"))) max 0);
            _out pushBack [_sd, _x, getText (_cfg >> "displayName"), _y];
        };
    } forEach _count;
    _out
};
AIZ14_tokens = createHashMap;     // side -> hashmap token -> [classes]
// [sideName, factionClass] -> {ok, roles {role: n}, vehicles {kind: n}} - the side's soldiers / vehicles / sets come from it
AIZ14_fnc_factionApply = {
    params ["_sideName", "_faction"];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _men = []; private _veh = [];
    {
        if (getText (_x >> "faction") == _faction) then {
            private _c = configName _x;
            if (_c isKindOf "CAManBase") then { _men pushBack _c } else { if (_c isKindOf "AllVehicles") then { _veh pushBack _c } };
        };
    } forEach ("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles"));
    if (count _men < 4) exitWith { ["FACTION_TOO_SMALL", [["men", count _men]]] call AIZ14_fnc_fail };
    private _role = {
        params ["_c"];
        private _t = toLower (getText (configFile >> "CfgVehicles" >> _c >> "displayName") + " " + _c);
        switch (true) do {
            case ((["pilot", "crew", "driver", "helicrew", "unarmed", "survivor", "diver", "uav"] findIf { (_t find _x) >= 0 }) >= 0): { "crew" };
            case ((["officer", "commander"] findIf { (_t find _x) >= 0 }) >= 0): { "officer" };
            case ((["squad leader", "sergeant", "_sl", " sl"] findIf { (_t find _x) >= 0 }) >= 0 && {(_t find "junior") < 0}): { "sl" };
            case ((["team leader", "junior sergeant", "_tl", "fireteam"] findIf { (_t find _x) >= 0 }) >= 0): { "tl" };
            case ((["(aa)", " aa", "_aa", "igla", "stinger", "strela", "manpad"] findIf { (_t find _x) >= 0 }) >= 0): { "aa" };
            case ((["asst", "assistant"] findIf { (_t find _x) >= 0 }) >= 0): { "aat" };
            case ((["rpg-26", "(lat)", "_lat", "light at", "m136", "at4", "rshg", "(rpg-18)"] findIf { (_t find _x) >= 0 }) >= 0): { "lat" };
            case ((["(at)", "_at", " at ", "anti-tank", "rpg", "javelin", "metis", "smaw", "maaws"] findIf { (_t find _x) >= 0 }) >= 0): { "at" };
            case ((["machinegun", "machine gun", "autorifle", "_ar", "_mg", "pkm", "m249", "m240", "rpk"] findIf { (_t find _x) >= 0 }) >= 0): { "ar" };
            case ((["grenadier", "_gl", "gp-25", "m203", "m320"] findIf { (_t find _x) >= 0 }) >= 0): { "gl" };
            case ((["medic", "corpsman", "life saver", "doctor"] findIf { (_t find _x) >= 0 }) >= 0): { "medic" };
            case ((["marksman", "sniper", "spotter", "dmr"] findIf { (_t find _x) >= 0 }) >= 0): { "marksman" };
            case ((["engineer", "sapper", "explosive", "mine", "repair"] findIf { (_t find _x) >= 0 }) >= 0): { "engineer" };
            default { "rifleman" };
        };
    };
    private _roles = createHashMap;
    { private _r = [_x] call _role; private _l = _roles getOrDefault [_r, []]; _l pushBack _x; _roles set [_r, _l] } forEach _men;
    private _get = { params ["_r", ["_alt", "rifleman"]]; private _l = _roles getOrDefault [_r, _roles getOrDefault [_alt, _roles getOrDefault ["rifleman", _men]]]; selectRandom _l };
    private _vk = createHashMap;
    {
        private _c = _x;
        private _k = switch (true) do {
            case (_c isKindOf "StaticWeapon"): {
                private _t = toLower _c;
                switch (true) do { case ((_t find "mortar") >= 0 || {(_t find "2b14") >= 0}): {"mortar"}; case ((_t find "aa") >= 0 || {(_t find "igla") >= 0} || {(_t find "zu23") >= 0} || {(_t find "stinger") >= 0}): {"static_aa"};
                    case ((_t find "at") >= 0 || {(_t find "tow") >= 0} || {(_t find "kornet") >= 0} || {(_t find "metis") >= 0} || {(_t find "spg") >= 0}): {"static_at"}; default {"hmg"} } };
            case (_c isKindOf "Helicopter"): { if ((count (getArray (configFile >> "CfgVehicles" >> _c >> "weapons"))) > 1) then { "heli_attack" } else { "heli" } };
            case (_c isKindOf "Plane"): { "plane" };
            case (_c isKindOf "Tank"): { if ((_c isKindOf "Tank_F") || {getNumber (configFile >> "CfgVehicles" >> _c >> "armor") > 600}) then { "tank" } else { "apc" } };
            case (_c isKindOf "Wheeled_APC_F" || {(toLower _c) find "btr" >= 0} || {(toLower _c) find "apc" >= 0}): { "apc" };
            case (_c isKindOf "Truck_F" || {(toLower _c) find "truck" >= 0} || {(toLower _c) find "ural" >= 0} || {(toLower _c) find "kamaz" >= 0} || {(toLower _c) find "fmtv" >= 0}): { "truck" };
            case (_c isKindOf "Car"): { "car" };
            case (_c isKindOf "Ship"): { "boat" };
            default { "" };
        };
        if (_k isNotEqualTo "") then { private _l = _vk getOrDefault [_k, []]; _l pushBack _c; _vk set [_k, _l] };
    } forEach _veh;
    // the side's group compositions (fireteam / squad / sentries / at_team) now use these soldiers
    private _sn = toLower _sideName;
    {
        _x params ["_comp", "_slots"];
        private _h = AIZ5_comp getOrDefault [_comp, createHashMap];
        _h set [_sn, _slots apply { [_x] call _get }];
        AIZ5_comp set [_comp, _h];
    } forEach [["fireteam", ["tl", "ar", "gl", "lat"]], ["squad", ["sl", "tl", "ar", "gl", "lat", "rifleman", "tl", "medic"]],
               ["sentries", ["rifleman", "rifleman"]], ["at_team", ["tl", "at", "aat"]]];
    // set tokens (%MAN %OFFICER %GUNNER %AA_MAN %AT_MAN %CAR %TRUCK %HMG %AA %AT %MORTAR)
    private _tk = createHashMap;
    { _tk set [_x select 0, _x select 1] } forEach [
        ["%MAN", (_roles getOrDefault ["rifleman", _men])], ["%OFFICER", (_roles getOrDefault ["officer", _roles getOrDefault ["sl", _men]])],
        ["%GUNNER", (_roles getOrDefault ["ar", _roles getOrDefault ["rifleman", _men]])], ["%AA_MAN", (_roles getOrDefault ["aa", []])],
        ["%AT_MAN", (_roles getOrDefault ["lat", _roles getOrDefault ["at", []]])], ["%CAR", (_vk getOrDefault ["car", []])],
        ["%TRUCK", (_vk getOrDefault ["truck", []])], ["%HMG", (_vk getOrDefault ["hmg", []])], ["%AA", (_vk getOrDefault ["static_aa", []])],
        ["%AT", (_vk getOrDefault ["static_at", []])], ["%MORTAR", (_vk getOrDefault ["mortar", []])]];
    AIZ14_tokens set [_sn, _tk];
    missionNamespace setVariable [format ["AIZ14_vehicles_%1", _sn], _vk];
    missionNamespace setVariable [format ["AIZ14_faction_%1", _sn], _faction];
    private _rc = createHashMap; { _rc set [_x, count _y] } forEach _roles;
    private _vc = createHashMap; { _vc set [_x, count _y] } forEach _vk;
    createHashMapFromArray [["ok", true], ["faction", _faction], ["side", _sn], ["roles", _rc], ["vehicles", _vc],
        ["sample", (_roles getOrDefault ["rifleman", _men]) select [0, 2]]]
};
// [sideName, kind] -> a vehicle class of the side's faction (or "")
AIZ14_fnc_factionVehicle = {
    params ["_sideName", "_kind"];
    private _vk = missionNamespace getVariable [format ["AIZ14_vehicles_%1", toLower _sideName], createHashMap];
    private _l = _vk getOrDefault [_kind, []];
    if (_l isEqualTo []) then { "" } else { selectRandom _l }
};
// tokens: faction first, then the V012 vanilla mapping
AIZ14_fnc_sideClassV12 = AIZ12_fnc_sideClass;
AIZ12_fnc_sideClass = {
    params ["_cls", "_side"];
    if ((_cls select [0, 1]) != "%") exitWith { _cls };
    private _sn = toLower str _side;
    if (_side == resistance) then { _sn = "independent" };
    private _l = ((AIZ14_tokens getOrDefault [_sn, createHashMap]) getOrDefault [_cls, []]);
    if (_l isNotEqualTo []) exitWith { selectRandom _l };
    [_cls, _side] call AIZ14_fnc_sideClassV12
};

// ================================================================== PASSIVE ENEMIES (amsid: "make enemies go passive - cool interactions")
// [group key, mode] mode: passive (hold fire, weapons lowered, ignore players) | parley (passive + leader faces the
// nearest player and waits to talk) | hostile (back to normal)
AIZ14_fnc_passive = {
    params ["_gk", ["_mode", "passive"]];
    private _g = [_gk] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ14_fnc_fail };
    private _us = (units _g) select { alive _x };
    if (_mode == "hostile") exitWith {
        { private _u = _x; { _u enableAI _x } forEach ["AUTOTARGET", "TARGET", "AUTOCOMBAT", "FSM"]; _u setCaptive false } forEach _us;
        _g setCombatMode "YELLOW"; _g setBehaviour "AWARE";
        _g setVariable ["AIZ14_passive", false];
        ["passive", [["group", _gk], ["mode", "hostile"]]] call AIZ12_fnc_ev;
        createHashMapFromArray [["ok", true], ["mode", "hostile"], ["men", count _us]]
    };
    _g setVariable ["AIZ14_passive", true];
    AIZ12_playGroups = AIZ12_playGroups - [_g];
    _g setVariable ["AIZ12_play", []];
    _g setCombatMode "BLUE"; _g setBehaviour "SAFE";
    {
        private _u = _x;
        { _u disableAI _x } forEach ["AUTOTARGET", "TARGET", "AUTOCOMBAT"];
        _u doWatch objNull;
        _u action ["WeaponOnBack", _u];
    } forEach _us;
    if (_mode == "parley") then {
        private _l = leader _g;
        private _pl = (allPlayers select { alive _x }) apply { [_x distance2D _l, _x] }; _pl sort true;
        if (_pl isNotEqualTo []) then { _l doWatch ((_pl select 0) select 1); _l setDir (_l getDir ((_pl select 0) select 1)) };
        doStop _l;
        if !(_l in AIZ5_npcs) then { AIZ5_npcs pushBack _l };
    };
    ["passive", [["group", _gk], ["mode", _mode]]] call AIZ12_fnc_ev;
    createHashMapFromArray [["ok", true], ["mode", _mode], ["men", count _us], ["leader", [leader _g, "N"] call AIZ5_fnc_key], ["name", name leader _g]]
};
// passive groups don't dig in or take cover
AIZ14_fnc_takeCoverV13 = AIZ13_fnc_takeCover;
AIZ13_fnc_takeCover = { params ["_g", "_threat"]; if (_g getVariable ["AIZ14_passive", false]) exitWith { 0 }; [_g, _threat] call AIZ14_fnc_takeCoverV13 };

// ================================================================== RACE COURSE (V013: "two fences are not a course")
// [[x,y] centre, dir, length m, width m] -> {ok, key, gates}: an oval of cones and tyre walls, start/finish line, slalom
AIZ14_fnc_course = {
    params ["_c", ["_dir", 0], ["_len", 300], ["_wid", 70]];
    _len = (_len max 80) min 900; _wid = (_wid max 30) min 250;
    private _p0 = [_c select 0, _c select 1, 0];
    private _cone = [["RoadCone_L_F", "RoadCone_F"]] call AIZ13_fnc_pickCls;
    private _tyre = [["Land_Tyres_F", "Land_Tyre_F"]] call AIZ13_fnc_pickCls;
    private _flag = [["Flag_Checkered_F", "FlagChecked_F", "Flag_White_F"]] call AIZ13_fnc_pickCls;
    private _objs = [];
    private _place = { params ["_cls", "_dx", "_dy", ["_d", 0]];
        private _o2 = [_dx, _dy, _dir] call AIZ14_fnc_rot;
        private _w = [(_p0 select 0) + (_o2 select 0), (_p0 select 1) + (_o2 select 1), 0];
        if (!surfaceIsWater _w && {_cls isNotEqualTo ""}) then {
            private _o = createVehicle [_cls, _w, [], 0, "CAN_COLLIDE"]; _o setDir (_dir + _d); _o setPosATL _w; _o setVariable ["AIZ13_prop", true];
            _objs pushBack _o;
        };
    };
    // the oval: two straights + two half circles, inner and outer edge
    private _half = _len / 2 - _wid / 2;
    private _rIn = _wid / 2 - 6; private _rOut = _wid / 2 + 6;
    for "_y" from (-_half) to _half step 12 do { { [_cone, _x, _y] call _place } forEach [-_rOut, -_rIn, _rIn, _rOut] };
    {
        private _cy = _x select 0; private _sgn = _x select 1;
        for "_a" from 0 to 180 step 15 do {
            { [if ((_a mod 45) == 0 && {_x == _rOut}) then { _tyre } else { _cone }, _x * (cos _a), _cy + _sgn * _x * (sin _a)] call _place } forEach [_rIn, _rOut];
        };
    } forEach [[_half, 1], [-_half, -1]];
    // slalom on one straight, start / finish line with flags
    for "_y" from (-_half + 20) to (_half - 20) step 18 do { [_cone, if (((_y + _half) mod 36) < 18) then { -_wid / 2 + 3 } else { -_wid / 2 - 3 }, _y] call _place };
    { [_flag, _x, 0] call _place } forEach [_rIn - 1, _rOut + 1];
    for "_xx" from _rIn to _rOut step 2 do { [_cone, _xx, 0] call _place };
    if (_objs isEqualTo []) exitWith { ["NO_CLASSES"] call AIZ14_fnc_fail };
    private _main = _objs select 0;
    _main setVariable ["AIZ9_objs", _objs - [_main]];
    { _x enableSimulationGlobal false } forEach (_objs select { !(_x isKindOf "AllVehicles") && {((toLower typeOf _x) find "flag") < 0} });
    createHashMapFromArray [["ok", true], ["key", [_main, "C"] call AIZ5_fnc_key], ["objects", count _objs], ["start", [_p0 getPos [_wid / 2, _dir + 90]] call AIZ14_fnc_xy]]
};

// ================================================================== PUPPET UNSTICK (V013: a posed worker never moved)
AIZ14_fnc_unstick = {
    params ["_k"];
    private _u = [_k] call AIZ12_fnc_unit;
    if (isNil "_u" || {isNull _u}) exitWith { ["NOT_FOUND"] call AIZ14_fnc_fail };
    private _why = format ["anim %1, attached %2, PATH %3, MOVE %4, ANIM %5, stance %6", animationState _u, !isNull attachedTo _u,
        _u checkAIFeature "PATH", _u checkAIFeature "MOVE", _u checkAIFeature "ANIM", unitPos _u];
    if (!isNil { _u getVariable "BIS_fnc_ambientAnim__animset" }) then { _u call BIS_fnc_ambientAnim__terminate };
    detach _u;
    [_u, ""] remoteExec ["switchMove", 0];
    { _u enableAI _x } forEach ["MOVE", "PATH", "ANIM", "FSM"];
    _u forceWalk false; _u setUnitPos "UP";
    _u setPosATL ((getPosATL _u) vectorAdd [0.3, 0.3, 0.1]);
    _u setVariable ["AIZ12_posed", false];
    createHashMapFromArray [["ok", true], ["was", _why]]
};

// ================================================================== CLASS SEARCH: vehicles are vehicles (V013: "Hunter" = a man)
AIZ14_fnc_findClassV8 = AIZ8_fnc_findClass;
AIZ8_fnc_findClass = {
    params ["_text", ["_kind", "any"], ["_max", 5]];
    if (_kind == "vehicle" && {isClass (configFile >> "CfgVehicles" >> _text)} && {_text isKindOf "CAManBase"}) exitWith { [] };
    [_text, _kind, _max] call AIZ14_fnc_findClassV8
};

diag_log "AIZ14: compositions, sites, buildings, factions, passive, course, screen loaded";
