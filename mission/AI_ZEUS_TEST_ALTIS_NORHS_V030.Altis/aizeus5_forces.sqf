/*
    AI ZEUS V5 - PLACING FORCES, TRANSPORT, OBJECTIVES (server)
      placeGroup : put a group EXACTLY at a location (town centre, building, grid...) with a posture
      transport  : helicopter (or car) pick-up -> drop-off -> return, as a long-running behaviour
      objectives : V3 objectives + "kind" (clear | reach | manual). A "clear" objective is only
                   captured after enemies were actually present and then removed (V4 bug: an empty
                   objective was captured the moment a player walked in).
*/
if (!isServer) exitWith {};

AIZ5_comp = createHashMapFromArray [
    ["fireteam", createHashMapFromArray [
        ["east", ["O_Soldier_TL_F", "O_Soldier_AR_F", "O_Soldier_GL_F", "O_Soldier_LAT_F"]],
        ["west", ["B_Soldier_TL_F", "B_soldier_AR_F", "B_Soldier_GL_F", "B_soldier_LAT_F"]],
        ["independent", ["I_Soldier_TL_F", "I_Soldier_AR_F", "I_Soldier_GL_F", "I_Soldier_LAT_F"]]]],
    ["squad", createHashMapFromArray [
        ["east", ["O_Soldier_SL_F", "O_Soldier_TL_F", "O_Soldier_AR_F", "O_Soldier_GL_F", "O_Soldier_LAT_F", "O_Soldier_F", "O_Soldier_TL_F", "O_medic_F"]],
        ["west", ["B_Soldier_SL_F", "B_Soldier_TL_F", "B_soldier_AR_F", "B_Soldier_GL_F", "B_soldier_LAT_F", "B_Soldier_F", "B_Soldier_TL_F", "B_medic_F"]],
        ["independent", ["I_Soldier_SL_F", "I_Soldier_TL_F", "I_Soldier_AR_F", "I_Soldier_GL_F", "I_Soldier_LAT_F", "I_soldier_F", "I_Soldier_TL_F", "I_medic_F"]]]],
    ["sentries", createHashMapFromArray [
        ["east", ["O_Soldier_F", "O_Soldier_F"]], ["west", ["B_Soldier_F", "B_Soldier_F"]], ["independent", ["I_soldier_F", "I_soldier_F"]]]],
    ["at_team", createHashMapFromArray [
        ["east", ["O_Soldier_TL_F", "O_Soldier_AT_F", "O_Soldier_AAT_F"]], ["west", ["B_Soldier_TL_F", "B_soldier_AT_F", "B_soldier_AAT_F"]],
        ["independent", ["I_Soldier_TL_F", "I_Soldier_AT_F", "I_Soldier_AAT_F"]]]],
    ["civilians", createHashMapFromArray [
        ["civilian", ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_4_F", "C_man_polo_5_F", "C_man_shorts_1_F"]]]]
];
AIZ5_civNames = ["Nikos", "Eleni", "Yiannis", "Maria", "Kostas", "Sofia", "Dimitris", "Katerina", "Andreas", "Georgios", "Petros", "Anna"];

// [side, composition, [x,y], posture, radius, count, hidden, names]
// posture: garrison | defend | patrol | hold | ambush | wander
// V012: names = the names the story gave these people (["Yannis"]): unit 1 gets the first name, and so on. The
// requested name is set when the unit is created, so the NPC voice, HQ and the map all use the same name.
AIZ5_fnc_placeGroup = {
    params ["_sideName", "_compName", "_pos", ["_posture", "defend"], ["_radius", 80], ["_count", 0], ["_hidden", true], ["_wantNames", []]];
    private _comp = AIZ5_comp getOrDefault [toLower _compName, createHashMap];
    if ((count _comp) == 0) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_COMPOSITION"], ["allowed", keys AIZ5_comp]] };
    private _isCiv = (toLower _compName) == "civilians";
    if (_isCiv) then { _sideName = "civilian" };
    private _classes = (_comp getOrDefault [toLower _sideName, []]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_classes isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_CLASSES_FOR_SIDE"], ["side", _sideName]] };
    if (_count > 0) then {
        private _c = [];
        for "_i" from 0 to ((_count min 12) - 1) do { _c pushBack (_classes select (_i % (count _classes))) };
        _classes = _c;
    };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + (count _classes) > 80) exitWith {
        createHashMapFromArray [["ok", false], ["code", "UNIT_BUDGET"]]
    };
    private _p = [_pos select 0, _pos select 1, 0];
    if (surfaceIsWater _p) exitWith { createHashMapFromArray [["ok", false], ["code", "POSITION_IN_WATER"]] };
    // candidate spots: building positions for garrison, scattered ground otherwise
    private _spots = [];
    if (toLower _posture == "garrison") then {
        { _spots append (_x buildingPos -1) } forEach (nearestObjects [_p, ["House"], _radius]);
        _spots = _spots call BIS_fnc_arrayShuffle;
    };
    private _side = if (_isCiv) then { civilian } else { [_sideName] call AIZ5_fnc_sideOf };
    private _hostile = !_isCiv && {(_side getFriend (call AIZ3_fnc_playerSide)) < 0.6};
    private _grp = createGroup [_side, true];
    private _made = 0; private _skipped = 0; private _names = [];
    {
        private _spot = if (_spots isNotEqualTo []) then { _spots deleteAt 0 } else { _p getPos [random (_radius * 0.5), random 360] };
        if (_hostile && {_hidden} && {([_spot] call AIZ3_fnc_visibleCount) > 0} && {(_spot select 2) < 1}) then {
            _skipped = _skipped + 1;
        } else {
            private _u = _grp createUnit [_x, _spot, [], 0, "CAN_COLLIDE"];
            if (!isNull _u) then {
                _u setPosATL _spot;
                _u setVariable ["AIZ5_owned", true];
                _u setSkill AIZ3_skill;
                _made = _made + 1;
                private _given = if (_made <= count _wantNames) then { _wantNames select (_made - 1) } else { "" };
                if (_isCiv) then {
                    private _nm = if (_given isNotEqualTo "") then { _given } else { selectRandom AIZ5_civNames };
                    _u setVariable ["AIZ5_name", _nm, true];
                    _u setVariable ["AIZ5_npc", true];
                    AIZ5_npcs pushBack _u;
                    _names pushBack [[_u, "N"] call AIZ5_fnc_key, _nm];
                } else {
                    if (_given isNotEqualTo "") then {
                        _u setVariable ["AIZ5_name", _given, true];
                        _names pushBack [[_u, "N"] call AIZ5_fnc_key, _given];
                    };
                };
            };
        };
    } forEach _classes;
    if (_made == 0) exitWith {
        deleteGroup _grp;
        createHashMapFromArray [["ok", false], ["code", if (_skipped > 0) then {"ALL_SPOTS_VISIBLE_TO_PLAYERS"} else {"NO_UNITS_CREATED"}]]
    };
    switch (toLower _posture) do {
        case "garrison": { { doStop _x; _x disableAI "PATH" } forEach (units _grp) };
        case "patrol":   { [_grp, _p, _radius max 50] call BIS_fnc_taskPatrol };
        case "wander":   { _grp setBehaviour "SAFE"; _grp setSpeedMode "LIMITED"; [_grp, _p, _radius max 40] call BIS_fnc_taskPatrol };
        case "ambush":   { _grp setBehaviour "STEALTH"; _grp setCombatMode "YELLOW"; { _x setUnitPos "MIDDLE"; doStop _x } forEach (units _grp) };
        case "hold":     { { doStop _x } forEach (units _grp) };
        default          { [_grp, _p] call BIS_fnc_taskDefend };
    };
    private _k = [_grp, "P"] call AIZ5_fnc_key;
    { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    ["placed", createHashMapFromArray [["group", _k], ["side", str _side], ["units", _made], ["posture", _posture], ["pos", [round (_p select 0), round (_p select 1)]]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["group", _k], ["units", _made], ["skippedVisible", _skipped], ["npcs", _names],
        ["pos", [round (_p select 0), round (_p select 1)]]]
};

// [vehicleKey or "", classIfSpawn, side, pickup [x,y], dropoff [x,y], passengerNames[], return [x,y], taskId]
AIZ5_fnc_transport = {
    params ["_vehKey", "_cls", "_sideName", "_pickup", "_drop", ["_names", []], ["_ret", []], ["_tid", "T"]];
    private _veh = [_vehKey] call AIZ5_fnc_obj;
    if (!isNull _veh && {!alive _veh}) exitWith { createHashMapFromArray [["ok", false], ["code", "VEHICLE_DESTROYED"]] };
    if (isNull _veh) then {
        if (!isClass (configFile >> "CfgVehicles" >> _cls)) exitWith {};
        private _from = if (_ret isEqualTo []) then { call AIZ5_fnc_base } else { _ret };
        private _air = _cls isKindOf "Air";
        _veh = createVehicle [_cls, [_from select 0, _from select 1, if (_air) then {80} else {0}], [], 30, if (_air) then {"FLY"} else {"NONE"}];
    };
    if (isNull _veh) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_VEHICLE"], ["class", _cls]] };
    if (isNull (driver _veh)) then { createVehicleCrew _veh };
    if (isNull (driver _veh)) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_CREW"]] };
    private _vk = [_veh, "V"] call AIZ5_fnc_key;
    if (_ret isEqualTo []) then { _ret = [round ((getPosATL _veh) select 0), round ((getPosATL _veh) select 1)] };
    { _x addCuratorEditableObjects [[_veh], true] } forEach allCurators;
    [_veh, _pickup, _drop, _names, _ret, _tid, _vk] spawn {
        params ["_veh", "_pickup", "_drop", "_names", "_ret", "_tid", "_vk"];
        private _air = _veh isKindOf "Air";
        private _grp = group (driver _veh);
        _grp setBehaviour "CARELESS"; _grp setCombatMode "BLUE";
        if (_air) then { _veh flyInHeight 60 };
        private _ev = { params ["_s", ["_x2", ""]]; ["transport", createHashMapFromArray [["task", _tid], ["vehicle", _vk], ["stage", _s], ["note", _x2]]] call AIZ5_fnc_event };
        // V012: a helicopter only counts as landed when it TOUCHES THE GROUND (V011: "at pickup" while it hovered
        // 40 m up). It re-tries the landing every 20 s, then its pilot is pinned (MOVE off) so it can't lift off
        // while people board. Returns [pad, landed].
        private _goLand = {
            params ["_veh", "_grp", "_dest", "_mode", "_air"];
            private _pad = createVehicle ["Land_HelipadEmpty_F", [_dest select 0, _dest select 1, 0], [], 0, "NONE"];
            if (_air) then { (driver _veh) enableAI "MOVE"; _veh land "NONE"; _veh flyInHeight 60 };
            _grp move (getPosATL _pad);
            _veh doMove (getPosATL _pad);
            private _t = time;
            waitUntil { sleep 1; !alive _veh || {(_veh distance2D _pad) < (if (_air) then {180} else {25})} || {time - _t > 600} };
            private _landed = false;
            if (_air && {alive _veh}) then {
                _veh land _mode;
                private _t2 = time; private _tl = time;
                waitUntil {
                    sleep 1;
                    if (time - _tl > 20 && {!isTouchingGround _veh}) then { _tl = time; _veh doMove (getPosATL _pad); _veh land _mode };
                    !alive _veh || {isTouchingGround _veh && {((getPosATL _veh) select 2) < 1.5}} || {time - _t2 > 150}
                };
                _landed = alive _veh && {isTouchingGround _veh};
                if (_landed && {_mode != "LAND"}) then { (driver _veh) disableAI "MOVE"; _veh engineOn true };
            } else { doStop _veh; _landed = alive _veh && {(_veh distance2D _pad) < 40} };
            _veh setVariable ["AIZ12_landed", _landed, true];
            [_pad, _landed]
        };
        // V012: while people board, a pinned helicopter that lifts off anyway is put down again
        private _keepDown = {
            params ["_veh", "_pad"];
            if (alive _veh && {_veh isKindOf "Air"} && {!isTouchingGround _veh} && {((getPosATL _veh) select 2) > 2}) then {
                (driver _veh) enableAI "MOVE"; _veh doMove (getPosATL _pad); _veh land "GET IN";
                _veh setVariable ["AIZ12_landed", false, true];
            };
            if (alive _veh && {_veh isKindOf "Air"} && {isTouchingGround _veh}) then {
                (driver _veh) disableAI "MOVE";
                if !(_veh getVariable ["AIZ12_landed", false]) then { ["touchdown", "on the ground"] call _ev };
                _veh setVariable ["AIZ12_landed", true, true];
            };
        };
        ["enroute_pickup"] call _ev;
        ([_veh, _grp, _pickup, "GET IN", _air] call _goLand) params ["_padA", "_landedA"];
        if (!alive _veh) exitWith { ["failed", "vehicle destroyed before pickup"] call _ev };
        if (_air && {!_landedA}) then { ["hovering", "could not set down at the pickup yet - trying again"] call _ev };
        ["at_pickup", if (_air) then { if (_veh getVariable ["AIZ12_landed", false]) then {"on the ground"} else {"NOT on the ground yet"} } else {""}] call _ev;
        private _pax = allPlayers select { alive _x && {_names isEqualTo [] || {(name _x) in _names}} && {(_x distance2D _veh) < 1500} };
        // V012: people who follow a player (freed hostages, escorts) board too
        { private _f = _x; if (alive _f && {(_f getVariable ["AIZ10_escort", objNull]) in _pax || {(_f getVariable ["AIZ12_follow", objNull]) in _pax}}) then { _pax pushBackUnique _f } } forEach allUnits;
        // V018: the boarding clock starts at the pickup and is EXTENDED while the passengers are walking towards it
        // (V016: the LZ was 330 m away, the player was walking, the heli left after 5 min and a second one came).
        private _t = time; private _lim = 300; private _best = 1e9; private _tp = time;
        waitUntil {
            sleep 2; [_veh, _padA] call _keepDown; _pax = _pax select { alive _x };
            private _d = 1e9; { _d = _d min (_x distance2D _veh) } forEach _pax;
            if (_d < _best - 15) then { _best = _d; if (time - _t > _lim - 60) then { _lim = (_lim + 60) min 720 } };
            if (time - _tp > 60) then { _tp = time; ["waiting", format ["%1 m from the nearest passenger", round _d]] call _ev };
            !alive _veh || {({ vehicle _x == _veh } count _pax) == (count _pax) && {(count _pax) > 0}} || {time - _t > _lim}
        };
        if (_air) then { (driver _veh) enableAI "MOVE" };
        if (!alive _veh) exitWith { ["failed", "vehicle destroyed at pickup"] call _ev };
        private _aboard = { vehicle _x == _veh } count _pax;
        if (_aboard > 0) then { ["boarded", format ["%1 of %2 passengers aboard", _aboard, count _pax]] call _ev };
        if (_aboard == 0) exitWith {
            ["failed", "nobody boarded - returning to base (call again and the same aircraft comes back)"] call _ev;
            ([_veh, _grp, _ret, "LAND", _air] call _goLand) params ["_padR"];
            { deleteVehicle _x } forEach [_padA, _padR];
        };
        ([_veh, _grp, _drop, "GET OUT", _air] call _goLand) params ["_padB", "_landedB"];
        if (!alive _veh) exitWith { ["failed", "vehicle destroyed en route"] call _ev };
        ["at_dropoff", if (_air) then { if (_landedB) then {"on the ground"} else {"NOT on the ground yet"} } else {""}] call _ev;
        _t = time;
        waitUntil { sleep 2; [_veh, _padB] call _keepDown; !alive _veh || {({ vehicle _x == _veh } count _pax) == 0} || {time - _t > 120} };
        if (_air) then { (driver _veh) enableAI "MOVE" };
        ["complete", "passengers delivered"] call _ev;
        sleep 5;
        ([_veh, _grp, _ret, "LAND", _air] call _goLand) params ["_padC"];
        { deleteVehicle _x } forEach [_padA, _padB, _padC];
        ["returned"] call _ev;
    };
    createHashMapFromArray [["ok", true], ["vehicle", _vk], ["name", [_veh] call AIZ5_fnc_dispName], ["task", _tid]]
};

// ------------------------------------------------------------- objectives with kinds
// [id, name, [x,y], radius, kind clear|reach|manual, state]
AIZ5_fnc_objective = {
    params ["_id", "_name", "_pos", ["_radius", 200], ["_kind", "clear"], ["_state", "enemy"]];
    private _r = [_id, _name, _pos, _radius, _state, true, "agent"] call AIZ3_fnc_objectiveUpsert;
    private _o = AIZ3_objectives get _id;
    _o set ["kind", toLower _kind];
    if (!("seen" in _o)) then { _o set ["seen", 0] };
    _r set ["kind", toLower _kind];
    _r
};

// replaces the V3 tick (the V3 telemetry loop calls this global every 5 s)
AIZ3_fnc_objectiveTick = {
    {
        private _o = _y;
        ([_o] call AIZ3_fnc_objectiveCounts) params ["_pl", "_ho"];
        _o set ["playersInside", _pl];
        _o set ["hostilesInside", _ho];
        _o set ["seen", (_o getOrDefault ["seen", 0]) max _ho];
        private _kind = _o getOrDefault ["kind", "clear"];
        private _st = _o get "state";
        private _done = false;
        if (_st in ["enemy", "contested", "neutral", "lost"]) then {
            switch (_kind) do {
                case "reach": { _done = _pl > 0 };
                case "manual": { _done = false };
                default { _done = _pl > 0 && {_ho == 0} && {(_o get "seen") > 0} };
            };
            if (_done) then {
                _o set ["hold", (_o getOrDefault ["hold", 0]) + 5];
                if ((_o get "hold") >= (if (_kind == "reach") then {10} else {15})) then {
                    [_o get "id", _o get "name", _o get "pos", _o get "radius", "captured", _o get "task", "engine"] call AIZ3_fnc_objectiveUpsert;
                    _o set ["hold", 0];
                };
            } else {
                _o set ["hold", 0];
                if (_kind == "clear" && {_pl > 0} && {_ho > 0} && {_st isNotEqualTo "contested"}) then {
                    [_o get "id", _o get "name", _o get "pos", _o get "radius", "contested", _o get "task", "engine"] call AIZ3_fnc_objectiveUpsert;
                };
            };
        };
    } forEach AIZ3_objectives;
};

AIZ3_fnc_qObjectives = {
    private _list = [];
    {
        private _o = _y;
        private _p = _o get "pos";
        _list pushBack (createHashMapFromArray [
            ["id", _o get "id"], ["name", _o get "name"], ["pos", [round (_p select 0), round (_p select 1)]],
            ["radius", _o get "radius"], ["state", _o get "state"], ["kind", _o getOrDefault ["kind", "clear"]],
            ["enemiesInside", _o getOrDefault ["hostilesInside", 0]], ["maxEnemiesSeen", _o getOrDefault ["seen", 0]],
            ["playersInside", _o getOrDefault ["playersInside", 0]], ["capturedAt", _o get "capturedAt"]
        ]);
    } forEach AIZ3_objectives;
    createHashMapFromArray [["ok", true], ["objectives", _list]]
};

// remove AI placed by V2/V3/V5 that no player can see (end of an operation)
AIZ5_fnc_cleanupUnseen = {
    params [["_keepWithin", 150]];
    private _n = 0;
    {
        if (!isPlayer _x && {(_x getVariable ["AIZ5_owned", false]) || {(_x getVariable ["AIZ3_action", ""]) isNotEqualTo ""} || {_x in AIZEUS_spawned}}) then {
            if (([getPosATL _x] call AIZ3_fnc_visibleCount) == 0 && {([getPosATL _x] call AIZ3_fnc_nearestPlayerDist) > _keepWithin}) then {
                deleteVehicle _x; _n = _n + 1;
            };
        };
    } forEach (allUnits + allDeadMen);
    AIZ5_npcs = AIZ5_npcs select { !isNull _x };
    createHashMapFromArray [["ok", true], ["removed", _n]]
};

diag_log "AIZ5: forces loaded";
