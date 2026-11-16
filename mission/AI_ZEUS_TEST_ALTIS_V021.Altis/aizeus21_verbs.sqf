/*
    AI ZEUS V021 - VERB TABLE AND SMALL VERB BODIES (server). New, additive file. D4 §5.

    Each verb: [body, lock, max_s, argument types, guard kind, minimum guard distance, position index, los_only allowed]
    A body is called as [args, id] in a spawned script and returns [true, result, products] or [false, why].
    Products are hashmaps {k: group|vehicle|object|marker, ref}. The gate tags them with AIZ21_tag = action id.

    V020 functions called (read and confirmed, see gm/catalog/verbs/*.json "confirm"):
      AIZ5_fnc_placeGroup (spawn_group, garrison_building), AIZ6_fnc_moveGroup (move_group, rest_group),
      AIZ8_fnc_spawnVehicle (spawn_vehicle, spawn_object), AIZ5_fnc_radio / AIZ5_fnc_gm (speak),
      AIZ14_fnc_factionApply (set_faction). build_set stays disabled (its V020 tool is more than one mission call).
*/
if (!isServer) exitWith {};

AIZ21_objects = createHashMap;      // V021 object id -> object (objects have no AIZP id of their own)
AIZ21_objSeq = 0;
AIZ21_markerTags = createHashMap;   // marker name -> action id

AIZ21_fnc_okH = { params ["_res", ["_prod", []]]; [true, _res, _prod] };
AIZ21_fnc_prod = { params ["_k", "_ref"]; createHashMapFromArray [["k", _k], ["ref", _ref]] };

// posture words -> engine values (D4 §4). "" leaves a field unchanged.
AIZ21_fnc_applyPosture = {
    params ["_g", "_beh", "_cm", "_spd", "_form", "_stance"];
    if (_beh isNotEqualTo "") then { _g setBehaviour (toUpper _beh) };
    if (_cm isNotEqualTo "") then {
        _g setCombatMode (switch (_cm) do { case "hold_fire": {"BLUE"}; case "return_fire": {"GREEN"}; default {"YELLOW"} });
    };
    if (_spd isNotEqualTo "") then { _g setSpeedMode (toUpper _spd) };
    if (_form isNotEqualTo "") then {
        _g setFormation (switch (_form) do {
            case "staggered_column": {"STAG COLUMN"}; case "echelon_left": {"ECH LEFT"}; case "echelon_right": {"ECH RIGHT"};
            default { toUpper _form } });
    };
    if (_stance isNotEqualTo "") then { { _x setUnitPos (toUpper _stance) } forEach (units _g) };
    _g setVariable ["AIZ21_stance", toUpper _stance];
};

AIZ21_fnc_keyOf = {
    params ["_g"];
    [_g, "P"] call AIZ5_fnc_key
};

// ------------------------------------------------------------------ creating
AIZ21_fnc_vSpawnObject = {
    params ["_a", "_id"];
    _a params ["_cls", "_pos", "_dir"];
    if (!isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { [false, "UNKNOWN_CLASS"] };
    private _o = createVehicle [_cls, [_pos select 0, _pos select 1, 0], [], 0, "CAN_COLLIDE"];
    if (isNull _o) exitWith { [false, "CREATE_FAILED"] };
    _o setDir _dir;
    AIZ21_objSeq = AIZ21_objSeq + 1;
    private _ref = format ["O21_%1", AIZ21_objSeq];
    AIZ21_objects set [_ref, _o];
    _o setVariable ["AIZ21_ref", _ref];
    private _p = getPosATL _o;
    [createHashMapFromArray [["object", _ref], ["pos", [round (_p select 0), round (_p select 1)]]], [["object", _ref] call AIZ21_fnc_prod]] call AIZ21_fnc_okH
};

AIZ21_fnc_vSpawnGroup = {
    params ["_a", "_id"];
    _a params ["_side", "_comp", "_pos", "_posture", "_radius", "_count"];
    private _r = [_side, _comp, _pos, _posture, _radius, _count, true, []] call AIZ5_fnc_placeGroup;
    if !(_r getOrDefault ["ok", false]) exitWith { [false, _r getOrDefault ["code", "FAILED"]] };
    private _g = [_r get "group"] call AIZ21_fnc_group;
    private _gid = if (isNull _g) then { _r get "group" } else { _g call AIZP_fnc_id };
    [createHashMapFromArray [["group", _r get "group"], ["gid", _gid], ["units", _r get "units"], ["pos", _r get "pos"],
        ["skippedVisible", _r getOrDefault ["skippedVisible", 0]]], [["group", _gid] call AIZ21_fnc_prod]] call AIZ21_fnc_okH
};

AIZ21_fnc_vSpawnVehicle = {
    params ["_a", "_id"];
    _a params ["_cls", "_pos", "_crew", "_side", "_dir", "_guard"];
    // at_base: about 12 m in front of the player nearest to the given position, facing the same way as him
    if ((_guard select 0) isEqualTo "at_base") then {
        private _pl = allPlayers select { alive _x };
        if (_pl isNotEqualTo []) then {
            private _near = _pl select 0;
            { if ((_x distance2D _pos) < (_near distance2D _pos)) then { _near = _x } } forEach _pl;
            private _f = _near getPos [12, getDir _near];
            _pos = [_f select 0, _f select 1];
            _dir = getDir _near;
        };
    };
    private _r = [_cls, _pos, _crew, _side, _dir, 1, false] call AIZ8_fnc_spawnVehicle;
    if !(_r getOrDefault ["ok", false]) exitWith { [false, _r getOrDefault ["code", "FAILED"]] };
    private _v = [_r get "vehicle"] call AIZ5_fnc_obj;
    private _vid = if (isNull _v) then { _r get "vehicle" } else { _v call AIZP_fnc_id };
    private _prod = [["vehicle", _vid] call AIZ21_fnc_prod];
    if (!isNull _v && {(count (crew _v)) > 0}) then { _prod pushBack (["group", (group ((crew _v) select 0)) call AIZP_fnc_id] call AIZ21_fnc_prod) };
    [createHashMapFromArray [["vehicle", _vid], ["key", _r get "vehicle"], ["class", _cls], ["pos", _r get "pos"], ["crew", _r get "crew"]], _prod] call AIZ21_fnc_okH
};

AIZ21_fnc_vRemove = {
    params ["_a", "_id"];
    _a params ["_tag", "_unseenOnly"];
    private _removed = []; private _skipped = [];
    private _hidden = { params ["_o"]; !_unseenOnly || {([getPosATL _o, 200] call AIZ21_fnc_guardUnseen) isEqualTo ""} };
    private _hasPlayer = { params ["_o"]; ((crew _o) findIf { isPlayer _x }) >= 0 };       // never delete a player
    {
        private _g = _x;
        if ((_g getVariable ["AIZ21_tag", ""]) isEqualTo _tag) then {
            private _l = leader _g;
            if (((units _g) findIf { isPlayer _x }) < 0 && {isNull _l || {[_l] call _hidden}}) then {
                _removed pushBack (_g call AIZP_fnc_id);
                { deleteVehicle _x } forEach (units _g);
                deleteGroup _g;
            } else { _skipped pushBack (_g call AIZP_fnc_id) };
        };
    } forEach +allGroups;
    {
        if ((_x getVariable ["AIZ21_tag", ""]) isEqualTo _tag) then {
            if (!([_x] call _hasPlayer) && {[_x] call _hidden}) then { _removed pushBack (_x call AIZP_fnc_id); { deleteVehicle _x } forEach (crew _x); deleteVehicle _x }
            else { _skipped pushBack (_x call AIZP_fnc_id) };
        };
    } forEach +vehicles;
    {
        private _o = _y;
        if (!isNull _o && {(_o getVariable ["AIZ21_tag", ""]) isEqualTo _tag}) then {
            if ([_o] call _hidden) then { _removed pushBack _x; deleteVehicle _o; AIZ21_objects deleteAt _x } else { _skipped pushBack _x };
        };
    } forEach +AIZ21_objects;
    { if (_y isEqualTo _tag) then { deleteMarker _x; _removed pushBack _x; AIZ21_markerTags deleteAt _x } } forEach +AIZ21_markerTags;
    [createHashMapFromArray [["removed", _removed], ["skipped", _skipped]]] call AIZ21_fnc_okH
};

// a body that never returns: proves the supervisor's time limit (self-test B9)
AIZ21_fnc_vWait = {
    params ["_a", "_id"];
    waitUntil { sleep 1; false };
};

AIZ21_fnc_vFaction = {
    params ["_a", "_id"];
    _a params ["_side", "_faction"];
    private _r = [_side, _faction] call AIZ14_fnc_factionApply;
    if !(_r getOrDefault ["ok", false]) exitWith { [false, _r getOrDefault ["code", "FAILED"]] };
    [createHashMapFromArray [["faction", _faction], ["side", _side], ["roles", _r getOrDefault ["roles", createHashMap]]]] call AIZ21_fnc_okH
};

// ------------------------------------------------------------------ directing existing groups
AIZ21_fnc_vPosture = {
    params ["_a", "_id"];
    _a params ["_ref", "_beh", "_cm", "_spd", "_form", "_stance"];
    private _g = [_ref] call AIZ21_fnc_group;
    [_g, _beh, _cm, _spd, _form, _stance] call AIZ21_fnc_applyPosture;
    [createHashMapFromArray [["group", _ref]]] call AIZ21_fnc_okH
};

AIZ21_fnc_vMove = {
    params ["_a", "_id"];
    _a params ["_ref", "_dest", "_mode", "_beh", "_cm", "_spd", "_form", "_stance"];
    private _g = [_ref] call AIZ21_fnc_group;
    private _k = [_g] call AIZ21_fnc_keyOf;
    private _r = [_k, _dest, _mode] call AIZ6_fnc_moveGroup;
    if !(_r getOrDefault ["ok", false]) exitWith { [false, _r getOrDefault ["code", "FAILED"]] };
    [_g, _beh, _cm, _spd, _form, _stance] call AIZ21_fnc_applyPosture;
    [createHashMapFromArray [["group", _ref], ["key", _k], ["distance", _r getOrDefault ["distance", 0]]]] call AIZ21_fnc_okH
};

// a route of points: MOVE waypoints and, when cycling, a closing CYCLE waypoint
AIZ21_fnc_route = {
    params ["_g", "_points", "_cycle"];
    for "_i" from ((count (waypoints _g)) - 1) to 1 step -1 do { deleteWaypoint [_g, _i] };    // keep waypoint 0, as V020 does
    { _x enableAI "PATH"; _x doFollow (leader _g) } forEach (units _g);
    {
        private _wp = _g addWaypoint [[_x select 0, _x select 1, 0], 0];
        _wp setWaypointType "MOVE";
        _wp setWaypointCompletionRadius 20;
    } forEach _points;
    if (_cycle && {(count _points) > 1}) then {
        private _first = _points select 0;
        private _c = _g addWaypoint [[_first select 0, _first select 1, 0], 0];
        _c setWaypointType "CYCLE";
    };
    _g setCurrentWaypoint [_g, 1];
};

AIZ21_fnc_vRest = {
    params ["_a", "_id"];
    _a params ["_ref", "_post", "_route", "_beh", "_cm", "_spd", "_form", "_stance"];
    private _g = [_ref] call AIZ21_fnc_group;
    if (_route isNotEqualTo []) then {
        [_g, _route, true] call AIZ21_fnc_route;
    } else {
        private _k = [_g] call AIZ21_fnc_keyOf;
        [_k, _post, "move"] call AIZ6_fnc_moveGroup;
    };
    [_g, _beh, _cm, _spd, _form, _stance] call AIZ21_fnc_applyPosture;
    [createHashMapFromArray [["group", _ref], ["route", count _route]]] call AIZ21_fnc_okH
};

AIZ21_fnc_vPatrol = {
    params ["_a", "_id"];
    _a params ["_ref", "_points", "_cycle", "_beh", "_cm", "_spd", "_form", "_stance"];
    private _g = [_ref] call AIZ21_fnc_group;
    [_g, _points, _cycle] call AIZ21_fnc_route;
    [_g, _beh, _cm, _spd, _form, _stance] call AIZ21_fnc_applyPosture;
    [createHashMapFromArray [["group", _ref], ["points", count _points]]] call AIZ21_fnc_okH
};

// ------------------------------------------------------------------ speaking and the map
AIZ21_fnc_vSay = {
    params ["_a", "_id"];
    _a params ["_voice", "_channel", "_text"];
    if (_text isEqualTo "" || {(count _text) > 400}) exitWith { [false, "BAD_TEXT"] };
    switch (_voice) do {
        case "hq": {
            private _r = [_text, str (call AIZ3_fnc_playerSide), "HQ"] call AIZ5_fnc_radio;
            if !(_r getOrDefault ["ok", false]) exitWith {};
        };
        case "zeus": { [_text, "global", ""] call AIZ5_fnc_gm };
        default {
            // admin: the host only (self-test D1). On a dedicated server there is no host to show it to.
            diag_log format ["AIZEUS: ADMIN %1", _text];
            if (hasInterface) then { systemChat ("[AI Zeus admin] " + _text) };
        };
    };
    [createHashMapFromArray [["voice", _voice], ["channel", _channel]]] call AIZ21_fnc_okH
};

AIZ21_fnc_vMarker = {
    params ["_a", "_id"];
    _a params ["_name", "_pos", "_kind", "_label", "_alpha"];
    deleteMarker _name;
    private _m = createMarker [_name, [_pos select 0, _pos select 1]];
    if (_m isEqualTo "") exitWith { [false, "MARKER_NOT_CREATED"] };
    _m setMarkerType (switch (_kind) do { case "objective": {"mil_objective"}; case "intel": {"mil_unknown"}; default {"mil_dot"} });
    _m setMarkerColor (switch (_kind) do { case "objective": {"ColorRed"}; case "intel": {"ColorOrange"}; default {"ColorBlack"} });
    _m setMarkerText _label;
    _m setMarkerAlpha _alpha;
    [createHashMapFromArray [["marker", _m]], [["marker", _m] call AIZ21_fnc_prod]] call AIZ21_fnc_okH
};

AIZ21_fnc_vClearMarker = {
    params ["_a", "_id"];
    _a params ["_name"];
    private _had = (markerType _name) isNotEqualTo "";
    deleteMarker _name;
    AIZ21_markerTags deleteAt _name;
    [createHashMapFromArray [["marker", _name], ["existed", _had]]] call AIZ21_fnc_okH
};

// ------------------------------------------------------------------ V020 tools, back through the gate (2026-11-16)
// Each calls ONE V020 mission function with plain arguments (read and confirmed, see the contracts). The guard is
// the last argument and is dropped before the call. Products are found by the gate's diff (groups, vehicles, mines).
AIZ21_fnc_legacy = {
    params ["_fn", "_args"];
    private _r = _args call _fn;
    if (isNil "_r") exitWith { [false, "NO_RESULT"] };
    if (_r isEqualType createHashMap) exitWith {
        if !(_r getOrDefault ["ok", true]) exitWith { [false, _r getOrDefault ["code", "FAILED"]] };
        [true, _r, []]
    };
    [true, createHashMapFromArray [["result", str _r]], []]
};
AIZ21_fnc_v_qrf = { params ["_a", "_id"]; [AIZ10_fnc_qrf, _a select [0, 4]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_convoy = { params ["_a", "_id"]; [AIZ10_fnc_convoy, _a select [0, 5]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_mortar_team = { params ["_a", "_id"]; [AIZ10_fnc_mortarTeam, _a select [0, 3]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_sniper_team = { params ["_a", "_id"]; [AIZ10_fnc_sniperTeam, _a select [0, 2]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_vehicle_patrol = { params ["_a", "_id"]; [AIZ10_fnc_vehiclePatrol, _a select [0, 3]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_road_ambush = { params ["_a", "_id"]; [AIZ10_fnc_roadAmbush, _a select [0, 3]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_ied = { params ["_a", "_id"]; [AIZ10_fnc_ied, _a select [0, 3]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_minefield = { params ["_a", "_id"]; [AIZ10_fnc_minefield, _a select [0, 5]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_hvt = { params ["_a", "_id"]; [AIZ10_fnc_hvt, _a select [0, 4]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_downed_aircraft = { params ["_a", "_id"]; [AIZ10_fnc_downedAircraft, _a select [0, 3]] call AIZ21_fnc_legacy };
AIZ21_fnc_v_set_environment = { params ["_a", "_id"]; [AIZ9_fnc_environment, _a] call AIZ21_fnc_legacy };
AIZ21_fnc_v_player_state = {
    params ["_a", "_id"];
    if !((_a select 1) in ["heal", "revive", "stamina_off", "stamina_on"]) exitWith { [false, "ACTION_NOT_ALLOWED"] };
    [AIZ9_fnc_playerState, _a] call AIZ21_fnc_legacy
};
AIZ21_fnc_v_arsenal_box = { params ["_a", "_id"]; [AIZ9_fnc_arsenalBox, _a] call AIZ21_fnc_legacy };

// ------------------------------------------------------------------ the table
//                                body                      lock     max_s types                                                                  guard     dmin pos los
AIZ21_verbs = createHashMapFromArray [
    ["spawn_object",      [AIZ21_fnc_vSpawnObject, "world", 20, ["STRING", "ARRAY", "SCALAR", "ARRAY"],                                  "create", 300, 1, false]],
    ["remove",            [AIZ21_fnc_vRemove,      "world", 20, ["STRING", "BOOL"],                                                      "",       0,   0, false]],
    ["selftest_wait",     [AIZ21_fnc_vWait,        "world", 8,  ["SCALAR"],                                                              "",       0,   0, false]],
    ["spawn_group",       [AIZ21_fnc_vSpawnGroup,  "world", 30, ["STRING", "STRING", "ARRAY", "STRING", "SCALAR", "SCALAR", "ARRAY"],    "create", 300, 2, false]],
    ["garrison_building", [AIZ21_fnc_vSpawnGroup,  "world", 30, ["STRING", "STRING", "ARRAY", "STRING", "SCALAR", "SCALAR", "ARRAY"],    "create", 300, 2, false]],
    ["spawn_vehicle",     [AIZ21_fnc_vSpawnVehicle,"world", 20, ["STRING", "ARRAY", "STRING", "STRING", "SCALAR", "ARRAY"],              "create", 20,  1, true]],
    ["set_posture",       [AIZ21_fnc_vPosture,     "world", 10, ["STRING", "STRING", "STRING", "STRING", "STRING", "STRING"],            "group",  0,   0, false]],
    ["move_group",        [AIZ21_fnc_vMove,        "world", 10, ["STRING", "ARRAY", "STRING", "STRING", "STRING", "STRING", "STRING", "STRING"], "group", 0, 0, false]],
    ["rest_group",        [AIZ21_fnc_vRest,        "world", 10, ["STRING", "ARRAY", "ARRAY", "STRING", "STRING", "STRING", "STRING", "STRING"],  "group", 0, 0, false]],
    ["patrol_route",      [AIZ21_fnc_vPatrol,      "world", 10, ["STRING", "ARRAY", "BOOL", "STRING", "STRING", "STRING", "STRING", "STRING"],   "group", 0, 0, false]],
    ["speak",             [AIZ21_fnc_vSay,         "none",  5,  ["STRING", "STRING", "STRING"],                                          "",       0,   0, false]],
    ["set_marker",        [AIZ21_fnc_vMarker,      "none",  5,  ["STRING", "ARRAY", "STRING", "STRING", "SCALAR"],                       "",       0,   0, false]],
    ["clear_marker",      [AIZ21_fnc_vClearMarker, "none",  5,  ["STRING"],                                                              "",       0,   0, false]],
    ["set_faction",       [AIZ21_fnc_vFaction,     "world", 30, ["STRING", "STRING"],                                                    "",       0,   0, false]],
    ["qrf",               [AIZ21_fnc_v_qrf,        "world", 30, ["ARRAY", "ARRAY", "STRING", "SCALAR", "ARRAY"],                         "create", 300, 0, false]],
    ["convoy",            [AIZ21_fnc_v_convoy,     "world", 40, ["ARRAY", "ARRAY", "STRING", "SCALAR", "BOOL", "ARRAY"],                 "create", 300, 0, false]],
    ["mortar_team",       [AIZ21_fnc_v_mortar_team,"world", 30, ["ARRAY", "STRING", "SCALAR", "ARRAY"],                                  "create", 300, 0, false]],
    ["sniper_team",       [AIZ21_fnc_v_sniper_team,"world", 30, ["ARRAY", "STRING", "ARRAY"],                                            "create", 300, 0, false]],
    ["vehicle_patrol",    [AIZ21_fnc_v_vehicle_patrol, "world", 30, ["ARRAY", "SCALAR", "STRING", "ARRAY"],                              "create", 300, 0, false]],
    ["road_ambush",       [AIZ21_fnc_v_road_ambush,"world", 30, ["ARRAY", "STRING", "SCALAR", "ARRAY"],                                  "create", 300, 0, false]],
    ["ied",               [AIZ21_fnc_v_ied,        "world", 20, ["ARRAY", "STRING", "BOOL", "ARRAY"],                                    "create", 200, 0, false]],
    ["minefield",         [AIZ21_fnc_v_minefield,  "world", 30, ["ARRAY", "SCALAR", "SCALAR", "STRING", "BOOL", "ARRAY"],                "create", 300, 0, false]],
    ["hvt",               [AIZ21_fnc_v_hvt,        "world", 30, ["ARRAY", "STRING", "STRING", "SCALAR", "ARRAY"],                        "create", 300, 0, false]],
    ["downed_aircraft",   [AIZ21_fnc_v_downed_aircraft, "world", 40, ["ARRAY", "STRING", "SCALAR", "ARRAY"],                             "create", 300, 0, false]],
    ["set_environment",   [AIZ21_fnc_v_set_environment, "none", 10, ["SCALAR", "SCALAR", "SCALAR", "SCALAR", "SCALAR", "SCALAR"],       "",       0,   0, false]],
    ["player_state",      [AIZ21_fnc_v_player_state, "none", 10, ["STRING", "STRING"],                                                   "",       0,   0, false]],
    ["arsenal_box",       [AIZ21_fnc_v_arsenal_box,"world", 15, ["ARRAY", "STRING", "STRING"],                                          "",       0,   0, false]]
];
AIZ21_enabled = createHashMap;
{ AIZ21_enabled set [_x, true] } forEach (keys AIZ21_verbs);
AIZ21_enabled set ["build_set", false];

diag_log "AIZ5_DIAG V021 verbs loaded";
