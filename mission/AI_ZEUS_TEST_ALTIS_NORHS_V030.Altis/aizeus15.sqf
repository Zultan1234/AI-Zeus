// AI ZEUS V015 - GROUND AWARENESS (after the V014 playtest, 8 Nov 2026)
//   amsid: "u cant just put a bunch of comps and not have the ai know what is inside the comps"
//   - every scene knows what is in it (water tower, bunker with 2 floors, barracks...) and where a man can stand
//     (floors, roofs, tower tops - probed with ray casts, not guessed)
//   - guards go where a human Zeus would put them: marksmen up the towers, bunker men on the top floor, gunners on guns
//   - every new AI unit is checked 3 s after it spawns: under a floor / off its spot / wrong faction -> fixed
//   - a scene is only built where its WHOLE footprint is clear (V014 tested one point per object: Telos clipping)
//   - local area map: walls, sandbag lines, sheds with roofs, gates, helipads, enclosed compounds and their free space
//   - vehicles placed inside a compound / under a shed / along a wall / exactly where an old one stood (replace)
//   - R2T camera rig for the optional aizeus_r2t extension (the AI's own camera; the host's view never moves)

AIZ15_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ15_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };
AIZ15_fnc_compass = {
    params ["_b"];
    _b = (_b + 360) mod 360;
    ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"] select ((round (_b / 45)) mod 8)
};

// ================================================================== WHAT AN OBJECT IS (by meaning, not class name)
// [substring of the class (lower case), label, kind]   kind: tower | bunker | building | wall | gun | shed | tent | gate |
// helipad | net | prop | light
AIZ15_meanings = [
    ["watertower", "water tower", "tower"], ["water_tower", "water tower", "tower"], ["ttowerbig", "radio tower", "tower"],
    ["ttowersmall", "radio mast", "tower"], ["communication_f", "radio tower", "tower"], ["telek", "radio mast", "tower"],
    ["cargo_tower", "cargo tower (4 floors)", "tower"], ["cargo_patrol", "cargo watchtower", "tower"], ["hbarriertower", "HESCO watchtower", "tower"],
    ["watchtower", "watchtower", "tower"], ["lookout", "lookout tower", "tower"], ["guardtower", "guard tower", "tower"],
    ["mil_guardhouse", "guardhouse", "building"], ["cargo_hq", "cargo HQ (2 floors)", "bunker"], ["cargo_house", "cargo house", "building"],
    ["cargo_post", "cargo post (2 floors)", "bunker"], ["barracks", "barracks", "building"], ["bagbunker_tower", "sandbag bunker tower (2 floors)", "bunker"],
    ["bagbunker_large", "large sandbag bunker", "bunker"], ["bagbunker", "sandbag bunker", "bunker"], ["pillbox", "pillbox", "bunker"],
    ["bunker", "bunker", "bunker"], ["hbarrier_big", "tall HESCO wall", "wall"], ["hbarrier", "HESCO wall", "wall"], ["bagfence", "sandbag wall", "wall"],
    ["sandbag", "sandbag wall", "wall"], ["razorwire", "razor wire", "wall"], ["concrete_smallwall", "concrete wall", "wall"],
    ["cncbarrier", "concrete barrier", "wall"], ["cncwall", "concrete wall", "wall"], ["mil_wall", "military wall", "wall"], ["wall", "wall", "wall"],
    ["fence", "fence", "wall"], ["czechhedgehog", "tank trap", "wall"], ["bargate", "bar gate", "gate"], ["gate", "gate", "gate"],
    ["helipad", "helipad", "helipad"], ["hangar", "hangar", "shed"], ["shed", "shed", "shed"], ["shelter", "shelter", "shed"], ["carport", "carport", "shed"],
    ["canopy", "canopy", "shed"], ["medevac_house", "medical tent", "tent"], ["medevac", "medical tent", "tent"], ["tent", "tent", "tent"],
    ["camonet", "camo net", "net"], ["camo_net", "camo net", "net"], ["cargonet", "cargo net", "prop"], ["flag", "flag", "prop"],
    ["lamp", "lamp", "light"], ["portablelight", "work light", "light"], ["fuelstation", "fuel station", "building"], ["fuel", "fuel tank", "prop"],
    ["toilet", "toilet", "prop"], ["container", "container", "prop"], ["crate", "crate", "prop"], ["box", "box", "prop"], ["barrel", "barrel", "prop"],
    ["table", "table", "prop"], ["chair", "chair", "prop"], ["campfire", "campfire", "prop"], ["fireplace", "fire pit", "prop"]
];
AIZ15_fnc_meaning = {
    params ["_o"];
    private _c = toLower typeOf _o;
    private _i = AIZ15_meanings findIf { (_c find (_x select 0)) >= 0 };
    if (_i >= 0) exitWith { [(AIZ15_meanings select _i) select 1, (AIZ15_meanings select _i) select 2] };
    private _dn = getText (configFile >> "CfgVehicles" >> typeOf _o >> "displayName");
    if (_dn isEqualTo "") then { _dn = typeOf _o };
    if (_o isKindOf "StaticWeapon") exitWith { [_dn, "gun"] };
    if (_o isKindOf "AllVehicles") exitWith { [_dn, "vehicle"] };
    if (count (_o buildingPos -1) > 0) exitWith { [_dn, "building"] };
    private _bb = boundingBoxReal _o;
    private _h = abs ((_bb select 1 select 2) - (_bb select 0 select 2));
    [_dn, if (_h > 6) then { "tower" } else { "prop" }]
};

// ================================================================== WHERE A MAN CAN STAND
// [object] -> [[floor (0 = ground floor), posASL, "floor"|"top"]...]  floors from building positions; tops (roofs,
// tower platforms, the water tower's walkway) probed with ray casts from above: a flat surface of THIS object, 2.5 m+
// above the ground, with head room.
AIZ15_fnc_spots = {
    params ["_o"];
    if (isNull _o) exitWith { [] };
    private _cached = _o getVariable ["AIZ15_spots", []];
    if (_cached isNotEqualTo []) exitWith { _cached };
    private _out = [];
    private _gz = getTerrainHeightASL (getPosATL _o);
    {
        private _a = AGLToASL _x;
        _out pushBack [round (((_a select 2) - _gz) / 2.9), _a, "floor"];
    } forEach (_o buildingPos -1);
    private _bb = boundingBoxReal _o;
    _bb params ["_mn", "_mx"];
    private _h = (_mx select 2) - (_mn select 2);
    private _hiFloor = 0;
    { _hiFloor = _hiFloor max (((_x select 1) select 2) - _gz) } forEach _out;
    if (_h > 3.5 && {_hiFloor < (_h - 3)}) then {
        private _sx = ((_mx select 0) - (_mn select 0)) max 1; private _sy = ((_mx select 1) - (_mn select 1)) max 1;
        private _nx = (ceil (_sx / 1.0)) min 12; private _ny = (ceil (_sy / 1.0)) min 12;
        private _tops = [];
        for "_i" from 0 to _nx do {
            for "_j" from 0 to _ny do {
                private _mx0 = (_mn select 0) + _sx * (_i / (_nx max 1));
                private _my0 = (_mn select 1) + _sy * (_j / (_ny max 1));
                private _from = _o modelToWorldWorld [_mx0, _my0, (_mx select 2) + 1];
                private _to = [_from select 0, _from select 1, _gz + 0.5];
                private _hits = lineIntersectsSurfaces [_from, _to, objNull, objNull, true, 1, "GEOM", "NONE"];
                if (_hits isNotEqualTo []) then {
                    (_hits select 0) params ["_hp", "_hn", "_ho", "_hpar"];
                    if ((_ho == _o || {_hpar == _o}) && {(_hn select 2) > 0.85} && {((_hp select 2) - _gz) > 2.5}) then {
                        private _head = lineIntersectsSurfaces [_hp vectorAdd [0, 0, 0.15], _hp vectorAdd [0, 0, 1.9], objNull, objNull, true, 1, "GEOM", "NONE"];
                        if (_head isEqualTo [] && {(_tops findIf { (_x distance _hp) < 1.4 }) < 0}) then { _tops pushBack (_hp vectorAdd [0, 0, 0.05]) };
                    };
                };
            };
        };
        // the highest platforms first, at most 6
        _tops = _tops apply { [_x select 2, _x] }; _tops sort false;
        { _out pushBack [round ((((_x select 1) select 2) - _gz) / 2.9), _x select 1, "top"] } forEach (_tops select [0, 6]);
    };
    _o setVariable ["AIZ15_spots", _out];
    _out
};
// [object] -> highest standing spots first
AIZ15_fnc_bestSpots = {
    params ["_o", ["_n", 4]];
    private _s = ([_o] call AIZ15_fnc_spots) apply { [((_x select 1) select 2) + (if ((_x select 2) == "top") then { 0.5 } else { 0 }), _x] };
    _s sort false;
    (_s select [0, _n]) apply { _x select 1 }
};

// ================================================================== SCENE MANIFEST
// [main object, centre [x,y]] -> [[index, label, kind, side-of-scene, distance, floors, tops], ...] + props summary
AIZ15_fnc_manifest = {
    params ["_main", "_c"];
    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
    private _rows = []; private _props = createHashMap;
    {
        private _o = _x;
        if (!isNull _o) then {
            ([_o] call AIZ15_fnc_meaning) params ["_label", "_kind"];
            if (_kind in ["prop", "light", "net"]) then { _props set [_label, (_props getOrDefault [_label, 0]) + 1] } else {
                private _d = _c distance2D _o;
                private _side = if (_d < 4) then { "centre" } else { [_c getDir _o] call AIZ15_fnc_compass };
                private _sp = if (_kind in ["tower", "bunker", "building"]) then { [_o] call AIZ15_fnc_spots } else { [] };
                private _floors = []; { if !((_x select 0) in _floors) then { _floors pushBack (_x select 0) } } forEach (_sp select { (_x select 2) == "floor" });
                _rows pushBack [_forEachIndex, _label, _kind, _side, round _d, count _floors, { (_x select 2) == "top" } count _sp];
            };
        };
    } forEach _all;
    private _pl = []; { _pl pushBack [_x, _y] } forEach _props;
    _main setVariable ["AIZ15_manifest", _rows];
    [_rows, _pl]
};
// [key] -> {ok, name, rows, props, posted [[index, unit key, spot kind, floor]...]}
AIZ15_fnc_sceneInfo = {
    params ["_key"];
    private _main = [_key] call AIZ5_fnc_obj;
    if (isNil "_main" || {!(_main isEqualType objNull)} || {isNull _main}) exitWith { ["NOT_FOUND"] call AIZ15_fnc_fail };
    private _c = getPosATL _main;
    private _cc = _main getVariable ["AIZ15_centre", [_c select 0, _c select 1]];
    ([_main, _cc] call AIZ15_fnc_manifest) params ["_rows", "_props"];
    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
    private _posted = [];
    {
        private _u = _x;
        private _i = _u getVariable ["AIZ15_onIdx", -1];
        if (alive _u && {_i >= 0} && {(_u getVariable ["AIZ15_scene", ""]) == _key}) then {
            _posted pushBack [_i, [group _u, "P"] call AIZ5_fnc_key, _u getVariable ["AIZ15_spotKind", ""], _u getVariable ["AIZ15_floor", 0]];
        };
    } forEach allUnits;
    createHashMapFromArray [["ok", true], ["name", _main getVariable ["AIZ14_name", typeOf _main]], ["pos", [_cc] call AIZ15_fnc_xy], ["rows", _rows],
        ["props", _props], ["posted", _posted], ["count", count _all]]
};

// ================================================================== FOOTPRINT (the whole object, not its centre)
AIZ15_bb = createHashMap;
// [class] -> [[minX,minY,minZ],[maxX,maxY,maxZ]] (model space, cached; measured on a local throw-away copy)
AIZ15_fnc_bbOf = {
    params ["_cls"];
    private _k = toLower _cls;
    private _c = AIZ15_bb getOrDefault [_k, []];
    if (_c isNotEqualTo []) exitWith { _c };
    private _t = createVehicleLocal [_cls, [100 + random 50, 100 + random 50, 500], [], 0, "CAN_COLLIDE"];
    _t enableSimulation false;
    private _b = boundingBoxReal _t;
    deleteVehicle _t;
    _c = [_b select 0, _b select 1];
    AIZ15_bb set [_k, _c];
    _c
};
// [bbox, [x,y], dir, ignore objects, shrink m, heli] -> number of blocked tests (0 = the footprint is clear).
// Horizontal rays along the 4 edges and 2 diagonals at knee and chest height (walls, fences, sandbags: a vertical ray
// inside a thin wall crosses no surface) + vertical rays over the footprint (roofs, overhangs, sheds, other vehicles).
AIZ15_fnc_footBlocked = {
    params ["_bb", "_p", "_d", ["_ignore", []], ["_shrink", 0.3], ["_heli", false]];
    _bb params ["_mn", "_mx"];
    private _x0 = (_mn select 0) + _shrink; private _x1 = (_mx select 0) - _shrink;
    private _y0 = (_mn select 1) + _shrink; private _y1 = (_mx select 1) - _shrink;
    if (_x1 <= _x0) then { private _m = ((_mn select 0) + (_mx select 0)) / 2; _x0 = _m - 0.2; _x1 = _m + 0.2 };
    if (_y1 <= _y0) then { private _m = ((_mn select 1) + (_mx select 1)) / 2; _y0 = _m - 0.2; _y1 = _m + 0.2 };
    private _hgt = ((_mx select 2) - (_mn select 2)) max 1;
    private _lx0 = _x0; private _lx1 = _x1; private _ly0 = _y0; private _ly1 = _y1;
    if (_heli) then { _lx0 = _x0 * 0.3; _lx1 = _x1 * 0.3; _ly0 = _y0 * 0.75; _ly1 = _y1 * 0.75 };
    private _w = { params ["_mx0", "_my0"]; private _r = [_mx0, _my0, _d] call AIZ14_fnc_rot; [(_p select 0) + (_r select 0), (_p select 1) + (_r select 1)] };
    private _hit = {
        params ["_a", "_b"];
        private _h = lineIntersectsSurfaces [_a, _b, objNull, objNull, true, 4, "GEOM", "NONE"];
        (_h findIf { private _o = _x select 2; private _q = _x select 3; !isNull _o && {!(_o in _ignore)} && {!(_q in _ignore)} && {!(_o isKindOf "CAManBase")} && {!(_o isKindOf "Logic")} && {!([_o] call AIZ15_fnc_isBush)} }) >= 0
    };
    private _blocked = 0;
    private _corners = [[_lx0, _ly0], [_lx1, _ly0], [_lx1, _ly1], [_lx0, _ly1]] apply { _x call _w };
    {
        private _ht = _x;
        { _x params ["_i", "_j"];
            private _a = _corners select _i; private _b = _corners select _j;
            private _za = (getTerrainHeightASL _a) max (getTerrainHeightASL _b);
            if ([[_a select 0, _a select 1, _za + _ht], [_b select 0, _b select 1, _za + _ht]] call _hit) then { _blocked = _blocked + 1 };
        } forEach [[0, 1], [1, 2], [2, 3], [3, 0], [0, 2], [1, 3]];
    } forEach ([0.6, 1.6] select { _x < _hgt + 0.3 });
    private _nx = (ceil ((_x1 - _x0) / 1.5)) min 4; private _ny = (ceil ((_y1 - _y0) / 1.5)) min 4;
    for "_i" from 0 to _nx do {
        for "_j" from 0 to _ny do {
            private _q = [_x0 + (_x1 - _x0) * (_i / (_nx max 1)), _y0 + (_y1 - _y0) * (_j / (_ny max 1))] call _w;
            private _z = getTerrainHeightASL _q;
            private _zlo = if (_heli) then { _z + 3 } else { _z + 0.4 };
            if ([[_q select 0, _q select 1, _zlo], [_q select 0, _q select 1, _z + (_hgt min 6) + 0.1]] call _hit) then { _blocked = _blocked + 1 };
            if (surfaceIsWater _q) then { _blocked = _blocked + 1 };
        };
    };
    _blocked
};
AIZ15_fnc_isBush = { params ["_o"]; ((typeOf _o) isEqualTo "") && {(((getModelInfo _o) select 0) select [0, 2]) in ["b_", "c_"]} };
AIZ15_fnc_isMajor = {
    params ["_c"];
    _c = toLower _c;
    ((AIZ14_upright findIf { (_c find _x) >= 0 }) >= 0) || {(_c find "hbarrier") >= 0} || {(_c find "wall") >= 0} || {(_c find "bagbunker") >= 0}
};

// ================================================================== SCENE PLACEMENT V015
// Same contract as AIZ14_fnc_compPlace (the agent calls it by that name). Differences:
//  - the best 10 poses (rotation x shift, ranked by the V014 point score) get a FULL footprint test of every major
//    object; the first pose where all of them are clear wins. None clear -> DOES_NOT_FIT (no "15% may clip")
//  - people are placed AFTER the scene has settled (V014: guards created in the same frame fell through the barracks
//    floor), on measured spots, a human Zeus' way: gunners on guns, marksmen on tower tops, bunker men on the top floor
//  - the scene's manifest (what is in it, where a man can stand) comes back with the result
AIZ15_fnc_compPlace = {
    params ["_name", "_objs", "_pos", ["_dir", -1], ["_mode", "open"], ["_sideName", "east"], ["_force", false], ["_people", -1], ["_maxShift", 40]];
    _objs = _objs select { isClass (configFile >> "CfgVehicles" >> (_x select 0)) && {!((_x select 0) isKindOf "CAManBase")} };
    if (_objs isEqualTo []) exitWith { ["NO_CLASSES: none of the composition's objects exist with the loaded mods"] call AIZ15_fnc_fail };
    private _side = if (toLower _sideName == "civilian") then { civilian } else { [_sideName] call AIZ5_fnc_sideOf };
    private _rad = 3;
    { _rad = _rad max ((sqrt (((_x select 1) ^ 2) + ((_x select 2) ^ 2))) + 1.5) } forEach _objs;
    private _p0 = [_pos select 0, _pos select 1, 0];
    private _roadMode = _mode == "road";
    private _g = [_p0, _rad + _maxShift] call AIZ14_fnc_grid;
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
    // 1. rank every pose by the cheap point score
    private _poses = [];
    {
        private _sh = _x;
        private _p = if ((_sh select 0) == 0) then { _p0 } else {
            if (_roadMode && {(_dirs select 0) >= 0}) then { _p0 getPos [_sh select 0, (_dirs select 0) + (_sh select 1)] } else { _p0 getPos [_sh select 0, _sh select 1] } };
        {
            private _s = [_objs, _p, _x, _g, _roadMode] call AIZ14_fnc_compScore;
            _poses pushBack [(_s select 0) + (_sh select 0) * 0.15, _p, _x, _s];
        } forEach _dirs;
    } forEach _shifts;
    _poses sort true;
    // 2. full footprint test of the major objects on the best poses
    private _majorsList = _objs select { [_x select 0] call AIZ15_fnc_isMajor };
    { [_x select 0] call AIZ15_fnc_bbOf } forEach _majorsList;
    private _best = []; private _bestBlocked = 1e9; private _tested = 0;
    {
        _x params ["_tot", "_pp", "_dd", "_sc"];
        if (_tested < 10 && {(_sc select 4) <= (_rad * 0.45 + 2)}) then {
            _tested = _tested + 1;
            private _bl = 0;
            {
                _x params ["_cls", "_dx", "_dy", ["_dz", 0], ["_odir", 0]];
                if (_dz < 0.5) then {
                    private _o2 = [_dx, _dy, _dd] call AIZ14_fnc_rot;
                    _bl = _bl + ([[_cls] call AIZ15_fnc_bbOf, [(_pp select 0) + (_o2 select 0), (_pp select 1) + (_o2 select 1)], _odir + _dd, [], 0.35] call AIZ15_fnc_footBlocked);
                };
                if (_bl > 0 && {_bl >= _bestBlocked}) exitWith {};
            } forEach _majorsList;
            if (_bl < _bestBlocked) then { _bestBlocked = _bl; _best = [_pp, _dd, _sc] };
        };
        if (_bestBlocked == 0) exitWith {};
    } forEach _poses;
    if (_best isEqualTo [] || {_bestBlocked > 0}) exitWith {
        [format ["DOES_NOT_FIT: no spot within %1 m where the whole scene (%2 buildings / walls) stands clear of houses, walls, trees and vehicles - pick a smaller scene or another site",
            _maxShift, count _majorsList], [["blocked", _bestBlocked], ["tested", _tested]]] call AIZ15_fnc_fail
    };
    _best params ["_pp", "_dd", "_sc"];
    if (!_force && {_side != civilian} && {(_side getFriend (call AIZ12_fnc_playersSide)) < 0.6} && {([_pp] call AIZ3_fnc_visibleCount) > 0}) exitWith {
        ["VISIBLE_TO_PLAYERS: hostile scenes are built out of sight - pick another site"] call AIZ15_fnc_fail
    };
    // 3. spawn
    private _spawned = []; private _dropped = 0;
    {
        _x params ["_cls", "_dx", "_dy", ["_dz", 0], ["_odir", 0]];
        private _o2 = [_dx, _dy, _dd] call AIZ14_fnc_rot;
        private _w = [(_pp select 0) + (_o2 select 0), (_pp select 1) + (_o2 select 1), _dz];
        private _c = toLower _cls;
        private _major = [_cls] call AIZ15_fnc_isMajor;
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
    if (_spawned isEqualTo []) exitWith { ["NOTHING_PLACED"] call AIZ15_fnc_fail };
    private _fixed = 0;
    {
        private _o = _x;
        private _z = (getPosATL _o) select 2;
        private _want = 0;
        { if (toLower (typeOf _o) == toLower (_x select 0)) exitWith { _want = (_x select 3) } } forEach _objs;
        if (abs (_z - _want) > 0.7 && {_want < 0.3}) then { _o setPosATL [(getPosATL _o) select 0, (getPosATL _o) select 1, 0]; _fixed = _fixed + 1 };
    } forEach _spawned;
    private _main = _spawned select 0;
    { if (((toLower typeOf _x) find "bargate") >= 0 || {((toLower typeOf _x) find "tower") >= 0} || {((toLower typeOf _x) find "cargo") >= 0}) exitWith { _main = _x } } forEach _spawned;
    _main setVariable ["AIZ9_objs", _spawned - [_main]];
    _main setVariable ["AIZ14_name", _name];
    _main setVariable ["AIZ15_centre", [_pp select 0, _pp select 1]];
    private _key = [_main, "C"] call AIZ5_fnc_key;
    { _x addCuratorEditableObjects [_spawned, true] } forEach allCurators;
    // 4. let the buildings settle, then measure and post people
    sleep 1.5;
    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
    private _grp = grpNull; private _guards = 0; private _postNotes = [];
    if (_side != civilian && {_people != 0}) then {
        _grp = createGroup [_side, true];
        private _want = if (_people > 0) then { _people } else { (2 + floor ((count _spawned) / 12)) min 8 };
        _guards = [_grp, _all, _key, _pp, _want, _rad] call AIZ15_fnc_postPeople;
        { _x setVariable ["AIZ5_owned", true] } forEach (units _grp);
        _grp setBehaviour "SAFE";
        { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    };
    ([_main, [_pp select 0, _pp select 1]] call AIZ15_fnc_manifest) params ["_rows", "_props"];
    AIZ14_compSeq = AIZ14_compSeq + 1;
    ["set_built", [["key", _key], ["name", _name], ["pos", [_pp] call AIZ15_fnc_xy], ["objects", count _spawned], ["guards", _guards]]] call AIZ12_fnc_ev;
    createHashMapFromArray [["ok", true], ["key", _key], ["pos", [_pp] call AIZ15_fnc_xy], ["dir", round _dd], ["placed", count _spawned],
        ["dropped", _dropped], ["fixed", _fixed], ["guards", _guards], ["group", if (isNull _grp) then { "" } else { [_grp, "P"] call AIZ5_fnc_key }],
        ["shift", round (_p0 distance2D _pp)], ["score", round (_sc select 0)], ["radius", round _rad], ["rows", _rows], ["props", _props],
        ["posted", (units _grp) apply { [_x getVariable ["AIZ15_onIdx", -1], _x getVariable ["AIZ15_spotKind", ""], _x getVariable ["AIZ15_floor", 0]] }]]
};

// [group, scene objects, scene key, centre, how many, radius] -> men posted. Order of a human Zeus:
//  1 static guns get gunners  2 tower tops get marksmen (pairs)  3 bunkers / cargo posts: top floor first  4 gates
//  5 the rest stand around the centre
AIZ15_fnc_marksman = {
    params ["_side"];
    private _sn = toLower str _side; if (_side == resistance) then { _sn = "independent" };
    private _c = ["O_soldier_M_F", _sn] call AIZ15_fnc_roleClass;
    if (_c isEqualTo "") then { _c = switch (_side) do { case west: {"B_soldier_M_F"}; case resistance: {"I_Soldier_M_F"}; default {"O_soldier_M_F"} } };
    _c
};
AIZ15_fnc_postPeople = {
    params ["_grp", "_all", "_key", "_c", "_want", "_rad"];
    private _side = side _grp;
    private _n = 0;
    private _post = {
        params ["_cls", "_spot", "_idx", "_kind", "_floor", "_stance"];
        private _u = _grp createUnit [_cls, ASLToAGL _spot, [], 0, "CAN_COLLIDE"];
        _u setPosASL _spot;
        _u disableAI "PATH";
        _u setUnitPos _stance;
        _u setVariable ["AIZ15_spot", _spot];
        _u setVariable ["AIZ15_scene", _key];
        _u setVariable ["AIZ15_onIdx", _idx];
        _u setVariable ["AIZ15_spotKind", _kind];
        _u setVariable ["AIZ15_floor", _floor];
        _u setVariable ["AIZ5_owned", true];
        _u setDir (_c getDir _spot);
        _n = _n + 1;
        _u
    };
    // 1 guns
    { if (_n < _want && {_x isKindOf "StaticWeapon"} && {isNull gunner _x}) then {
        private _u = _grp createUnit [["%GUNNER", _side] call AIZ12_fnc_sideClass, getPosATL _x, [], 0, "CAN_COLLIDE"];
        _u moveInGunner _x; _u setVariable ["AIZ15_scene", _key]; _u setVariable ["AIZ15_onIdx", _forEachIndex]; _u setVariable ["AIZ15_spotKind", "gun"];
        _u setVariable ["AIZ5_owned", true]; _n = _n + 1;
    } } forEach _all;
    // 2 tower tops (marksmen), 3 bunkers top floor, then lower floors
    private _cands = [];
    {
        private _o = _x; private _oi = _forEachIndex;
        ([_o] call AIZ15_fnc_meaning) params ["_label", "_kind"];
        if (_kind in ["tower", "bunker", "building"]) then {
            {
                _x params ["_fl", "_sp", "_sk"];
                private _rank = switch (true) do {
                    case (_kind == "tower" && {_sk == "top"}): { 100 + _fl };
                    case (_kind == "tower"): { 80 + _fl };
                    case (_kind == "bunker"): { 60 + _fl * 5 };
                    default { 30 + _fl * 3 };
                };
                _cands pushBack [_rank, _sp, _oi, _sk, _fl, _kind];
            } forEach ([_o] call AIZ15_fnc_spots);
        };
    } forEach _all;
    _cands sort false;
    private _usedObj = createHashMap;
    {
        _x params ["_rank", "_sp", "_idx", "_sk", "_fl", "_kind"];
        // at most 2 men per structure (a pair), 1 per spot, spots 1.2 m apart
        if (_n < _want && {(_usedObj getOrDefault [_idx, 0]) < 2}) then {
            private _cls = if (_kind == "tower" || {_fl >= 2}) then { [_side] call AIZ15_fnc_marksman } else { ["%MAN", _side] call AIZ12_fnc_sideClass };
            [_cls, _sp, _idx, _sk, _fl, if (_sk == "top" || {_kind == "bunker"}) then { "MIDDLE" } else { "UP" }] call _post;
            _usedObj set [_idx, (_usedObj getOrDefault [_idx, 0]) + 1];
        };
    } forEach _cands;
    // 4 gates
    { if (_n < _want && {((toLower typeOf _x) find "bargate") >= 0}) then {
        private _q = AGLToASL ((getPosATL _x) getPos [3, getDir _x + 90]);
        private _u = [["%MAN", _side] call AIZ12_fnc_sideClass, _q, _forEachIndex, "gate", 0, "UP"] call _post;
        [_u] spawn { params ["_u"]; sleep 1; [_u, "guard"] call AIZ12_fnc_poseUnit };
    } } forEach _all;
    // 5 the rest around the centre, on clear ground
    while { _n < (_want min 3) } do {
        private _q = [[_c select 0, _c select 1, 0] getPos [random (_rad * 0.6), random 360], 0.8, 8, -1, false, false] call AIZ13_fnc_clearSpot;
        if (_q isEqualTo []) exitWith {};
        if (count _q == 2) then { _q = [_q select 0, _q select 1, 0] };    // V025: clearSpot gives [x,y]
        private _u = [["%MAN", _side] call AIZ12_fnc_sideClass, AGLToASL _q, -1, "ground", 0, "UP"] call _post;
        _u setVariable ["AIZ15_spot", []];
        _u enableAI "PATH";
        [_u] spawn { params ["_u"]; sleep 1; [_u, selectRandom ["guard", "watch", "sit_ground", "civ_idle"]] call AIZ12_fnc_poseUnit };
    };
    _n
};

// [unit / group key, scene key, index, "top"|"floor N"|"highest"] -> {ok, moved}: put men on a named spot of a scene
// object ("put the snipers on the water tower")
AIZ15_fnc_toSpot = {
    params ["_who", "_key", ["_idx", -1], ["_which", "highest"]];
    private _units = [];
    private _o = objNull;
    private _m = [_who] call AIZ5_fnc_obj;
    if (!isNil "_m" && {_m isEqualType objNull} && {!isNull _m}) then { _units = [_m] } else {
        private _g = [_who] call AIZ10_fnc_grp;
        if (!isNull _g) then { _units = (units _g) select { alive _x } };
    };
    if (_units isEqualTo []) exitWith { ["UNITS_NOT_FOUND"] call AIZ15_fnc_fail };
    private _main = [_key] call AIZ5_fnc_obj;
    if (isNil "_main" || {!(_main isEqualType objNull)} || {isNull _main}) exitWith { ["SCENE_NOT_FOUND"] call AIZ15_fnc_fail };
    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
    if (_idx < 0 || {_idx >= count _all}) exitWith { ["NO_SUCH_OBJECT", [["count", count _all]]] call AIZ15_fnc_fail };
    _o = _all select _idx;
    private _sp = [_o] call AIZ15_fnc_spots;
    if (_which == "top") then { _sp = _sp select { (_x select 2) == "top" } };
    if ((_which find "floor") == 0) then { private _f = parseNumber (_which select [6]); _sp = _sp select { (_x select 0) == _f } };
    if (_sp isEqualTo []) exitWith { ["NO_SPOT: that object has no place to stand there", [["spots", count ([_o] call AIZ15_fnc_spots)]]] call AIZ15_fnc_fail };
    private _sorted = _sp apply { [((_x select 1) select 2), _x] }; _sorted sort false;
    private _moved = 0;
    {
        private _s = (_sorted select (_forEachIndex mod (count _sorted))) select 1;
        _s params ["_fl", "_pos", "_sk"];
        moveOut _x;
        _x setPosASL (_pos vectorAdd [(_forEachIndex mod 2) * 0.7, 0, 0]);
        _x disableAI "PATH";
        _x setUnitPos (if (_sk == "top") then { "MIDDLE" } else { "UP" });
        _x setVariable ["AIZ15_spot", _pos vectorAdd [(_forEachIndex mod 2) * 0.7, 0, 0]];
        _x setVariable ["AIZ15_scene", _key]; _x setVariable ["AIZ15_onIdx", _idx]; _x setVariable ["AIZ15_spotKind", _sk]; _x setVariable ["AIZ15_floor", _fl];
        _x setVariable ["AIZ15_chk", false]; _x setVariable ["AIZ15_seen", time];
        _moved = _moved + 1;
    } forEach _units;
    createHashMapFromArray [["ok", true], ["moved", _moved], ["object", ([_o] call AIZ15_fnc_meaning) select 0], ["spots", count _sp]]
};

// ================================================================== EVERY NEW AI UNIT IS CHECKED (3 s after it appears)
//  - off its measured spot by > 1.2 m (fell through a floor, slid off a roof) -> put back once, then the next spot
//  - standing UNDER a floor (a surface between its eyes and its feet: V014 "the enemies are under the barracks") ->
//    lifted onto that floor
//  - wrong faction (a hard-coded vanilla class from an old spawn path while the side uses RHS) -> swapped for the
//    same role of the side's faction, same group, same place
AIZ15_fnc_menOf = {
    params ["_sn"];
    private _fac = missionNamespace getVariable [format ["AIZ14_faction_%1", _sn], ""];
    if (_fac isEqualTo "") exitWith { [] };
    private _cache = missionNamespace getVariable [format ["AIZ15_men_%1", _sn], []];
    if (_cache isNotEqualTo [] && {(_cache select 0) == _fac}) exitWith { _cache select 1 };
    private _men = (("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles")) select { getText (_x >> "faction") == _fac && {(configName _x) isKindOf "CAManBase"} }) apply { configName _x };
    missionNamespace setVariable [format ["AIZ15_men_%1", _sn], [_fac, _men]];
    _men
};
AIZ15_fnc_roleClass = {
    params ["_old", "_sn"];
    private _men = [_sn] call AIZ15_fnc_menOf;
    if (_men isEqualTo []) exitWith { "" };
    private _t = toLower (_old + " " + getText (configFile >> "CfgVehicles" >> _old >> "displayName"));
    private _keys = switch (true) do {
        case ((["sniper", "marksman", "spotter"] findIf { (_t find _x) >= 0 }) >= 0): { ["sniper", "marksman", "dmr", "spotter"] };
        case ((["medic", "corpsman"] findIf { (_t find _x) >= 0 }) >= 0): { ["medic"] };
        case ((["_lat", "(lat)", "light at"] findIf { (_t find _x) >= 0 }) >= 0): { ["_lat", "lat", "rpg"] };
        case ((["_at", "(at)", "anti-tank"] findIf { (_t find _x) >= 0 }) >= 0): { ["_at", "at", "rpg"] };
        case ((["_ar", "autorifle", "machinegun", "_mg"] findIf { (_t find _x) >= 0 }) >= 0): { ["_ar", "machinegun", "_mg", "pkm", "m249"] };
        case ((["officer", "commander"] findIf { (_t find _x) >= 0 }) >= 0): { ["officer", "commander"] };
        case ((["crew", "pilot", "driver"] findIf { (_t find _x) >= 0 }) >= 0): { ["crew", "pilot", "driver"] };
        case ((["engineer", "repair", "explosive"] findIf { (_t find _x) >= 0 }) >= 0): { ["engineer", "sapper"] };
        default { ["rifleman", "_rifleman", "soldier"] };
    };
    private _l = _men select { private _m = toLower (_x + " " + getText (configFile >> "CfgVehicles" >> _x >> "displayName")); (_keys findIf { (_m find _x) >= 0 }) >= 0 };
    if (_l isEqualTo []) then { _l = _men select { ((toLower _x) find "rifleman") >= 0 } };
    if (_l isEqualTo []) then { _l = _men };
    selectRandom _l
};
// [unit] -> the replacement (or the unit itself)
AIZ15_fnc_swapFaction = {
    params ["_u"];
    private _sn = toLower str (side group _u);
    if (side group _u == resistance) then { _sn = "independent" };
    private _fac = missionNamespace getVariable [format ["AIZ14_faction_%1", _sn], ""];
    if (_fac isEqualTo "" || {getText (configFile >> "CfgVehicles" >> typeOf _u >> "faction") == _fac}) exitWith { _u };
    private _cls = [typeOf _u, _sn] call AIZ15_fnc_roleClass;
    if (_cls isEqualTo "") exitWith { _u };
    private _g = group _u;
    private _veh = vehicle _u;
    private _role = assignedVehicleRole _u;
    private _pos = getPosASL _u; private _dir = getDir _u; private _stance = unitPos _u;
    private _vars = ["AIZ15_spot", "AIZ15_scene", "AIZ15_onIdx", "AIZ15_spotKind", "AIZ15_floor", "AIZ10_shots"] apply { [_x, _u getVariable _x] };
    private _lead = leader _g == _u;
    private _n = _g createUnit [_cls, ASLToAGL _pos, [], 0, "CAN_COLLIDE"];
    { _x params ["_k", "_v"]; if (!isNil "_v") then { _n setVariable [_k, _v] } } forEach _vars;
    _n setVariable ["AIZ5_owned", true];
    _n setSkill (skill _u);
    if (!(_u checkAIFeature "PATH")) then { _n disableAI "PATH" };
    if (_veh != _u) then {
        _veh deleteVehicleCrew _u;
        switch (toLower (_role param [0, ""])) do {
            case "driver": { _n moveInDriver _veh };
            case "turret": { _n moveInTurret [_veh, _role select 1] };
            default { _n moveInCargo _veh };
        };
    } else {
        deleteVehicle _u;
        _n setPosASL _pos; _n setDir _dir; _n setUnitPos _stance;
    };
    if (_lead) then { _g selectLeader _n };
    { _x addCuratorEditableObjects [[_n], true] } forEach allCurators;
    _n
};
AIZ15_fnc_checkUnit = {
    params ["_u"];
    private _notes = [];
    if (!alive _u) exitWith { _notes };
    // faction first (it replaces the unit)
    if (!isPlayer _u && {side group _u != civilian} && {!captive _u} && {(_u getVariable ["AIZ5_name", ""]) isEqualTo ""} && {(_u getVariable ["AIZ5_key", ""]) isEqualTo ""} && {!(_u in AIZ5_npcs)}) then {
        private _n = [_u] call AIZ15_fnc_swapFaction;
        if (_n != _u) then { _notes pushBack format ["faction %1 -> %2", typeOf _u, typeOf _n]; _u = _n };
    };
    if (vehicle _u == _u) then {
        private _spot = _u getVariable ["AIZ15_spot", []];
        private _p = getPosASL _u;
        if (_spot isNotEqualTo [] && {(_p distance _spot) > 1.2}) then {
            if (_u getVariable ["AIZ15_reset", false]) then {
                // fell twice from this spot -> the next spot of the same object, else stand on the ground beside it
                private _key = _u getVariable ["AIZ15_scene", ""]; private _idx = _u getVariable ["AIZ15_onIdx", -1];
                private _main = [_key] call AIZ5_fnc_obj;
                private _alt = [];
                if (!isNil "_main" && {_main isEqualType objNull} && {!isNull _main} && {_idx >= 0}) then {
                    private _all = [_main] + (_main getVariable ["AIZ9_objs", []]);
                    if (_idx < count _all) then { _alt = (([_all select _idx] call AIZ15_fnc_spots) select { ((_x select 1) distance _spot) > 1.2 }) apply { _x select 1 } };
                };
                if (_alt isNotEqualTo []) then { _u setPosASL (_alt select 0); _u setVariable ["AIZ15_spot", _alt select 0]; _notes pushBack "moved to another spot (the first one did not hold)" }
                else { _u setVariable ["AIZ15_spot", []]; _u enableAI "PATH"; _notes pushBack "spot did not hold - left on the ground" };
            } else {
                _u setPosASL _spot; _u setVariable ["AIZ15_reset", true];
                _notes pushBack format ["back on its spot (was %1 m off)", round (_p distance _spot)];
                _u setVariable ["AIZ15_chk", false]; _u setVariable ["AIZ15_seen", time];
            };
        } else {
            // under a floor: something solid between the eyes and the feet, well above the feet
            private _eye = eyePos _u;
            private _h = lineIntersectsSurfaces [_eye, _p vectorAdd [0, 0, -0.1], _u, objNull, true, 1, "GEOM", "NONE"];
            if (_h isNotEqualTo []) then {
                private _hp = (_h select 0) select 0; private _ho = (_h select 0) select 2;
                if (!isNull _ho && {!(_ho isKindOf "CAManBase")} && {((_hp select 2) - (_p select 2)) > 0.4}) then {
                    _u setPosASL (_hp vectorAdd [0, 0, 0.05]);
                    _u setVariable ["AIZ15_spot", _hp vectorAdd [0, 0, 0.05]];
                    _notes pushBack format ["was under the floor of %1 - lifted onto it", ([_ho] call AIZ15_fnc_meaning) select 0];
                };
            };
        };
    };
    if (_notes isNotEqualTo []) then {
        ["unit_fixed", [["group", [group _u, "P"] call AIZ5_fnc_key], ["class", typeOf _u], ["notes", _notes joinString "; "], ["pos", [getPosATL _u] call AIZ15_fnc_xy]]] call AIZ12_fnc_ev;
    };
    _notes
};
AIZ15_checkOn = true;
AIZ15_fnc_checkLoop = {
    while { true } do {
        sleep 2;
        if (AIZ15_checkOn) then {
            {
                private _u = _x;
                if (_u getVariable ["AIZ5_owned", false] && {!(_u getVariable ["AIZ15_chk", false])}) then {
                    private _t = _u getVariable ["AIZ15_seen", -1];
                    if (_t < 0) then { _u setVariable ["AIZ15_seen", time] } else {
                        if ((time - _t) >= 3) then { _u setVariable ["AIZ15_chk", true]; [_u] call AIZ15_fnc_checkUnit };
                    };
                };
            } forEach (allUnits select { alive _x && {!isPlayer _x} });
        };
    };
};
// [sideName, centre, radius] -> {ok, swapped}: mission-placed units of a side become the side's faction ("the ones in
// the HQ are still vanilla")
AIZ15_fnc_factionConvert = {
    params ["_sideName", "_c", ["_r", 300]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _n = 0;
    {
        if (side group _x == _side && {!isPlayer _x} && {alive _x} && {!captive _x} && {(_x getVariable ["AIZ5_name", ""]) isEqualTo ""} && {(_x getVariable ["AIZ5_key", ""]) isEqualTo ""}) then {
            private _new = [_x] call AIZ15_fnc_swapFaction;
            if (_new != _x) then { _n = _n + 1 };
        };
    } forEach (allUnits select { (_x distance2D _c) < _r });
    createHashMapFromArray [["ok", true], ["swapped", _n]]
};
// the old spawn paths with hard-coded vanilla classes ask the faction first
AIZ15_fnc_truckClassV10 = AIZ10_fnc_truckClass;
AIZ10_fnc_truckClass = {
    params ["_side"];
    private _sn = toLower str _side; if (_side == resistance) then { _sn = "independent" };
    private _c = [_sn, "truck"] call AIZ14_fnc_factionVehicle;
    if (_c isEqualTo "") then { [_side] call AIZ15_fnc_truckClassV10 } else { _c }
};
AIZ15_fnc_infClassesV0 = AIZEUS_fnc_infClasses;
AIZEUS_fnc_infClasses = {
    params ["_side"];
    private _sn = toLower str _side; if (_side == resistance) then { _sn = "independent" };
    if (([_sn] call AIZ15_fnc_menOf) isEqualTo []) exitWith { [_side] call AIZ15_fnc_infClassesV0 };
    ((["%MAN", "%GUNNER", "%AT_MAN", "%MAN"] apply { [_x, _side] call AIZ12_fnc_sideClass }) select { (_x select [0, 1]) != "%" && {_x isNotEqualTo ""} })
};

// ================================================================== LOCAL AREA MAP (compound scale)
// [centre [x,y], radius, reference [x,y]] -> {ok, compound, walls, sheds, gates, helipads, buildings, vehicles, objects}
// Objects keep ids A1, A2... (AIZ15_area) so the agent can say "under shed A4" / "along wall A7".
AIZ15_area = [];
AIZ15_fnc_isWall = { params ["_c"]; _c = toLower _c; (["wall", "fence", "hbarrier", "bagfence", "sandbag", "concrete", "cncbarrier", "cncwall", "razorwire", "barrier", "czechhedgehog", "net_fence", "mil_wall", "stone_8m", "stone_4m"] findIf { (_c find _x) >= 0 }) >= 0 };
AIZ15_fnc_isShed = { params ["_c"]; _c = toLower _c; (["shed", "shelter", "carport", "canopy", "hangar", "garage", "carservice", "tank_shelter"] findIf { (_c find _x) >= 0 }) >= 0 };
AIZ15_fnc_areaMap = {
    params ["_c", ["_r", 90], ["_ref", []]];
    if (_ref isEqualTo []) then { _ref = _c };
    private _c3 = [_c select 0, _c select 1, 0];
    private _objs = (nearestObjects [_c3, [], _r, true]) select {
        !(_x isKindOf "CAManBase") && {!(_x isKindOf "Logic")} && {!(_x isKindOf "#mark")} && {!isObjectHidden _x} && {(typeOf _x) isNotEqualTo ""}
    };
    AIZ15_area = [];
    private _walls = []; private _sheds = []; private _gates = []; private _pads = []; private _blds = []; private _vehs = [];
    // occupancy grid, 2.5 m cells: 2 = wall, 1 = other solid
    private _cell = 2.5;
    private _n = ceil ((_r * 2) / _cell);
    private _ox = (_c select 0) - _r; private _oy = (_c select 1) - _r;
    private _occ = createHashMap;
    private _mark = {
        params ["_o", "_v"];
        private _bb = boundingBoxReal _o; _bb params ["_mn", "_mx"];
        private _sx = (_mx select 0) - (_mn select 0); private _sy = (_mx select 1) - (_mn select 1);
        if (_sx > 60 || {_sy > 60}) exitWith {};
        private _nx = (ceil (_sx / 1.2)) max 1; private _ny = (ceil (_sy / 1.2)) max 1;
        for "_i" from 0 to _nx do {
            for "_j" from 0 to _ny do {
                private _w = _o modelToWorld [(_mn select 0) + _sx * (_i / _nx), (_mn select 1) + _sy * (_j / _ny), 0];
                private _k = format ["%1_%2", floor (((_w select 0) - _ox) / _cell), floor (((_w select 1) - _oy) / _cell)];
                if ((_occ getOrDefault [_k, 0]) < _v) then { _occ set [_k, _v] };
            };
        };
    };
    {
        private _o = _x;
        private _cls = typeOf _o;
        private _bb = boundingBoxReal _o; _bb params ["_mn", "_mx"];
        private _len = ((_mx select 0) - (_mn select 0)) max ((_mx select 1) - (_mn select 1));
        private _hgt = (_mx select 2) - (_mn select 2);
        if (_len > 0.8 && {_hgt > 0.4}) then {
            ([_o] call AIZ15_fnc_meaning) params ["_label", "_kind"];
            private _id = format ["A%1", (count AIZ15_area) + 1];
            private _isWall = [_cls] call AIZ15_fnc_isWall;
            private _isShed = [_cls] call AIZ15_fnc_isShed;
            private _rec = [];
            private _bear = round (_ref getDir _o); private _dist = round (_ref distance2D _o);
            switch (true) do {
                case (_o isKindOf "AllVehicles" && {!(_o isKindOf "StaticWeapon")}): {
                    private _vk = _o getVariable ["AIZ5_key", ""];
                    _vehs pushBack [_id, getText (configFile >> "CfgVehicles" >> _cls >> "displayName"), _vk, [getPosATL _o] call AIZ15_fnc_xy, round getDir _o, _dist, _bear];
                    [_o, 1] call _mark; _rec = [_id, _o];
                };
                case (_isWall && {_hgt < 6}): {
                    private _axis = if (((_mx select 0) - (_mn select 0)) >= ((_mx select 1) - (_mn select 1))) then { getDir _o + 90 } else { getDir _o };
                    _walls pushBack [_id, _label, [getPosATL _o] call AIZ15_fnc_xy, round (_axis mod 180), round _len, _dist, _bear];
                    [_o, 2] call _mark; _rec = [_id, _o];
                };
                case (_isShed): {
                    private _roof = lineIntersectsSurfaces [AGLToASL ((getPosATL _o) vectorAdd [0, 0, 0.5]), AGLToASL ((getPosATL _o) vectorAdd [0, 0, 20]), objNull, objNull, true, 1, "GEOM", "NONE"];
                    private _rh = if (_roof isEqualTo []) then { -1 } else { round ((((_roof select 0) select 0) select 2) - (getTerrainHeightASL (getPosATL _o))) };
                    _sheds pushBack [_id, _label, [getPosATL _o] call AIZ15_fnc_xy, round getDir _o, round ((_mx select 0) - (_mn select 0)), round ((_mx select 1) - (_mn select 1)), _rh, _dist, _bear];
                    _rec = [_id, _o];
                };
                case (_kind == "gate"): { _gates pushBack [_id, _label, [getPosATL _o] call AIZ15_fnc_xy, _dist, _bear]; [_o, 2] call _mark; _rec = [_id, _o] };
                case (_kind == "helipad"): { _pads pushBack [_id, [getPosATL _o] call AIZ15_fnc_xy, _dist, _bear]; _rec = [_id, _o] };
                case (count (_o buildingPos -1) > 0 || {_kind in ["tower", "bunker", "building"]}): {
                    private _sp = [_o] call AIZ15_fnc_spots;
                    private _fl = []; { if !((_x select 0) in _fl) then { _fl pushBack (_x select 0) } } forEach _sp;
                    _blds pushBack [_id, _label, [getPosATL _o] call AIZ15_fnc_xy, count _fl, round _len, _dist, _bear, { (_x select 2) == "top" } count _sp];
                    [_o, 2] call _mark; _rec = [_id, _o];
                };
                default { if (_hgt > 1 && {_len > 1.5} && {!(_o isKindOf "Bush")}) then { [_o, 1] call _mark } };
            };
            if (_rec isNotEqualTo []) then { AIZ15_area pushBack _rec };
        };
    } forEach _objs;
    // walls grow by one cell (closes entrances and gaps up to ~5 m) before the flood
    private _dil = +_occ;
    { if (_y == 2) then { private _ij = _x splitString "_"; private _i0 = parseNumber (_ij select 0); private _j0 = parseNumber (_ij select 1);
        { _dil set [format ["%1_%2", _i0 + (_x select 0), _j0 + (_x select 1)], 2] } forEach [[1,0],[-1,0],[0,1],[0,-1],[1,1],[1,-1],[-1,1],[-1,-1]] } } forEach _occ;
    // enclosure: flood from the reference cell through cells that are not walls / buildings
    private _sc = [floor (((_ref select 0) - _ox) / _cell), floor (((_ref select 1) - _oy) / _cell)];
    if ((_dil getOrDefault [format ["%1_%2", _sc select 0, _sc select 1], 0]) == 2) then {
        private _bestc = _sc; private _bd = 1e9;
        for "_i" from -4 to 4 do { for "_j" from -4 to 4 do {
            if ((_dil getOrDefault [format ["%1_%2", (_sc select 0) + _i, (_sc select 1) + _j], 0]) < 2 && {(abs _i + abs _j) < _bd}) then { _bd = abs _i + abs _j; _bestc = [(_sc select 0) + _i, (_sc select 1) + _j] };
        } };
        _sc = _bestc;
    };
    private _seen = createHashMap; private _todo = [_sc]; private _open = false; private _cnt = 0; private _free = 0;
    private _minx = 1e9; private _miny = 1e9; private _maxx = -1e9; private _maxy = -1e9;
    while { _todo isNotEqualTo [] && {_cnt < 3000} } do {
        private _q = _todo deleteAt 0;
        private _k = format ["%1_%2", _q select 0, _q select 1];
        if !(_k in _seen) then {
            _seen set [_k, true];
            if ((_q select 0) <= 0 || {(_q select 1) <= 0} || {(_q select 0) >= _n} || {(_q select 1) >= _n}) then { _open = true } else {
                private _v = _dil getOrDefault [_k, 0];
                if (_v < 2) then {
                    _cnt = _cnt + 1;
                    if (_v == 0) then { _free = _free + 1 };
                    _minx = _minx min (_q select 0); _miny = _miny min (_q select 1); _maxx = _maxx max (_q select 0); _maxy = _maxy max (_q select 1);
                    { _todo pushBack [(_q select 0) + (_x select 0), (_q select 1) + (_x select 1)] } forEach [[1, 0], [-1, 0], [0, 1], [0, -1]];
                };
            };
        };
        if (_open) exitWith {};
    };
    private _compound = [];
    if (!_open && {_cnt > 4}) then {
        private _w = (_maxx - _minx + 1) * _cell; private _l = (_maxy - _miny + 1) * _cell;
        private _cx = _ox + ((_minx + _maxx + 1) / 2) * _cell; private _cy = _oy + ((_miny + _maxy + 1) / 2) * _cell;
        _compound = [round _w, round _l, [round _cx, round _cy], round (_free * _cell * _cell)];
        missionNamespace setVariable ["AIZ15_lastCompound", [_ox, _oy, _cell, _seen, _dil, [_cx, _cy]]];
    } else { missionNamespace setVariable ["AIZ15_lastCompound", []] };
    private _byLen = { params ["_l", "_i"]; private _s = _l apply { [_x select _i, _x] }; _s sort true; _s apply { _x select 1 } };
    createHashMapFromArray [["ok", true], ["compound", _compound], ["walls", ([_walls, 5] call _byLen) select [0, 14]], ["sheds", ([_sheds, 7] call _byLen) select [0, 6]],
        ["gates", _gates select [0, 4]], ["helipads", _pads select [0, 4]], ["buildings", ([_blds, 5] call _byLen) select [0, 10]],
        ["vehicles", ([_vehs, 5] call _byLen) select [0, 10]], ["objects", count AIZ15_area]]
};
AIZ15_fnc_areaObj = { params ["_id"]; private _i = AIZ15_area findIf { (_x select 0) == _id }; if (_i < 0) then { objNull } else { (AIZ15_area select _i) select 1 } };

// ================================================================== VEHICLE PLACEMENT (inside / under / along / exact / near)
// [vehicle key, mode, ref [x,y], target id ("A4" shed / wall, or ""), dir (-1 = choose)] -> {ok, pos, dir, mode, tried, why}
AIZ15_fnc_placeVeh = {
    params ["_vkey", "_mode", ["_ref", []], ["_tid", ""], ["_dirWant", -1]];
    private _v = [_vkey] call AIZ5_fnc_obj;
    if (isNil "_v" || {!(_v isEqualType objNull)} || {isNull _v}) exitWith { ["VEHICLE_NOT_FOUND"] call AIZ15_fnc_fail };
    if ((crew _v) findIf { isPlayer _x } >= 0) exitWith { ["PLAYER_INSIDE: not moving a vehicle with a player in it"] call AIZ15_fnc_fail };
    if (_ref isEqualTo []) then { _ref = getPosATL _v };
    private _bb = [_v] call { params ["_v"]; private _b = boundingBoxReal _v; [_b select 0, _b select 1] };
    private _heli = _v isKindOf "Helicopter";
    private _ign = [_v] + (crew _v) + (attachedObjects _v);
    private _cands = []; private _dirs = [];
    private _t = if (_tid isEqualTo "") then { objNull } else { [_tid] call AIZ15_fnc_areaObj };
    switch (_mode) do {
        case "inside": {
            private _lc = missionNamespace getVariable ["AIZ15_lastCompound", []];
            if (_lc isEqualTo [] || {((_lc select 5) distance2D _ref) > 120}) then { [_ref, 90, _ref] call AIZ15_fnc_areaMap; _lc = missionNamespace getVariable ["AIZ15_lastCompound", []] };
            if (_lc isEqualTo []) exitWith {};
            _lc params ["_ox", "_oy", "_cell", "_seen", "_occ", "_cc"];
            { private _k = _x; if ((_occ getOrDefault [_k, 0]) == 0) then {
                private _ij = _k splitString "_";
                _cands pushBack [_ox + ((parseNumber (_ij select 0)) + 0.5) * _cell, _oy + ((parseNumber (_ij select 1)) + 0.5) * _cell];
            } } forEach (keys _seen);
            _cands = _cands apply { [_x distance2D _cc, _x] }; _cands sort true; _cands = _cands apply { _x select 1 };
            _dirs = [0, 90, 180, 270, 45, 135];
        };
        case "under": {
            if (isNull _t) then {
                private _s = (nearestObjects [[_ref select 0, _ref select 1, 0], [], 120]) select { [typeOf _x] call AIZ15_fnc_isShed };
                if (_s isNotEqualTo []) then { _t = _s select 0 };
            };
            if (isNull _t) exitWith {};
            private _b = boundingBoxReal _t; _b params ["_mn", "_mx"];
            for "_i" from 1 to 5 do { for "_j" from 1 to 5 do {
                private _w = _t modelToWorld [(_mn select 0) + ((_mx select 0) - (_mn select 0)) * (_i / 6), (_mn select 1) + ((_mx select 1) - (_mn select 1)) * (_j / 6), 0];
                private _roof = lineIntersectsSurfaces [AGLToASL (_w vectorAdd [0, 0, 0.5]), AGLToASL (_w vectorAdd [0, 0, 15]), objNull, objNull, true, 1, "GEOM", "NONE"];
                if (_roof isNotEqualTo [] && {(((_roof select 0) select 2) == _t) || {((_roof select 0) select 3) == _t}}) then { _cands pushBack [_w select 0, _w select 1] };
            } };
            _dirs = [getDir _t, getDir _t + 180, getDir _t + 90, getDir _t + 270];
        };
        case "along": {
            if (isNull _t) then {
                private _s = (nearestObjects [[_ref select 0, _ref select 1, 0], [], 80]) select { [typeOf _x] call AIZ15_fnc_isWall };
                if (_s isNotEqualTo []) then { _t = _s select 0 };
            };
            if (isNull _t) exitWith {};
            private _b = boundingBoxReal _t; _b params ["_mn", "_mx"];
            private _alongX = ((_mx select 0) - (_mn select 0)) >= ((_mx select 1) - (_mn select 1));
            private _axis = if (_alongX) then { getDir _t + 90 } else { getDir _t };
            private _half = (((_bb select 1) select 0) - ((_bb select 0) select 0)) / 2;
            // a chain of the same wall: this piece and its neighbours along the axis
            private _chain = [_t] + ((nearestObjects [_t, [typeOf _t], 40]) select { _x != _t });
            {
                private _p = getPosATL _x;
                { private _side = _x;
                    private _thick = if (_alongX) then { (_mx select 1) - (_mn select 1) } else { (_mx select 0) - (_mn select 0) };
                    private _off = _p getPos [_half + 1.0 + (_thick max 0.6) / 2, _axis + 90 * _side];
                    _cands pushBack [_off select 0, _off select 1];
                } forEach [1, -1];
            } forEach _chain;
            _cands = _cands apply { [_x distance2D _ref, _x] }; _cands sort true; _cands = _cands apply { _x select 1 };
            _dirs = [_axis, _axis + 180];
        };
        case "exact": { _cands = [[_ref select 0, _ref select 1]]; _dirs = [if (_dirWant >= 0) then { _dirWant } else { getDir _v }] };
        default {
            for "_r" from 0 to 40 step 4 do { for "_a" from 0 to 330 step 30 do { private _q = _ref getPos [_r, _a]; _cands pushBack [_q select 0, _q select 1] } };
            _dirs = [0, 90, 45, 135];
        };
    };
    if (_cands isEqualTo []) exitWith { [format ["NO_CANDIDATES: nothing found for '%1' there (no compound / shed / wall)", _mode]] call AIZ15_fnc_fail };
    if (_dirWant >= 0 && {_mode != "exact"}) then { _dirs = [_dirWant, _dirWant + 180] + _dirs };
    private _found = []; private _tried = 0;
    {
        private _q = _x;
        { if (_found isEqualTo [] && {_tried < 260}) then {
            _tried = _tried + 1;
            if (([_bb, _q, _x, _ign, 0.25, _heli] call AIZ15_fnc_footBlocked) == 0) then { _found = [_q, _x] };
        } } forEach _dirs;
        if (_found isNotEqualTo []) exitWith {};
    } forEach (_cands select [0, 80]);
    if (_found isEqualTo []) exitWith {
        [format ["DOES_NOT_FIT: the %1 does not fit %2 (tested %3 spots and headings with its real size)", getText (configFile >> "CfgVehicles" >> typeOf _v >> "displayName"), _mode, _tried], [["tried", _tried]]] call AIZ15_fnc_fail
    };
    _found params ["_q", "_d"];
    private _was = getPosATL _v;
    _v setVelocity [0, 0, 0];
    _v setDir _d;
    _v setPosATL [_q select 0, _q select 1, 0.15];
    _v setVectorUp (surfaceNormal [_q select 0, _q select 1]);
    sleep 1.5;
    private _drift = (getPosATL _v) distance2D [_q select 0, _q select 1];
    createHashMapFromArray [["ok", true], ["pos", [_q] call AIZ15_fnc_xy], ["dir", round _d], ["mode", _mode], ["tried", _tried], ["moved", round (_was distance2D _q)],
        ["drift", round _drift], ["target", if (isNull _t) then { "" } else { ([_t] call AIZ15_fnc_meaning) select 0 }]]
};

// [vehicle key, new class] -> {ok, key, old, cls, pos, dir, fits}: the new vehicle takes the old one's exact place and
// heading (V014: the swapped trucks landed in random spots, the Huey was never removed)
AIZ15_fnc_replaceVeh = {
    params ["_vkey", "_cls"];
    private _v = [_vkey] call AIZ5_fnc_obj;
    if (isNil "_v" || {!(_v isEqualType objNull)} || {isNull _v}) exitWith { ["VEHICLE_NOT_FOUND"] call AIZ15_fnc_fail };
    if !(isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { ["NO_SUCH_CLASS"] call AIZ15_fnc_fail };
    if ((crew _v) findIf { isPlayer _x } >= 0) exitWith { ["PLAYER_INSIDE"] call AIZ15_fnc_fail };
    private _p = getPosATL _v; private _vd = vectorDir _v; private _vu = vectorUp _v; private _d = getDir _v;
    private _oldName = getText (configFile >> "CfgVehicles" >> typeOf _v >> "displayName");
    private _crew = (crew _v) select { alive _x } apply { [_x, assignedVehicleRole _x] };
    { moveOut (_x select 0) } forEach _crew;
    private _side = side _v;
    deleteVehicle _v;
    sleep 0.2;
    private _n = createVehicle [_cls, [_p select 0, _p select 1, 0], [], 0, "CAN_COLLIDE"];
    _n setDir _d;
    _n setPosATL [_p select 0, _p select 1, (_p select 2) max 0.1];
    _n setVectorDirAndUp [_vd, _vu];
    [_n] call AIZ10_fnc_owned;
    {
        _x params ["_u", "_r"];
        switch (toLower (_r param [0, ""])) do { case "driver": { _u moveInDriver _n }; case "turret": { _u moveInTurret [_n, _r select 1] }; default { _u moveInCargo _n } };
    } forEach _crew;
    private _key = [_n, "V"] call AIZ5_fnc_key;
    sleep 0.5;
    private _bb = boundingBoxReal _n;
    private _bl = [[_bb select 0, _bb select 1], [_p select 0, _p select 1], _d, [_n] + (crew _n), 0.25, _n isKindOf "Helicopter"] call AIZ15_fnc_footBlocked;
    if (_bl > 0) then {
        // bigger than the old one: slide along its own axis until clear
        {
            private _q = _p getPos [abs _x, if (_x < 0) then { _d + 180 } else { _d }];
            if (([[_bb select 0, _bb select 1], [_q select 0, _q select 1], _d, [_n] + (crew _n), 0.25, _n isKindOf "Helicopter"] call AIZ15_fnc_footBlocked) == 0) exitWith {
                _n setPosATL [_q select 0, _q select 1, 0.1]; _p = _q; _bl = 0;
            };
        } forEach [1.5, -1.5, 3, -3, 4.5, -4.5];
    };
    createHashMapFromArray [["ok", true], ["key", _key], ["old", _oldName], ["cls", _cls], ["name", getText (configFile >> "CfgVehicles" >> _cls >> "displayName")],
        ["pos", [_p] call AIZ15_fnc_xy], ["dir", round _d], ["fits", _bl == 0], ["crew", count _crew]]
};
// [vehicle key] -> {ok, blocked}: does a vehicle stand clear (used after every spawn / move)
AIZ15_fnc_vehClear = {
    params ["_vkey"];
    private _v = [_vkey] call AIZ5_fnc_obj;
    if (isNil "_v" || {!(_v isEqualType objNull)} || {isNull _v}) exitWith { ["VEHICLE_NOT_FOUND"] call AIZ15_fnc_fail };
    private _bb = boundingBoxReal _v;
    private _bl = [[_bb select 0, _bb select 1], getPosATL _v, getDir _v, [_v] + (crew _v) + (attachedObjects _v), 0.3, _v isKindOf "Helicopter"] call AIZ15_fnc_footBlocked;
    createHashMapFromArray [["ok", true], ["blocked", _bl], ["pos", [getPosATL _v] call AIZ15_fnc_xy]]
};

// [label words, centre, radius] -> [[id-ish, label, [x,y], distance, key]] nearby objects of that meaning (map objects too):
// "water tower" exists even when nobody registered it
AIZ15_fnc_findNear = {
    params ["_words", "_c", ["_r", 400]];
    _words = toLower _words;
    private _out = [];
    {
        ([_x] call AIZ15_fnc_meaning) params ["_label", "_kind"];
        if ((toLower _label) find _words >= 0 || {(_words find (toLower _label)) >= 0 && {count _label > 3}}) then {
            _out pushBack [_label, [getPosATL _x] call AIZ15_fnc_xy, round (_x distance2D _c), _x getVariable ["AIZ5_key", ""], round (_c getDir _x)];
        };
    } forEach ((nearestObjects [[_c select 0, _c select 1, 0], [], _r, true]) select { !(_x isKindOf "CAManBase") && {(typeOf _x) isNotEqualTo ""} });
    _out select [0, 8]
};

// ================================================================== R2T CAMERA (the AI's own camera; optional aizeus_r2t extension)
// [target [x,y,z?], view "over"|"approach"|"close"|"low", from [x,y] (approach direction), file name] -> {ok, cam, file, ext}
// The camera renders into the texture "aizeus_r2t". A 2x2 pixel picture control in the corner shows that texture so
// the engine keeps rendering it (a texture nobody shows may never be drawn). The extension copies the pixels to a file.
AIZ15_r2tCam = objNull;
AIZ15_fnc_r2tShot = {
    params ["_t", ["_view", "over"], ["_from", []], ["_file", "aiz_r2t.bmp"]];
    if (!hasInterface) exitWith { ["NO_INTERFACE"] call AIZ15_fnc_fail };
    private _ext = "aizeus_r2t" callExtension "version";
    if (_ext isEqualTo "") exitWith { ["NO_EXTENSION: aizeus_r2t_x64.dll is not installed"] call AIZ15_fnc_fail };
    if ((_ext find "r2t:1") < 0) exitWith { [format ["NO_API: %1 (the game must be 2.22 or newer)", _ext]] call AIZ15_fnc_fail };
    private _tz = getTerrainHeightASL [_t select 0, _t select 1];
    private _tp = [_t select 0, _t select 1, _tz + 1.5];
    if (_from isEqualTo []) then {
        private _pl = allPlayers select { alive _x };
        _from = if (_pl isEqualTo []) then { [(_t select 0), (_t select 1) - 50] } else { getPosATL (_pl select 0) };
    };
    private _b = _tp getDir [_from select 0, _from select 1, 0];
    private _vd = switch (_view) do { case "approach": { [60, 12] }; case "close": { [18, 6] }; case "low": { [30, 2] }; default { [12, 45] } };
    private _xy = _tp getPos [_vd select 0, _b];
    private _cp = [_xy select 0, _xy select 1, (getTerrainHeightASL _xy) + (_vd select 1)];
    if (isNull AIZ15_r2tCam) then {
        AIZ15_r2tCam = "camera" camCreate (ASLToAGL _cp);
        AIZ15_r2tCam cameraEffect ["internal", "back", "aizeus_r2t"];
        "aizeus_r2t" setPiPEffect [0];
        AIZ15_r2tCam camSetFov 0.75;
    };
    AIZ15_r2tCam camSetPos (ASLToAGL _cp);
    AIZ15_r2tCam camSetTarget (ASLToAGL _tp);
    AIZ15_r2tCam camCommit 0;
    // keep the texture alive: a tiny picture in the corner of the main display (and of the Zeus display when open)
    private _mk = {
        params ["_d", "_var", "_size"];
        private _c = uiNamespace getVariable [_var, controlNull];
        if (isNull _d) exitWith { _c };
        if (isNull _c) then {
            _c = _d ctrlCreate ["RscPicture", -1];
            _c ctrlSetText "#(argb,1024,1024,1)r2t(aizeus_r2t,1.0)";
            uiNamespace setVariable [_var, _c];
        };
        _c ctrlSetPosition [safeZoneX + safeZoneW - _size - 0.002, safeZoneY + safeZoneH - _size - 0.002, _size, _size];
        _c ctrlCommit 0;
        _c
    };
    [findDisplay 46, "AIZ15_r2tCtrl", 0.003] call _mk;
    [findDisplay 312, "AIZ15_r2tCtrlZ", 0.003] call _mk;
    // wait until the engine has drawn the texture a few times at the new camera position (lastSeenFrameID moves on)
    private _frame = { private _r = ("aizeus_r2t" callExtension ["frame", ["aizeus_r2t"]]) select 0; parseNumber ((_r splitString "|") param [0, "-1"]) };
    private _f0 = call _frame;
    private _t0 = diag_tickTime;
    waitUntil { sleep 0.1; ((diag_tickTime - _t0) > 1.0 && {(call _frame) > (_f0 + 3)}) || {(diag_tickTime - _t0) > 3} };
    private _big = false;
    if ((call _frame) < 0) then {
        // not drawn yet: a 3-pixel picture may not count as visible - show a small thumbnail for a moment
        _big = true;
        [findDisplay 46, "AIZ15_r2tCtrl", 0.09] call _mk;
        [findDisplay 312, "AIZ15_r2tCtrlZ", 0.09] call _mk;
        private _t1 = diag_tickTime;
        waitUntil { sleep 0.1; ((call _frame) > 2) || {(diag_tickTime - _t1) > 3} };
    };
    if (AIZ15_r2tMode isNotEqualTo "") then { "aizeus_r2t" callExtension ["mode", [AIZ15_r2tMode]] };
    private _res = ("aizeus_r2t" callExtension ["shot", ["aizeus_r2t", _file]]) select 0;
    if (_res == "pending") then {
        // the engine answers on a later frame: ask until it does (max 3 s)
        private _t2 = diag_tickTime;
        waitUntil { sleep 0.1; _res = ("aizeus_r2t" callExtension ["result", []]) select 0; ((_res find "pending") != 0) || {(diag_tickTime - _t2) > 3} };
        if ((_res find "pending") == 0) then { "aizeus_r2t" callExtension ["cancel", []]; _res = "err|NO_CALLBACK (" + _res + ")" };
    };
    // back to 3 pixels
    { private _c = uiNamespace getVariable [_x, controlNull]; if (!isNull _c) then { _c ctrlSetPosition [safeZoneX + safeZoneW - 0.005, safeZoneY + safeZoneH - 0.005, 0.003, 0.003]; _c ctrlCommit 0 } } forEach ["AIZ15_r2tCtrl", "AIZ15_r2tCtrlZ"];
    // when it fails: what the engine has (all render targets), and whether picture-in-picture is on at all
    private _diag = if ((_res find "ok") == 0) then { "" } else { ("aizeus_r2t" callExtension ["list", []]) select 0 };
    createHashMapFromArray [["ok", (_res find "ok") == 0], ["res", _res], ["pip", isPipEnabled], ["targets", _diag], ["bigThumb", _big],
        ["focus", isGameFocused], ["ctrl", !isNull (uiNamespace getVariable ["AIZ15_r2tCtrl", controlNull])],
        ["cam", [_cp] call AIZ15_fnc_xy], ["camZ", round ((_cp select 2) - (getTerrainHeightASL _cp))],
        ["view", _view], ["bearing", round _b], ["frame0", _f0], ["frame1", call _frame], ["ext", _ext]]
};
// [target [x,y], file] -> {..}: ONE diagnostic run (console /r2tprobe). Keeps a visible thumbnail of the AI camera in
// the corner for 6 s and asks the engine for the texture on EVERY frame, alternating "under the graphics lock" and
// "without it", then tries a real shot both ways. Whatever works becomes AIZ15_r2tMode for this session.
AIZ15_r2tMode = "";
AIZ15_fnc_r2tProbe = {
    // 1.3 test: Arma hands the texture over once; the DLL keeps it. Does it keep updating?
    //   A: visible 0.25 thumbnail, view 1 (HQ from above)   B: visible thumbnail, view 2 (a different place)
    //   C: 3-pixel thumbnail, view 1                         D: no thumbnail at all, view 2
    // Same checksum = the picture did not change. The four BMPs are kept for inspection.
    params ["_t", ["_base", "aiz_probe"]];
    if (!hasInterface) exitWith { ["NO_INTERFACE"] call AIZ15_fnc_fail };
    private _ext = "aizeus_r2t" callExtension "version";
    if ((_ext find "1.3") < 0) exitWith { [format ["OLD_EXTENSION: %1 (need AIZeusR2T 1.3 - restart the agent with Arma closed)", _ext]] call AIZ15_fnc_fail };
    private _tz = getTerrainHeightASL [_t select 0, _t select 1];
    private _tp1 = [_t select 0, _t select 1, _tz + 1.5];
    private _xy1 = _tp1 getPos [12, 200];
    private _cp1 = [_xy1 select 0, _xy1 select 1, (getTerrainHeightASL _xy1) + 45];
    private _xy2 = _tp1 getPos [350, 90];
    private _cp2 = [_xy2 select 0, _xy2 select 1, (getTerrainHeightASL _xy2) + 25];
    private _tp2 = AGLToASL ((ASLToAGL _cp2) getPos [400, 90]);
    private _view = {
        params ["_cp", "_tp"];
        AIZ15_r2tCam camSetPos (ASLToAGL _cp); AIZ15_r2tCam camSetTarget (ASLToAGL _tp); AIZ15_r2tCam camCommit 0;
    };
    private _panel = {
        params ["_size"];
        {
            _x params ["_d", "_var"];
            private _c = uiNamespace getVariable [_var, controlNull];
            if (_size <= 0) then { if (!isNull _c) then { ctrlDelete _c }; uiNamespace setVariable [_var, controlNull] } else {
                if (!isNull _d) then {
                    if (isNull _c) then { _c = _d ctrlCreate ["RscPicture", -1]; _c ctrlSetText "#(argb,512,512,1)r2t(aizeus_r2t,1.0)"; uiNamespace setVariable [_var, _c] };
                    _c ctrlSetPosition [safeZoneX + safeZoneW - _size - 0.01, safeZoneY + safeZoneH - _size - 0.01, _size, _size];
                    _c ctrlCommit 0;
                };
            };
        } forEach [[findDisplay 46, "AIZ15_r2tCtrl"], [findDisplay 312, "AIZ15_r2tCtrlZ"]];
    };
    private _grab = {
        params ["_tag"];
        private _f = format ["%1_%2.bmp", _base, _tag];
        private _r = ("aizeus_r2t" callExtension ["grab", [_f]]) select 0;
        [_tag, _r, ((_r splitString "|") select { (_x find "sum ") == 0 }) param [0, ""]]
    };
    call AIZ15_fnc_r2tStop;
    "aizeus_r2t" callExtension ["mode", ["lock"]];
    AIZ15_r2tCam = "camera" camCreate (ASLToAGL _cp1);
    AIZ15_r2tCam cameraEffect ["internal", "back", "aizeus_r2t"];
    "aizeus_r2t" setPiPEffect [0];
    [_cp1, _tp1] call _view;
    [0.25] call _panel;
    // get the texture handed over (the DLL looks it up while it has none)
    private _out = [];
    private _t0 = diag_tickTime; private _first = "";
    waitUntil { sleep 0.25; _first = ("aizeus_r2t" callExtension ["grab", [format ["%1_0.bmp", _base]]]) select 0; ((_first find "ok") == 0) || {(diag_tickTime - _t0) > 5} };
    _out pushBack ["first", _first];
    if ((_first find "ok") == 0) then {
        sleep 1.5; _out pushBack (["A"] call _grab);
        [_cp2, _tp2] call _view; sleep 1.5; _out pushBack (["B"] call _grab);
        [0.003] call _panel; [_cp1, _tp1] call _view; sleep 1.5; _out pushBack (["C"] call _grab);
        [0] call _panel; [_cp2, _tp2] call _view; sleep 1.5; _out pushBack (["D"] call _grab);
    };
    private _log = ("aizeus_r2t" callExtension ["log", []]) select 0;
    call AIZ15_fnc_r2tStop;
    createHashMapFromArray [["ok", true], ["results", _out], ["log", _log], ["pip", isPipEnabled], ["focus", isGameFocused], ["fps", round diag_fps], ["ext", _ext]]
};
AIZ15_fnc_r2tStop = {
    "aizeus_r2t" callExtension ["drop", []];
    if (!isNull AIZ15_r2tCam) then { AIZ15_r2tCam cameraEffect ["terminate", "back", "aizeus_r2t"]; camDestroy AIZ15_r2tCam; AIZ15_r2tCam = objNull };
    { private _c = uiNamespace getVariable [_x, controlNull]; if (!isNull _c) then { ctrlDelete _c }; uiNamespace setVariable [_x, controlNull] } forEach ["AIZ15_r2tCtrl", "AIZ15_r2tCtrlZ"];
    true
};

// ================================================================== WIRING
AIZ14_fnc_compPlaceV14 = AIZ14_fnc_compPlace;
AIZ14_fnc_compPlace = AIZ15_fnc_compPlace;
[] spawn AIZ15_fnc_checkLoop;
