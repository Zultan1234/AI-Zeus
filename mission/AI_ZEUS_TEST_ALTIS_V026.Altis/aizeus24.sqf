// V024 mission helpers (loaded last by aizeus24_init.sqf). See Agent_V024/V024_NOTES.md.
AIZ24_fnc_fail = { params ["_code"]; createHashMapFromArray [["ok", false], ["code", _code]] };
AIZ24_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

// V025: the V024 clearSpot wrapper is gone (it broke every 2-D caller); aizeus15.sqf pads its one 3-D use itself.

// ------------------------------------------------------------------ ATTACH v2: any two objects, seated on the real surface
// [object key, carrier key, where "bed|roof|back|front|side|under|inside|offset", offset [right, forward, up] m (for
//  "offset", or added to the computed spot), rotate deg (around up), orient normal|upside_down|sideways]
//  -> {ok, okey, vkey, object, vehicle, where, offset, rotate, r (object radius), verified, surface}
AIZ24_fnc_attach = {
    params ["_ok", "_ck", ["_where", ""], ["_add", [0, 0, 0]], ["_rot", 0], ["_orient", "normal"]];
    private _o = [_ok] call AIZ11_fnc_objOf;
    private _v = [_ck] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ24_fnc_fail };
    if (isNull _v) exitWith { ["NO_CARRIER"] call AIZ24_fnc_fail };
    if (_o == _v) exitWith { ["SAME_OBJECT"] call AIZ24_fnc_fail };
    if (isPlayer _o) exitWith { ["NOT_PLAYERS"] call AIZ24_fnc_fail };
    if (((crew _o) findIf { isPlayer _x }) >= 0) exitWith { ["PLAYERS_INSIDE"] call AIZ24_fnc_fail };
    if (!isNull (attachedTo _o)) then { detach _o };
    private _vb = boundingBoxReal _v; private _ob = boundingBoxReal _o;
    private _vMin = _vb select 0; private _vMax = _vb select 1; private _oMin = _ob select 0; private _oMax = _ob select 1;
    private _oLow = if (_orient == "upside_down") then { -(_oMax select 2) } else { _oMin select 2 };
    private _oHigh = if (_orient == "upside_down") then { -(_oMin select 2) } else { _oMax select 2 };
    private _oLen = (_oMax select 1) - (_oMin select 1);
    private _oWid = (_oMax select 0) - (_oMin select 0);
    if (_where == "") then {
        _where = switch (true) do {
            case (_v isKindOf "Air"): { "under" };
            case (_v isKindOf "Car" || {_v isKindOf "Truck_F"} || {_v isKindOf "Ship"}): { "bed" };
            default { "roof" };
        };
    };
    // the spot in the carrier's model space (x right, y forward)
    private _xy = switch (_where) do {
        case "bed": {
            // V026: the real bed (rays along the carrier), the object's footprint centred on it
            private _bed = if (isNil "AIZ26_fnc_bedY") then { [] } else { [_v, _oLen] call AIZ26_fnc_bedY };
            private _oc = (((_oMin select 1) + (_oMax select 1)) / 2);
            if (_bed isEqualTo []) then { [0, ((((_vMin select 1) * 0.55) + (_oLen / 2)) max ((_vMin select 1) + (_oLen / 2) + 0.3))] } else {
                [-(((_oMin select 0) + (_oMax select 0)) / 2), (_bed select 0) - _oc]
            };
        };
        case "back": { [0, (_vMin select 1) - (_oLen / 2) - 0.1] };
        case "front": { [0, (_vMax select 1) + (_oLen / 2) + 0.1] };
        case "side": { [(_vMax select 0) + (_oWid / 2) + 0.05, 0] };
        default { [0, 0] };
    };
    _xy = [(_xy select 0) + (_add select 0), (_xy select 1) + (_add select 1)];
    // the surface under that spot: a ray from above the carrier straight down onto ITS geometry (bed floor, roof...)
    private _z = 0; private _surf = "estimated";
    if (_where in ["bed", "roof", "offset", ""]) then {
        private _top = _v modelToWorldWorld [_xy select 0, _xy select 1, (_vMax select 2) + 2];
        private _bot = _v modelToWorldWorld [_xy select 0, _xy select 1, (_vMin select 2) - 0.5];
        private _hits = (lineIntersectsSurfaces [_top, _bot, _o, objNull, true, 6, "GEOM", "FIRE"]) select { (_x select 2) == _v || {(_x select 3) == _v} };
        if (_hits isNotEqualTo []) then {
            private _hm = _v worldToModel (ASLToAGL ((_hits select 0) select 0));
            _z = (_hm select 2) - _oLow + 0.02;
            _surf = "ray";
        } else {
            _z = (if (_where == "bed") then { (_vMax select 2) * 0.3 } else { _vMax select 2 }) - _oLow;
        };
    } else {
        _z = switch (_where) do {
            case "back"; case "front": { (_vMin select 2) + 0.4 - _oLow };
            case "side": { (_vMin select 2) + 0.5 - _oLow };
            case "under": { (_vMin select 2) - _oHigh - 2 };
            case "inside": { 0.2 };
            default { 0 };
        };
    };
    private _off = [_xy select 0, _xy select 1, _z + (_add select 2)];
    if (_where == "offset") then { _off = _add };
    [_o, _v, _off, _rot, _orient] call AIZ24_fnc_place;
    if (_where == "inside") then { _o hideObjectGlobal true };
    private _seat = createHashMap;
    if (_where in ["bed", "roof"] && {!isNil "AIZ26_fnc_seat"}) then {
        _seat = [[_o, if (_o isKindOf "AllVehicles") then {"V"} else {"T"}] call AIZ5_fnc_key] call AIZ26_fnc_seat;
        _off = (_o getVariable ["AIZ24_att", [_off]]) select 0;
    };
    private _okey = [_o, if (_o isKindOf "AllVehicles") then {"V"} else {"T"}] call AIZ5_fnc_key;
    private _vkey = [_v, if (_v isKindOf "AllVehicles") then {"V"} else {"T"}] call AIZ5_fnc_key;
    ["attached", createHashMapFromArray [["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["okey", _okey], ["vkey", _vkey], ["where", _where]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["okey", _okey], ["vkey", _vkey], ["where", _where], ["offset", _off apply { (round (_x * 100)) / 100 }], ["rotate", _rot],
        ["r", (round ((((_oMax vectorDiff _oMin) select 0) max ((_oMax vectorDiff _oMin) select 1) max ((_oMax vectorDiff _oMin) select 2)) * 50)) / 100],
        ["verified", (attachedTo _o) == _v], ["surface", _surf], ["gap", _seat getOrDefault ["gap", -1]], ["seated", _seat getOrDefault ["fixed", false]]]
};
// [object, carrier, offset, rotate, orient]: attach and orient, remembering the numbers for nudges
AIZ24_fnc_place = {
    params ["_o", "_v", "_off", ["_rot", 0], ["_orient", "normal"]];
    _o attachTo [_v, _off];
    private _d = [sin _rot, cos _rot, 0];
    private _up = switch (_orient) do { case "upside_down": { [0, 0, -1] }; case "sideways": { [cos _rot, -(sin _rot), 0] }; default { [0, 0, 1] } };
    if (_orient == "sideways") then { _d = [0, 0, 1] };
    [_o, [_d, _up]] remoteExec ["setVectorDirAndUp", _o];
    [_o, _v] remoteExec ["disableCollisionWith", _o];
    [_v, _o] remoteExec ["disableCollisionWith", _v];
    _o allowDamage false;                                  // V026: a carried gun/crate never blows up its carrier
    _o setVariable ["AIZ11_on", _v, true];
    _o setVariable ["AIZ24_att", [_off, _rot, _orient], true];
    _o setVariable ["AIZ23_att", ["placed", _orient], true];
};
// [object key, [right, forward, up] metres to move it, rotate deg more] -> {ok, offset}
AIZ24_fnc_nudge = {
    params ["_ok", ["_d", [0, 0, 0]], ["_rot", 0]];
    private _o = [_ok] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ24_fnc_fail };
    private _v = attachedTo _o;
    if (isNull _v) exitWith { ["NOT_ATTACHED"] call AIZ24_fnc_fail };
    (_o getVariable ["AIZ24_att", [[0, 0, 0], 0, "normal"]]) params ["_off", "_r0", "_orient"];
    private _new = _off vectorAdd _d;
    [_o, _v, _new, _r0 + _rot, _orient] call AIZ24_fnc_place;
    createHashMapFromArray [["ok", true], ["offset", _new apply { (round (_x * 100)) / 100 }], ["rotate", _r0 + _rot]]
};
// [object key] -> {ok, pos ASL (centre), r, carrierDir, side ASL (a point 6 m to the carrier's right, for a side view)}
AIZ24_fnc_attachView = {
    params ["_ok"];
    private _o = [_ok] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ24_fnc_fail };
    private _v = attachedTo _o;
    private _bb = boundingBoxReal _o;
    private _c = _o modelToWorldWorld (((_bb select 0) vectorAdd (_bb select 1)) vectorMultiply 0.5);
    private _r = ((((_bb select 1) vectorDiff (_bb select 0)) select 0) max (((_bb select 1) vectorDiff (_bb select 0)) select 1)) / 2;
    private _ref = if (isNull _v) then { _o } else { _v };
    private _side = _ref modelToWorldWorld [8, 2, 0];
    createHashMapFromArray [["ok", true], ["pos", _c apply { (round (_x * 100)) / 100 }], ["r", (round (_r * 100)) / 100 max 0.3],
        ["dir", round getDir _ref], ["side", _side apply { round _x }], ["attached", !isNull _v]]
};

// ------------------------------------------------------------------ OFF THE ROAD (scenes, nets, sets)
// [[x,y], footprint radius] -> {ok, pos, moved}: the nearest spot (within 80 m) whose footprint touches no road,
// is dry land and fairly flat. Same spot if it is already fine.
AIZ24_fnc_offRoad = {
    params ["_p", ["_r", 10]];
    private _good = {
        params ["_q"];
        !(surfaceIsWater _q) && {((_q nearRoads (_r + 4)) isEqualTo [])} && {!(isOnRoad _q)}
            && {((surfaceNormal _q) select 2) > 0.92}
            && {(nearestObjects [_q, ["House", "Building"], (_r * 0.8) max 4]) isEqualTo []}
    };
    private _p3 = [_p select 0, _p select 1, 0];
    if ([_p3] call _good) exitWith { createHashMapFromArray [["ok", true], ["pos", [_p3] call AIZ24_fnc_xy], ["moved", 0]] };
    private _best = [];
    { private _d = _x; { private _q = _p3 getPos [_d, _x]; if (_best isEqualTo [] && {[_q] call _good}) then { _best = _q } } forEach [0, 45, 90, 135, 180, 225, 270, 315] } forEach [12, 20, 30, 45, 60, 80];
    if (_best isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_SPOT"], ["pos", [_p3] call AIZ24_fnc_xy]] };
    createHashMapFromArray [["ok", true], ["pos", [_best] call AIZ24_fnc_xy], ["moved", round (_best distance2D _p3)]]
};

// ------------------------------------------------------------------ ONE TASK AT A TIME on the map
// [[x,y] of the current objective or [], radius] -> {ok, shown, hidden}: the mission's objective circles away from the
// current objective are hidden (one task at a time); [] hides them all
AIZ24_fnc_objMarkers = {
    params ["_c", ["_r", 350]];
    private _s = 0; private _h = 0;
    {
        if ((_x find "AIZ3_obj_") == 0) then {
            private _vis = (_c isNotEqualTo []) && {((getMarkerPos _x) distance2D [_c select 0, _c select 1, 0]) < _r};
            _x setMarkerAlpha (if (_vis) then {1} else {0});
            if (_vis) then { _s = _s + 1 } else { _h = _h + 1 };
        };
    } forEach allMapMarkers;
    createHashMapFromArray [["ok", true], ["shown", _s], ["hidden", _h]]
};

// ------------------------------------------------------------------ CLUTTER: camo nets
// [max nets kept near players, radius] -> {ok, nets, removed}: extra nets that no player can see are removed
AIZ24_nets = ["CamoNet_BLUFOR_F", "CamoNet_OPFOR_F", "CamoNet_INDP_F", "CamoNet_BLUFOR_open_F", "CamoNet_OPFOR_open_F", "CamoNet_INDP_open_F",
              "CamoNet_BLUFOR_big_F", "CamoNet_OPFOR_big_F", "CamoNet_INDP_big_F", "CamoNet_ghex_F", "CamoNet_ghex_open_F", "CamoNet_ghex_big_F"];
AIZ24_fnc_trimNets = {
    params [["_keep", 2], ["_rad", 3000]];
    private _all = [];
    { _all append (nearestObjects [_x, AIZ24_nets, _rad]) } forEach (allPlayers select { alive _x });
    _all = (_all arrayIntersect _all) select { !isNull _x && {!(_x getVariable ["AIZ24_keep", false])} };
    private _rm = 0;
    if ((count _all) > _keep) then {
        private _byDist = [_all, [], { private _o = _x; private _d = 1e9; { _d = _d min (_o distance2D _x) } forEach allPlayers; _d }, "DESCEND"] call BIS_fnc_sortBy;
        {
            if ((count _all) - _rm > _keep && {([getPosASL _x] call AIZ3_fnc_visibleCount) == 0}) then { deleteVehicle _x; _rm = _rm + 1 };
        } forEach _byDist;
    };
    createHashMapFromArray [["ok", true], ["nets", count _all], ["removed", _rm]]
};

// ------------------------------------------------------------------ SECRET PEOPLE (twists stay secret)
// hostage_situation normally makes the hostage obvious at once (task on the map, HQ radio). With AIZ24_secret set,
// the marking waits until AIZ24_fnc_reveal is called (the brain reveals him when the twist happens).
if (isNil "AIZ24_markOrig") then { AIZ24_markOrig = AIZ10_fnc_hostageMark };
AIZ24_secret = false;
AIZ10_fnc_hostageMark = {
    if (missionNamespace getVariable ["AIZ24_secret", false]) exitWith {
        (_this select 0) setVariable ["AIZ24_markArgs", _this, true];
        createHashMap
    };
    _this call AIZ24_markOrig
};
// [person key] -> {ok, task}
AIZ24_fnc_reveal = {
    params ["_k"];
    private _h = [_k] call AIZ11_fnc_objOf;
    if (isNull _h) exitWith { ["NO_PERSON"] call AIZ24_fnc_fail };
    private _a = _h getVariable ["AIZ24_markArgs", []];
    if (_a isEqualTo []) exitWith { createHashMapFromArray [["ok", true], ["task", _h getVariable ["AIZ10_task", ""]], ["note", "already public"]] };
    _h setVariable ["AIZ24_markArgs", [], true];
    private _m = _a call AIZ24_markOrig;
    createHashMapFromArray [["ok", true], ["task", _m getOrDefault ["task", ""]], ["description", _m getOrDefault ["description", ""]]]
};

// ------------------------------------------------------------------ HELICOPTERS STAY DOWN (V024 copy of AIZ5_fnc_transport)
AIZ5_fnc_transport = {   // V024 copy: the helicopter stays on the ground while people get in / out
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
                // V024: pinned at once and told to fly at 0 m, so it does not lift off in the second before the pin
                if (_landed && {_mode != "LAND"}) then { (driver _veh) disableAI "MOVE"; _veh flyInHeight 0; doStop _veh; _veh engineOn true; _veh setVelocity [0, 0, 0] };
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
            if (alive _veh && {_veh isKindOf "Air"} && {((getPosATL _veh) select 2) < 3}) then {
                // V024: never climb while people board or leave
                private _vv = velocity _veh; if ((_vv select 2) > 0) then { _veh setVelocity [0, 0, 0] };
                _veh flyInHeight 0;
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
            sleep 1; [_veh, _padA] call _keepDown; _pax = _pax select { alive _x };
            private _d = 1e9; { _d = _d min (_x distance2D _veh) } forEach _pax;
            if (_d < _best - 15) then { _best = _d; if (time - _t > _lim - 60) then { _lim = (_lim + 60) min 720 } };
            if (time - _tp > 60) then { _tp = time; ["waiting", format ["%1 m from the nearest passenger", round _d]] call _ev };
            !alive _veh || {({ vehicle _x == _veh } count _pax) == (count _pax) && {(count _pax) > 0}} || {time - _t > _lim}
        };
        if (_air) then { (driver _veh) enableAI "MOVE"; _veh flyInHeight 60 };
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
        waitUntil { sleep 1; [_veh, _padB] call _keepDown; !alive _veh || {({ vehicle _x == _veh } count _pax) == 0} || {time - _t > 120} };
        if (_air) then { (driver _veh) enableAI "MOVE"; _veh flyInHeight 60 };
        ["complete", "passengers delivered"] call _ev;
        sleep 5;
        ([_veh, _grp, _ret, "LAND", _air] call _goLand) params ["_padC"];
        { deleteVehicle _x } forEach [_padA, _padB, _padC];
        ["returned"] call _ev;
    };
    createHashMapFromArray [["ok", true], ["vehicle", _vk], ["name", [_veh] call AIZ5_fnc_dispName], ["task", _tid]]
};

diag_log "AIZ24 loaded: attach v2, off-road, one task, nets, secret people, heli stays down, clearSpot fix";
