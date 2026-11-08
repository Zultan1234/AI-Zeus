// AI ZEUS V018 - helpers for the operation controller (queries only; nothing here changes the world).
//   call AIZ18_fnc_keySeq                         -> number: the mission's key counter (AIZ5_keySeq)
//   [seq, pos, radius] call AIZ18_fnc_keysSince   -> {ok, keys}: keys made after seq near pos (reconcile after a timeout)
//   [pos, radius] call AIZ18_fnc_landmarks        -> {ok, found: [[kind, [x,y], class, radius, id]]}  (church, mosque, school...)
//   [names] call AIZ18_fnc_markers                -> {ok, markers: [[name, [x,y]]]} - which of them really exist
//   [keys] call AIZ18_fnc_entities                -> {ok, items: [{key, exists, alive, name, pos, side, captive, type, group}]}
//   call AIZ18_fnc_roster                         -> {ok, players: [{uid, name, side, group, role, vehicle, seat, alive,
//                                                     pilot_slot, medic, engineer, explosives}]}

AIZ18_fnc_keySeq = { if (isNil "AIZ5_keySeq") then { 0 } else { AIZ5_keySeq } };

AIZ18_fnc_keysSince = {
    params ["_seq", "_pos", ["_r", 250]];
    private _out = [];
    if (isNil "AIZ5_byKey") exitWith { createHashMapFromArray [["ok", true], ["keys", []]] };
    {
        private _k = _x;
        private _n = parseNumber (_k select [1]);
        if (_n > _seq) then {
            private _o = _y;
            if (_o isEqualType grpNull) then { _o = if (isNull _o) then { objNull } else { leader _o } };
            if (!isNull _o && {(_o distance2D _pos) < _r}) then { _out pushBack _k };
        };
    } forEach AIZ5_byKey;
    createHashMapFromArray [["ok", true], ["keys", _out]]
};

AIZ18_fnc_landmarks = {
    params ["_pos", ["_r", 1500]];
    private _out = [];
    private _seen = [];
    private _add = {
        params ["_o", "_kind"];
        if !(_o in _seen) then {
            _seen pushBack _o;
            private _p = getPosATL _o;
            _out pushBack [_kind, [round (_p select 0), round (_p select 1)], typeOf _o, round ((boundingBoxReal _o) select 2),
                format ["L%1_%2", round (_p select 0), round (_p select 1)]];
        };
    };
    {
        _x params ["_type", "_kind"];
        { [_x, _kind] call _add } forEach (nearestTerrainObjects [_pos, [_type], _r, false, true]);
    } forEach [["CHURCH", "church"], ["CHAPEL", "chapel"], ["FUEL STATION", "fuel"], ["HOSPITAL", "hospital"], ["LIGHTHOUSE", "lighthouse"],
               ["TRANSMITTER", "transmitter"], ["WATERTOWER", "watertower"], ["BUNKER", "bunker"], ["FORTRESS", "castle"], ["RUIN", "ruin"]];
    private _kw = [["church", "church"], ["chapel", "chapel"], ["mosque", "mosque"], ["school", "school"], ["hospital", "hospital"],
                   ["factory", "factory"], ["warehouse", "warehouse"], ["barn", "barn"], ["hangar", "hangar"], ["castle", "castle"],
                   ["stadium", "stadium"], ["fuelstation", "fuel"], ["lighthouse", "lighthouse"], ["watertower", "watertower"],
                   ["ttowerbig", "transmitter"]];
    {
        private _o = _x;
        private _c = toLower (typeOf _o);
        private _i = _kw findIf { (_c find (_x select 0)) >= 0 };
        if (_i >= 0) then { [_o, (_kw select _i) select 1] call _add };
    } forEach (nearestTerrainObjects [_pos, ["BUILDING", "HOUSE", "CHURCH", "CHAPEL"], _r, false, true]);
    createHashMapFromArray [["ok", true], ["found", _out]]
};

AIZ18_fnc_markers = {
    params ["_names"];
    private _out = [];
    { if (_x in allMapMarkers) then { private _p = getMarkerPos _x; _out pushBack [_x, [round (_p select 0), round (_p select 1)]] } } forEach _names;
    createHashMapFromArray [["ok", true], ["markers", _out]]
};

AIZ18_fnc_entities = {
    params ["_keys"];
    private _out = [];
    {
        private _k = _x;
        private _o = [_k] call AIZ5_fnc_obj;
        private _isG = _o isEqualType grpNull;
        private _u = if (_isG) then { if (isNull _o) then { objNull } else { leader _o } } else { _o };
        if (isNull _u) then {
            _out pushBack createHashMapFromArray [["key", _k], ["exists", false], ["alive", false]];
        } else {
            private _p = getPosATL _u;
            _out pushBack createHashMapFromArray [["key", _k], ["exists", true],
                ["alive", if (_isG) then { ({ alive _x } count (units _o)) > 0 } else { alive _u }],
                ["name", _u getVariable ["AIZ5_name", if (_u isKindOf "CAManBase") then { name _u } else { typeOf _u }]],
                ["pos", [round (_p select 0), round (_p select 1)]], ["side", str (side group _u)], ["captive", captive _u],
                ["type", typeOf _u], ["group", _isG]];
        };
    } forEach _keys;
    createHashMapFromArray [["ok", true], ["items", _out]]
};

AIZ18_fnc_roster = {
    private _out = [];
    {
        private _p = _x;
        private _cfg = configOf _p;
        private _v = vehicle _p;
        _out pushBack createHashMapFromArray [["uid", getPlayerUID _p], ["name", name _p], ["side", str (side group _p)],
            ["group", groupId (group _p)], ["role", roleDescription _p],
            ["vehicle", if (_v == _p) then { "" } else { getText (configOf _v >> "displayName") }],
            ["seat", if (_v == _p) then { "" } else { str (assignedVehicleRole _p) }], ["alive", alive _p],
            ["pilot_slot", ((toLower (typeOf _p)) find "pilot") >= 0 || {((toLower (roleDescription _p)) find "pilot") >= 0}],
            ["medic", getNumber (_cfg >> "attendant") == 1], ["engineer", getNumber (_cfg >> "engineer") == 1],
            ["explosives", getNumber (_cfg >> "canDeactivateMines") == 1]];
    } forEach (allPlayers select { !(_x isKindOf "HeadlessClient_F") });
    createHashMapFromArray [["ok", true], ["players", _out]]
};

diag_log "AIZ5_DIAG V018 controller helpers ready";
