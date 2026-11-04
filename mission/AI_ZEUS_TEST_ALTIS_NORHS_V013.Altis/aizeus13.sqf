// AI ZEUS V013 - server additions (after V012):
//   * sets are built on CLEAR ground: never inside / on top of a house, ruin, wall or fence (V012: the captive camp was
//     built into a ruined house - place_for "hostage" returned the house itself and nothing checked the footprint)
//   * scattered props: single objects and small piles around a set, not everything in one heap
//   * travel helpers: the road AHEAD of a moving vehicle (twists on the way), vehicle state for damage reports
//   * teleport moves PEOPLE, never the vehicle they sit in (V012: "teleport P43" moved the crewed Ghost Hawk)
//   * nearby help never sends a civilian / hostage / captive as the medic (V012: the hostage "treated" mahdi)
//   * enemies take COVER: defenders dig in behind trees / rocks / walls, and "bound" goes from cover to cover
//     (V012: "they literally just stood out in the open")
if (!isServer) exitWith {};
AIZ13_loaded = true;

AIZ13_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ13_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };
AIZ13_fnc_pickCls = { private _list = if ((_this select 0) isEqualType []) then { _this select 0 } else { _this }; private _l = _list select { isClass (configFile >> "CfgVehicles" >> _x) }; if (_l isEqualTo []) then { "" } else { selectRandom _l } };
AIZ13_civCls = ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_4_F", "C_man_shorts_1_F", "C_man_p_fugitive_F"];

// ================================================================== CLEAR GROUND
AIZ13_hardTypes = ["BUILDING", "HOUSE", "CHURCH", "CHAPEL", "BUNKER", "FORTRESS", "VIEW-TOWER", "LIGHTHOUSE", "FUELSTATION",
    "HOSPITAL", "TRANSMITTER", "WALL", "FENCE", "RUIN", "WATERTOWER", "SHIPWRECK", "FOUNTAIN", "STACK", "TOURISM", "POWERSOLAR", "POWERWIND"];
AIZ13_softTypes = ["TREE", "SMALL TREE", "BUSH", "ROCK", "ROCKS"];

// object -> its half extent on the ground (metres): used to skip far blockers quickly
AIZ13_fnc_extent = {
    params ["_o"];
    private _bb = boundingBoxReal _o;
    private _a = _bb select 0; private _b = _bb select 1;
    sqrt (((abs (_a select 0)) max (abs (_b select 0))) ^ 2 + ((abs (_a select 1)) max (abs (_b select 1))) ^ 2)
};

// [center, radius] -> [hard [[obj, extent]...], soft [[obj, radius]...]]
AIZ13_fnc_blockers = {
    params ["_c", "_r"];
    private _c2 = [_c select 0, _c select 1, 0];
    private _h = nearestTerrainObjects [_c2, AIZ13_hardTypes, _r + 30, false, true];
    _h append ((nearestObjects [_c2, ["House", "Building", "Wall", "Fence", "Ruins", "Strategic"], _r + 30]) select { !(_x isKindOf "AllVehicles") });
    _h = _h arrayIntersect _h;
    private _hard = (_h select { !isNull _x && {!(_x getVariable ["AIZ13_prop", false])} }) apply { [_x, [_x] call AIZ13_fnc_extent] };
    private _soft = (nearestTerrainObjects [_c2, AIZ13_softTypes, _r + 6, false, true]) apply {
        private _t = toUpper ((getModelInfo _x) select 0);
        [_x, if ((_t find "ROCK") >= 0 || {(_t find "STONE") >= 0}) then { ([_x] call AIZ13_fnc_extent) min 4 } else { if ((_t find "BUSH") >= 0 || {(_t find "B_") == 0}) then { 1.6 } else { 1.1 }}]
    };
    [_hard, _soft]
};

// [point [x,y], blockers, pad] -> true = inside a building / wall / fence (or against a trunk, rock, bush)
AIZ13_fnc_pointBlocked = {
    params ["_p", "_bl", ["_pad", 0.8]];
    _bl params ["_hard", "_soft"];
    private _px = _p select 0; private _py = _p select 1;
    private _hit = (_hard findIf {
        _x params ["_o", "_ext"];
        if (((getPosATL _o) distance2D [_px, _py]) > (_ext + _pad + 0.5)) then { false } else {
            private _m = _o worldToModel [_px, _py, 1];
            private _bb = boundingBoxReal _o;
            private _a = _bb select 0; private _b = _bb select 1;
            (_m select 0) > ((_a select 0) - _pad) && {(_m select 0) < ((_b select 0) + _pad)}
                && {(_m select 1) > ((_a select 1) - _pad)} && {(_m select 1) < ((_b select 1) + _pad)}
        }
    }) >= 0;
    if (_hit) exitWith { true };
    (_soft findIf { ((getPosATL (_x select 0)) distance2D [_px, _py]) < (_x select 1) }) >= 0
};

// [center, foot radius, blockers, avoidRoad] -> true when nothing solid lies under the set's footprint
AIZ13_fnc_spotClear = {
    params ["_c", "_fr", "_bl", ["_noRoad", true]];
    if (surfaceIsWater [_c select 0, _c select 1]) exitWith { false };
    private _pts = [[_c select 0, _c select 1]];
    {
        private _rr = _x;
        for "_a" from 0 to 315 step 45 do { _pts pushBack ([_c select 0, _c select 1] getPos [_rr, _a]) };
    } forEach ([_fr * 0.5, _fr] select { _x > 0.6 });
    if (_noRoad && {(_pts findIf { isOnRoad [_x select 0, _x select 1, 0] }) >= 0}) exitWith { false };
    // only what is close to THIS footprint (a town has hundreds of objects; most are far)
    private _c2 = [_c select 0, _c select 1];
    private _near = [((_bl select 0) select { ((getPosATL (_x select 0)) distance2D _c2) < ((_x select 1) + _fr + 2) }),
                     ((_bl select 1) select { ((getPosATL (_x select 0)) distance2D _c2) < ((_x select 1) + _fr + 1) })];
    if ((_near select 0) isEqualTo [] && {(_near select 1) isEqualTo []}) exitWith { true };
    (_pts findIf { [_x, _near] call AIZ13_fnc_pointBlocked }) < 0
};

// [pos, foot radius, max shift m, road dir (-1 = not a road set), avoid soft cover too, want flat ground]
//   -> [x, y] (the nearest spot whose whole footprint is clear) or []
AIZ13_fnc_clearSpot = {
    params ["_p", "_fr", ["_max", 70], ["_roadDir", -1], ["_softToo", true], ["_flat", true]];
    private _p0 = [_p select 0, _p select 1, 0];
    private _bl = [_p0, _max + _fr] call AIZ13_fnc_blockers;
    private _blHard = [_bl select 0, []];
    private _res = [];
    if (_roadDir >= 0) exitWith {
        // a checkpoint / roadblock stays ON the road: slide along it, never into the houses beside it
        {
            private _c = _p0 getPos [_x, _roadDir];
            if (_res isEqualTo [] && {isOnRoad _c || {(_c nearRoads 6) isNotEqualTo []}} && {[_c, (_fr * 0.6) max 2, _blHard, false] call AIZ13_fnc_spotClear}) then { _res = [_c select 0, _c select 1] };
        } forEach ([0, 8, -8, 16, -16, 24, -24, 32, -32, 40, -40] select { abs _x <= _max });
        _res
    };
    private _ok = {
        params ["_c", "_strict"];
        ([_c, _fr, if (_strict && {_softToo}) then { _bl } else { _blHard }, true] call AIZ13_fnc_spotClear)
            && {!_strict || {!_flat} || {(_c isFlatEmpty [-1, -1, 0.3, _fr max 3, 0, false, objNull]) isNotEqualTo []}}
    };
    {
        private _strict = _x;
        if (_res isEqualTo []) then {
            if ([_p0, _strict] call _ok) then { _res = [_p0 select 0, _p0 select 1] };
            private _r = 5;
            while { _res isEqualTo [] && {_r <= _max} } do {
                private _a0 = random 360;
                for "_i" from 0 to 11 do {
                    if (_res isEqualTo []) then {
                        private _c = _p0 getPos [_r, _a0 + _i * 30];
                        if ([_c, _strict] call _ok) then { _res = [_c select 0, _c select 1] };
                    };
                };
                _r = _r + 6;
            };
        };
    } forEach [true, false];
    _res
};

// [pos, foot radius] -> report only (for the agent's eyes): {ok, clear, blockers}
AIZ13_fnc_footprint = {
    params ["_p", ["_fr", 6]];
    private _bl = [_p, _fr] call AIZ13_fnc_blockers;
    createHashMapFromArray [["ok", true], ["clear", [_p, _fr, _bl, false] call AIZ13_fnc_spotClear],
        ["blockers", count ((_bl select 0) select { ((getPosATL (_x select 0)) distance2D _p) < (_fr + (_x select 1)) })]]
};

// ================================================================== SETS on clear ground
// V012 signature + anchor ("road" | "open" | "building" | "any") + scatter [theme, count, rMin, rMax]
AIZ13_fnc_buildSetV12 = AIZ12_fnc_buildSet;
AIZ12_fnc_buildSet = {
    params ["_name", "_items", "_pos", ["_dir", 0], ["_sideName", "east"], ["_gk", ""], ["_force", false], ["_anchor", "open"], ["_scatter", []]];
    if (_items isEqualTo []) exitWith { ["NO_ITEMS"] call AIZ13_fnc_fail };
    private _fr = 2;
    { (_x select 1) params ["_dx", "_dy"]; _fr = _fr max (sqrt (_dx * _dx + _dy * _dy) + 1) } forEach _items;
    _fr = _fr min 14;
    private _p0 = [_pos select 0, _pos select 1, 0];
    private _isRoad = _anchor == "road";
    private _spot = [_p0, _fr, if (_isRoad) then { 40 } else { 70 }, if (_isRoad) then { _dir } else { -1 },
        !_isRoad && {_anchor != "building"}, !_isRoad] call AIZ13_fnc_clearSpot;
    if (_spot isEqualTo []) exitWith {
        [format ["NO_CLEAR_GROUND: houses / walls cover every spot within %1 m of %2 - build it somewhere else", if (_isRoad) then {40} else {70}, [_p0] call AIZ13_fnc_xy]] call AIZ13_fnc_fail
    };
    // every item that would still stand inside something solid: props are dropped, people step out of it
    private _bl = [_spot, _fr + 2] call AIZ13_fnc_blockers;
    private _blHard = [_bl select 0, []];
    private _cs = cos _dir; private _sn = sin _dir;
    private _px = _spot select 0; private _py = _spot select 1;
    private _keep = []; private _dropped = [];
    {
        _x params ["_cls", "_off", ["_dOff", 0], ["_mode", "static"], ["_label", ""], ["_extra", ""]];
        _off params ["_dx", "_dy", ["_dz", 0]];
        private _wp = [_px + _dx * _cs + _dy * _sn, _py - _dx * _sn + _dy * _cs];
        if (_mode == "top" || {!([_wp, if (_isRoad) then { _blHard } else { _bl }, 0.4] call AIZ13_fnc_pointBlocked)}) then { _keep pushBack _x } else {
            if (_mode in ["actor", "manned"]) then {
                private _q = [];
                { if (_q isEqualTo []) then { private _c = _wp getPos [_x select 0, _x select 1]; if !([_c, _bl, 0.4] call AIZ13_fnc_pointBlocked) then { _q = _c } } }
                    forEach [[1.5, 0], [1.5, 90], [1.5, 180], [1.5, 270], [3, 45], [3, 135], [3, 225], [3, 315]];
                if (_q isNotEqualTo []) then {
                    private _ax = (_q select 0) - _px; private _ay = (_q select 1) - _py;
                    _keep pushBack [_cls, [_ax * _cs - _ay * _sn, _ax * _sn + _ay * _cs, _dz], _dOff, _mode, _label, _extra];
                } else { _dropped pushBack _label };
            } else { _dropped pushBack _label };
        };
    } forEach _items;
    if (_keep isEqualTo []) exitWith { ["NO_CLEAR_GROUND: nothing of the set fits there"] call AIZ13_fnc_fail };
    private _r = [_name, _keep, _spot, _dir, _sideName, _gk, _force] call AIZ13_fnc_buildSetV12;
    if (_r getOrDefault ["ok", false]) then {
        _r set ["shifted", round (_p0 distance2D _spot)];
        _r set ["dropped", _dropped];
        if (_scatter isNotEqualTo []) then {
            _scatter params [["_theme", "military"], ["_n", 5], ["_rMin", _fr + 2], ["_rMax", _fr + 30]];
            private _s = [_spot, _rMin, _rMax, _theme, _n, _r get "key", !_isRoad] call AIZ13_fnc_scatter;
            _r set ["scattered", _s getOrDefault ["placed", 0]];
        };
    };
    _r
};

// ================================================================== SCATTERED PROPS
// a human mission maker does not put everything in one heap: single objects and small piles around the place
// entries: "class" (a single object) or [[class, dx, dy, ddir], ...] (a small pile). Missing classes are skipped.
AIZ13_scatterThemes = createHashMapFromArray [
    ["military", ["Land_PaperBox_closed_F", "Land_PaperBox_open_full_F", "Land_Pallets_F", "Land_BarrelEmpty_F", "Land_MetalBarrel_F",
        "Land_CanisterFuel_F", "Land_Sacks_heap_F", "Land_WoodenBox_F", "Land_Tyre_F", "Land_Tyres_F", "Land_BagFence_Short_F",
        "Land_GarbageBags_F", "Land_WaterBarrel_F", "Land_ToolTrolley_01_F", "Land_Portable_generator_F", "Land_CinderBlocks_F",
        "Land_FieldToilet_F", "Land_JunkPile_F", "Land_Garbage_square3_F",
        [["Land_BarrelEmpty_F", 0, 0, 0], ["Land_BarrelEmpty_F", 0.8, 0.2, 30], ["Land_BarrelSand_F", 0.35, 0.85, 0]],
        [["Land_PaperBox_closed_F", 0, 0, 0], ["Land_PaperBox_closed_F", 1.2, 0.1, 8], ["Land_PaperBox_open_empty_F", 0.5, 1.2, 40]],
        [["Land_CanisterFuel_F", 0, 0, 0], ["Land_CanisterFuel_F", 0.45, 0.1, 20], ["Land_MetalBarrel_F", -0.8, 0.3, 0]],
        [["Land_BagFence_Short_F", 0, 0, 0], ["Land_BagFence_Short_F", 1.5, 0.4, 20]],
        [["Land_Pallets_stack_F", 0, 0, 0], ["Land_Pallet_F", 1.6, 0.3, 12]],
        [["Land_Tyre_F", 0, 0, 0], ["Land_Tyre_F", 0.3, 0.7, 50], ["Land_Tyres_F", 1.3, 0.2, 0]]]],
    ["camp", ["Land_WoodPile_F", "Land_Sleeping_bag_F", "Land_Sleeping_bag_brown_F", "Land_Ground_sheet_F", "Land_CanisterPlastic_F",
        "Land_BakedBeans_F", "Land_Bucket_painted_F", "Land_WoodenLog_F", "Land_Axe_fire_F", "Land_Garbage_square3_F", "Land_GarbageBags_F",
        "Land_Camping_Light_F", "Land_FirePlace_F",
        [["Land_WoodPile_F", 0, 0, 0], ["Land_WoodenLog_F", 1.2, 0.3, 40], ["Land_Axe_fire_F", 0.6, -0.4, 10]],
        [["Land_Sleeping_bag_F", 0, 0, 0], ["Land_Sleeping_bag_brown_F", 1.1, 0.2, 10]],
        [["Land_CanisterPlastic_F", 0, 0, 0], ["Land_BakedBeans_F", 0.5, 0.2, 0], ["Land_Bucket_painted_F", -0.5, 0.3, 0]]]],
    ["civil", ["Land_GarbageBags_F", "Land_Garbage_line_F", "Land_Garbage_square5_F", "Land_Pallets_F", "Land_Pallet_vertical_F",
        "Land_Sacks_goods_F", "Land_CratesWooden_F", "Land_CratesShabby_F", "Land_BarrelTrash_F", "Land_BarrelTrash_grey_F",
        "Land_WheelCart_F", "Land_Bucket_F", "Land_Basket_F", "Land_Tyre_F", "Land_CanisterPlastic_F", "Land_GasTank_01_blue_F",
        "Land_ChairPlastic_F", "Land_ChairWood_F", "Land_WoodPile_F", "Land_JunkPile_F", "Land_GarbageContainer_open_F",
        [["Land_ChairPlastic_F", 0, 0, 0], ["Land_ChairPlastic_F", 1.2, 0.4, 160], ["Land_TablePlastic_01_F", 0.6, 0.9, 0]],
        [["Land_GarbageBags_F", 0, 0, 0], ["Land_BarrelTrash_F", 1.0, 0.3, 0]],
        [["Land_Sacks_goods_F", 0, 0, 0], ["Land_Sack_F", 1.1, 0.2, 30], ["Land_Basket_F", 0.4, 1.0, 0]]]],
    ["farm", ["Land_WoodPile_F", "Land_WheelCart_F", "Land_Bucket_F", "Land_Basket_F", "Land_Sack_F", "Land_Sacks_heap_F",
        "Land_Pallets_F", "Land_GasTank_01_blue_F", "Land_WaterBarrel_F",
        [["Land_Sacks_heap_F", 0, 0, 0], ["Land_Sack_F", 1.0, 0.4, 20]]]],
    ["junk", ["Land_JunkPile_F", "Land_Tyres_F", "Land_Tyre_F", "Land_Garbage_line_F", "Land_GarbageBags_F", "Land_BarrelEmpty_grey_F",
        "Land_Wreck_Car2_F", "Land_Wreck_Car3_F", "Land_Pallets_F"]]
];

// [center, rMin, rMax, theme, count, parent set key ("" = new group of props), avoid roads] -> {ok, key, placed}
AIZ13_fnc_scatter = {
    params ["_c", ["_rMin", 6], ["_rMax", 35], ["_theme", "military"], ["_n", 5], ["_parentKey", ""], ["_noRoad", true]];
    private _entries = AIZ13_scatterThemes getOrDefault [toLower _theme, AIZ13_scatterThemes get "military"];
    _n = (_n max 0) min 12;
    _rMax = _rMax max (_rMin + 4);
    private _bl = [_c, _rMax] call AIZ13_fnc_blockers;
    private _objs = []; private _taken = [];
    for "_i" from 1 to _n do {
        private _e = selectRandom _entries;
        if (_e isEqualType "") then { _e = [[_e, 0, 0, 0]] };
        _e = _e select { isClass (configFile >> "CfgVehicles" >> (_x select 0)) };
        if (_e isNotEqualTo []) then {
            private _q = [];
            for "_t" from 1 to 10 do {
                if (_q isEqualTo []) then {
                    private _cand = [_c select 0, _c select 1] getPos [_rMin + random (_rMax - _rMin), random 360];
                    if (!(surfaceIsWater _cand) && {!_noRoad || {!isOnRoad _cand}} && {(_taken findIf { (_x distance2D _cand) < 2.5 }) < 0}
                        && {!([_cand, _bl, 0.6] call AIZ13_fnc_pointBlocked)}) then { _q = _cand };
                };
            };
            if (_q isNotEqualTo []) then {
                _taken pushBack _q;
                private _d0 = random 360; private _cs = cos _d0; private _sn = sin _d0;
                {
                    _x params ["_cls", ["_dx", 0], ["_dy", 0], ["_dd", 0]];
                    private _wp = [(_q select 0) + _dx * _cs + _dy * _sn, (_q select 1) - _dx * _sn + _dy * _cs, 0];
                    if (_forEachIndex == 0 || {!([_wp, _bl, 0.3] call AIZ13_fnc_pointBlocked)}) then {
                        private _o = createVehicle [_cls, _wp, [], 0, "CAN_COLLIDE"];
                        _o setDir (_d0 + _dd + random 10 - 5);
                        _o setPosATL _wp;
                        _o setVectorUp (surfaceNormal _wp);
                        if (_cls in ["Land_FirePlace_F", "Land_Camping_Light_F"]) then { _o inflame true } else { _o enableSimulationGlobal false };
                        _o setVariable ["AIZ13_prop", true];
                        _objs pushBack _o;
                    };
                } forEach _e;
            };
        };
    };
    if (_objs isEqualTo []) exitWith { ["NO_ROOM_FOR_PROPS"] call AIZ13_fnc_fail };
    { _x addCuratorEditableObjects [_objs, true] } forEach allCurators;
    private _key = "";
    private _parent = if (_parentKey isEqualTo "") then { objNull } else { [_parentKey] call AIZ5_fnc_obj };
    if (isNil "_parent") then { _parent = objNull };
    if (!isNull _parent) then {
        _parent setVariable ["AIZ9_objs", (_parent getVariable ["AIZ9_objs", []]) + _objs];
        _key = _parentKey;
    } else {
        private _main = _objs select 0;
        _main setVariable ["AIZ9_objs", _objs - [_main]];
        _key = [_main, "C"] call AIZ5_fnc_key;
    };
    createHashMapFromArray [["ok", true], ["key", _key], ["placed", count _objs], ["pos", [_c] call AIZ13_fnc_xy]]
};

// ================================================================== PEOPLE, not vehicles
// V012: "teleport P43" (a hostage group) resolved to the group's leader, who sat in the Ghost Hawk -> the helicopter
// was teleported. A person / group key now moves the PEOPLE (out of any vehicle); only a vehicle key moves a vehicle.
AIZ13_fnc_teleportV8 = AIZ8_fnc_teleport;
AIZ8_fnc_teleport = {
    params ["_t", "_pos"];
    private _o = [_t] call AIZ8_fnc_target;
    if (isNil "_o") then { _o = objNull };
    private _low = toLower _t;
    private _people = (_low find "player:") != 0 && {(_low find "vehicle_of:") != 0} && {(_low find "nearest_vehicle:") != 0}
        && {(_o isEqualType grpNull) || {_o isKindOf "CAManBase"}};
    if (!_people) exitWith { [_t, _pos] call AIZ13_fnc_teleportV8 };
    private _us = (if (_o isEqualType grpNull) then { units _o } else { [_o] }) select { alive _x && {!isPlayer _x} };
    if (_us isEqualTo []) exitWith { ["TARGET_NOT_FOUND"] call AIZ13_fnc_fail };
    private _p = [_pos select 0, _pos select 1, 0];
    if (surfaceIsWater _p) exitWith { ["POSITION_IN_WATER"] call AIZ13_fnc_fail };
    {
        private _u = _x;
        if (vehicle _u != _u) then { moveOut _u; unassignVehicle _u };
        private _s = (_p getPos [1.5 + _forEachIndex * 1.2, random 360]) findEmptyPosition [0, 15, "CAManBase"];
        if (_s isEqualTo []) then { _s = _p getPos [2 + _forEachIndex, random 360] };
        [_u, [_s select 0, _s select 1, 0]] spawn { params ["_u", "_s"]; sleep 0.3; _u setPosATL _s };
    } forEach _us;
    createHashMapFromArray [["ok", true], ["moved", format ["%1 (%2 people, on foot)", [_us select 0] call AIZ5_fnc_dispName, count _us]], ["pos", [_p] call AIZ13_fnc_xy]]
};

// V012: the freed hostage was picked as "the nearest friendly" to heal mahdi ("Dimitris: On it. Stay down.")
AIZ13_fnc_nearbyHelpV7 = AIZ7_fnc_nearbyHelp;
AIZ7_fnc_nearbyHelp = {
    params ["_pn", ["_need", "heal"], ["_radius", 500], ["_tid", "H"]];
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p) exitWith { [_pn, _need, _radius, _tid] call AIZ13_fnc_nearbyHelpV7 };
    private _not = (_p nearEntities ["CAManBase", _radius]) select {
        !isPlayer _x && {!(_x getVariable ["AIZ7_busy", false])} && {
            (_x isKindOf "Civilian") || {captive _x} || {_x in AIZ12_puppets} || {(typeOf _x select [0, 2]) == "C_"}
            || {(_x getVariable ["AIZ5_hostage", false])} || {(_x getVariable ["AIZ13_life", ""]) isNotEqualTo ""} || {primaryWeapon _x isEqualTo ""}
        }
    };
    { _x setVariable ["AIZ7_busy", true] } forEach _not;
    private _r = [_pn, _need, _radius, _tid] call AIZ13_fnc_nearbyHelpV7;
    { _x setVariable ["AIZ7_busy", false] } forEach _not;
    _r
};

// ================================================================== VEHICLE STATE (honest damage reports)
// [keys] -> [[key, name, alive, canMove, canFire, damage%, crewAlive, crewInside, fuel%, wheelsOrTracksHit, nearestPlayerM]]
AIZ13_fnc_vehState = {
    params ["_keys"];
    _keys apply {
        private _v = [_x] call AIZ5_fnc_obj;
        if (isNil "_v" || {isNull _v} || {!(_v isKindOf "AllVehicles")} || {_v isKindOf "CAManBase"}) then { [_x, "", false, false, false, 100, 0, 0, 0, false, -1] } else {
            private _hp = getAllHitPointsDamage _v;
            private _wheel = false;
            if (_hp isNotEqualTo []) then {
                { if (((toLower _x) find "wheel" >= 0 || {(toLower _x) find "track" >= 0}) && {((_hp select 2) select _forEachIndex) > 0.6}) then { _wheel = true } } forEach (_hp select 0);
            };
            [_x, getText (configFile >> "CfgVehicles" >> typeOf _v >> "displayName"), alive _v, canMove _v, canFire _v, round (damage _v * 100),
             { alive _x } count (crew _v), count (crew _v), round (fuel _v * 100), _wheel, round ([getPosATL _v] call AIZ3_fnc_nearestPlayerDist)]
        }
    }
};

// ================================================================== TRAVEL
// [player name] -> {ok, moving, kind (car|air|boat|foot), speed km/h, heading, onRoad, vehicle key, crewed by AI}
AIZ13_fnc_travel = {
    params ["_pn"];
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ13_fnc_fail };
    private _v = vehicle _p;
    private _kind = if (_v == _p) then { "foot" } else { if (_v isKindOf "Air") then { "air" } else { if (_v isKindOf "Ship") then { "boat" } else { "car" } } };
    private _vel = velocity _v;
    private _spd = round ((vectorMagnitude _vel) * 3.6);
    private _hd = if (_spd > 3) then { round (((_vel select 0) atan2 (_vel select 1)) + 360) mod 360 } else { round (getDir _v) };
    createHashMapFromArray [["ok", true], ["moving", _spd > (if (_kind == "foot") then { 4 } else { 15 })], ["kind", _kind], ["speed", _spd],
        ["heading", _hd], ["onRoad", isOnRoad (getPosATL _v)], ["vehicle", if (_v == _p) then { "" } else { [_v, "V"] call AIZ5_fnc_key }],
        ["aiDriver", _v != _p && {!isNull driver _v} && {!isPlayer driver _v}], ["pos", [getPosATL _v] call AIZ13_fnc_xy],
        ["height", round ((getPosATL _v) select 2)]]
};

// [player name, distance m] -> {ok, pos, dir, dist, visible} : the road AHEAD of him, following the road network
// (V012 twists used "a point in the direction he faces", which on a winding road is a field)
AIZ13_fnc_aheadRoad = {
    params ["_pn", ["_dist", 700]];
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ13_fnc_fail };
    private _v = vehicle _p;
    private _vel = velocity _v;
    private _hd = if ((vectorMagnitude _vel) > 1) then { ((_vel select 0) atan2 (_vel select 1)) } else { getDir _v };
    private _rs = (getPosATL _v) nearRoads 40;
    if (_rs isEqualTo []) exitWith { ["NOT_ON_A_ROAD"] call AIZ13_fnc_fail };
    _rs = _rs apply { [_x distance2D _v, _x] }; _rs sort true;
    private _cur = (_rs select 0) select 1;
    private _walked = 0; private _seen = [_cur];
    private _dir = _hd;
    while { _walked < _dist } do {
        private _next = (roadsConnectedTo _cur) select { !(_x in _seen) };
        if (_next isEqualTo []) exitWith {};
        private _sc = _next apply { [abs ((((_cur getDir _x) - _dir) + 540) mod 360 - 180), _x] };
        _sc sort true;
        private _best = (_sc select 0) select 1;
        if (((_sc select 0) select 0) > 100) exitWith {};
        _walked = _walked + (_cur distance2D _best);
        _dir = _cur getDir _best;
        _cur = _best; _seen pushBack _cur;
        if (count _seen > 400) exitWith {};
    };
    if (_walked < (_dist * 0.4)) exitWith { ["ROAD_ENDS", [["walked", round _walked]]] call AIZ13_fnc_fail };
    private _pos = getPosATL _cur;
    createHashMapFromArray [["ok", true], ["pos", [_pos] call AIZ13_fnc_xy], ["dir", round _dir], ["dist", round _walked],
        ["visible", ([_pos] call AIZ3_fnc_visibleCount) > 0]]
};

// [[x,y] on a road, dir] -> {ok, left, right}: free ground beside the road (for a stranded car, a shepherd, an ambush)
AIZ13_fnc_roadside = {
    params ["_pos", ["_dir", 0], ["_off", 7]];
    private _out = [];
    {
        private _c = [_pos select 0, _pos select 1] getPos [_off, _dir + _x];
        private _s = [_c, 2.5, 12, -1, true, false] call AIZ13_fnc_clearSpot;
        _out pushBack (if (_s isEqualTo []) then { [] } else { _s });
    } forEach [-90, 90];
    createHashMapFromArray [["ok", true], ["left", _out select 0], ["right", _out select 1]]
};

// ================================================================== TRAVEL TWIST PIECES (placed on the road AHEAD)
// [[x,y] on the road, road dir] -> {ok, car, man, name}: a broken-down civilian car at the roadside, the driver waving
AIZ13_fnc_strandedCar = {
    params ["_pos", ["_dir", 0]];
    private _cls = [["C_Offroad_01_F", "C_Hatchback_01_F", "C_Van_01_transport_F", "C_Truck_02_transport_F", "C_SUV_01_F"]] call AIZ13_fnc_pickCls;
    if (_cls isEqualTo "") exitWith { ["NO_CLASS"] call AIZ13_fnc_fail };
    private _side = selectRandom [90, -90];
    private _q = [[_pos select 0, _pos select 1] getPos [3.5, _dir + _side], 2.6, 10, -1, false, false] call AIZ13_fnc_clearSpot;
    if (_q isEqualTo []) exitWith { ["NO_ROADSIDE_ROOM"] call AIZ13_fnc_fail };
    private _v = createVehicle [_cls, [_q select 0, _q select 1, 0], [], 0, "CAN_COLLIDE"];
    _v setDir (_dir + 8); _v setPosATL [_q select 0, _q select 1, 0];
    _v setFuel 0.05;
    { if ((toLower _x) find "wheel" >= 0) exitWith { _v setHitPointDamage [_x, 1] } } forEach ((getAllHitPointsDamage _v) select 0);
    _v setVariable ["AIZ5_owned", true];
    private _g = createGroup [civilian, true];
    private _m = _g createUnit [[AIZ13_civCls] call AIZ13_fnc_pickCls, (getPosATL _v) getPos [3, _dir + _side], [], 0, "CAN_COLLIDE"];
    _m setVariable ["AIZ5_owned", true];
    _m setDir (_m getDir _pos);
    [_m] spawn { params ["_m"]; sleep 1; [_m, "civ_idle"] call AIZ12_fnc_poseUnit };
    if !(_m in AIZ5_npcs) then { AIZ5_npcs pushBack _m };
    createHashMapFromArray [["ok", true], ["car", [_v, "V"] call AIZ5_fnc_key], ["man", [_m, "N"] call AIZ5_fnc_key], ["name", name _m],
        ["pos", [_q] call AIZ13_fnc_xy]]
};

// [[x,y] on the road, dir] -> {ok, herd, shepherd}: goats / sheep crossing the road with their shepherd
AIZ13_fnc_herd = {
    params ["_pos", ["_dir", 0]];
    private _cls = [["Goat_random_F", "Sheep_random_F"]] call AIZ13_fnc_pickCls;
    if (_cls isEqualTo "") exitWith { ["NO_CLASS"] call AIZ13_fnc_fail };
    private _n = 5 + floor random 5;
    for "_i" from 1 to _n do {
        private _a = createAgent [_cls, [_pos select 0, _pos select 1] getPos [random 9, random 360], [], 0, "NONE"];
        _a setVariable ["AIZ5_owned", true];
        _a moveTo ([_pos select 0, _pos select 1] getPos [25, _dir + 90]);
    };
    private _g = createGroup [civilian, true];
    private _s = _g createUnit [[["C_man_hunter_1_F", "C_man_p_fugitive_F", "C_man_1"]] call AIZ13_fnc_pickCls, [_pos select 0, _pos select 1] getPos [8, _dir - 90], [], 0, "CAN_COLLIDE"];
    _s setVariable ["AIZ5_owned", true];
    _s forceWalk true; _g setBehaviour "CARELESS";
    _s doMove ([_pos select 0, _pos select 1] getPos [30, _dir + 90]);
    if !(_s in AIZ5_npcs) then { AIZ5_npcs pushBack _s };
    createHashMapFromArray [["ok", true], ["herd", _n], ["shepherd", [_s, "N"] call AIZ5_fnc_key], ["name", name _s]]
};

// [[x,y] on the road, dir, bodies] -> {ok, key}: a burnt-out car on the road, maybe bodies beside it
AIZ13_fnc_wreck = {
    params ["_pos", ["_dir", 0], ["_bodies", 1]];
    private _cls = [["Land_Wreck_Offroad_F", "Land_Wreck_Car2_F", "Land_Wreck_Car3_F", "Land_Wreck_Van_F", "Land_Wreck_Truck_dropside_F"]] call AIZ13_fnc_pickCls;
    if (_cls isEqualTo "") exitWith { ["NO_CLASS"] call AIZ13_fnc_fail };
    private _w = createVehicle [_cls, [_pos select 0, _pos select 1, 0], [], 0, "CAN_COLLIDE"];
    _w setDir (_dir + 20 + random 40); _w setPosATL [_pos select 0, _pos select 1, 0];
    private _objs = [];
    if (isClass (configFile >> "CfgVehicles" >> "test_EmptyObjectForFireBig")) then {
        private _f = createVehicle ["test_EmptyObjectForFireBig", getPosATL _w, [], 0, "CAN_COLLIDE"];
        _f attachTo [_w, [0, 0, 0.5]]; _objs pushBack _f;
    };
    private _g = createGroup [civilian, true];
    for "_i" from 1 to (_bodies max 0) do {
        private _b = _g createUnit [[AIZ13_civCls] call AIZ13_fnc_pickCls, (getPosATL _w) getPos [3 + random 3, random 360], [], 0, "CAN_COLLIDE"];
        _b setDamage 1; _objs pushBack _b;
    };
    _w setVariable ["AIZ9_objs", _objs];
    createHashMapFromArray [["ok", true], ["key", [_w, "C"] call AIZ5_fnc_key], ["pos", [_pos] call AIZ13_fnc_xy]]
};

// [player name] -> {ok, wheel}: one wheel of the car he is in goes flat (a nail, a pothole)
AIZ13_fnc_flatTire = {
    params ["_pn"];
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p || {vehicle _p == _p} || {!((vehicle _p) isKindOf "Car")}) exitWith { ["NOT_IN_A_CAR"] call AIZ13_fnc_fail };
    private _v = vehicle _p;
    private _ws = ((getAllHitPointsDamage _v) select 0) select { (toLower _x) find "wheel" >= 0 && {(toLower _x) find "steering" < 0} };
    if (_ws isEqualTo []) exitWith { ["NO_WHEELS"] call AIZ13_fnc_fail };
    private _w = selectRandom _ws;
    _v setHitPointDamage [_w, 1];
    createHashMapFromArray [["ok", true], ["wheel", _w], ["vehicle", [_v] call AIZ5_fnc_dispName]]
};

// ================================================================== COVER
// [unit position, threat position, search radius] -> [x,y,0] behind the best nearby cover, or []
AIZ13_fnc_coverPoint = {
    params ["_from", "_threat", ["_r", 30], ["_taken", []]];
    private _objs = nearestTerrainObjects [_from, ["TREE", "SMALL TREE", "BUSH", "ROCK", "ROCKS", "WALL", "FENCE", "HIDE"], _r, true, true];
    _objs append ((nearestObjects [_from, ["BagFence_base_F", "HBarrier_base_F", "Wall", "Land_CncBarrier_F", "Land_CncBarrierMedium_F"], _r]) select { !(_x isKindOf "AllVehicles") });
    private _best = []; private _bestS = 1e9; private _n = 0;
    {
        if (_n < 14) then {
            _n = _n + 1;
            private _op = getPosATL _x;
            private _ext = ([_x] call AIZ13_fnc_extent) min 3;
            private _c = _op getPos [_ext + 0.7, _threat getDir _op];
            if (!(surfaceIsWater _c) && {(_taken findIf { (_x distance2D _c) < 2.5 }) < 0}) then {
                private _eye = AGLToASL [_threat select 0, _threat select 1, 1.7];
                private _vis = [objNull, "VIEW", objNull] checkVisibility [_eye, AGLToASL [_c select 0, _c select 1, 1.0]];
                private _s = (_from distance2D _c) + _vis * 60 - (if ((_c distance2D _threat) > (_from distance2D _threat) + 15) then { -10 } else { 0 });
                if (_vis < 0.6 && {_s < _bestS}) then { _bestS = _s; _best = [_c select 0, _c select 1, 0] };
            };
        };
    } forEach _objs;
    _best
};

// [group, threat position] -> number of men sent to cover. They crouch / lie behind it and stay.
AIZ13_fnc_takeCover = {
    params ["_g", "_threat"];
    private _taken = []; private _n = 0;
    {
        private _u = _x;
        if (alive _u && {vehicle _u == _u} && {!isPlayer _u} && {_u checkAIFeature "PATH"}) then {
            private _c = [getPosATL _u, _threat, 35, _taken] call AIZ13_fnc_coverPoint;
            if (_c isNotEqualTo []) then {
                _taken pushBack _c; _n = _n + 1;
                [_u] call AIZ12_fnc_pFree;
                _u doMove _c;
                _u setVariable ["AIZ13_cover", _c];
                [_u, _c, _threat] spawn {
                    params ["_u", "_c", "_threat"];
                    private _t0 = time;
                    waitUntil { sleep 1; !alive _u || {(_u distance2D _c) < 2.2} || {time - _t0 > 40} };
                    if (alive _u) then {
                        doStop _u;
                        _u setUnitPos (if ((_u distance2D _threat) < 250) then { "MIDDLE" } else { selectRandom ["MIDDLE", "DOWN"] });
                        _u doWatch (AGLToASL [_threat select 0, _threat select 1, 1.5]);
                    };
                };
            } else { _u setUnitPos "MIDDLE" };
        };
    } forEach (units _g);
    _g setVariable ["AIZ13_dugIn", [time, _threat]];
    _n
};

// defenders dig in when the fight comes: hostile groups that hold a spot (no plan, no waypoints, not a garrison) take
// cover facing the players once they know about them (or a player is within 250 m / they are in combat), within 800 m;
// again if the players come from another side
AIZ13_fnc_digInTick = {
    private _ps = call AIZ12_fnc_playersSide;
    {
        private _g = _x;
        private _l = leader _g;
        if (!isNull _l && {alive _l} && {!isPlayer _l} && {vehicle _l == _l} && {(side _g) != civilian} && {((side _g) getFriend _ps) < 0.6}
            && {!(_g in AIZ12_playGroups)} && {(count waypoints _g) <= 1} && {_l checkAIFeature "PATH"} && {(speed _l) < 3}
            && {(units _g) findIf { isPlayer _x } < 0} && {({ alive _x } count (units _g)) >= 2}) then {
            private _pl = (allPlayers select { alive _x && {(_x distance2D _l) < 800} }) apply { [_x distance2D _l, _x] };
            if (_pl isNotEqualTo []) then {
                _pl sort true;
                private _tgt = (_pl select 0) select 1;
                // only once they are AWARE of the players (posed guards stay relaxed until something happens)
                if ((_g knowsAbout _tgt) >= 0.7 || {(behaviour _l) == "COMBAT"} || {((_pl select 0) select 0) <= 250}) then {
                    private _tp = getPosATL _tgt;
                    private _dug = _g getVariable ["AIZ13_dugIn", []];
                    if (_dug isEqualTo [] || {(abs (((_l getDir (_dug select 1)) - (_l getDir _tp) + 540) mod 360 - 180)) > 60}) then {
                        private _n = [_g, _tp] call AIZ13_fnc_takeCover;
                        if (_n > 0) then { ["play", [["group", [_g, "P"] call AIZ5_fnc_key], ["play", "dig_in"], ["stage", "in_cover"], ["note", format ["%1 men behind cover", _n]]]] call AIZ12_fnc_ev };
                    };
                };
            };
        };
    } forEach (allGroups select { (side _x) in [east, independent, west] && {local _x} });
};

// plays: "take_cover" is new; "bound" now moves from cover to cover (V012: across the open road)
if !("take_cover" in AIZ12_plays) then { AIZ12_plays pushBack "take_cover" };
AIZ13_fnc_playTickV12 = AIZ12_fnc_playTick;
AIZ12_fnc_playTick = {
    params ["_g"];
    private _p = _g getVariable ["AIZ12_play", []];
    if (_p isEqualTo []) exitWith {};
    _p params ["_play", "_tpos", "_t0", "_stage", "_trig", "_tStage", "_size0"];
    if !(_play in ["take_cover", "bound"]) exitWith { [_g] call AIZ13_fnc_playTickV12 };
    private _us = (units _g) select { alive _x && {!captive _x} };
    if (_us isEqualTo []) exitWith { AIZ12_playGroups = AIZ12_playGroups - [_g] };
    if (count _us <= (_size0 / 2) max 1 && {_size0 >= 3}) exitWith { [_g] call AIZ13_fnc_playTickV12 };
    private _l = leader _g;
    private _kn = [_g] call AIZ12_fnc_known;
    private _kpos = if (_kn isNotEqualTo []) then { _kn select 1 } else { _tpos };
    private _set = { params ["_s", ["_n", ""]]; _p set [3, _s]; _p set [5, time]; [_g, _s, _n] call AIZ12_fnc_pev };
    if (_play == "take_cover") exitWith {
        private _thr = if (_kpos isNotEqualTo []) then { _kpos } else {
            private _pl = (allPlayers select { alive _x }) apply { [_x distance2D _l, _x] }; _pl sort true;
            if (_pl isEqualTo []) then { [] } else { getPosATL ((_pl select 0) select 1) }
        };
        if (_thr isEqualTo []) exitWith {};
        if (_stage == "start") then {
            private _n = [_g, _thr] call AIZ13_fnc_takeCover;
            _g setCombatMode "YELLOW"; _g setBehaviour "COMBAT";
            ["in_cover", format ["%1 men behind cover", _n]] call _set;
        };
        if (_stage == "in_cover" && {time - _tStage > 25} && {_kpos isNotEqualTo []}) then {
            { if (_forEachIndex % 2 == 0 && {(_x distance2D _kpos) < 400}) then { _x doSuppressiveFire (AGLToASL (_kpos vectorAdd [random 6 - 3, random 6 - 3, 1])) } } forEach _us;
            _p set [5, time];
        };
    };
    // bound: half the group moves 25-55 m to COVER towards the enemy while the other half suppresses from cover
    if (_kpos isEqualTo []) exitWith {};
    if ((_l distance2D _kpos) < 60) exitWith { _p set [0, "assault"]; ["assault", "close enough to rush"] call _set };
    if (time - _tStage > 11 || {_stage == "start"}) then {
        private _team = if (_stage == "A") then {"B"} else {"A"};
        ["move_" + _team, "cover to cover"] call _set; _p set [3, _team];
        private _taken = [];
        {
            private _mine = if (_team == "A") then { _forEachIndex % 2 == 0 } else { _forEachIndex % 2 == 1 };
            if (_mine) then {
                private _ahead = (getPosATL _x) getPos [40, (_x getDir _kpos) + (random 40 - 20)];
                private _c = [_ahead, _kpos, 25, _taken] call AIZ13_fnc_coverPoint;
                if (_c isEqualTo []) then { _c = _ahead };
                _taken pushBack _c;
                _x setUnitPos "MIDDLE"; _x forceSpeed -1;
                _x doMove _c;
            } else {
                doStop _x; _x setUnitPos "MIDDLE"; _x doSuppressiveFire (AGLToASL (_kpos vectorAdd [0, 0, 1]));
            };
        } forEach _us;
    };
};

[] spawn {
    sleep 20;
    while { true } do {
        if (missionNamespace getVariable ["AIZ13_digIn", true]) then { call AIZ13_fnc_digInTick };
        sleep 6;
    };
};

diag_log "AIZ13: clear-ground sets, scatter, travel, vehicle state, cover loaded";
