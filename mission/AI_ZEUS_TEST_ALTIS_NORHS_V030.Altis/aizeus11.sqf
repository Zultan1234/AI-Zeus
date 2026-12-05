/*
    AI ZEUS V011 - mission additions (server). Loaded after V10.
      AIZ11_fnc_spot             : a fitting spot for an object/vehicle: front (of a player), road, helipad, airstrip,
                                   parking, open, previous - sized to the object
      AIZ11_fnc_moveTo           : put a vehicle/object/group at a position (remembers where it was before)
      AIZ11_fnc_bringVehicle     : the player's own / nearest vehicle of a kind (heli, car, truck, boat, any)
      AIZ11_fnc_buildComposition : build a preset composition from an item list sent by the agent (keep/remove/add)
      AIZ11_fnc_slotAnims        : a few units of a group near a composition play fitting animations (break out in combat)
      AIZ11_fnc_mapDraw / mapClear : agent map markers (prefix aiz11_) - never touches the players' own markers
      AIZ11_fnc_attachAny        : attach ANY object or vehicle to a vehicle: normal | upside_down | sideways; top | back | under
      AIZ11_fnc_detach           : take it off again and set it down next to the vehicle
      AIZ11_fnc_surrenderCheck   : the situation of an enemy's group when a player tells him to give up
    Every function returns a hashmap with "ok" and, on failure, a "code".
*/
if (!isServer) exitWith {};
if (!isNil "AIZ11_loaded") exitWith {};
AIZ11_loaded = true;

AIZ11_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ11_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

// radius an object needs on the ground (class name or object)
AIZ11_fnc_radius = {
    params ["_c"];
    private _r = if (_c isEqualType "") then { (sizeOf _c) / 2 } else {
        private _bb = boundingBoxReal _c;
        ((((_bb select 1) select 0) - ((_bb select 0) select 0)) max (((_bb select 1) select 1) - ((_bb select 0) select 1))) / 2
    };
    (_r max 2) min 25
};

AIZ11_fnc_objOf = {
    params ["_k"];
    private _o = [_k] call AIZ8_fnc_target;
    if (_o isEqualType grpNull) then { _o = if (isNull _o) then { objNull } else { vehicle leader _o } };
    _o
};

// ------------------------------------------------------------------ location knowledge
// [kind, [x,y] near, class or object key, playerName, maxDist] -> {ok, pos, dir, kind, what, dist}
AIZ11_fnc_spot = {
    params ["_kind", ["_near", []], ["_what", ""], ["_pName", ""], ["_max", 1500]];
    private _p = [_pName] call AIZ5_fnc_player;
    private _obj = objNull;
    private _cls = "C_Offroad_01_F";
    if (_what isNotEqualTo "") then {
        if (isClass (configFile >> "CfgVehicles" >> _what)) then { _cls = _what } else {
            _obj = [_what] call AIZ11_fnc_objOf;
            if (!isNull _obj) then { _cls = typeOf _obj };
        };
    };
    if (_near isEqualTo []) then { _near = if (!isNull _p) then { getPosATL _p } else { if (!isNull _obj) then { getPosATL _obj } else { [0, 0, 0] } } };
    _near = [_near select 0, _near select 1, 0];
    private _r = if (!isNull _obj) then { [_obj] call AIZ11_fnc_radius } else { [_cls] call AIZ11_fnc_radius };
    private _isAir = _cls isKindOf "Air";
    private _pos = []; private _dir = -1; private _what2 = "";
    switch (toLower _kind) do {
        case "front": {
            private _ref = if (!isNull _p) then { _p } else { objNull };
            private _d = if (isNull _ref) then { 0 } else { getDir _ref };
            private _c = _near getPos [(_r * 2 + 6) max 10, _d];
            private _s = _c findEmptyPosition [0, 25, _cls];
            if (_s isNotEqualTo []) then { _pos = _s; _dir = _d; _what2 = "in front of " + (if (isNull _ref) then {"the spot"} else {name _ref}) };
        };
        case "road": {
            private _rs = (_near nearRoads 250) select { ((getRoadInfo _x) select 0) in ["ROAD", "MAIN ROAD", "TRACK"] };
            _rs = _rs apply { [_x distance2D _near, _x] }; _rs sort true;
            {
                private _rd = _x select 1;
                private _con = roadsConnectedTo _rd;
                private _d = if (_con isNotEqualTo []) then { _rd getDir (_con select 0) } else { random 360 };
                private _side = (getPosATL _rd) getPos [((getRoadInfo _rd) select 1) / 2 + _r * 0.6, _d + 90];
                if (!(surfaceIsWater _side) && {(nearestObjects [_side, ["LandVehicle", "Air", "Building"], _r + 1]) isEqualTo []}) exitWith {
                    _pos = _side; _dir = _d; _what2 = "at the side of the road";
                };
            } forEach (_rs select [0, 12]);
        };
        case "helipad": {
            private _hs = (nearestObjects [_near, ["HeliH"], _max]) select {
                ((nearestObjects [_x, ["LandVehicle", "Air"], _r + 2]) select { alive _x }) isEqualTo []
            };
            if (_hs isNotEqualTo []) then { private _h = _hs select 0; _pos = getPosATL _h; _dir = getDir _h; _what2 = "on a helipad" };
        };
        case "airstrip": {
            private _cfg = configFile >> "CfgWorlds" >> worldName;
            private _ils = [getArray (_cfg >> "ilsPosition")];
            { _ils pushBack getArray (_x >> "ilsPosition") } forEach ("true" configClasses (_cfg >> "SecondaryAirports"));
            _ils = (_ils select { count _x >= 2 && {(_x select 0) > 0} }) apply { [_near distance2D [_x select 0, _x select 1, 0], _x] };
            _ils sort true;
            if (_ils isNotEqualTo []) then {
                private _a = (_ils select 0) select 1;
                private _s = [_a select 0, _a select 1, 0] findEmptyPosition [10, 150, _cls];
                if (_s isNotEqualTo []) then { _pos = _s; _what2 = "at the airfield" };
            };
        };
        case "parking": {
            private _rs = (_near nearRoads 200) apply { [_x distance2D _near, _x] }; _rs sort true;
            {
                private _b = nearestBuilding (_x select 1);
                if (!isNull _b && {(_b distance (_x select 1)) < 40}) exitWith {
                    private _s = (getPosATL (_x select 1)) findEmptyPosition [4, 30, _cls];
                    if (_s isNotEqualTo []) then { _pos = _s; _dir = (_x select 1) getDir _b; _what2 = "parked by a building" };
                };
            } forEach (_rs select [0, 10]);
        };
        case "open": {
            for "_i" from 0 to 24 do {
                private _c = _near getPos [30 + _i * 15, random 360];
                if (!(surfaceIsWater _c) && {(_c isFlatEmpty [_r + (if (_isAir) then {6} else {2}), -1, 0.25, _r + 2, 0, false]) isNotEqualTo []}
                    && {(nearestObjects [_c, ["House", "Building", "Wall"], _r + (if (_isAir) then {15} else {4})]) isEqualTo []}
                    && {(nearestTerrainObjects [_c, ["TREE", "SMALL TREE", "BUSH", "ROCK"], _r + (if (_isAir) then {10} else {2})]) isEqualTo []}) exitWith {
                    _pos = _c; _what2 = "on open flat ground";
                };
            };
        };
        case "previous": {
            if (!isNull _obj) then {
                private _pv = _obj getVariable ["AIZ11_prev", []];
                if (_pv isNotEqualTo []) then { _pos = _pv; _what2 = "where it was before" };
            };
        };
    };
    if (_pos isEqualTo []) exitWith { ["NO_SPOT", [["kind", _kind]]] call AIZ11_fnc_fail };
    if (surfaceIsWater _pos && {!(_cls isKindOf "Ship")}) exitWith { ["POSITION_IN_WATER"] call AIZ11_fnc_fail };
    private _rel = if (!isNull _p) then { round (_p distance2D _pos) } else { -1 };
    createHashMapFromArray [["ok", true], ["pos", [_pos] call AIZ11_fnc_xy], ["dir", round _dir], ["kind", _kind], ["what", _what2],
        ["dist", _rel], ["bearing", if (!isNull _p) then { round (_p getDir _pos) } else { -1 }]]
};

// [target key, [x,y], dir or -1] -> {ok, moved, pos}; remembers the old position (for "previous")
AIZ11_fnc_moveTo = {
    params ["_k", "_pos", ["_dir", -1]];
    private _o = [_k] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["TARGET_NOT_FOUND"] call AIZ11_fnc_fail };
    if ((crew _o) findIf { isPlayer _x } >= 0 && {!(_o isKindOf "CAManBase")}) exitWith { ["PLAYERS_INSIDE"] call AIZ11_fnc_fail };
    private _old = getPosATL _o;
    _o setVariable ["AIZ11_prev", [_old select 0, _old select 1, 0], true];
    private _p = [_pos select 0, _pos select 1, 0];
    [_o, [0, 0, 0]] remoteExec ["setVelocity", _o];
    if (_dir >= 0) then { [_o, _dir] remoteExec ["setDir", _o] };
    [_o, _p] remoteExec ["setPosATL", _o];
    [_o, surfaceNormal _p] remoteExec ["setVectorUp", _o];
    createHashMapFromArray [["ok", true], ["moved", [_o] call AIZ5_fnc_dispName], ["key", [_o, "V"] call AIZ5_fnc_key],
        ["pos", [_p] call AIZ11_fnc_xy], ["from", [_old] call AIZ11_fnc_xy]]
};

// [playerName, kind heli|car|truck|boat|plane|any, maxDist] -> {ok, key, name, dist, mine}
AIZ11_fnc_bringVehicle = {
    params ["_pName", ["_kind", "any"], ["_max", 4000]];
    private _p = [_pName] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ11_fnc_fail };
    private _types = switch (toLower _kind) do {
        case "heli": { ["Helicopter"] }; case "plane": { ["Plane"] }; case "boat": { ["Ship"] };
        case "truck": { ["Truck_F"] }; case "car": { ["Car"] }; default { ["LandVehicle", "Air", "Ship"] };
    };
    private _vs = (_p nearEntities [_types, _max]) select {
        alive _x && {canMove _x} && {(crew _x) findIf { alive _x } < 0} && {!(_x getVariable ["AIZ5_enemyOwned", false])}
        && {!((locked _x) in [2, 3])} && {isNull attachedTo _x}
    };
    // his last vehicle first ("bring my heli"), then the nearest
    private _last = _p getVariable ["AIZ11_lastVeh", objNull];
    private _pick = objNull;
    if (!isNull _last && {_last in _vs}) then { _pick = _last } else {
        _vs = _vs apply { [_p distance _x, _x] }; _vs sort true;
        if (_vs isNotEqualTo []) then { _pick = (_vs select 0) select 1 };
    };
    if (isNull _pick) exitWith { ["NO_VEHICLE", [["kind", _kind]]] call AIZ11_fnc_fail };
    createHashMapFromArray [["ok", true], ["key", [_pick, "V"] call AIZ5_fnc_key], ["name", [_pick] call AIZ5_fnc_dispName],
        ["class", typeOf _pick], ["dist", round (_p distance _pick)], ["mine", _pick == _last]]
};
// remember the last vehicle each player drove or flew
AIZ11_fnc_trackVehicles = {
    {
        if (vehicle _x != _x && {driver (vehicle _x) == _x || {(vehicle _x) isKindOf "Air"}}) then { _x setVariable ["AIZ11_lastVeh", vehicle _x] };
    } forEach allPlayers;
};
[] spawn { while { true } do { call AIZ11_fnc_trackVehicles; sleep 10 } };

// ------------------------------------------------------------------ decoration v3: preset compositions
// [preset name, items [[class, [dx,dy,dz], dir, mode], ...], anchor, sideName, force] -> same as AIZ9_fnc_composition
AIZ11_fnc_buildComposition = {
    params ["_name", "_items", "_anchor", ["_sideName", "west"], ["_force", false]];
    if (_items isEqualTo []) exitWith { ["NO_ITEMS"] call AIZ11_fnc_fail };
    AIZ9_templates set ["__v11", _items];
    private _sup = (toLower _name) in AIZ9_needsSupport;
    if (_sup) then { AIZ9_needsSupport pushBack "__v11" };
    private _r = ["__v11", _anchor, _sideName, _force] call AIZ9_fnc_composition;
    AIZ9_templates deleteAt "__v11";
    if (_sup) then { AIZ9_needsSupport = AIZ9_needsSupport - ["__v11"] };
    _r
};
AIZ9_needsSupport append ["guard_post", "hostage_guard"];

// [group key, composition key, [styles]] -> {ok, units}. Units close to the composition play the styles; they break
// out of it when they get into combat (BIS_fnc_ambientAnimCombat). Civilians get the plain ambient animation.
AIZ11_fnc_slotAnims = {
    params ["_gk", "_ck", ["_styles", ["guard"]]];
    private _g = [_gk] call AIZ10_fnc_grp;
    private _c = [_ck] call AIZ5_fnc_obj;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ11_fnc_fail };
    private _ref = if (isNull _c) then { leader _g } else { _c };
    private _us = ((units _g) select { alive _x && {!isPlayer _x} && {vehicle _x == _x} && {(_x distance _ref) < 60}
        && {!(_x getVariable ["AIZ11_anim", false])} && {behaviour _x != "COMBAT"} }) apply { [_x distance _ref, _x] };
    _us sort true;
    private _n = 0;
    {
        if (_forEachIndex >= count _us) exitWith {};
        private _u = (_us select _forEachIndex) select 1;
        private _sets = AIZ9_anims getOrDefault [toLower _x, AIZ9_anims get "idle"];
        _u setVariable ["AIZ11_anim", true];
        if ((side group _u) == civilian) then { [_u, selectRandom _sets, "ASIS"] call BIS_fnc_ambientAnim }
        else { [_u, selectRandom _sets, "ASIS", {false}, "COMBAT"] call BIS_fnc_ambientAnimCombat };
        _n = _n + 1;
    } forEach (_styles select [0, 3]);
    createHashMapFromArray [["ok", true], ["units", _n]]
};

// ------------------------------------------------------------------ map drawing (agent markers only)
// [[name, shape, type, color, [x,y], [a,b], text, alpha, brush, dir], ...] -> {ok, drawn}
AIZ11_fnc_mapDraw = {
    params ["_list"];
    private _n = 0;
    {
        _x params ["_nm", ["_shape", "ICON"], ["_type", "mil_dot"], ["_color", "ColorBlack"], "_pos", ["_size", [1, 1]], ["_text", ""],
            ["_alpha", 1], ["_brush", "Solid"], ["_dir", 0]];
        if ((_nm find "aiz11_") == 0) then {
            deleteMarker _nm;
            private _m = createMarker [_nm, [_pos select 0, _pos select 1]];
            _m setMarkerShape _shape;
            if (_shape == "ICON") then { _m setMarkerType _type } else { _m setMarkerBrush _brush; _m setMarkerSize _size; _m setMarkerDir _dir };
            _m setMarkerColor _color;
            _m setMarkerText _text;
            _m setMarkerAlpha _alpha;
            _n = _n + 1;
        };
    } forEach _list;
    createHashMapFromArray [["ok", true], ["drawn", _n]]
};
// [prefix] -> {ok, removed}. Only agent markers (prefix must start with aiz11_)
AIZ11_fnc_mapClear = {
    params [["_prefix", "aiz11_"]];
    if ((_prefix find "aiz11_") != 0) exitWith { ["NOT_AGENT_MARKERS"] call AIZ11_fnc_fail };
    private _ms = allMapMarkers select { (_x find _prefix) == 0 };
    { deleteMarker _x } forEach _ms;
    createHashMapFromArray [["ok", true], ["removed", count _ms]]
};

// [[names]] -> {ok, removed}: exact agent markers
AIZ11_fnc_mapDelete = {
    params ["_names"];
    private _ms = _names select { (_x find "aiz11_") == 0 && {_x in allMapMarkers} };
    { deleteMarker _x } forEach _ms;
    createHashMapFromArray [["ok", true], ["removed", count _ms]]
};

// ------------------------------------------------------------------ attach anything
// [object key, carrier key, orient normal|upside_down|sideways, where top|back|under] -> {ok, object, vehicle, mass}
AIZ11_fnc_attachAny = {
    params ["_ok", "_ck", ["_orient", "normal"], ["_where", ""]];
    private _o = [_ok] call AIZ11_fnc_objOf;
    private _v = [_ck] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ11_fnc_fail };
    if (isNull _v) exitWith { ["NO_VEHICLE"] call AIZ11_fnc_fail };
    if (_o == _v) exitWith { ["SAME_OBJECT"] call AIZ11_fnc_fail };
    if ((crew _o) findIf { isPlayer _x } >= 0) exitWith { ["PLAYERS_INSIDE"] call AIZ11_fnc_fail };
    if (!isNull (attachedTo _o)) then { detach _o };
    private _vb = boundingBoxReal _v; private _ob = boundingBoxReal _o;
    private _vMin = _vb select 0; private _vMax = _vb select 1; private _oMin = _ob select 0; private _oMax = _ob select 1;
    if (_where == "") then {
        _where = if (_v isKindOf "Air") then {"under"} else { if ((getMass _o) > 300 || {_o isKindOf "AllVehicles"}) then {"top"} else {"back"} };
    };
    // height of the object's lowest point after rotating it
    private _oLow = switch (_orient) do {
        case "upside_down": { -(_oMax select 2) };
        case "sideways": { (_oMin select 0) };
        default { _oMin select 2 };
    };
    private _oHigh = switch (_orient) do {
        case "upside_down": { -(_oMin select 2) };
        case "sideways": { (_oMax select 0) };
        default { _oMax select 2 };
    };
    private _off = switch (_where) do {
        case "under": { [0, 0, (_vMin select 2) - _oHigh - 2] };
        case "back": { [0, (_vMin select 1) + 0.4, 0.3] };
        default {
            // on the load bed / roof: rear half for trucks, centre otherwise
            private _y = if (_v isKindOf "Truck_F") then { ((_vMin select 1) * 0.45) } else { 0 };
            [0, _y, ((_vMax select 2) * 0.55) - _oLow]
        };
    };
    _o attachTo [_v, _off];
    private _vdu = switch (_orient) do {
        case "upside_down": { [[0, 1, 0], [0, 0, -1]] };
        case "sideways": { [[0, 1, 0], [1, 0, 0]] };
        default { [[0, 1, 0], [0, 0, 1]] };
    };
    [_o, _vdu] remoteExec ["setVectorDirAndUp", _o];          // local-argument command: run where the object is local
    _o setVariable ["AIZ11_on", _v, true];
    [_o, _v] remoteExec ["disableCollisionWith", _o];
    ["attached", createHashMapFromArray [["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName], ["orient", _orient]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName],
        ["mass", round (getMass _o)], ["orient", _orient], ["where", _where]]
};

// [object key or "player:<name>" (= whatever is attached to his vehicle / nearest)] -> {ok, object}
AIZ11_fnc_detach = {
    params ["_k"];
    private _o = [_k] call AIZ11_fnc_objOf;
    if (!isNull _o && {isNull (attachedTo _o)}) then {
        // a player or his vehicle: take the nearest thing attached to the vehicle next to him
        private _v = if (_o isKindOf "CAManBase") then { vehicle _o } else { _o };
        private _near = if (_v == _o && {_o isKindOf "CAManBase"}) then {
            ((_o nearEntities [["LandVehicle", "Air", "Ship"], 20]) apply { attachedObjects _x }) } else { [attachedObjects _v] };
        private _all = []; { _all append _x } forEach _near;
        _all = _all select { !isNull _x && {!(_x isKindOf "CAManBase")} };
        _o = if (_all isEqualTo []) then { objNull } else { _all select 0 };
    };
    if (isNull _o || {isNull (attachedTo _o)}) exitWith { ["NOTHING_ATTACHED"] call AIZ11_fnc_fail };
    private _v = attachedTo _o;
    detach _o;
    private _s = (_v getPos [([_v] call AIZ11_fnc_radius) + ([_o] call AIZ11_fnc_radius) + 1, (getDir _v) + 180]) findEmptyPosition [0, 15, typeOf _o];
    if (_s isEqualTo []) then { _s = _v getPos [8, (getDir _v) + 180] };
    [_o, [_s select 0, _s select 1, 0.3]] remoteExec ["setPosATL", _o];
    [_o, surfaceNormal _s] remoteExec ["setVectorUp", _o];
    _o setVariable ["AIZ11_on", objNull, true];
    createHashMapFromArray [["ok", true], ["object", [_o] call AIZ5_fnc_dispName], ["vehicle", [_v] call AIZ5_fnc_dispName]]
};

// ------------------------------------------------------------------ surrender by talking
// [npc key, playerName] -> {ok, group, alive, size, players, contact, closest, surrendered}
AIZ11_fnc_surrenderCheck = {
    params ["_k", "_pName"];
    private _u = [_k, _pName] call AIZ5_fnc_npcResolve;
    if (isNull _u || {!alive _u}) exitWith { ["NO_NPC"] call AIZ11_fnc_fail };
    private _g = group _u;
    private _p = [_pName] call AIZ5_fnc_player;
    private _alive = (units _g) select { alive _x };
    private _size = _g getVariable ["AIZ10_size", -1];
    if (_size < count _alive) then { _size = count _alive; _g setVariable ["AIZ10_size", _size] };
    private _pls = allPlayers select { alive _x && {(_x distance _u) < 150} };
    private _contact = (!isNull _p) && {(_alive findIf { (_x knowsAbout _p) > 1.5 }) >= 0} && {behaviour (leader _g) == "COMBAT"};
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["alive", count _alive], ["size", _size],
        ["players", count _pls], ["contact", _contact], ["closest", if (isNull _p) then {999} else { round (_p distance _u) }],
        ["surrendered", _u getVariable ["AIZ10_surrendered", false]], ["captive", captive _u]]
};

diag_log "AIZ11: loaded (spots, decoration v3, map drawing, attach anything, surrender check)";
