/*
    AI ZEUS V007 - mission additions (server). Loaded after V6.
      AIZ7_fnc_context    : V5 context + nearby SOLDIERS / crews (any side) so they can hear direct chat
      AIZ7_fnc_nearbyHelp : the nearest friendly AI helps a player (heal / repair / cover) instead of
                            sending a truck from far away. Reports as a "support" event (same stages).
      AIZ7_fnc_encounter  : small en-route encounter on a road ahead of the players
                            (civilian_checkpoint | broken_vehicle | refugees | small_patrol)
      AIZ7_fnc_markers    : the map markers players placed (text, type, colour, position)
*/
if (!isServer) exitWith {};
if (!isNil "AIZ7_loaded") exitWith {};
AIZ7_loaded = true;

// ------------------------------------------------------------------ context with soldiers
AIZ7_fnc_context = {
    params [["_name", ""]];
    private _h = [_name] call AIZ5_fnc_context;
    if !(_h getOrDefault ["ok", false]) exitWith { _h };
    private _p = [_name] call AIZ5_fnc_player;
    private _ps = side group _p;
    private _men = [];
    {
        if (_x isKindOf "CAManBase") then { _men pushBack _x } else { _men append ((crew _x) select { alive _x }) };
    } forEach (_p nearEntities [["CAManBase", "LandVehicle", "Air"], 40]);
    _men append ((crew (vehicle _p)) select { _x != _p });          // V010: the crew of the player's own vehicle
    _men = (_men arrayIntersect _men) select { alive _x && {!isPlayer _x} && {(side group _x) != civilian} && {!(_x getVariable ["AIZ9_hostage", false])} };
    private _list = [];
    {
        private _s = side group _x;
        private _v = vehicle _x;
        private _role = if (_v != _x) then {
            if (driver _v == _x && {_v isKindOf "Air"}) then {"pilot"} else { if (driver _v == _x) then {"driver"} else {"crew"} }
        } else { getText (configFile >> "CfgVehicles" >> typeOf _x >> "displayName") };
        _list pushBack createHashMapFromArray [
            ["npc", [_x, "N"] call AIZ5_fnc_key], ["name", _x getVariable ["AIZ5_name", name _x]],
            ["side", str _s], ["friendly", (_s getFriend _ps) >= 0.6], ["dist", round (_p distance _x)],
            ["dir", [_p, _x] call AIZ5_fnc_relDir], ["role", _role], ["group", [group _x, "P"] call AIZ5_fnc_key],
            ["medic", _x getUnitTrait "Medic"], ["engineer", _x getUnitTrait "Engineer"],
            ["captive", captive _x], ["inPlayerGroup", group _x == group _p],
            ["inMyVehicle", vehicle _p != _p && {vehicle _x == vehicle _p}]];
    } forEach _men;
    private _idx = [];
    { _idx pushBack [_x get "dist", _forEachIndex] } forEach _list;
    _idx sort true;
    _h set ["soldiers", (_idx select [0, 6]) apply { _list select (_x select 1) }];
    _h
};

// ------------------------------------------------------------------ nearby friendly help
// [playerName, need heal|repair|cover, radius, taskId] -> {ok, group, unit, name, dist}
AIZ7_fnc_nearbyHelp = {
    params ["_pn", ["_need", "heal"], ["_radius", 500], ["_tid", "H"]];
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p) exitWith { createHashMapFromArray [["ok", false], ["code", "PLAYER_NOT_FOUND"]] };
    private _ps = side group _p;
    private _cands = (_p nearEntities ["CAManBase", _radius]) select {
        alive _x && {!isPlayer _x} && {vehicle _x == _x} && {(side group _x) == _ps} && {!(_x getVariable ["AIZ7_busy", false])}
    };
    private _target = objNull;
    if (_need == "repair") then {
        private _vs = (_p nearEntities [["LandVehicle", "Air"], 80]) select { alive _x && {(damage _x) > 0.05 || {!canMove _x}} };
        _vs = _vs apply { [_p distance _x, _x] };
        _vs sort true;
        if (_vs isNotEqualTo []) then { _target = (_vs select 0) select 1 };
    };
    if (_need == "repair" && {isNull _target}) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_DAMAGED_VEHICLE_NEAR_PLAYER"]] };
    // prefer the right specialist, then the closest
    private _scored = _cands apply {
        private _bonus = switch (_need) do {
            case "heal": { if (_x getUnitTrait "Medic") then {300} else {0} };
            case "repair": { if (_x getUnitTrait "Engineer") then {300} else {0} };
            default { 0 };
        };
        [(_p distance _x) - _bonus, _x]
    };
    _scored sort true;
    if (_scored isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_FRIENDLY_NEAR"], ["radius", _radius]] };
    private _u = (_scored select 0) select 1;
    private _g = group _u;
    private _gk = [_g, "P"] call AIZ5_fnc_key;
    private _uk = [_u, "N"] call AIZ5_fnc_key;
    _u setVariable ["AIZ7_busy", true];
    private _dist = round (_u distance _p);
    [_u, _p, _need, _target, _tid, _gk, _uk] spawn {
        params ["_u", "_p", "_need", "_target", "_tid", "_gk", "_uk"];
        private _ev = { params ["_s", ["_n", ""]]; ["support", createHashMapFromArray [["task", _tid], ["group", _gk], ["vehicle", _uk], ["stage", _s], ["note", _n]]] call AIZ5_fnc_event };
        private _goal = if (isNull _target) then { _p } else { _target };
        _u enableAI "PATH"; _u setUnitPos "AUTO"; _u forceSpeed -1;
        ["enroute", format ["%1 moving to you, %2 m", name _u, round (_u distance _goal)]] call _ev;
        private _t0 = time;
        if (_need == "cover") exitWith {
            (group _u) move (getPosATL _p);
            waitUntil { sleep 3; !alive _u || {(_u distance _p) < 30} || {time - _t0 > 300} };
            _u setVariable ["AIZ7_busy", false];
            if (!alive _u) exitWith { ["failed", "helper killed on the way"] call _ev };
            if ((_u distance _p) >= 30) exitWith { ["failed", "could not reach you"] call _ev };
            ["arrived", "team next to you"] call _ev;
            [group _u, getPosATL _p] call BIS_fnc_taskDefend;
            ["done", "covering your position"] call _ev;
        };
        waitUntil { sleep 2; _u doMove (getPosATL _goal); !alive _u || {!alive _p} || {(_u distance _goal) < 4} || {time - _t0 > 300} };
        if (!alive _u) exitWith { ["failed", "helper killed on the way"] call _ev };
        if ((_u distance _goal) >= 4) exitWith { _u setVariable ["AIZ7_busy", false]; ["failed", "could not reach you in 5 minutes"] call _ev };
        doStop _u;
        ["arrived", format ["%1 is with you", name _u]] call _ev;
        ["working", if (_need == "heal") then {"treating"} else {"repairing"}] call _ev;
        _u playMoveNow "AinvPknlMstpSnonWnonDnon_medic_1";
        sleep (if (_need == "heal") then {10} else {20});
        if (!alive _u) exitWith { ["failed", "helper was hit while working"] call _ev };
        if (_need == "heal") then { if (isNil "AIZ29_fnc_heal") then { _p setDamage 0 } else { [_p] call AIZ29_fnc_heal } } else { _target setDamage 0; _target setFuel ((fuel _target) max 0.4) };
        _u setVariable ["AIZ7_busy", false];
        _u doFollow (leader (group _u));
        ["done", if (_need == "heal") then {"patched up"} else { format ["%1 repaired", [_target] call AIZ5_fnc_dispName] }] call _ev;
    };
    createHashMapFromArray [["ok", true], ["task", _tid], ["group", _gk], ["unit", _uk], ["name", name _u],
        ["role", getText (configFile >> "CfgVehicles" >> typeOf _u >> "displayName")], ["dist", _dist], ["etaSec", round (_dist / 3) + 15]]
};

// ------------------------------------------------------------------ en-route encounters
// [kind, [x,y], hostileSide] -> {ok, kind, pos, npcs:[[key,name]], group}
AIZ7_fnc_encounter = {
    params ["_kind", "_pos", ["_hostile", "east"]];
    _kind = toLower _kind;
    private _c = [_pos select 0, _pos select 1, 0];
    private _roads = _c nearRoads 250;
    private _spot = _c;
    private _dir = random 360;
    // a road spot nobody is looking at
    {
        private _rp = getPosATL _x;
        if (([_rp] call AIZ3_fnc_visibleCount) == 0 && {([_rp] call AIZ3_fnc_nearestPlayerDist) > 250}) exitWith {
            _spot = _rp;
            private _con = roadsConnectedTo _x;
            if (_con isNotEqualTo []) then { _dir = _x getDir (_con select 0) };
        };
    } forEach (_roads call BIS_fnc_arrayShuffle);
    if (surfaceIsWater _spot) exitWith { createHashMapFromArray [["ok", false], ["code", "POSITION_IN_WATER"]] };
    if (([_spot] call AIZ3_fnc_visibleCount) > 0) exitWith { createHashMapFromArray [["ok", false], ["code", "PLAYERS_CAN_SEE_IT"]] };
    private _npcs = [];
    private _mkCiv = {
        params ["_at"];
        private _g = createGroup [civilian, true];
        private _u = _g createUnit [selectRandom ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_shorts_1_F"], _at, [], 3, "NONE"];
        private _nm = selectRandom AIZ5_civNames;
        _u setVariable ["AIZ5_name", _nm]; _u setVariable ["AIZ5_npc", true]; _u setVariable ["AIZ5_owned", true];
        AIZ5_npcs pushBack _u;
        _npcs pushBack [[_u, "N"] call AIZ5_fnc_key, _nm];
        _u
    };
    private _gk = "";
    switch (_kind) do {
        case "civilian_checkpoint": {
            private _car = createVehicle [selectRandom ["C_Offroad_01_F", "C_SUV_01_F", "C_Van_01_transport_F"], _spot, [], 0, "NONE"];
            _car setDir (_dir + 90);
            _car setVariable ["AIZ5_owned", true];
            for "_i" from 1 to 2 do { private _u = [_spot getPos [4 + random 3, _dir + (_i * 60)]] call _mkCiv; doStop _u };
        };
        case "broken_vehicle": {
            private _car = createVehicle [selectRandom ["C_Offroad_01_F", "C_Hatchback_01_F", "C_Truck_02_transport_F"], _spot getPos [4, _dir + 90], [], 0, "NONE"];
            _car setDir _dir;
            _car setHitPointDamage ["HitLFWheel", 1];
            _car setFuel 0;
            _car setVariable ["AIZ5_owned", true];
            private _u = [_spot getPos [3, _dir]] call _mkCiv; doStop _u;
        };
        case "refugees": {
            private _first = objNull;
            for "_i" from 1 to 3 do {
                private _u = [_spot getPos [2 * _i, _dir]] call _mkCiv;
                if (isNull _first) then { _first = _u } else { [_u] joinSilent (group _first) };
            };
            (group _first) setSpeedMode "LIMITED";
            (group _first) move (_spot getPos [800, _dir]);
        };
        case "small_patrol": {
            private _r = [_hostile, "sentries", [_spot select 0, _spot select 1], "patrol", 120, 0, true] call AIZ5_fnc_placeGroup;
            if !(_r getOrDefault ["ok", false]) exitWith {};
            _gk = _r get "group";
        };
        default {};
    };
    if (_npcs isEqualTo [] && {_gk isEqualTo ""}) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_KIND_OR_FAILED"], ["allowed", ["civilian_checkpoint", "broken_vehicle", "refugees", "small_patrol"]]] };
    { _x addCuratorEditableObjects [(_spot nearEntities [["CAManBase", "Car"], 30]), true] } forEach allCurators;
    createHashMapFromArray [["ok", true], ["kind", _kind], ["pos", [round (_spot select 0), round (_spot select 1)]], ["npcs", _npcs], ["group", _gk]]
};

// ------------------------------------------------------------------ player map markers
AIZ7_fnc_markers = {
    private _out = [];
    {
        if ((_x find "_USER_DEFINED") == 0) then {
            private _p = getMarkerPos _x;
            _out pushBack createHashMapFromArray [["text", markerText _x], ["type", getMarkerType _x], ["color", getMarkerColor _x],
                ["shape", markerShape _x], ["pos", [round (_p select 0), round (_p select 1)]]];
        };
    } forEach allMapMarkers;
    createHashMapFromArray [["ok", true], ["markers", _out select [0, 30]]]
};

diag_log "AIZ7: loaded";
