/*
    AI ZEUS V3 - TELEMETRY, EVENTS, OBJECTIVES   (server only)
    ===========================================================
    Snapshot = OBSERVED engine facts only. Anything inferred (boredom,
    pacing, effectiveness) is computed and labelled on the Python side.
*/
if (!isServer) exitWith {};

AIZ3_xSeq = 0;      // keys for non-V3 groups that appear in snapshots
AIZ3_relevance = 2500;

// [type, dataHashmap, (source)] call AIZ3_fnc_pushEvent
AIZ3_fnc_pushEvent = {
    params ["_type", ["_data", createHashMap], ["_source", "engine"]];
    AIZ3_eventSeq = AIZ3_eventSeq + 1;
    private _e = createHashMapFromArray [
        ["seq", AIZ3_eventSeq], ["t", round time], ["type", _type], ["source", _source], ["data", _data]
    ];
    AIZ3_events pushBack _e;
    if (count AIZ3_events > 100) then { AIZ3_events deleteAt 0 };
    ["AIZ3_EVT " + str AIZ3_eventSeq, [_e] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
    _e
};

AIZ3_fnc_keyOfGroup = {
    params ["_g"];
    private _k = _g getVariable ["AIZ3_key", ""];
    if (_k isEqualTo "") then {
        AIZ3_xSeq = AIZ3_xSeq + 1;
        _k = format ["X%1", AIZ3_xSeq];
        _g setVariable ["AIZ3_key", _k];
        AIZ3_groupsByKey set [_k, _g];
    };
    _k
};

// =====================================================================
// OBJECTIVES
// =====================================================================
// [id, name, pos, radius, state, task, source] -> result hashmap
AIZ3_fnc_objectiveUpsert = {
    params ["_id", "_name", "_pos", ["_radius", 250], ["_state", "enemy"], ["_task", false], ["_source", "agent"]];
    _pos = [_pos] call AIZ3_fnc_pos3;
    private _mk = "AIZ3_obj_" + _id;
    private _created = false;
    if (!(_mk in allMapMarkers)) then {
        createMarker [_mk, _pos];
        _mk setMarkerShape "ELLIPSE";
        _mk setMarkerBrush "Border";
        createMarker [_mk + "_l", _pos];
        (_mk + "_l") setMarkerType "mil_objective";
        _created = true;
    };
    _mk setMarkerPos _pos;
    _mk setMarkerSize [_radius, _radius];
    (_mk + "_l") setMarkerPos _pos;
    (_mk + "_l") setMarkerText _name;
    private _o = AIZ3_objectives getOrDefault [_id, createHashMap];
    private _old = _o getOrDefault ["state", ""];
    if ((count _o) == 0) then {
        _o = createHashMapFromArray [["id", _id], ["hold", 0], ["since", time], ["capturedAt", -1], ["task", false]];
        AIZ3_objectives set [_id, _o];
    };
    _o set ["name", _name];
    _o set ["pos", _pos];
    _o set ["radius", _radius];
    _o set ["state", _state];
    _o set ["maxHostilesForCapture", _o getOrDefault ["maxHostilesForCapture", 1]];
    private _col = switch (_state) do { case "captured": {"ColorBLUFOR"}; case "contested": {"ColorYellow"}; case "neutral": {"ColorGrey"}; default {"ColorOPFOR"} };
    _mk setMarkerColor _col;
    if (_task && {!(_o get "task")} && {!isNil "BIS_fnc_taskCreate"}) then {
        [true, "AIZ3_task_" + _id, [format ["Secure %1.", _name], _name, _mk], _pos, "ASSIGNED", 1, true, "attack", true] call BIS_fnc_taskCreate;
        _o set ["task", true];
    };
    if (_old isNotEqualTo _state) then {
        if (_state isEqualTo "captured") then { _o set ["capturedAt", time] };
        if ((_o get "task") && {_state in ["captured", "lost"]}) then {
            ["AIZ3_task_" + _id, if (_state isEqualTo "captured") then {"SUCCEEDED"} else {"FAILED"}] call BIS_fnc_taskSetState;
        };
        ["objective_state", createHashMapFromArray [["objective", _id], ["name", _name], ["from", _old], ["to", _state]], _source] call AIZ3_fnc_pushEvent;
    };
    createHashMapFromArray [["ok", true], ["objective", _id], ["marker", _mk], ["createdMarker", _created], ["state", _state]]
};

// Operator/testing override. The event is tagged source=operator_forced so
// the planner never mistakes it for a capture that happened in play.
AIZ3_fnc_forceObjectiveState = {
    params ["_id", "_state"];
    private _o = AIZ3_objectives getOrDefault [_id, createHashMap];
    if ((count _o) == 0) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_OBJECTIVE"]] };
    [_id, _o get "name", _o get "pos", _o get "radius", _state, _o get "task", "operator_forced"] call AIZ3_fnc_objectiveUpsert
};

AIZ3_fnc_objectiveCounts = {
    params ["_o"];
    private _ps = call AIZ3_fnc_playerSide;
    private _pos = _o get "pos"; private _r = _o get "radius";
    private _pl = { alive _x && {(_x distance2D _pos) < _r} } count allPlayers;
    private _ho = { alive _x && {!isPlayer _x} && {((side group _x) getFriend _ps) < 0.6} && {(side group _x) != civilian} && {(_x distance2D _pos) < _r} } count allUnits;
    [_pl, _ho]
};

AIZ3_fnc_objectiveTick = {
    {
        private _o = _y;
        ([_o] call AIZ3_fnc_objectiveCounts) params ["_pl", "_ho"];
        _o set ["playersInside", _pl];
        _o set ["hostilesInside", _ho];
        private _st = _o get "state";
        if (_st in ["enemy", "contested", "neutral", "lost"]) then {
            if (_pl > 0 && {_ho <= (_o get "maxHostilesForCapture")}) then {
                _o set ["hold", (_o get "hold") + 5];
                if ((_o get "hold") >= 20) then {
                    [_o get "id", _o get "name", _o get "pos", _o get "radius", "captured", _o get "task", "engine"] call AIZ3_fnc_objectiveUpsert;
                    _o set ["hold", 0];
                };
            } else {
                _o set ["hold", 0];
                if (_pl > 0 && {_st isNotEqualTo "contested"}) then {
                    [_o get "id", _o get "name", _o get "pos", _o get "radius", "contested", _o get "task", "engine"] call AIZ3_fnc_objectiveUpsert;
                };
            };
        } else {
            if (_st isEqualTo "captured" && {_pl == 0} && {_ho >= 3}) then {
                [_o get "id", _o get "name", _o get "pos", _o get "radius", "lost", _o get "task", "engine"] call AIZ3_fnc_objectiveUpsert;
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
            ["radius", _o get "radius"], ["state", _o get "state"], ["capturedAt", _o get "capturedAt"],
            ["playersInside", _o getOrDefault ["playersInside", 0]], ["hostilesInside", _o getOrDefault ["hostilesInside", 0]]
        ]);
    } forEach AIZ3_objectives;
    createHashMapFromArray [["ok", true], ["objectives", _list]]
};

// =====================================================================
// KILL EVENTS
// =====================================================================
addMissionEventHandler ["EntityKilled", {
    params ["_killed", "_killer", "_instigator"];
    private _src = if (isNull _instigator) then { _killer } else { _instigator };
    private _isMan = _killed isKindOf "CAManBase";
    private _kind = "unit";
    if (_isMan && {isPlayer _killed}) then { _kind = "player" };
    if (!_isMan) then { _kind = "vehicle" };
    private _p = getPosATL _killed;
    ["killed", createHashMapFromArray [
        ["kind", _kind],
        ["side", str (side group _killed)],
        ["ownerAction", _killed getVariable ["AIZ3_action", ""]],
        ["killerIsPlayer", (!isNull _src) && {isPlayer _src}],
        ["killerSide", if (isNull _src) then {"UNKNOWN"} else { str (side group _src) }],
        ["pos", [round (_p select 0), round (_p select 1)]]
    ]] call AIZ3_fnc_pushEvent;
}];

// =====================================================================
// SNAPSHOT  (observed facts, bounded size)
// =====================================================================
AIZ3_fnc_snapshot = {
    AIZ3_snapSeq = AIZ3_snapSeq + 1;
    private _center = call AIZ3_fnc_playersCenter;
    private _players = (allPlayers select { !(_x isKindOf "HeadlessClient_F") }) apply {
        private _p = getPosATL _x;
        createHashMapFromArray [
            ["uid", getPlayerUID _x], ["name", name _x], ["alive", alive _x],
            ["side", str (side group _x)], ["group", [group _x] call AIZ3_fnc_keyOfGroup],
            ["pos", [round (_p select 0), round (_p select 1)]],
            ["damage", (round ((damage _x) * 100)) / 100],
            ["vehicle", if ((vehicle _x) == _x) then {""} else { typeOf (vehicle _x) }],
            ["behaviour", behaviour _x]
        ]
    };
    private _groups = [];
    {
        private _g = _x;
        private _own = _g getVariable ["AIZ3_action", ""];
        private _alive = { alive _x } count (units _g);
        if (_alive > 0 && {_own isNotEqualTo "" || {((leader _g) distance2D _center) < AIZ3_relevance}}) then {
            [_g] call AIZ3_fnc_keyOfGroup;
            _groups pushBack ([_g] call AIZ3_fnc_groupInfo);
        };
    } forEach allGroups;
    _groups = _groups select [0, 40];
    private _vehs = [];
    {
        if (!(_x isKindOf "CAManBase") && {(_x distance2D _center) < 2000 || {(_x getVariable ["AIZ3_action", ""]) isNotEqualTo ""}}) then {
            private _p = getPosATL _x;
            _vehs pushBack (createHashMapFromArray [
                ["key", _x getVariable ["AIZ3_key", ""]], ["type", typeOf _x],
                ["pos", [round (_p select 0), round (_p select 1)]], ["alive", alive _x],
                ["side", if ((count (crew _x)) > 0) then { str (side group ((crew _x) select 0)) } else {"EMPTY"}],
                ["crew", { alive _x } count (crew _x)], ["damage", (round ((damage _x) * 100)) / 100],
                ["fuel", (round ((fuel _x) * 100)) / 100], ["ownerAction", _x getVariable ["AIZ3_action", ""]]
            ]);
        };
    } forEach (vehicles select { (_x isKindOf "LandVehicle") || {_x isKindOf "Air"} || {_x isKindOf "Ship"} });
    _vehs = _vehs select [0, 25];
    private _acts = [];
    { _acts pushBack [_x, _y get "status", _y get "skill"] } forEach AIZ3_ledger;
    createHashMapFromArray [
        ["snapshot_id", format ["S%1", AIZ3_snapSeq]],
        ["t", round time], ["daytime", (round (daytime * 100)) / 100], ["world", worldName],
        ["api_version", AIZ3_apiVersion],
        ["players", _players], ["groups", _groups], ["vehicles", _vehs],
        ["objectives", (call AIZ3_fnc_qObjectives) get "objectives"],
        ["last_event_seq", AIZ3_eventSeq],
        ["recent_events", AIZ3_events select [((count AIZ3_events) - 15) max 0, 15]],
        ["actions", _acts select [((count _acts) - 15) max 0, 15]],
        ["budgets", createHashMapFromArray [
            ["v3_units_alive", call AIZ3_fnc_ownedUnitsAlive], ["max_units_total", AIZ3_maxUnitsTotal],
            ["max_units_per_action", AIZ3_maxUnitsPerAction], ["max_vehicles_per_action", AIZ3_maxVehPerAction],
            ["busy_action", AIZ3_busy]
        ]]
    ]
};

AIZ3_fnc_emitSnapshot = {
    private _s = call AIZ3_fnc_snapshot;
    ["AIZ3_SNAP " + (_s get "snapshot_id"), [_s] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
    _s get "snapshot_id"
};

AIZ3_fnc_startTelemetry = {
    [] spawn {
        sleep 3;
        while { true } do {
            call AIZ3_fnc_objectiveTick;
            sleep 5;
        };
    };
    [] spawn {
        sleep 5;
        while { true } do {
            call AIZ3_fnc_emitSnapshot;
            sleep AIZ3_snapInterval;
        };
    };
};

diag_log "AIZ3: telemetry loaded";
