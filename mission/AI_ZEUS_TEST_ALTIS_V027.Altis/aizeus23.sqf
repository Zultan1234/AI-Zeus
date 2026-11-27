// V023 mission helpers. Loaded last (aizeus23_init.sqf). Nothing here runs unless the agent calls it, except the
// passive-group reaction, which wraps V014's AIZ14_fnc_passive.

AIZ23_fnc_fail = { params ["_code"]; createHashMapFromArray [["ok", false], ["code", _code]] };
AIZ23_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

// ------------------------------------------------------------------ ATTACH (by key, with a ledger on both objects)
// [object key, carrier key, where bed|roof|back|front|side|under|inside, orient normal|upside_down|sideways]
//   -> {ok, object, vehicle, okey, vkey, where, offset, verified}
AIZ23_fnc_attach = {
    params ["_ok", "_ck", ["_where", ""], ["_orient", "normal"]];
    private _o = [_ok] call AIZ11_fnc_objOf;
    private _v = [_ck] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ23_fnc_fail };
    if (isNull _v) exitWith { ["NO_VEHICLE"] call AIZ23_fnc_fail };
    if (_o == _v) exitWith { ["SAME_OBJECT"] call AIZ23_fnc_fail };
    if (isPlayer _o) exitWith { ["NOT_PLAYERS"] call AIZ23_fnc_fail };
    if (((crew _o) findIf { isPlayer _x }) >= 0) exitWith { ["PLAYERS_INSIDE"] call AIZ23_fnc_fail };
    if (!isNull (attachedTo _o)) then { detach _o };
    private _vb = boundingBoxReal _v; private _ob = boundingBoxReal _o;
    private _vMin = _vb select 0; private _vMax = _vb select 1; private _oMin = _ob select 0; private _oMax = _ob select 1;
    private _oLow = switch (_orient) do { case "upside_down": { -(_oMax select 2) }; case "sideways": { _oMin select 0 }; default { _oMin select 2 } };
    private _oHigh = switch (_orient) do { case "upside_down": { -(_oMin select 2) }; case "sideways": { _oMax select 0 }; default { _oMax select 2 } };
    private _oLen = (_oMax select 1) - (_oMin select 1);
    private _oWid = (_oMax select 0) - (_oMin select 0);
    if (_where == "") then {
        _where = switch (true) do {
            case (_v isKindOf "Air"): { "under" };
            case (_v isKindOf "Car" || {_v isKindOf "Truck_F"} || {_v isKindOf "Ship"}): { "bed" };
            default { "roof" };
        };
    };
    private _off = switch (_where) do {
        // load bed of a pickup / truck: rear part of the vehicle, a little above the bed floor (about 45 % of the height)
        case "bed": { [0, ((((_vMin select 1) * 0.55) + (_oLen / 2)) max ((_vMin select 1) + (_oLen / 2) + 0.3)), ((_vMax select 2) * 0.42) - _oLow] };
        case "roof": { [0, 0, (_vMax select 2) - _oLow] };
        case "back": { [0, (_vMin select 1) - (_oLen / 2) - 0.1, (_vMin select 2) + 0.4 - _oLow] };
        case "front": { [0, (_vMax select 1) + (_oLen / 2) + 0.1, (_vMin select 2) + 0.4 - _oLow] };
        case "side": { [(_vMax select 0) + (_oWid / 2) + 0.05, 0, (_vMin select 2) + 0.5 - _oLow] };
        case "under": { [0, 0, (_vMin select 2) - _oHigh - 2] };
        case "inside": { [0, 0, 0.2] };
        default { [0, 0, (_vMax select 2) - _oLow] };
    };
    _o attachTo [_v, _off];
    private _vdu = switch (_orient) do {
        case "upside_down": { [[0, 1, 0], [0, 0, -1]] };
        case "sideways": { [[0, 1, 0], [1, 0, 0]] };
        default { [[0, 1, 0], [0, 0, 1]] };
    };
    [_o, _vdu] remoteExec ["setVectorDirAndUp", _o];
    [_o, _v] remoteExec ["disableCollisionWith", _o];
    if (_where == "inside") then { _o hideObjectGlobal true };
    _o setVariable ["AIZ11_on", _v, true];
    _o setVariable ["AIZ23_att", [_where, _orient], true];
    private _okey = [_o, if (_o isKindOf "AllVehicles") then {"V"} else {"T"}] call AIZ5_fnc_key;
    private _vkey = [_v, if (_v isKindOf "AllVehicles") then {"V"} else {"T"}] call AIZ5_fnc_key;
    ["attached", createHashMapFromArray [["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["okey", _okey], ["vkey", _vkey], ["where", _where]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["okey", _okey], ["vkey", _vkey], ["where", _where], ["orient", _orient], ["offset", _off apply { (round (_x * 100)) / 100 }],
        ["verified", (attachedTo _o) == _v]]
};

// [object key] -> {ok, object, vehicle, okey, vkey}
AIZ23_fnc_detach = {
    params ["_k"];
    private _o = [_k] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ23_fnc_fail };
    private _v = attachedTo _o;
    if (isNull _v) exitWith { ["NOTHING_ATTACHED"] call AIZ23_fnc_fail };
    detach _o;
    _o hideObjectGlobal false;
    private _s = (_v getPos [(sizeOf typeOf _v) / 2 + 1.5, (getDir _v) + 180]) findEmptyPosition [0, 15, typeOf _o];
    if (_s isEqualTo []) then { _s = _v getPos [8, (getDir _v) + 180] };
    [_o, [_s select 0, _s select 1, 0.3]] remoteExec ["setPosATL", _o];
    [_o, surfaceNormal _s] remoteExec ["setVectorUp", _o];
    _o setVariable ["AIZ11_on", objNull, true];
    _o setVariable ["AIZ23_att", nil, true];
    createHashMapFromArray [["ok", true], ["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["okey", [_o, "T"] call AIZ5_fnc_key], ["vkey", [_v, "V"] call AIZ5_fnc_key]]
};

// [[keys...] or [] = everything attached near players (800 m)] -> {ok, items: [[okey, oname, vkey, vname, where]]}
// The truth about what is attached to what, read from the game.
AIZ23_fnc_attachments = {
    params [["_keys", []]];
    private _objs = [];
    if (_keys isEqualTo []) then {
        {
            private _p = _x;
            { _objs append (attachedObjects _x) } forEach ((_p nearEntities [["LandVehicle", "Air", "Ship"], 800]) + (nearestObjects [_p, ["ReammoBox_F", "ThingX"], 800]));
        } forEach (allPlayers select { alive _x });
    } else {
        { private _o = [_x] call AIZ11_fnc_objOf; if (!isNull _o) then { _objs pushBack _o } } forEach _keys;
    };
    _objs = _objs arrayIntersect _objs;
    private _out = [];
    {
        private _v = attachedTo _x;
        _out pushBack [[_x, "T"] call AIZ5_fnc_key, [_x] call AIZ5_fnc_dispName,
            if (isNull _v) then { "" } else { [_v, "V"] call AIZ5_fnc_key },
            if (isNull _v) then { "" } else { [_v] call AIZ5_fnc_dispName },
            (_x getVariable ["AIZ23_att", [""]]) select 0];
    } forEach (_objs select { !isNull _x && {!(_x isKindOf "CAManBase")} });
    createHashMapFromArray [["ok", true], ["items", _out]]
};

// ------------------------------------------------------------------ PASSIVE GROUPS REACT
// V022 playtest: a passive (hold-fire) guard watched his friend die and did nothing. Now a passive group turns
// hostile the moment one of them is hit or killed, or someone not on their side fires near them, and it is told who.
AIZ23_fnc_breakPassive = {
    params ["_u", "_by"];
    private _g = group _u;
    if (isNull _g || {!(_g getVariable ["AIZ14_passive", false])}) exitWith {};
    private _gk = _g getVariable ["AIZ23_gk", ""];
    if (_gk isEqualTo "") then { _gk = [leader _g, "P"] call AIZ5_fnc_key };
    { private _m = _x; { _m enableAI _x } forEach ["AUTOTARGET", "TARGET", "AUTOCOMBAT", "FSM"]; _m setCaptive false } forEach units _g;
    _g setVariable ["AIZ14_passive", false];
    _g setCombatMode "RED"; _g setBehaviour "COMBAT";
    if (!isNull _by) then { { _x reveal [_by, 4]; _x doTarget _by } forEach (units _g select { alive _x }) };
    ["passive_broken", createHashMapFromArray [["group", _gk], ["by", if (isNull _by) then {""} else { name _by }],
        ["pos", [getPosATL _u] call AIZ23_fnc_xy]]] call AIZ5_fnc_event;
};
AIZ23_fnc_armPassive = {
    params ["_g"];
    {
        if !(_x getVariable ["AIZ23_armed", false]) then {
            _x setVariable ["AIZ23_armed", true];
            _x addEventHandler ["Hit", { params ["_u", "_src", "_dmg", "_ins"]; [_u, if (isNull _ins) then {_src} else {_ins}] call AIZ23_fnc_breakPassive }];
            _x addEventHandler ["Killed", { params ["_u", "_k", "_ins"]; [_u, if (isNull _ins) then {_k} else {_ins}] call AIZ23_fnc_breakPassive }];
            _x addEventHandler ["FiredNear", { params ["_u", "_firer"];
                if (!isNull _firer && {(side group _firer) != (side group _u)} && {(_u distance _firer) < 60}) then { [_u, _firer] call AIZ23_fnc_breakPassive } }];
        };
    } forEach units _g;
};
if (isNil "AIZ23_passiveOrig") then { AIZ23_passiveOrig = AIZ14_fnc_passive };
AIZ14_fnc_passive = {
    params ["_gk", ["_mode", "passive"]];
    private _r = _this call AIZ23_passiveOrig;
    if (_mode != "hostile" && {_r getOrDefault ["ok", false]}) then {
        private _g = [_gk] call AIZ10_fnc_grp;
        if (!isNull _g) then { _g setVariable ["AIZ23_gk", _gk]; [_g] call AIZ23_fnc_armPassive };
    };
    _r
};

// ------------------------------------------------------------------ MAP FEATURES (what a place really has)
// [] -> {ok, places: [[name, type, [x,y], {kind: [count, [x,y] centre, water_m]}]]}
// One survey per named place (600 m): piers and quays (docks), industry, fuel, military, airfield, church, hospital,
// castle, market, stadium, lighthouse, power plant, quarry/mine. "water_m" = distance from the kind's centre to the sea.
AIZ23_kinds = [
    ["docks", ["pier", "quay", "nav_pier", "breakwater", "dock", "canal_wall", "crane", "containerline", "cargo20", "cargo40"]],
    ["industry", ["factory", "warehouse", "shed_ind", "dp_", "indpipe", "tank_rust", "industrial", "workshop", "garage_v"]],
    ["fuel", ["fuelstation", "fuel_tank", "dp_bigtank", "tank_rust", "fs_roof", "fs_feed"]],
    ["military", ["mil_", "cargo_hq", "cargo_tower", "cargo_patrol", "cargo_house", "barracks", "bunker", "razorwire"]],
    ["airfield", ["airport", "hangar", "controltower", "tbox", "runway", "helipad"]],
    ["church", ["church", "chapel"]],
    ["hospital", ["hospital", "medevac"]],
    ["castle", ["castle"]],
    ["market", ["market", "kiosk", "stall", "shop"]],
    ["stadium", ["stadium", "football"]],
    ["lighthouse", ["lighthouse"]],
    ["power", ["powerstation", "dp_transformer", "solarpanel", "wind"]],
    ["quarry", ["quarry", "mine_", "conveyor", "stone_shed"]]
];
AIZ23_fnc_waterDist = {
    params ["_c"];
    private _best = 9999;
    { private _d = _x; { private _p = _c getPos [_d, _x]; if (surfaceIsWater _p) exitWith { _best = _best min _d } } forEach [0, 45, 90, 135, 180, 225, 270, 315] } forEach [25, 60, 120, 250, 500];
    _best
};
AIZ23_fnc_mapFeatures = {
    private _locs = nearestLocations [[worldSize / 2, worldSize / 2, 0], ["NameCityCapital", "NameCity", "NameVillage", "NameLocal", "Airport", "NameMarine"], worldSize];
    private _out = [];
    {
        private _l = _x;
        private _c = locationPosition _l;
        private _objs = nearestTerrainObjects [_c, ["HOUSE", "BUILDING", "QUAY", "FUELSTATION", "LIGHTHOUSE", "CHURCH", "CHAPEL", "HOSPITAL", "TRANSMITTER", "POWERSOLAR", "POWERWIND", "FENCE", "WALL", "HIDE"], 600, false, true];
        private _found = createHashMap;
        {
            private _o = _x;
            private _t = toLower (typeOf _o);
            if (_t isEqualTo "") then { _t = toLower ((getModelInfo _o) select 0) };
            {
                _x params ["_kind", "_words"];
                if ((_words findIf { (_t find _x) >= 0 }) >= 0) then {
                    private _cur = _found getOrDefault [_kind, [0, [0, 0]]];
                    private _p = getPosATL _o;
                    _found set [_kind, [(_cur select 0) + 1, [((_cur select 1) select 0) + (_p select 0), ((_cur select 1) select 1) + (_p select 1)]]];
                };
            } forEach AIZ23_kinds;
        } forEach _objs;
        private _h = createHashMap;
        {
            private _n = _y select 0;
            private _sum = _y select 1;
            private _cen = [(_sum select 0) / _n, (_sum select 1) / _n, 0];
            if (_x != "docks" || {_n >= 3}) then { _h set [_x, [_n, [_cen] call AIZ23_fnc_xy, [_cen] call AIZ23_fnc_waterDist]] };
        } forEach _found;
        if ((text _l) isNotEqualTo "") then { _out pushBack [text _l, type _l, [_c] call AIZ23_fnc_xy, _h] };
    } forEach _locs;
    createHashMapFromArray [["ok", true], ["world", worldName], ["places", _out]]
};

// [[x,y]] -> {ok, seen}: how many players could see that spot now
AIZ23_fnc_seen = { params ["_p"]; createHashMapFromArray [["ok", true], ["seen", [_p] call AIZ3_fnc_visibleCount]] };

// ------------------------------------------------------------------ INTEL INSIDE A VEHICLE
// V022 playtest: "the documents in the car did not work" - intel was dropped 15 m away on the ground. Now the vehicle
// itself carries it: a hold action "Search the <vehicle>" (works from the doors, 6 m), then the usual intel event.
// [vehicle key, title, text, [reveal x,y] or [], where words e.g. "taped under the dash"] -> {ok, key, vkey, pos}
AIZ23_fnc_vehicleIntel = {
    params ["_vk", ["_title", "documents"], ["_text", ""], ["_reveal", []], ["_where", "in the cab"]];
    private _v = [_vk] call AIZ11_fnc_objOf;
    if (isNull _v) exitWith { ["NO_VEHICLE"] call AIZ23_fnc_fail };
    _v setVariable ["AIZ23_intel", [_title, _text, _reveal], true];
    _v setVariable ["AIZ23_intelDone", false, true];
    private _label = format ["Search the %1 (%2)", [_v] call AIZ5_fnc_dispName, _where];
    [_v, _label, "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_search_ca.paa", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_search_ca.paa",
        "alive _target && {!(_target getVariable ['AIZ23_intelDone', false])} && {_this distance _target < 6}",
        "alive _target && {_caller distance _target < 6}",
        {}, {},
        { params ["_target", "_caller"]; [_target, _caller] remoteExec ["AIZ23_fnc_vehicleIntelDone", 2] },
        {}, [], 4, 10, true, false] remoteExec ["BIS_fnc_holdActionAdd", 0, _v];
    createHashMapFromArray [["ok", true], ["key", [_v, "V"] call AIZ5_fnc_key], ["vkey", [_v, "V"] call AIZ5_fnc_key],
        ["pos", [getPosATL _v] call AIZ23_fnc_xy], ["vehicle", [_v] call AIZ5_fnc_dispName]]
};
AIZ23_fnc_vehicleIntelDone = {
    params ["_v", "_caller"];
    if (isNull _v || {_v getVariable ["AIZ23_intelDone", false]}) exitWith {};
    _v setVariable ["AIZ23_intelDone", true, true];
    (_v getVariable ["AIZ23_intel", ["documents", "", []]]) params ["_title", "_text", "_rp"];
    private _who = if (isNull _caller) then {""} else { name _caller };
    if (_rp isNotEqualTo []) then {
        AIZ9_seq = AIZ9_seq + 1;
        private _m = createMarker [format ["AIZ9_intel_%1", AIZ9_seq], [_rp select 0, _rp select 1]];
        _m setMarkerType "hd_unknown"; _m setMarkerColor "ColorRed"; _m setMarkerText (_title select [0, 40]);
    };
    [format ["INTEL (%1): %2", _who, _text]] remoteExec ["hint", 0];
    ["intel_found", createHashMapFromArray [["key", _v getVariable ["AIZ5_key", ""]], ["title", _title], ["text", _text],
        ["by", _who], ["revealPos", _rp], ["in_vehicle", true]]] call AIZ5_fnc_event;
};

diag_log "AIZ23 loaded: attach by key, attachments, passive groups react, map features";
