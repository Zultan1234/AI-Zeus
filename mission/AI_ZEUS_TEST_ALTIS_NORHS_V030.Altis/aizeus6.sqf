/*
    AI ZEUS V006 - mission additions (server). Loaded after the V5 files.
      AIZ6_fnc_status    : facts about vehicles / groups / players for the Python verifier
      AIZ6_fnc_findSite  : scored landing zones, staging areas, rally points, overwatch
      AIZ6_fnc_support   : a support team (engineers / medic / ammo / infantry) that DRIVES in
                           from an unseen staging area, unloads and does its job; reports stages
      AIZ6_fnc_moveGroup : move / hold / follow for any group the agent knows by key
    Events: AIZ5_EVT ... type "support" (stage: enroute, stuck, arrived, working, done, failed)
*/
if (!isServer) exitWith {};
if (!isNil "AIZ6_loaded") exitWith {};
AIZ6_loaded = true;

// extra compositions for place_units
AIZ5_comp set ["engineers", createHashMapFromArray [
    ["east", ["O_engineer_F", "O_soldier_repair_F", "O_Soldier_F"]],
    ["west", ["B_engineer_F", "B_soldier_repair_F", "B_Soldier_F"]],
    ["independent", ["I_engineer_F", "I_Soldier_repair_F", "I_soldier_F"]]]];
AIZ5_comp set ["medics", createHashMapFromArray [
    ["east", ["O_medic_F", "O_Soldier_F"]], ["west", ["B_medic_F", "B_Soldier_F"]], ["independent", ["I_medic_F", "I_soldier_F"]]]];

AIZ6_supportClasses = createHashMapFromArray [
    ["engineers", AIZ5_comp get "engineers"],
    ["medic", AIZ5_comp get "medics"],
    ["ammo", createHashMapFromArray [["east", ["O_Soldier_A_F", "O_Soldier_F"]], ["west", ["B_Soldier_A_F", "B_Soldier_F"]], ["independent", ["I_Soldier_A_F", "I_soldier_F"]]]],
    ["infantry", AIZ5_comp get "fireteam"]
];
AIZ6_supportVehicles = createHashMapFromArray [
    ["engineers", createHashMapFromArray [["west", ["B_Truck_01_Repair_F", "B_MRAP_01_F"]], ["east", ["O_Truck_03_repair_F", "O_MRAP_02_F"]], ["independent", ["I_Truck_02_box_F", "I_MRAP_03_F"]]]],
    ["medic", createHashMapFromArray [["west", ["B_Truck_01_medical_F", "B_MRAP_01_F"]], ["east", ["O_Truck_03_medical_F", "O_MRAP_02_F"]], ["independent", ["I_Truck_02_medical_F", "I_MRAP_03_F"]]]],
    ["ammo", createHashMapFromArray [["west", ["B_Truck_01_ammo_F", "B_MRAP_01_F"]], ["east", ["O_Truck_03_ammo_F", "O_MRAP_02_F"]], ["independent", ["I_Truck_02_ammo_F", "I_MRAP_03_F"]]]],
    ["infantry", createHashMapFromArray [["west", ["B_Truck_01_transport_F", "B_MRAP_01_F"]], ["east", ["O_Truck_03_transport_F", "O_MRAP_02_F"]], ["independent", ["I_Truck_02_transport_F", "I_MRAP_03_F"]]]]
];

AIZ6_fnc_hostileNear = {
    // number of alive units hostile to the players within _r of _p
    params ["_p", "_r"];
    private _ps = call AIZ3_fnc_playerSide;
    { alive _x && {!isPlayer _x} && {(side group _x) != civilian} && {((side group _x) getFriend _ps) < 0.6} } count (_p nearEntities [["CAManBase", "LandVehicle"], _r])
};

// ------------------------------------------------------------------ status for the verifier
// [keys] -> {ok, items: {key: {...}}, players: [...]}
AIZ6_fnc_status = {
    params [["_keys", []]];
    private _items = createHashMap;
    {
        private _k = _x;
        private _o = [_k] call AIZ5_fnc_obj;
        private _h = createHashMap;
        if (_o isEqualType grpNull) then {
            if (isNull _o) then { _h set ["exists", false] } else {
                private _alive = (units _o) select { alive _x };
                _h set ["exists", true];
                _h set ["kind", "group"];
                _h set ["alive", count _alive];
                if (_alive isNotEqualTo []) then {
                    private _l = leader _o;
                    if (!alive _l) then { _l = _alive select 0 };
                    private _p = getPosATL _l;
                    _h set ["pos", [round (_p select 0), round (_p select 1)]];
                    _h set ["speed", round (speed (vehicle _l))];
                    _h set ["inVehicle", (vehicle _l) != _l];
                };
            };
        } else {
            if (isNull _o) then { _h set ["exists", false] } else {
                private _p = getPosATL _o;
                _h set ["exists", true];
                _h set ["kind", if (_o isKindOf "Air") then {"air"} else { if (_o isKindOf "CAManBase") then {"man"} else {"vehicle"} }];
                _h set ["alive", alive _o];
                _h set ["pos", [round (_p select 0), round (_p select 1)]];
                _h set ["height", round (_p select 2)];
                _h set ["speed", round (speed _o)];
                _h set ["landed", isTouchingGround _o || {(_p select 2) < 2}];
                _h set ["damage", (round ((damage _o) * 100)) / 100];
                _h set ["crew", { alive _x } count (crew _o)];
                _h set ["players", ((crew _o) select { isPlayer _x }) apply { name _x }];
                _h set ["name", [_o] call AIZ5_fnc_dispName];
            };
        };
        _items set [_k, _h];
    } forEach _keys;
    private _pl = (allPlayers select { alive _x }) apply {
        private _p = getPosATL _x;
        createHashMapFromArray [["name", name _x], ["pos", [round (_p select 0), round (_p select 1)]],
            ["vehicle", if (vehicle _x == _x) then {""} else { [vehicle _x, "V"] call AIZ5_fnc_key }],
            ["damage", (round ((damage _x) * 100)) / 100]]
    };
    createHashMapFromArray [["ok", true], ["items", _items], ["players", _pl]]
};

// ------------------------------------------------------------------ site finder
// [purpose lz|staging|rally|overwatch|drop, center [x,y], minR, maxR, avoidEnemiesM, count] -> {ok, sites:[...]}
// Run it SCHEDULED (the agent sends it with spawn) - it samples terrain.
AIZ6_fnc_findSite = {
    params [["_purpose", "lz"], "_center", ["_minR", 0], ["_maxR", 500], ["_avoid", 300], ["_count", 3]];
    _purpose = toLower _purpose;
    private _c = [_center select 0, _center select 1, 0];
    private _baseH = getTerrainHeightASL _c;
    private _found = [];
    private _relaxedList = [];
    private _tries = 0;
    private _range = (_maxR - _minR) max 10;
    while { (count _found) < 12 && {_tries < 220} } do {
        _tries = _tries + 1;
        private _p = _c getPos [_minR + (sqrt (random 1)) * _range, random 360];
        _p set [2, 0];
        if (!surfaceIsWater _p) then {
            private _onRoad = false;
            if (_purpose isEqualTo "staging") then {
                private _rd = _p nearRoads 80;
                if (_rd isNotEqualTo []) then { _p = getPosATL (_rd select 0); _p set [2, 0]; _onRoad = true };
            };
            private _clear = switch (_purpose) do {
                case "lz": { 14 };
                case "drop": { 8 };
                default { 5 };
            };
            private _flat = (_p isFlatEmpty [_clear, 0, if (_purpose in ["lz", "drop"]) then {0.2} else {0.35}, _clear, 0, false, objNull]) isNotEqualTo [];
            if (_onRoad) then { _flat = true };
            private _bld = count (nearestObjects [_p, ["House", "Building"], if (_purpose isEqualTo "lz") then {35} else {12}]);
            private _obst = if (_purpose in ["lz", "drop"]) then {
                count (nearestTerrainObjects [_p, ["TREE", "SMALL TREE", "BUSH", "HOUSE", "BUILDING", "WALL", "FENCE", "ROCK", "ROCKS", "POWER LINES", "TRANSMITTER"], if (_purpose isEqualTo "lz") then {18} else {8}, false])
            } else { 0 };
            private _enemy = [_p, _avoid] call AIZ6_fnc_hostileNear;
            private _vis = if (_purpose isEqualTo "staging") then { [_p] call AIZ3_fnc_visibleCount } else { 0 };
            private _dPl = [_p] call AIZ3_fnc_nearestPlayerDist;
            private _hgt = (getTerrainHeightASL _p) - _baseH;
            private _ok = _flat && {_bld == 0} && {_obst == 0} && {_enemy == 0} && {_vis == 0};
            if (_purpose isEqualTo "overwatch") then { _ok = _ok && {_hgt > 8} };
            if (_purpose isEqualTo "staging") then { _ok = _ok && {_onRoad} };
            // score: close to the wanted spot, far from enemies, open ground
            private _score = 100 - ((_p distance2D _c) / (_maxR max 1)) * 40 - _bld * 6 - _obst * 4 - _enemy * 25 - _vis * 30;
            if (_purpose isEqualTo "overwatch") then { _score = _score + (_hgt min 60) };
            if (_onRoad) then { _score = _score + 10 };
            private _rec = createHashMapFromArray [
                ["pos", [round (_p select 0), round (_p select 1)]], ["distFromCenter", round (_p distance2D _c)],
                ["bearingFromCenter", round (_c getDir _p)], ["buildingsNear", _bld], ["obstacles", _obst],
                ["enemiesWithin", _enemy], ["visibleToPlayers", _vis], ["nearestPlayer", round _dPl],
                ["onRoad", _onRoad], ["flat", _flat], ["heightAbove", round _hgt], ["score", round _score]];
            if (_ok) then { _found pushBack [_score, _rec] } else {
                if (_flat && {_enemy == 0} && {_vis == 0} && {_obst <= 3}) then { _relaxedList pushBack [_score, _rec] };
            };
        };
    };
    private _quality = "good";
    if (_found isEqualTo []) then { _found = _relaxedList; _quality = "relaxed" };
    _found sort false;
    private _out = (_found select [0, _count max 1]) apply { (_x select 1) set ["quality", _quality]; _x select 1 };
    createHashMapFromArray [["ok", _out isNotEqualTo []], ["code", if (_out isEqualTo []) then {"NO_SITE"} else {""}],
        ["purpose", _purpose], ["tries", _tries], ["sites", _out]]
};

// ------------------------------------------------------------------ support team that drives in
// [kind, side, staging [x,y], dest [x,y], targetKey, taskId]
AIZ6_fnc_support = {
    params ["_kind", ["_sideName", "west"], "_staging", "_dest", ["_targetKey", ""], ["_tid", "S"]];
    _kind = toLower _kind;
    _sideName = toLower _sideName;
    if (!(_kind in AIZ6_supportClasses)) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_SUPPORT"], ["allowed", keys AIZ6_supportClasses]] };
    private _classes = ((AIZ6_supportClasses get _kind) getOrDefault [_sideName, []]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    private _vehs = ((AIZ6_supportVehicles get _kind) getOrDefault [_sideName, []]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_classes isEqualTo [] || {_vehs isEqualTo []}) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_CLASSES_FOR_SIDE"]] };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + (count _classes) + 1 > 80) exitWith { createHashMapFromArray [["ok", false], ["code", "UNIT_BUDGET"]] };
    private _s3 = [_staging select 0, _staging select 1, 0];
    private _cls = _vehs select 0;
    private _spot = _s3 findEmptyPosition [0, 60, _cls];
    if (_spot isEqualTo []) then { _spot = _s3 };
    private _veh = createVehicle [_cls, _spot, [], 0, "NONE"];
    if (isNull _veh) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_VEHICLE"]] };
    private _rd = _spot nearRoads 50;
    if (_rd isNotEqualTo []) then {
        private _r = _rd select 0;
        private _con = roadsConnectedTo _r;
        if (_con isNotEqualTo []) then { _veh setDir (_r getDir (_con select 0)) };
    };
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _grp = createGroup [_side, true];
    private _drv = _grp createUnit [_classes select ((count _classes) - 1), _spot, [], 5, "NONE"];
    _drv moveInDriver _veh;
    private _team = [];
    { private _u = _grp createUnit [_x, _spot, [], 5, "NONE"]; _u moveInCargo _veh; _team pushBack _u } forEach _classes;
    { _x setVariable ["AIZ5_owned", true]; _x setSkill AIZ3_skill } forEach (units _grp);
    _grp setBehaviour "AWARE"; _grp setCombatMode "YELLOW"; _grp setSpeedMode "FULL";
    private _gk = [_grp, "P"] call AIZ5_fnc_key;
    private _vk = [_veh, "V"] call AIZ5_fnc_key;
    { _x addCuratorEditableObjects [(units _grp) + [_veh], true] } forEach allCurators;
    private _dist = round (_veh distance2D [_dest select 0, _dest select 1]);
    [_veh, _grp, _team, _kind, [_dest select 0, _dest select 1, 0], _targetKey, _tid, _gk, _vk] spawn {
        params ["_veh", "_grp", "_team", "_kind", "_dest", "_targetKey", "_tid", "_gk", "_vk"];
        private _ev = { params ["_s", ["_n", ""]]; ["support", createHashMapFromArray [["task", _tid], ["group", _gk], ["vehicle", _vk], ["stage", _s], ["note", _n]]] call AIZ5_fnc_event };
        private _target = [_targetKey] call AIZ5_fnc_obj;
        private _goal = if (!isNull _target && {_target isEqualType objNull}) then { getPosATL _target } else { _dest };
        _grp move _goal;
        _veh doMove _goal;
        ["enroute", format ["%1 m to go", round (_veh distance2D _goal)]] call _ev;
        private _last = getPosATL _veh; private _stuck = 0; private _t0 = time;
        waitUntil {
            sleep 5;
            if (!isNull _target && {_target isEqualType objNull} && {alive _target}) then { _goal = getPosATL _target };
            private _moved = _veh distance2D _last;
            _last = getPosATL _veh;
            if (_moved < 6 && {(_veh distance2D _goal) > 90}) then {
                _stuck = _stuck + 1;
                if (_stuck in [3, 6, 9]) then {
                    _grp move _goal; _veh doMove _goal;
                    if (_stuck == 6) then {
                        // nudge back onto the nearest road towards the goal
                        private _rds = (_veh nearRoads 120) apply { [_x distance2D _goal, _x] };
                        _rds sort true;
                        if (_rds isNotEqualTo []) then { _veh setPos (getPosATL ((_rds select 0) select 1)) };
                    };
                    ["stuck", format ["not moving, %1 m to go (retry %2)", round (_veh distance2D _goal), _stuck / 3]] call _ev;
                };
            } else { _stuck = 0 };
            !alive _veh || {!alive (driver _veh)} || {(_veh distance2D _goal) < 70} || {_stuck >= 12} || {time - _t0 > 900}
        };
        if (!alive _veh || {({ alive _x } count (units _grp)) == 0}) exitWith { ["failed", "vehicle or team destroyed"] call _ev };
        if ((_veh distance2D _goal) >= 70) exitWith { ["failed", format ["could not get through, stopped %1 m short", round (_veh distance2D _goal)]] call _ev };
        doStop _veh;
        { unassignVehicle _x; doGetOut _x } forEach (_team select { alive _x });
        sleep 4;
        ["arrived", format ["%1 dismounted %2 m from target", _kind, round (_veh distance2D _goal)]] call _ev;
        switch (_kind) do {
            case "engineers": {
                if (isNull _target || {!(_target isEqualType objNull)}) exitWith { ["done", "engineers on site (no vehicle to repair given)"] call _ev };
                { _x doMove (getPosATL _target) } forEach (_team select { alive _x });
                private _t = time;
                waitUntil { sleep 2; ({ alive _x && {(_x distance _target) < 12} } count _team) > 0 || {time - _t > 120} || {!alive _target} };
                if (!alive _target) exitWith { ["failed", "target vehicle is destroyed - cannot repair"] call _ev };
                if (({ alive _x && {(_x distance _target) < 12} } count _team) == 0) exitWith { ["failed", "engineers could not reach the vehicle"] call _ev };
                ["working", "repairing"] call _ev;
                { if (alive _x && {(_x distance _target) < 15}) then { _x playMoveNow "AinvPknlMstpSnonWnonDnon_medic_1" } } forEach _team;
                sleep 25;
                if (!alive _target) exitWith { ["failed", "vehicle destroyed during repair"] call _ev };
                _target setDamage 0;
                _target setFuel ((fuel _target) max 0.5);
                ["done", format ["%1 repaired", [_target] call AIZ5_fnc_dispName]] call _ev;
            };
            case "medic": {
                ["working", "treating wounded"] call _ev;
                sleep 15;
                private _healed = 0;
                { if ((_x distance2D _veh) < 60) then { _x setDamage 0; _healed = _healed + 1 } } forEach (allPlayers select { alive _x });
                ["done", format ["%1 player(s) treated", _healed]] call _ev;
            };
            case "ammo": {
                private _crate = createVehicle ["Box_NATO_Ammo_F", (getPosATL _veh) getPos [8, random 360], [], 0, "NONE"];
                ["done", "ammo crate dropped next to the truck"] call _ev;
            };
            default {
                [_grp, getPosATL _veh] call BIS_fnc_taskDefend;
                ["done", "team in position"] call _ev;
            };
        };
    };
    createHashMapFromArray [["ok", true], ["task", _tid], ["group", _gk], ["vehicle", _vk], ["name", [_veh] call AIZ5_fnc_dispName],
        ["units", count (units _grp)], ["distance", _dist], ["etaSec", round (_dist / 9)]]
};

// ------------------------------------------------------------------ move / hold / follow
// [groupKey, dest [x,y] or [], mode move|hold|follow, playerName]
AIZ6_fnc_moveGroup = {
    params ["_gk", ["_dest", []], ["_mode", "move"], ["_pn", ""]];
    private _g = [_gk] call AIZ5_fnc_obj;
    if (_g isEqualType objNull) then { _g = group _g };
    if (isNull _g || {({ alive _x } count (units _g)) == 0}) exitWith { createHashMapFromArray [["ok", false], ["code", "GROUP_NOT_FOUND"]] };
    for "_i" from ((count (waypoints _g)) - 1) to 1 step -1 do { deleteWaypoint [_g, _i] };
    { _x enableAI "PATH"; _x doFollow (leader _g) } forEach (units _g);
    switch (toLower _mode) do {
        case "hold": { { doStop _x } forEach (units _g) };
        case "follow": {
            private _p = [_pn] call AIZ5_fnc_player;
            if (isNull _p) exitWith {};
            _g setVariable ["AIZ6_follow", _p];
            [_g] spawn {
                params ["_g"];
                for "_i" from 1 to 120 do {
                    private _p = _g getVariable ["AIZ6_follow", objNull];
                    if (isNull _p || {!alive _p} || {({ alive _x } count (units _g)) == 0}) exitWith {};
                    if (((leader _g) distance _p) > 25) then { _g move (getPosATL _p) };
                    sleep 10;
                };
            };
        };
        default {
            if (_dest isEqualTo []) exitWith {};
            _g setVariable ["AIZ6_follow", objNull];
            private _wp = _g addWaypoint [[_dest select 0, _dest select 1, 0], 0];
            _wp setWaypointType "MOVE";
            _g setCurrentWaypoint _wp;
            _g move [_dest select 0, _dest select 1, 0];
        };
    };
    private _l = leader _g;
    createHashMapFromArray [["ok", true], ["group", _gk], ["mode", _mode], ["alive", { alive _x } count (units _g)],
        ["distance", if (_dest isEqualTo []) then {0} else { round (_l distance2D [_dest select 0, _dest select 1]) }]]
};

diag_log "AIZ6: loaded";
