/*
    AI Zeus V025 helpers (loaded last, after aizeus24.sqf).
      AIZ25_fnc_bigBuilding  : the enterable building with the most rooms near a spot (for close-quarters stages)
      AIZ25_fnc_cqbFill      : a defended building to clear room by room - men spread over every floor, most of them
                               holding a room or a window, two moving between rooms until the players are close
      AIZ25_fnc_bomber       : a civilian with a heavy vest near the road ahead; runs at the nearest player when close
      AIZ25_fnc_mapJanitor   : keeps the map clean - old intel/hold/enemy/drawing markers are hidden, at most N visible
      AIZ25_fnc_giveKit      : put the loadout of a unit class on a player (or fill a box with exactly that kit)
      AIZ25_fnc_vehRole      : ammo / fuel / repair / medical / transport of a vehicle (for replace_vehicle)
*/

// [[x,y], radius, min positions] -> {ok, key, n, name, pos}  (biggest first; not a ruin; prefers 2+ floors)
AIZ25_fnc_bigBuilding = {
    params ["_pos", ["_r", 300], ["_min", 8]];
    private _p = [_pos select 0, _pos select 1, 0];
    private _best = objNull; private _bestScore = -1; private _bestN = 0;
    {
        private _b = _x;
        if (damage _b < 0.9 && {!isObjectHidden _b} && {!(_b isKindOf "Ruins")}) then {
            private _bp = _b buildingPos -1;
            private _n = count _bp;
            if (_n >= _min) then {
                private _zs = _bp apply { _x select 2 };
                private _floors = 1 + floor (((selectMax _zs) - (selectMin _zs)) / 2.8);
                private _score = _n + 4 * (_floors min 3) - ((_p distance2D _b) / 60);
                if (_score > _bestScore) then { _best = _b; _bestScore = _score; _bestN = _n };
            };
        };
    } forEach (nearestObjects [_p, ["House", "Building"], _r, true]);
    if (isNull _best) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_BIG_BUILDING"]] };
    private _dn = getText (configFile >> "CfgVehicles" >> typeOf _best >> "displayName");
    if (_dn isEqualTo "") then { _dn = typeOf _best };
    createHashMapFromArray [["ok", true], ["key", [_best, "B"] call AIZ5_fnc_key], ["n", _bestN], ["name", _dn],
        ["pos", [round ((getPosATL _best) select 0), round ((getPosATL _best) select 1)]]]
};

// [building key, side name, classes[]] -> {ok, group, units, building, pos, floors, roamers, skippedVisible}
AIZ25_fnc_cqbFill = {
    params ["_bkey", ["_sideName", "east"], ["_classes", []]];
    private _b = [_bkey] call AIZ5_fnc_obj;
    if (isNull _b) exitWith { createHashMapFromArray [["ok", false], ["code", "BUILDING_NOT_FOUND"]] };
    _classes = (_classes select [0, 10]) select { isClass (configFile >> "CfgVehicles" >> _x) && {_x isKindOf "CAManBase"} };
    if (_classes isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_VALID_UNIT_CLASSES"]] };
    private _spots = _b buildingPos -1;
    if ((count _spots) < 4) exitWith { createHashMapFromArray [["ok", false], ["code", "TOO_FEW_ROOMS"]] };
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _hostile = (_side getFriend (call AIZ3_fnc_playerSide)) < 0.6;
    // rooms by floor (2.8 m a floor)
    private _z0 = selectMin (_spots apply { _x select 2 });
    private _byFloor = createHashMap;
    {
        private _f = floor (((_x select 2) - _z0) / 2.8);
        private _l = _byFloor getOrDefault [_f, []]; _l pushBack _x; _byFloor set [_f, _l];
    } forEach (_spots call BIS_fnc_arrayShuffle);
    private _floors = keys _byFloor; _floors sort true;
    private _grp = createGroup [_side, true];
    private _made = 0; private _skipped = 0; private _fi = 0; private _roamers = [];
    {
        private _cls = _x;
        private _spot = [];
        for "_k" from 0 to ((count _floors) - 1) do {
            if (_spot isEqualTo []) then {
                private _f = _floors select ((_fi + _k) mod (count _floors));
                private _l = _byFloor get _f;
                if (_l isNotEqualTo []) then { _spot = _l deleteAt 0 };
            };
        };
        _fi = _fi + 1;
        if (_spot isNotEqualTo []) then {
            if (_hostile && {([_spot] call AIZ3_fnc_visibleCount) > 0}) then { _skipped = _skipped + 1 } else {
                private _u = _grp createUnit [_cls, _spot, [], 0, "CAN_COLLIDE"];
                _u setPosATL _spot;
                _u setVariable ["AIZ5_owned", true];
                _u setVariable ["AIZ25_cqb", _bkey];
                _u setSkill AIZ3_skill;
                doStop _u;
                if ((_made mod 4) == 1 && {(count _roamers) < 2}) then { _roamers pushBack _u } else {
                    _u disableAI "PATH";
                    _u setUnitPos (selectRandom ["UP", "UP", "MIDDLE"]);
                };
                _made = _made + 1;
            };
        };
    } forEach _classes;
    if (_made == 0) exitWith { deleteGroup _grp; createHashMapFromArray [["ok", false], ["code", if (_skipped > 0) then {"ALL_SPOTS_VISIBLE_TO_PLAYERS"} else {"NO_UNITS_CREATED"}]] };
    _grp setBehaviour "AWARE"; _grp setCombatMode "YELLOW";
    { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    // two men walk between rooms until a player is close - then they hold a doorway
    [_b, _roamers] spawn {
        params ["_b", "_rs"];
        private _bp = _b buildingPos -1;
        while { (_rs findIf { alive _x }) >= 0 } do {
            sleep (20 + random 20);
            {
                if (alive _x) then {
                    if (([getPosATL _x] call AIZ3_fnc_nearestPlayerDist) < 45) then {
                        doStop _x; _x disableAI "PATH"; _x setUnitPos "MIDDLE"; _x setVariable ["AIZ25_held", true];
                    } else { _x doMove (selectRandom _bp) };
                };
            } forEach _rs;
            if ((_rs findIf { alive _x && {!(_x getVariable ["AIZ25_held", false])} }) < 0) exitWith {};
        };
    };
    createHashMapFromArray [["ok", true], ["group", [_grp, "P"] call AIZ5_fnc_key], ["units", _made], ["building", _bkey],
        ["pos", [round ((getPosATL _b) select 0), round ((getPosATL _b) select 1)]], ["floors", count _floors],
        ["roamers", count _roamers], ["skippedVisible", _skipped]]
};

// [[x,y] on the road ahead, road dir] -> {ok, man, name, pos}
AIZ25_fnc_bomber = {
    params ["_pos", ["_dir", 0]];
    private _spot = [_pos select 0, _pos select 1, 0] getPos [9, _dir + 90];
    private _g = createGroup [civilian, true];
    private _u = _g createUnit [[AIZ13_civCls] call AIZ13_fnc_pickCls, _spot, [], 0, "CAN_COLLIDE"];
    removeVest _u; _u addVest "V_TacVest_blk";                // the tell: a civilian in a heavy black vest
    _u setVariable ["AIZ5_owned", true];
    _u setVariable ["AIZ25_bomber", true, true];
    _u setDir (_dir + 270);
    _u disableAI "PATH";
    _u setUnitPos "UP";
    private _name = name _u;
    private _key = [_u, "N"] call AIZ5_fnc_key;
    [_u] spawn {
        params ["_u"];
        private _boom = { params ["_p"]; private _b = "Sh_82mm_AMOS" createVehicle [_p select 0, _p select 1, 0.5]; _b setVelocity [0, 0, -50] };
        waitUntil { sleep 1; !alive _u || {([getPosATL _u] call AIZ3_fnc_nearestPlayerDist) < 140} };
        if (!alive _u) exitWith {};
        _u enableAI "PATH"; _u forceSpeed 7; _u setBehaviour "CARELESS";
        private _t = time;
        while { alive _u && {time - _t < 90} } do {
            private _pl = allPlayers select { alive _x };
            if (_pl isEqualTo []) exitWith {};
            private _near = [_pl, [], { _x distance _u }, "ASCEND"] call BIS_fnc_sortBy;
            private _tg = _near select 0;
            if ((_u distance _tg) < 6) exitWith { [getPosATL _u] call _boom; _u setDamage 1 };
            _u doMove (getPosATL _tg);
            sleep 1.5;
        };
        if (!alive _u && {random 1 < 0.3}) then { sleep 0.8; [getPosATL _u] call _boom };   // dead-man switch, sometimes
    };
    createHashMapFromArray [["ok", true], ["man", _key], ["name", _name], ["pos", [round (_spot select 0), round (_spot select 1)]]]
};

// [keep prefixes (lower case), keep-near [x,y] or [], keep radius, max visible] -> {ok, hidden, visible}
// Hides (alpha 0, nothing deleted) AI Zeus markers that clutter: old intel / hostage-hold / enemy-sighting markers
// (older than 5 min), old drawings (older than 10 min), and anything over the cap (oldest first).
// Never touches player markers, the mission's own markers, or markers near the current objective.
if (isNil "AIZ25_seen") then { AIZ25_seen = createHashMap };
AIZ25_fnc_mapJanitor = {
    params [["_keepPfx", []], ["_near", []], ["_r", 350], ["_cap", 8]];
    private _now = time; private _hid = 0; private _vis = [];
    {
        private _m = _x; private _lm = toLower _m;
        if ((_m find "_USER_DEFINED") != 0 && {(_lm find "aiz") == 0} && {markerAlpha _m > 0}) then {
            if !(_lm in AIZ25_seen) then { AIZ25_seen set [_lm, _now] };
            private _age = _now - (AIZ25_seen get _lm);
            private _keep = (_keepPfx findIf { (_lm find _x) == 0 }) >= 0;
            if (!_keep && {_near isNotEqualTo []} && {((getMarkerPos _m) distance2D [_near select 0, _near select 1, 0]) < _r}) then { _keep = true };
            private _old = false;
            if (!_keep) then {
                if ((_lm find "intel") >= 0 || {(_lm find "aiz10_hold") == 0} || {(_lm find "aizeus_enemy") == 0}) then { _old = _age > 300 };
                if ((_lm find "aiz11_") == 0) then { _old = _age > 600 };
                if ((_lm find "aiz3_obj_") == 0) then { _old = true };
            };
            if (_old) then { _m setMarkerAlpha 0; _hid = _hid + 1 } else { if (!_keep) then { _vis pushBack [_age, _m] } };
        };
    } forEach allMapMarkers;
    if ((count _vis) > _cap) then {
        _vis sort false;                                   // oldest first
        { (_x select 1) setMarkerAlpha 0; _hid = _hid + 1 } forEach (_vis select [0, (count _vis) - _cap]);
    };
    createHashMapFromArray [["ok", true], ["hidden", _hid], ["visible", (count _vis) min _cap]]
};

// [player name, unit class, "player"|"box"] -> {ok, to, kit}
AIZ25_fnc_giveKit = {
    params ["_pn", "_cls", ["_to", "player"]];
    if !(isClass (configFile >> "CfgVehicles" >> _cls) && {_cls isKindOf "CAManBase"}) exitWith { createHashMapFromArray [["ok", false], ["code", "NOT_A_UNIT_CLASS"]] };
    private _p = [_pn] call AIZ5_fnc_player;
    if (isNull _p) exitWith { createHashMapFromArray [["ok", false], ["code", "PLAYER_NOT_FOUND"]] };
    private _kit = getUnitLoadout _cls;
    private _dn = getText (configFile >> "CfgVehicles" >> _cls >> "displayName");
    if (_to == "player") exitWith {
        [_p, _kit] remoteExec ["setUnitLoadout", _p];
        createHashMapFromArray [["ok", true], ["to", name _p], ["kit", _dn]]
    };
    private _box = "Box_NATO_Equip_F" createVehicle ((getPosATL _p) getPos [2, getDir _p]);
    clearItemCargoGlobal _box; clearWeaponCargoGlobal _box; clearMagazineCargoGlobal _box; clearBackpackCargoGlobal _box;
    _box setVariable ["AIZ5_owned", true];
    _kit params ["_pw", "_sw", "_hw", "_uni", "_vest", "_bp", "_hat", "_fg", "_bino", "_items"];
    {
        if (_x isNotEqualTo []) then {
            _box addWeaponCargoGlobal [_x select 0, 1];
            { if (_x isEqualType "" && {_x != ""}) then { _box addItemCargoGlobal [_x, 1] } } forEach [_x select 1, _x select 2, _x select 3, _x select 6];
            { if (_x isNotEqualTo []) then { _box addMagazineCargoGlobal [_x select 0, 2] } } forEach [_x select 4, _x select 5];
        };
    } forEach [_pw, _sw, _hw];
    {
        if (_x isNotEqualTo []) then {
            if (_forEachIndex == 2) then { _box addBackpackCargoGlobal [_x select 0, 1] } else { _box addItemCargoGlobal [_x select 0, 1] };
            { if (_x isEqualType [] && {count _x >= 2} && {(_x select 0) isEqualType ""}) then {
                if (isClass (configFile >> "CfgMagazines" >> (_x select 0))) then {
                    _box addMagazineCargoGlobal [_x select 0, _x select 1] } else { _box addItemCargoGlobal [_x select 0, _x select 1] };
            } } forEach (_x select 1);
        };
    } forEach [_uni, _vest, _bp];
    { if (_x isEqualType "" && {_x != ""}) then { _box addItemCargoGlobal [_x, 1] } } forEach [_hat, _fg];
    if (_bino isNotEqualTo []) then { _box addItemCargoGlobal [_bino select 0, 1] };
    { if (_x != "") then { _box addItemCargoGlobal [_x, 1] } } forEach _items;
    createHashMapFromArray [["ok", true], ["to", "box"], ["box", [_box, "V"] call AIZ5_fnc_key], ["kit", _dn]]
};

// [vehicle key] -> {ok, role, cls, name}
AIZ25_fnc_vehRole = {
    params ["_k"];
    private _v = [_k] call AIZ5_fnc_obj;
    if (isNull _v) exitWith { createHashMapFromArray [["ok", false], ["code", "NOT_FOUND"]] };
    private _c = configFile >> "CfgVehicles" >> typeOf _v;
    private _role = switch (true) do {
        case (getNumber (_c >> "transportAmmo") > 0 || {getNumber (_c >> "ace_rearm_defaultSupply") > 0}): { "ammo" };
        case (getNumber (_c >> "transportFuel") > 0): { "fuel" };
        case (getNumber (_c >> "transportRepair") > 0): { "repair" };
        case (getNumber (_c >> "attendant") > 0): { "medical" };
        default { "" };
    };
    createHashMapFromArray [["ok", true], ["role", _role], ["cls", typeOf _v], ["name", getText (_c >> "displayName")]]
};

true
