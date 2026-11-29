/*
    AI Zeus V029 helpers (server): the commander in the barracks (waits for everyone, briefs in person), who is in the
    room, who can hear an NPC (with a position fallback), the getaway car of the hunt, and TFAR radio key events
    (only when TFAR is loaded). ACE support is in aizeus29_ace.sqf (only when ACE is loaded).
*/

// ------------------------------------------------------------------ THE COMMANDER IN THE BARRACKS
// [[x,y] HQ, name, search radius] -> {ok, key, pos, building, class}. One commander per mission; a second call returns him.
AIZ29_fnc_cmdInfo = {
    params ["_u"];
    createHashMapFromArray [["ok", true], ["key", [_u, "N"] call AIZ5_fnc_key], ["pos", [getPosATL _u] call AIZ9_fnc_xy],
        ["building", if (isNil "AIZ29_cmdBuilding" || {isNull AIZ29_cmdBuilding}) then {""} else {typeOf AIZ29_cmdBuilding}],
        ["class", typeOf _u]]
};

AIZ29_fnc_commander = {
    params ["_pos", ["_name", "General Harlan"], ["_r", 150]];
    if (!isNil "AIZ29_cmd" && {alive AIZ29_cmd}) exitWith { [AIZ29_cmd] call AIZ29_fnc_cmdInfo };
    private _pl = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
    private _side = if (_pl isEqualTo []) then { west } else { side group (_pl select 0) };
    private _fac = if (_pl isEqualTo []) then { "BLU_F" } else { getText (configFile >> "CfgVehicles" >> typeOf (_pl select 0) >> "faction") };
    private _cls = "";
    {
        private _c = configName _x;
        if (_cls isEqualTo "" && {getText (_x >> "faction") == _fac} && {_c isKindOf "CAManBase"}) then {
            private _t = toLower (_c + " " + getText (_x >> "displayName"));
            if ((_t find "officer") >= 0 || {(_t find "commander") >= 0}) then { _cls = _c };
        };
    } forEach ("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles"));
    if (_cls isEqualTo "") then { _cls = ["B_officer_F", "O_officer_F", "I_officer_F"] select (([west, east, independent] find _side) max 0) };
    // the barracks: a building with rooms near HQ, military buildings first
    private _best = objNull; private _bs = -1e9;
    {
        private _b = _x;
        private _n = count (_b buildingPos -1);
        if (_n >= 2 && {alive _b}) then {
            private _t = toLower typeOf _b;
            private _mil = (["barrack", "cargo_hq", "cargo_house", "mil_", "military", "_hq_"] findIf { (_t find _x) >= 0 }) >= 0;
            private _s = (if (_mil) then {300} else {0}) + ((_n min 10) * 5) - (_b distance2D _pos);
            if (_s > _bs) then { _bs = _s; _best = _b };
        };
    } forEach (nearestObjects [[_pos select 0, _pos select 1, 0], ["House", "Building"], _r]);
    AIZ29_cmdBuilding = _best;
    private _spot = [_pos select 0, _pos select 1, 0];
    if (!isNull _best) then {
        private _ps = (_best buildingPos -1) apply { [_x select 2, _x] };
        _ps sort true;                                              // the ground floor: everyone can stand around him
        _spot = (_ps select 0) select 1;
    };
    private _g = createGroup [_side, true];
    private _u = _g createUnit [_cls, _spot, [], 0, "CAN_COLLIDE"];
    _u setPosATL _spot;
    _u allowDamage false;
    _u disableAI "PATH";
    _u setUnitPos "UP";
    _u setVariable ["AIZ5_name", _name, true];
    _u setVariable ["AIZ5_npc", true];
    _u setVariable ["AIZ5_owned", true];
    _u setVariable ["AIZ29_commander", true, true];
    if (!isNil "AIZ5_npcs") then { AIZ5_npcs pushBack _u };
    { _x addCuratorEditableObjects [[_u], true] } forEach allCurators;
    AIZ29_cmd = _u;
    [_u] call AIZ29_fnc_cmdInfo
};

// [npc key, radius] -> {ok, near: [names], all: [names]} - who is in the room with him
AIZ29_fnc_room = {
    params ["_k", ["_r", 15]];
    private _o = [_k] call AIZ11_fnc_objOf;
    private _all = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
    if (isNull _o) exitWith { createHashMapFromArray [["ok", false], ["near", []], ["all", _all apply { name _x }]] };
    createHashMapFromArray [["ok", true], ["near", (_all select { _x distance _o <= _r }) apply { name _x }],
        ["all", _all apply { name _x }], ["pos", [getPosATL _o] call AIZ9_fnc_xy]]
};

// [[x,y], radius] -> [player names] within radius of a position (the voice fallback when an NPC object is not found)
AIZ29_fnc_hearersAt = {
    params ["_p", ["_r", 10]];
    private _c = [_p select 0, _p select 1, 0];
    (allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} && {(_x distance2D _c) <= _r} }) apply { name _x }
};

// ------------------------------------------------------------------ THE HUNT: a car pulls away from a place he left
// [[x,y] from, [x,y] to, side] -> {ok, vehicle, group, pos} | {ok false, error}
AIZ29_fnc_runner = {
    params ["_from", "_to", ["_sideName", "east"]];
    private _sd = [_sideName] call AIZ5_fnc_sideOf;
    private _rs = ([_from select 0, _from select 1, 0] nearRoads 150) apply { [_x distance2D _from, _x] };
    if (_rs isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["error", "NO_ROAD"]] };
    _rs sort true;
    private _spot = [];
    {
        private _p = getPosATL (_x select 1);
        if (([_p] call AIZ3_fnc_visibleCount) == 0 && {(allPlayers findIf { (_x distance2D _p) < 200 }) < 0}) exitWith { _spot = _p };
    } forEach _rs;
    if (_spot isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["error", "IN_VIEW"]] };
    private _cars = ["C_Offroad_01_F", "C_Hatchback_01_F", "C_Van_01_transport_F"] select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_cars isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["error", "NO_CAR_CLASS"]] };
    private _v = createVehicle [selectRandom _cars, _spot, [], 0, "NONE"];
    _v setDir (_spot getDir [_to select 0, _to select 1, 0]);
    private _cls = ((AIZ5_comp getOrDefault ["sentries", createHashMap]) getOrDefault [toLower _sideName, []]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_cls isEqualTo []) then { _cls = ["O_G_Soldier_F", "O_G_Soldier_lite_F"] };
    private _g = createGroup [_sd, true];
    for "_i" from 0 to 1 do {
        private _u = _g createUnit [_cls select (_i min ((count _cls) - 1)), _spot, [], 5, "NONE"];
        _u moveInAny _v;
    };
    _g setBehaviour "CARELESS";
    _g setSpeedMode "FULL";
    _g setCombatMode "GREEN";
    private _wp = _g addWaypoint [[_to select 0, _to select 1, 0], 25];
    _wp setWaypointType "GETOUT";
    private _wp2 = _g addWaypoint [[_to select 0, _to select 1, 0], 15];
    _wp2 setWaypointType "GUARD";
    _wp2 setWaypointBehaviour "AWARE";
    { _x addCuratorEditableObjects [[_v] + units _g, true] } forEach allCurators;
    if (!isNil "AIZ10_fnc_owned") then { [_v] call AIZ10_fnc_owned };
    createHashMapFromArray [["ok", true], ["vehicle", [_v, "V"] call AIZ5_fnc_key], ["group", [_g, "P"] call AIZ5_fnc_key],
        ["pos", [_spot] call AIZ9_fnc_xy]]
};

// ------------------------------------------------------------------ TFAR: who presses the radio key, on which net
AIZ29_tfar = isClass (configFile >> "CfgPatches" >> "tfar_core") || {isClass (configFile >> "CfgPatches" >> "task_force_radio")};

AIZ29_fnc_tangent = {
    params ["_name", ["_type", "sr"], ["_freq", ""], ["_down", false], ["_add", false]];
    ["tangent", createHashMapFromArray [["player", _name], ["type", _type], ["freq", _freq], ["down", _down], ["additional", _add]]] call AIZ5_fnc_event;
};

if (AIZ29_tfar) then {
    [[], {
        if (!hasInterface) exitWith {};
        waitUntil { sleep 1; !isNil "CBA_fnc_addEventHandler" && {!isNull player} };
        if (!isNil "AIZ29_tangentEH") exitWith {};
        AIZ29_tangentEH = ["TFAR_event_OnTangent", {
            params ["_unit", "_radio", ["_type", 0], ["_add", false], ["_down", false]];
            if (_unit != player) exitWith {};
            private _t = ["sr", "lr", "dd"] select ((_type max 0) min 2);
            private _f = "";
            if (_t isEqualTo "sr" && {!isNil "TFAR_fnc_getSwFrequency"}) then { _f = format ["%1", _radio call TFAR_fnc_getSwFrequency] };
            if (_t isEqualTo "lr" && {!isNil "TFAR_fnc_getLrFrequency"}) then { _f = format ["%1", _radio call TFAR_fnc_getLrFrequency] };
            [name player, _t, _f, _down, _add] remoteExec ["AIZ29_fnc_tangent", 2];
        }] call CBA_fnc_addEventHandler;
    }] remoteExec ["spawn", 0, "AIZ29_tfarEH"];
};


// ------------------------------------------------------------------ MAP: the task markers of the game stay hidden
// V028 showed the game's own objective markers (AIZ3_obj_*, the whole task sentence) on top of the agent's short lead
// markers. The agent draws one short marker per open task now ("A: van", "B: contact", "Target"); these stay hidden.
AIZ24_fnc_objMarkers = {
    params ["_c", ["_r", 350]];
    private _h = 0;
    { if ((_x find "AIZ3_obj_") == 0) then { _x setMarkerAlpha 0; _h = _h + 1 } } forEach allMapMarkers;
    createHashMapFromArray [["ok", true], ["shown", 0], ["hidden", _h]]
};

AIZ29_fnc_status = {
    createHashMapFromArray [["ok", true], ["tfar", AIZ29_tfar], ["ace", !isNil "AIZ29_ace" && {AIZ29_ace}],
        ["ace_parts", if (isNil "AIZ29_aceParts") then { createHashMap } else { AIZ29_aceParts }]]
};

diag_log format ["AIZ29: commander, room, hearers, hunt runner loaded; TFAR %1", AIZ29_tfar];
