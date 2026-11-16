/*
    AI ZEUS V021 - QUERY TABLE (server). New, additive, READ-ONLY file. D4 §2.4.

        [1, qid, epoch, query, args] call AIZ21_fnc_query;   ->  one AIZG_Q line (chunked)

    Every query only reads: nothing here creates, deletes, moves, orders or shows anything (ST-10).
    A wrong epoch is answered with ok = false; queries are free to retry.
*/
if (!isServer) exitWith {};

AIZ21_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

AIZ21_fnc_qGroupState = {
    params ["_ref"];
    private _g = [_ref] call AIZ21_fnc_group;
    if (isNull _g) exitWith { createHashMapFromArray [["exists", false]] };
    private _l = leader _g;
    createHashMapFromArray [
        ["exists", true], ["alive", { alive _x } count (units _g)],
        ["pos", if (isNull _l) then { [] } else { [getPosATL _l] call AIZ21_fnc_xy }],
        ["beh", behaviour _l], ["cm", combatMode _g], ["spd", speedMode _g], ["form", formation _g],
        ["stance", _g getVariable ["AIZ21_stance", ""]],
        ["wps", (waypoints _g) apply { private _wp = waypointPosition _x; [round (_wp select 0), round (_wp select 1), waypointType _x] }],
        ["wp", currentWaypoint _g], ["tag", _g getVariable ["AIZ21_tag", ""]], ["key", _g getVariable ["AIZ5_key", ""]],
        ["side", str (side _g)]
    ]
};

AIZ21_fnc_qTags = {
    params [["_ids", []]];
    private _want = { params ["_t"]; _t isNotEqualTo "" && {(_ids isEqualTo []) || {_t in _ids}} };
    private _items = [];
    {
        private _t = _x getVariable ["AIZ21_tag", ""];
        if ([_t] call _want) then {
            private _l = leader _x;
            _items pushBack createHashMapFromArray [["k", "group"], ["ref", _x call AIZP_fnc_id], ["tag", _t],
                ["alive", ({ alive _x } count (units _x)) > 0], ["n", { alive _x } count (units _x)],
                ["pos", if (isNull _l) then { [] } else { [getPosATL _l] call AIZ21_fnc_xy }]];
        };
    } forEach allGroups;
    {
        private _t = _x getVariable ["AIZ21_tag", ""];
        // an object made by spawn_object is listed once, as an object (Arma also lists it in `vehicles`)
        if ([_t] call _want && {(_x getVariable ["AIZ21_ref", ""]) isEqualTo ""}) then {
            _items pushBack createHashMapFromArray [["k", "vehicle"], ["ref", _x call AIZP_fnc_id], ["tag", _t], ["alive", alive _x],
                ["pos", [getPosATL _x] call AIZ21_fnc_xy]];
        };
    } forEach vehicles;
    {
        private _t = if (isNull _y) then { "" } else { _y getVariable ["AIZ21_tag", ""] };
        if ([_t] call _want) then {
            _items pushBack createHashMapFromArray [["k", "object"], ["ref", _x], ["tag", _t], ["alive", alive _y], ["pos", [getPosATL _y] call AIZ21_fnc_xy]];
        };
    } forEach AIZ21_objects;
    { if ([_y] call _want) then { _items pushBack createHashMapFromArray [["k", "marker"], ["ref", _x], ["tag", _y], ["alive", true], ["pos", [getMarkerPos _x] call AIZ21_fnc_xy]] } } forEach AIZ21_markerTags;
    _items
};

AIZ21_fnc_query = {
    params [["_v", 0], ["_qid", ""], ["_epoch", ""], ["_q", ""], ["_a", []]];
    private _ok = true;
    private _r = createHashMap;
    if (_epoch isNotEqualTo AIZP_epoch) then { _ok = false; _r set ["why", "WRONG_EPOCH"] } else {
        switch (_q) do {
            case "ping": { _r = createHashMapFromArray [["e", AIZP_epoch], ["t", time]] };
            case "gate_status": {
                private _e = AIZ21_ledger getOrDefault [_a select 0, createHashMap];
                _r = if ((count _e) == 0) then { createHashMapFromArray [["st", "unknown"], ["t", time]] } else {
                    createHashMapFromArray [["st", _e get "st"], ["res", _e getOrDefault ["res", createHashMap]], ["prod", _e getOrDefault ["prod", []]], ["t", time]] };
            };
            case "tag_census": { _r = createHashMapFromArray [["items", [_a param [0, []]] call AIZ21_fnc_qTags]] };
            case "visible": {
                private _p = _a select 0;
                _r = createHashMapFromArray [["nearest_m", round ([_p] call AIZ3_fnc_nearestPlayerDist)], ["los", ([_p] call AIZ3_fnc_visibleCount) > 0]];
            };
            case "group_state": { _r = [_a select 0] call AIZ21_fnc_qGroupState };
            case "entity_status": {
                private _o = [_a select 0] call AIZ21_fnc_find;
                _r = if (_o isEqualType grpNull) then {
                    if (isNull _o) then { createHashMapFromArray [["exists", false]] } else {
                        createHashMapFromArray [["exists", true], ["kind", "group"], ["pos", [getPosATL (leader _o)] call AIZ21_fnc_xy], ["alive", ({ alive _x } count (units _o)) > 0]] };
                } else {
                    if (isNull _o) then { createHashMapFromArray [["exists", false]] } else {
                        createHashMapFromArray [["exists", true], ["kind", if (_o isKindOf "AllVehicles") then {"vehicle"} else {"object"}],
                            ["pos", [getPosATL _o] call AIZ21_fnc_xy], ["alive", alive _o], ["damage", (round ((damage _o) * 100)) / 100],
                            ["upright", ((vectorUp _o) select 2) > 0.7], ["class", typeOf _o]] };
                };
            };
            case "marker_state": {
                private _m = _a select 0;
                _r = if ((markerType _m) isEqualTo "") then { createHashMapFromArray [["exists", false]] } else {
                    createHashMapFromArray [["exists", true], ["pos", [getMarkerPos _m] call AIZ21_fnc_xy], ["text", markerText _m], ["alpha", markerAlpha _m]] };
            };
            case "places_near": {
                _a params ["_p", "_rad"];
                private _l = nearestLocations [[_p select 0, _p select 1], ["NameCityCapital", "NameCity", "NameVillage", "NameLocal", "Hill", "Airport"], _rad];
                _r = createHashMapFromArray [["places", (_l select [0, 30]) apply { [text _x, type _x, [locationPosition _x] call AIZ21_fnc_xy, round ((locationPosition _x) distance2D _p)] }]];
            };
            case "roster": { _r = createHashMapFromArray [["players", call AIZ18_fnc_roster]] };
            case "road_points": {
                _a params ["_p", "_rad", "_n"];
                private _roads = ([_p select 0, _p select 1] nearRoads _rad) select [0, 200];
                private _pts = [];
                if (_roads isNotEqualTo []) then {
                    private _step = (floor ((count _roads) / (_n max 1))) max 1;
                    for "_i" from 0 to ((count _roads) - 1) step _step do { _pts pushBack ([getPosATL (_roads select _i)] call AIZ21_fnc_xy) };
                };
                _r = createHashMapFromArray [["points", _pts select [0, _n]]];
            };
            case "faction_check": {
                _a params ["_ref", "_side"];
                private _g = [_ref] call AIZ21_fnc_group;
                private _f = missionNamespace getVariable [format ["AIZ14_faction_%1", toLower _side], ""];
                _r = if (isNull _g) then { createHashMapFromArray [["exists", false]] } else {
                    private _cls = (units _g) apply { typeOf _x };
                    createHashMapFromArray [["exists", true], ["classes", _cls select [0, 6]], ["faction", _f],
                        ["match", (_f isEqualTo "") || {(_cls findIf { (getText (configFile >> "CfgVehicles" >> _x >> "faction")) isNotEqualTo _f }) < 0}]] };
            };
            case "buildings_near": {
                _a params ["_p", "_rad"];
                private _bs = (nearestObjects [[_p select 0, _p select 1], ["House", "Building"], _rad]) select { (count (_x buildingPos -1)) >= 2 };
                if (_bs isEqualTo []) then {
                    _bs = (nearestTerrainObjects [[_p select 0, _p select 1], ["HOUSE", "BUILDING"], _rad, true]) select { (count (_x buildingPos -1)) >= 2 };
                };
                _r = createHashMapFromArray [["buildings", (_bs select [0, 12]) apply { [typeOf _x, getText (configFile >> "CfgVehicles" >> typeOf _x >> "displayName"), [getPosATL _x] call AIZ21_fnc_xy, count (_x buildingPos -1)] }]];
            };
            default { _ok = false; _r set ["why", "UNKNOWN_QUERY"] };
        };
    };
    ["AIZG_Q", _qid, createHashMapFromArray [["q", _qid], ["t", time], ["e", AIZP_epoch], ["ok", _ok], ["r", _r]]] call AIZ21_fnc_emit;
};

diag_log "AIZ5_DIAG V021 queries loaded";
