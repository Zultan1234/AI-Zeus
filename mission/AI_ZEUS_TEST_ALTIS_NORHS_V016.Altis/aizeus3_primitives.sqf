/*
    AI ZEUS V3 - PRIMITIVE API  v3.0.0   (server only)
    ==================================================
    The ONLY functions generated skills may call. Contracts (typed args,
    preconditions, locality, outputs, failure codes, side effects) are the
    single source of truth in  Agent_V3/zeus3/primitives.py  and are rendered
    to  Agent_V3/docs/primitives.md.

    Conventions
      * Step primitives:  [stepKey, arg1, arg2, ...] call AIZ3_fnc_pXxx
        - must run inside AIZ3_fnc_runAction (they need the current action)
        - are IDEMPOTENT per (action, stepKey, args): a repeated call returns
          the cached result instead of acting again
        - throw [category, code, message, stepKey] on failure
        - return a hashmap with "ok" = true on success
      * Positions are [x, y] or [x, y, z] (ATL, z ignored).
      * Locality: all primitives execute on the server. Groups/vehicles they
        create are server-local, which is what addWaypoint, setBehaviour and
        addCuratorEditableObjects need. A primitive that is given a group not
        local to the server fails with LOCALITY_BRIDGE/NOT_SERVER_LOCAL.
*/
if (!isServer) exitWith {};

// =====================================================================
// TEMPLATES  (permitted spawn templates; vanilla classes, isClass-checked)
// =====================================================================
AIZ3_templates = createHashMapFromArray [
    ["inf_fireteam", createHashMapFromArray [
        ["kind", "infantry"],
        ["east", ["O_Soldier_TL_F", "O_Soldier_AR_F", "O_Soldier_GL_F", "O_Soldier_LAT_F"]],
        ["west", ["B_Soldier_TL_F", "B_soldier_AR_F", "B_Soldier_GL_F", "B_soldier_LAT_F"]],
        ["independent", ["I_Soldier_TL_F", "I_Soldier_AR_F", "I_Soldier_GL_F", "I_Soldier_LAT_F"]]
    ]],
    ["inf_squad", createHashMapFromArray [
        ["kind", "infantry"],
        ["east", ["O_Soldier_SL_F", "O_Soldier_TL_F", "O_Soldier_AR_F", "O_Soldier_GL_F", "O_Soldier_LAT_F", "O_Soldier_F", "O_Soldier_TL_F", "O_medic_F"]],
        ["west", ["B_Soldier_SL_F", "B_Soldier_TL_F", "B_soldier_AR_F", "B_Soldier_GL_F", "B_soldier_LAT_F", "B_Soldier_F", "B_Soldier_TL_F", "B_medic_F"]],
        ["independent", ["I_Soldier_SL_F", "I_Soldier_TL_F", "I_Soldier_AR_F", "I_Soldier_GL_F", "I_Soldier_LAT_F", "I_soldier_F", "I_Soldier_TL_F", "I_medic_F"]]
    ]],
    ["inf_at_team", createHashMapFromArray [
        ["kind", "infantry"],
        ["east", ["O_Soldier_TL_F", "O_Soldier_AT_F", "O_Soldier_AAT_F", "O_Soldier_F"]],
        ["west", ["B_Soldier_TL_F", "B_soldier_AT_F", "B_soldier_AAT_F", "B_Soldier_F"]],
        ["independent", ["I_Soldier_TL_F", "I_Soldier_AT_F", "I_Soldier_AAT_F", "I_soldier_F"]]
    ]],
    ["mrap_hmg", createHashMapFromArray [
        ["kind", "vehicle"],
        ["east", "O_MRAP_02_hmg_F"], ["west", "B_MRAP_01_hmg_F"], ["independent", "I_MRAP_03_hmg_F"]
    ]],
    ["truck_transport", createHashMapFromArray [
        ["kind", "vehicle"],
        ["east", "O_Truck_03_transport_F"], ["west", "B_Truck_01_transport_F"], ["independent", "I_Truck_02_transport_F"]
    ]]
];

AIZ3_wpTypes    = ["MOVE", "SAD", "GUARD", "HOLD", "SENTRY"];
AIZ3_behaviours = ["CARELESS", "SAFE", "AWARE", "COMBAT", "STEALTH"];
AIZ3_combatModes = ["BLUE", "GREEN", "WHITE", "YELLOW", "RED"];
AIZ3_speeds     = ["LIMITED", "NORMAL", "FULL"];

// =====================================================================
// VISIBILITY / SAFETY
// =====================================================================
// Number of alive players who can see a point (checked 1.0 m and 2.5 m above
// ground). checkVisibility ignores terrain (BIKI), so terrainIntersectASL is
// checked first. Beyond AIZ3_visRange a point is treated as not visible.
AIZ3_fnc_visibleCount = {
    params ["_pos"];
    _pos = [_pos] call AIZ3_fnc_pos3;
    private _n = 0;
    {
        private _pl = _x;
        private _eye = eyePos _pl;
        private _seen = false;
        {
            private _tgt = AGLToASL [_pos select 0, _pos select 1, _x];
            if ((_eye distance _tgt) < AIZ3_visRange && {!(terrainIntersectASL [_eye, _tgt])}) then {
                private _v = [vehicle _pl, "VIEW", objNull] checkVisibility [_eye, _tgt];
                if (_v > 0.15) then { _seen = true };
            };
        } forEach [1.0, 2.5];
        if (_seen) then { _n = _n + 1 };
    } forEach (allPlayers select { alive _x });
    _n
};

AIZ3_fnc_nearestPlayerDist = {
    params ["_pos"];
    _pos = [_pos] call AIZ3_fnc_pos3;
    private _d = 1e9;
    { _d = _d min (_pos distance2D _x) } forEach (allPlayers select { alive _x });
    _d
};

// [pos, minPlayerDist] -> safety record (read-only, usable as a query)
AIZ3_fnc_checkSpawnSafety = {
    params ["_pos", ["_minPlayerDist", 300]];
    _pos = [_pos] call AIZ3_fnc_pos3;
    private _near = [_pos] call AIZ3_fnc_nearestPlayerDist;
    private _vis  = [_pos] call AIZ3_fnc_visibleCount;
    private _water = surfaceIsWater _pos;
    createHashMapFromArray [
        ["ok", true], ["position", [round (_pos select 0), round (_pos select 1)]],
        ["nearestPlayerDist", round _near], ["visibleTo", _vis], ["water", _water],
        ["safe", (!_water) && {_near >= _minPlayerDist} && {_vis == 0}]
    ]
};

// Raw search (no ledger). Returns hashmap with ok=false, code=NO_VALID_POSITION on failure.
AIZ3_fnc_findSpawnPosRaw = {
    params ["_center", "_minD", "_maxD", ["_bearing", -1], ["_arc", 360], ["_minPlayerDist", 300], ["_hidden", true], ["_road", false]];
    _center = [_center] call AIZ3_fnc_pos3;
    if (_minD < 0 || {_maxD <= _minD} || {_maxD > 5000}) exitWith {
        createHashMapFromArray [["ok", false], ["code", "BAD_DISTANCE_RANGE"]]
    };
    private _found = [];
    private _tries = 0;
    private _rej = createHashMapFromArray [["water", 0], ["players", 0], ["visible", 0], ["slope", 0]];
    while { _found isEqualTo [] && {_tries < 80} } do {
        _tries = _tries + 1;
        private _b = if (_bearing < 0) then { random 360 } else { _bearing - (_arc / 2) + random _arc };
        private _p = [_center, _minD + random (_maxD - _minD), _b] call AIZ3_fnc_offset;
        if (_road) then {
            private _roads = _p nearRoads 150;
            if (_roads isNotEqualTo []) then { _p = getPosATL (_roads select 0); _p set [2, 0] };
        };
        private _ok = true;
        if (surfaceIsWater _p) then { _ok = false; _rej set ["water", (_rej get "water") + 1] };
        if (_ok && {([_p] call AIZ3_fnc_nearestPlayerDist) < _minPlayerDist}) then { _ok = false; _rej set ["players", (_rej get "players") + 1] };
        if (_ok && {!_road} && {(_p isFlatEmpty [-1, -1, 0.5, 4, 0, false, objNull]) isEqualTo []}) then { _ok = false; _rej set ["slope", (_rej get "slope") + 1] };
        if (_ok && {_hidden} && {([_p] call AIZ3_fnc_visibleCount) > 0}) then { _ok = false; _rej set ["visible", (_rej get "visible") + 1] };
        if (_ok) then { _found = _p };
    };
    if (_found isEqualTo []) exitWith {
        createHashMapFromArray [["ok", false], ["code", "NO_VALID_POSITION"], ["tries", _tries], ["rejected", _rej]]
    };
    createHashMapFromArray [
        ["ok", true],
        ["position", [round (_found select 0), round (_found select 1)]],
        ["nearestPlayerDist", round ([_found] call AIZ3_fnc_nearestPlayerDist)],
        ["visibleTo", [_found] call AIZ3_fnc_visibleCount],
        ["distanceFromCenter", round (_found distance2D _center)],
        ["bearingFromCenter", round (_center getDir _found)],
        ["tries", _tries]
    ]
};

// =====================================================================
// STEP PRIMITIVES
// =====================================================================
// find_spawn_position
AIZ3_fnc_pFindSpawnPos = {
    params ["_step", "_center", "_minD", "_maxD", "_bearing", "_arc", "_minPlayerDist", "_hidden", "_road"];
    private _sig = [_center, _minD, _maxD, _bearing, _arc, _minPlayerDist, _hidden, _road];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    ["find_spawn_position", _step] call AIZ3_fnc_checkFault;
    private _r = _sig call AIZ3_fnc_findSpawnPosRaw;
    if (!(_r get "ok")) then {
        ["PRECONDITION", _r get "code", format ["no spawn position: %1", _r], _step] call AIZ3_fnc_fail;
    };
    [_step, _sig, _r, []] call AIZ3_fnc_stepStore
};

// spawn_group
AIZ3_fnc_pSpawnGroup = {
    params ["_step", "_template", "_sideName", "_pos", ["_minPlayerDist", 300], ["_hidden", true], ["_maxActionUnits", 16]];
    private _sig = [_template, _sideName, _pos, _minPlayerDist, _hidden, _maxActionUnits];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    private _a = call AIZ3_fnc_cur;
    ["spawn_group", _step] call AIZ3_fnc_checkFault;

    private _tpl = AIZ3_templates getOrDefault [_template, createHashMap];
    if ((count _tpl) == 0 || {(_tpl get "kind") isNotEqualTo "infantry"}) then {
        ["INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", format ["'%1' is not a permitted infantry template", _template], _step] call AIZ3_fnc_fail;
    };
    private _side = [_sideName] call AIZ3_fnc_sideFromName;
    if (_side isEqualTo sideUnknown) then {
        ["INVALID_ARGUMENT", "BAD_SIDE", format ["side '%1'", _sideName], _step] call AIZ3_fnc_fail;
    };
    private _classes = (_tpl getOrDefault [toLower _sideName, []]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_classes isEqualTo []) then {
        ["MISSING_CAPABILITY", "TEMPLATE_UNAVAILABLE", format ["template %1 has no loaded classes for %2", _template, _sideName], _step] call AIZ3_fnc_fail;
    };
    private _p = [_pos] call AIZ3_fnc_pos3;
    // preconditions re-checked at execution time
    if (surfaceIsWater _p) then { ["PRECONDITION", "SPAWN_IN_WATER", str _p, _step] call AIZ3_fnc_fail };
    private _near = [_p] call AIZ3_fnc_nearestPlayerDist;
    if (_near < _minPlayerDist) then {
        ["PRECONDITION", "TOO_CLOSE_TO_PLAYERS", format ["%1 m < %2 m", round _near, _minPlayerDist], _step] call AIZ3_fnc_fail;
    };
    private _vis = [_p] call AIZ3_fnc_visibleCount;
    if (_hidden && {_vis > 0}) then {
        ["PRECONDITION", "VISIBLE_TO_PLAYERS", format ["%1 players can see %2", _vis, _p], _step] call AIZ3_fnc_fail;
    };
    private _cap = _maxActionUnits min AIZ3_maxUnitsPerAction;
    if ((_a get "unitsCreated") + (count _classes) > _cap) then {
        ["PRECONDITION", "ACTION_UNIT_LIMIT", format ["%1 + %2 > %3", _a get "unitsCreated", count _classes, _cap], _step] call AIZ3_fnc_fail;
    };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count _classes) > AIZ3_maxUnitsTotal) then {
        ["PRECONDITION", "GLOBAL_UNIT_LIMIT", format ["live V3 units would exceed %1", AIZ3_maxUnitsTotal], _step] call AIZ3_fnc_fail;
    };

    private _grp = createGroup [_side, true];
    if (isNull _grp) then { ["RUNTIME", "GROUP_LIMIT", "createGroup returned grpNull", _step] call AIZ3_fnc_fail };
    private _key = [_a, _grp, _step] call AIZ3_fnc_recordGroup;
    // record the step NOW (before units exist) so a crash mid-loop is still traceable
    private _refs = [["group", _key]];
    (_a get "steps") set [_step, [_sig, createHashMapFromArray [["ok", false], ["partial", true]], _refs]];
    _grp setVariable ["AIZ3_spawnPos", _p];
    _grp setVariable ["AIZ3_spawnTime", time];
    {
        private _u = _grp createUnit [_x, _p, [], 8, "FORM"];
        if (!isNull _u) then {
            _u setVariable ["AIZ3_action", _a get "id"];
            _u setSkill AIZ3_skill;
            _a set ["unitsCreated", (_a get "unitsCreated") + 1];
        };
    } forEach _classes;
    private _alive = { alive _x } count (units _grp);
    if (_alive == 0) then { ["RUNTIME", "NO_UNITS_CREATED", "createUnit produced no units", _step] call AIZ3_fnc_fail };
    private _res = createHashMapFromArray [
        ["ok", true], ["group", _key], ["count", _alive], ["side", _sideName],
        ["position", [round (_p select 0), round (_p select 1)]],
        ["nearestPlayerDistAtSpawn", round _near], ["visibleToAtSpawn", _vis]
    ];
    ["spawned", createHashMapFromArray [["action", _a get "id"], ["group", _key], ["count", _alive], ["pos", _res get "position"]]] call AIZ3_fnc_pushEvent;
    [_step, _sig, _res, _refs] call AIZ3_fnc_stepStore
};

// spawn_vehicle (crewed, own group)
AIZ3_fnc_pSpawnVehicle = {
    params ["_step", "_template", "_sideName", "_pos", ["_minPlayerDist", 400], ["_hidden", true], ["_maxActionUnits", 16]];
    private _sig = [_template, _sideName, _pos, _minPlayerDist, _hidden, _maxActionUnits];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    private _a = call AIZ3_fnc_cur;
    ["spawn_vehicle", _step] call AIZ3_fnc_checkFault;
    private _tpl = AIZ3_templates getOrDefault [_template, createHashMap];
    if ((count _tpl) == 0 || {(_tpl get "kind") isNotEqualTo "vehicle"}) then {
        ["INVALID_ARGUMENT", "UNKNOWN_TEMPLATE", format ["'%1' is not a permitted vehicle template", _template], _step] call AIZ3_fnc_fail;
    };
    private _side = [_sideName] call AIZ3_fnc_sideFromName;
    if (_side isEqualTo sideUnknown) then { ["INVALID_ARGUMENT", "BAD_SIDE", _sideName, _step] call AIZ3_fnc_fail };
    private _cls = _tpl getOrDefault [toLower _sideName, ""];
    if (_cls isEqualTo "" || {!isClass (configFile >> "CfgVehicles" >> _cls)}) then {
        ["MISSING_CAPABILITY", "TEMPLATE_UNAVAILABLE", format ["vehicle class '%1' not loaded", _cls], _step] call AIZ3_fnc_fail;
    };
    if (count (_a get "vehicles") >= AIZ3_maxVehPerAction) then {
        ["PRECONDITION", "ACTION_VEHICLE_LIMIT", str AIZ3_maxVehPerAction, _step] call AIZ3_fnc_fail;
    };
    private _p = [_pos] call AIZ3_fnc_pos3;
    if (surfaceIsWater _p) then { ["PRECONDITION", "SPAWN_IN_WATER", str _p, _step] call AIZ3_fnc_fail };
    private _near = [_p] call AIZ3_fnc_nearestPlayerDist;
    if (_near < _minPlayerDist) then { ["PRECONDITION", "TOO_CLOSE_TO_PLAYERS", format ["%1 m", round _near], _step] call AIZ3_fnc_fail };
    private _vis = [_p] call AIZ3_fnc_visibleCount;
    if (_hidden && {_vis > 0}) then { ["PRECONDITION", "VISIBLE_TO_PLAYERS", str _vis, _step] call AIZ3_fnc_fail };
    if ((call AIZ3_fnc_ownedUnitsAlive) + 3 > AIZ3_maxUnitsTotal) then { ["PRECONDITION", "GLOBAL_UNIT_LIMIT", "", _step] call AIZ3_fnc_fail };
    if ((_a get "unitsCreated") + 3 > (_maxActionUnits min AIZ3_maxUnitsPerAction)) then { ["PRECONDITION", "ACTION_UNIT_LIMIT", "vehicle crew would exceed the action budget", _step] call AIZ3_fnc_fail };

    private _ret = [_p, random 360, _cls, _side] call BIS_fnc_spawnVehicle;   // [veh, crew, group]
    _ret params [["_veh", objNull], ["_crew", []], ["_grp", grpNull]];
    if (isNull _veh) then { ["RUNTIME", "VEHICLE_NOT_CREATED", _cls, _step] call AIZ3_fnc_fail };
    private _vkey = [_a, _veh, _step] call AIZ3_fnc_recordVehicle;
    private _refs = [["vehicle", _vkey]];
    private _gkey = "";
    if (!isNull _grp) then {
        _gkey = [_a, _grp, _step] call AIZ3_fnc_recordGroup;
        _refs pushBack ["group", _gkey];
        _grp setVariable ["AIZ3_spawnPos", _p];
        _grp setVariable ["AIZ3_spawnTime", time];
        { _x setVariable ["AIZ3_action", _a get "id"]; _x setSkill AIZ3_skill } forEach _crew;
        _a set ["unitsCreated", (_a get "unitsCreated") + (count _crew)];
    };
    private _res = createHashMapFromArray [
        ["ok", true], ["vehicle", _vkey], ["group", _gkey], ["crew", count _crew], ["class", _cls],
        ["position", [round (_p select 0), round (_p select 1)]],
        ["nearestPlayerDistAtSpawn", round _near], ["visibleToAtSpawn", _vis]
    ];
    ["spawned", createHashMapFromArray [["action", _a get "id"], ["vehicle", _vkey], ["group", _gkey], ["pos", _res get "position"]]] call AIZ3_fnc_pushEvent;
    [_step, _sig, _res, _refs] call AIZ3_fnc_stepStore
};

AIZ3_fnc_groupByKey = {
    params ["_key", "_step"];
    private _g = AIZ3_groupsByKey getOrDefault [_key, grpNull];
    if (isNull _g) then { ["INVALID_ARGUMENT", "UNKNOWN_GROUP", format ["no live group '%1'", _key], _step] call AIZ3_fnc_fail };
    if (!local _g) then { ["LOCALITY_BRIDGE", "NOT_SERVER_LOCAL", format ["group %1 is not local to the server", _key], _step] call AIZ3_fnc_fail };
    if (({ alive _x } count (units _g)) == 0) then { ["PRECONDITION", "GROUP_DEAD", _key, _step] call AIZ3_fnc_fail };
    _g
};

// add_waypoint
AIZ3_fnc_pAddWaypoint = {
    params ["_step", "_gkey", "_pos", ["_type", "MOVE"], ["_beh", "AWARE"], ["_cm", "YELLOW"], ["_speed", "NORMAL"], ["_radius", 30]];
    private _sig = [_gkey, _pos, _type, _beh, _cm, _speed, _radius];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    ["add_waypoint", _step] call AIZ3_fnc_checkFault;
    private _g = [_gkey, _step] call AIZ3_fnc_groupByKey;
    _type = toUpper _type; _beh = toUpper _beh; _cm = toUpper _cm; _speed = toUpper _speed;
    if (!(_type in AIZ3_wpTypes)) then { ["INVALID_ARGUMENT", "BAD_WAYPOINT_TYPE", _type, _step] call AIZ3_fnc_fail };
    if (!(_beh in AIZ3_behaviours)) then { ["INVALID_ARGUMENT", "BAD_BEHAVIOUR", _beh, _step] call AIZ3_fnc_fail };
    if (!(_cm in AIZ3_combatModes)) then { ["INVALID_ARGUMENT", "BAD_COMBAT_MODE", _cm, _step] call AIZ3_fnc_fail };
    if (!(_speed in AIZ3_speeds)) then { ["INVALID_ARGUMENT", "BAD_SPEED", _speed, _step] call AIZ3_fnc_fail };
    private _p = [_pos] call AIZ3_fnc_pos3;
    if (surfaceIsWater _p) then { ["PRECONDITION", "TARGET_IN_WATER", format ["waypoint target %1 is water", _p], _step] call AIZ3_fnc_fail };
    private _before = count (waypoints _g);
    private _wp = _g addWaypoint [_p, 0];
    _wp setWaypointType _type;
    _wp setWaypointBehaviour _beh;
    _wp setWaypointCombatMode _cm;
    _wp setWaypointSpeed _speed;
    _wp setWaypointCompletionRadius (_radius max 5);
    if ((count (waypoints _g)) <= _before) then { ["RUNTIME", "WAYPOINT_NOT_ADDED", _gkey, _step] call AIZ3_fnc_fail };
    private _res = createHashMapFromArray [["ok", true], ["group", _gkey], ["index", _wp select 1], ["target", [round (_p select 0), round (_p select 1)]]];
    [_step, _sig, _res, []] call AIZ3_fnc_stepStore
};

// set_behaviour
AIZ3_fnc_pSetBehaviour = {
    params ["_step", "_gkey", ["_beh", "AWARE"], ["_cm", "YELLOW"], ["_speed", "NORMAL"]];
    private _sig = [_gkey, _beh, _cm, _speed];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    private _g = [_gkey, _step] call AIZ3_fnc_groupByKey;
    _beh = toUpper _beh; _cm = toUpper _cm; _speed = toUpper _speed;
    if (!(_beh in AIZ3_behaviours)) then { ["INVALID_ARGUMENT", "BAD_BEHAVIOUR", _beh, _step] call AIZ3_fnc_fail };
    if (!(_cm in AIZ3_combatModes)) then { ["INVALID_ARGUMENT", "BAD_COMBAT_MODE", _cm, _step] call AIZ3_fnc_fail };
    if (!(_speed in AIZ3_speeds)) then { ["INVALID_ARGUMENT", "BAD_SPEED", _speed, _step] call AIZ3_fnc_fail };
    _g setBehaviour _beh;
    _g setCombatMode _cm;
    _g setSpeedMode _speed;
    [_step, _sig, createHashMapFromArray [["ok", true], ["group", _gkey]], []] call AIZ3_fnc_stepStore
};

// withdraw_group: replace waypoints with a single MOVE to a fallback point
AIZ3_fnc_pWithdrawGroup = {
    params ["_step", "_gkey", "_pos"];
    private _sig = [_gkey, _pos];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    private _g = [_gkey, _step] call AIZ3_fnc_groupByKey;
    private _p = [_pos] call AIZ3_fnc_pos3;
    if (surfaceIsWater _p) then { ["PRECONDITION", "TARGET_IN_WATER", str _p, _step] call AIZ3_fnc_fail };
    private _last = (count (waypoints _g)) - 1;
    for "_i" from _last to 1 step -1 do { deleteWaypoint [_g, _i] };
    private _wp = _g addWaypoint [_p, 0];
    _wp setWaypointType "MOVE";
    _wp setWaypointBehaviour "AWARE";
    _wp setWaypointSpeed "FULL";
    _g setCurrentWaypoint _wp;
    [_step, _sig, createHashMapFromArray [["ok", true], ["group", _gkey], ["target", [round (_p select 0), round (_p select 1)]]], []] call AIZ3_fnc_stepStore
};

// set_objective: create or update an objective + map marker (+ optional task)
AIZ3_fnc_pSetObjective = {
    params ["_step", "_id", "_name", "_pos", ["_radius", 250], ["_state", "enemy"], ["_task", false]];
    private _sig = [_id, _name, _pos, _radius, _state, _task];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    private _a = call AIZ3_fnc_cur;
    if (!(_state in ["neutral", "enemy", "contested", "captured", "lost"])) then { ["INVALID_ARGUMENT", "BAD_OBJECTIVE_STATE", _state, _step] call AIZ3_fnc_fail };
    private _r = [_id, _name, _pos, _radius, _state, _task, "agent"] call AIZ3_fnc_objectiveUpsert;
    private _refs = [];
    if (_r get "createdMarker") then { _refs = [["marker", _r get "marker"]]; (_a get "markers") pushBack (_r get "marker") };
    [_step, _sig, _r, _refs] call AIZ3_fnc_stepStore
};

// send_message (all players, systemChat)
AIZ3_fnc_pMessage = {
    params ["_step", ["_sender", "HQ"], ["_text", ""]];
    private _sig = [_sender, _text];
    private _c = [_step, _sig] call AIZ3_fnc_stepCached;
    if (!isNil "_c") exitWith { _c };
    if (_text isEqualTo "" || {count _text > 300}) then { ["INVALID_ARGUMENT", "BAD_TEXT", "text must be 1..300 chars", _step] call AIZ3_fnc_fail };
    [format ["%1: %2", _sender, _text]] remoteExec ["systemChat", 0];
    diag_log format ["AIZ3: message %1: %2", _sender, _text];
    [_step, _sig, createHashMapFromArray [["ok", true]], []] call AIZ3_fnc_stepStore
};

// zeus_register: make everything this action created editable by all curators
AIZ3_fnc_registerEditable = {
    params ["_a"];
    private _objs = [];
    { private _g = AIZ3_groupsByKey getOrDefault [_x, grpNull]; if (!isNull _g) then { _objs append (units _g) } } forEach (_a get "groups");
    { private _v = AIZ3_vehByKey getOrDefault [_x, objNull]; if (!isNull _v) then { _objs pushBack _v } } forEach (_a get "vehicles");
    { _x addCuratorEditableObjects [_objs, true] } forEach allCurators;
    count _objs
};

AIZ3_fnc_pZeusRegister = {
    params ["_step"];
    private _a = call AIZ3_fnc_cur;
    private _n = [_a] call AIZ3_fnc_registerEditable;
    // not cached: registering twice is harmless and later entities must be included
    createHashMapFromArray [["ok", true], ["registered", _n], ["curators", count allCurators]]
};

// =====================================================================
// READ-ONLY QUERIES  (used through AIZ3_fnc_query, never mutate)
// =====================================================================
AIZ3_fnc_groupInfo = {
    params ["_g"];
    private _alive = (units _g) select { alive _x };
    private _l = leader _g;
    private _lp = getPosATL _l;
    private _sp = _g getVariable ["AIZ3_spawnPos", []];
    private _wps = waypoints _g;
    private _cur = currentWaypoint _g;
    private _curPos = if (_cur < count _wps) then { waypointPosition (_wps select _cur) } else { [] };
    createHashMapFromArray [
        ["key", _g getVariable ["AIZ3_key", ""]],
        ["side", str (side _g)],
        ["alive", count _alive],
        ["pos", [round (_lp select 0), round (_lp select 1)]],
        ["behaviour", behaviour _l], ["combatMode", combatMode _g],
        ["waypoints", (count _wps) - 1], ["currentWaypoint", _cur],
        ["currentWaypointPos", if (_curPos isEqualTo []) then {[]} else {[round (_curPos select 0), round (_curPos select 1)]}],
        ["ownerAction", _g getVariable ["AIZ3_action", ""]],
        ["spawnPos", if (_sp isEqualTo []) then {[]} else {[round (_sp select 0), round (_sp select 1)]}],
        ["movedFromSpawn", if (_sp isEqualTo []) then {-1} else { round (_lp distance2D _sp) }],
        ["inVehicle", (vehicle _l) != _l],
        ["isPlayerGroup", (count ((units _g) select { isPlayer _x })) > 0]
    ]
};

AIZ3_fnc_qGroup = {
    params ["_key"];
    private _g = AIZ3_groupsByKey getOrDefault [_key, grpNull];
    if (isNull _g) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_GROUP"], ["key", _key]] };
    private _h = [_g] call AIZ3_fnc_groupInfo;
    _h set ["ok", true];
    _h
};

AIZ3_fnc_qActionStatus = {
    params ["_aid"];
    private _h = [_aid] call AIZ3_fnc_actionSummary;
    _h set ["ok", true];
    _h
};

AIZ3_fnc_qNearestPlace = {
    params [["_center", []], ["_radius", 3000]];
    if (_center isEqualTo []) then { _center = call AIZ3_fnc_playersCenter };
    private _locs = nearestLocations [[_center] call AIZ3_fnc_pos3, ["NameCityCapital", "NameCity", "NameVillage"], _radius];
    if (_locs isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_PLACE"]] };
    private _l = _locs select 0;
    private _p = locationPosition _l;
    createHashMapFromArray [["ok", true], ["name", text _l], ["position", [round (_p select 0), round (_p select 1)]],
        ["distance", round (_p distance2D _center)]]
};

diag_log "AIZ3: primitives loaded";
