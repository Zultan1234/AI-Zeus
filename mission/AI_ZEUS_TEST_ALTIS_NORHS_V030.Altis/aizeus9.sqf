/*
    AI ZEUS V009 - mission additions (server). Loaded after V8.
    Buildings, ambience and the default skill library (things the V008 skill builder could not make):
      AIZ9_fnc_findBuilding    : buildings by type (military, barracks, tower, house, church, mosque, industrial, office, any)
      AIZ9_fnc_survey          : what an area really has (buildings, roads, open ground, time, world) - for the ambience officer
      AIZ9_fnc_garrisonBuilding: a group inside ONE building (its real building positions)
      AIZ9_fnc_hostage         : hostage(s) inside a building + guards + "Free hostage" hold action (space bar)
      AIZ9_fnc_intel           : an intel item (documents / laptop / phone / map / photos) with a "Take intel" hold action
      AIZ9_fnc_holdAction      : generic hold action on any object (search, talk, disarm, use) -> event to the agent
      AIZ9_fnc_composition     : object templates (fob, command_post, checkpoint, barricade, burning_tyres, burning_wreck,
                                 campfire, market, trash, supply_dump, sandbag_nest, medical_point, camp) - never in open fields
      AIZ9_fnc_sound / _music  : ambient sounds (radio chatter, alarm, prayer call, church bells, mission files) and music
      AIZ9_fnc_ambientAnim     : units guard / sit / brief / kneel / repair... (break out when combat starts)
      AIZ9_fnc_pylons          : aircraft weapon pylons (at, aa, cas, rockets, bombs, guns, empty, copy)
      AIZ9_fnc_environment     : time of day and weather
      AIZ9_fnc_playerState     : heal, revive, respawn, stamina on/off, give/take Zeus
      AIZ9_fnc_arsenalBox      : full arsenal / ammo / launchers / medical box
      AIZ9_fnc_civOrder        : a civilian (or freed hostage) gets in / out of a vehicle, follows, joins, stays
    Every function returns a hashmap with "ok" and, on failure, a "code".
*/
if (!isServer) exitWith {};
if (!isNil "AIZ9_loaded") exitWith {};
AIZ9_loaded = true;
AIZ9_seq = 0;
AIZ9_sounds = createHashMap;

AIZ9_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ9_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };

// ------------------------------------------------------------------ buildings
AIZ9_fnc_bcat = {
    params ["_b"];
    private _c = toLower (typeOf _b);
    // V012 fix: ["a","b"] call _has used to unpack the list (params took only "a", a STRING) -> findIf error,
    // and every building search / garrison / auto-dressing failed. _this is the whole list.
    private _has = { (_this findIf { (_c find _x) >= 0 }) >= 0 };
    switch (true) do {
        case (["mosque", "minaret"] call _has): { "mosque" };
        case (["chapel", "church", "cathedral", "orthodox"] call _has): { "church" };
        case (["barracks", "miloffices", "cargo_house", "cargo_hq", "guardhouse"] call _has): { "barracks" };
        case (["cargo_tower", "cargo_patrol", "hbarriertower", "airport_tower", "watchtower"] call _has): { "tower" };
        case (["mil_", "bunker", "military", "hangar_f", "bagbunker"] call _has): { "military" };
        case (["office", "hospital", "school", "police", "municipal"] call _has): { "office" };
        case (["factory", "shed", "warehouse", "ind_", "dp_", "hangar", "garage", "workshop", "fuelstation", "barn", "silo"] call _has): { "industrial" };
        default { "house" };
    };
};

// [type, [x,y], radius, max, minPositions] -> {ok, buildings: [[key, cat, name, positions, dist, bearing, [x,y]], ...]}
AIZ9_fnc_findBuilding = {
    params [["_type", "any"], "_pos", ["_radius", 400], ["_max", 6], ["_minPos", 2]];
    _type = toLower _type;
    if (_type == "compound") then { _type = "house"; _minPos = _minPos max 5 };
    private _p = [_pos select 0, _pos select 1, 0];
    private _out = [];
    {
        private _b = _x;
        if (damage _b < 0.9 && {!isObjectHidden _b} && {!(_b isKindOf "Ruins")}) then {
            private _n = count (_b buildingPos -1);
            if (_n >= _minPos) then {
                private _cat = [_b] call AIZ9_fnc_bcat;
                private _ok = switch (_type) do {
                    case "any": { true };
                    case "military": { _cat in ["military", "barracks", "tower"] };
                    default { _cat == _type };
                };
                if (_ok) then { _out pushBack [_b, _cat, _n, _p distance2D _b] };
            };
        };
    } forEach (nearestObjects [_p, ["House", "Building"], _radius, true]);
    if (_type in ["military", "barracks", "tower", "office", "industrial"]) then {
        _out = [_out, [], { -(_x select 2) + ((_x select 3) / 100) }, "ASCEND"] call BIS_fnc_sortBy;
    };
    _out = _out select [0, _max];
    createHashMapFromArray [["ok", _out isNotEqualTo []], ["code", if (_out isEqualTo []) then {"NO_BUILDING_OF_THAT_TYPE"} else {""}],
        ["buildings", _out apply {
            _x params ["_b", "_cat", "_n", "_d"];
            private _dn = getText (configFile >> "CfgVehicles" >> typeOf _b >> "displayName");
            if (_dn isEqualTo "") then { _dn = typeOf _b };
            [[_b, "B"] call AIZ5_fnc_key, _cat, _dn, _n, round _d, round (_p getDir _b), [getPosATL _b] call AIZ9_fnc_xy]
        }]]
};

// [[x,y], radius] -> buildings by type, roads (pos, dir, inTown), open spots, houses count, daytime, world
AIZ9_fnc_survey = {
    params ["_pos", ["_radius", 250]];
    private _p = [_pos select 0, _pos select 1, 0];
    private _bs = (["any", _p, _radius, 40, 1] call AIZ9_fnc_findBuilding) getOrDefault ["buildings", []];
    private _byCat = createHashMap;
    { private _l = _byCat getOrDefault [_x select 1, []]; _l pushBack _x; _byCat set [_x select 1, _l] } forEach _bs;
    private _pick = [];
    { _pick append (_y select [0, if (_x == "house") then {6} else {3}]) } forEach _byCat;
    private _roads = [];
    {
        private _r = _x;
        if ((_roads findIf { (_x select 0) distance2D _r < 45 }) < 0) then {
            private _con = roadsConnectedTo _r;
            private _dir = if (_con isEqualTo []) then { 0 } else { _r getDir (_con select 0) };
            private _town = count ((nearestObjects [_r, ["House"], 45]) select { count (_x buildingPos -1) > 0 }) >= 3;
            _roads pushBack [getPosATL _r, round _dir, _town, round (_p distance2D _r)];
        };
    } forEach ((_p nearRoads _radius) select [0, 120]);
    _roads = _roads select [0, 8];
    private _open = [];
    for "_i" from 1 to 3 do {
        private _s = [_p, 10, _radius, 8, 0, 0.25, 0, [], [[], []]] call BIS_fnc_findSafePos;
        if (_s isNotEqualTo [] && {count _s >= 2} && {(_s distance2D _p) < _radius * 1.5}) then { _open pushBack ([_s] call AIZ9_fnc_xy) };
    };
    createHashMapFromArray [["ok", true], ["world", worldName], ["daytime", (round (daytime * 100)) / 100], ["date", date],
        ["houses", count (_bs select { (_x select 1) == "house" })], ["buildings", _pick],
        ["roads", _roads apply { [[_x select 0] call AIZ9_fnc_xy, _x select 1, _x select 2, _x select 3] }], ["open", _open]]
};

// [buildingKey, side, classes[], description] -> {ok, group, units, building}
AIZ9_fnc_garrisonBuilding = {
    params ["_bkey", ["_sideName", "east"], ["_classes", []], ["_holdAll", false]];
    private _b = [_bkey] call AIZ5_fnc_obj;
    if (isNull _b) exitWith { ["BUILDING_NOT_FOUND"] call AIZ9_fnc_fail };
    _classes = (_classes select [0, 12]) select { isClass (configFile >> "CfgVehicles" >> _x) && {_x isKindOf "CAManBase"} };
    if (_classes isEqualTo []) exitWith { ["NO_VALID_UNIT_CLASSES"] call AIZ9_fnc_fail };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + (count _classes) > 90) exitWith { ["UNIT_BUDGET"] call AIZ9_fnc_fail };
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _hostile = (_side getFriend (call AIZ3_fnc_playerSide)) < 0.6;
    private _spots = (_b buildingPos -1) call BIS_fnc_arrayShuffle;
    private _grp = createGroup [_side, true];
    private _made = 0; private _skipped = 0;
    {
        private _spot = if (_spots isNotEqualTo []) then { _spots deleteAt 0 } else { _b getPos [((sizeOf typeOf _b) / 2) + 3, random 360] };
        if (_hostile && {([_spot] call AIZ3_fnc_visibleCount) > 0}) then { _skipped = _skipped + 1 } else {
            private _u = _grp createUnit [_x, _spot, [], 0, "CAN_COLLIDE"];
            _u setPosATL _spot;
            _u setVariable ["AIZ5_owned", true];
            _u setSkill AIZ3_skill;
            doStop _u;
            if (_holdAll || {_made % 2 == 0}) then { _u disableAI "PATH" };
            _made = _made + 1;
        };
    } forEach _classes;
    if (_made == 0) exitWith { deleteGroup _grp; [if (_skipped > 0) then {"ALL_SPOTS_VISIBLE_TO_PLAYERS"} else {"NO_UNITS_CREATED"}] call AIZ9_fnc_fail };
    { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    createHashMapFromArray [["ok", true], ["group", [_grp, "P"] call AIZ5_fnc_key], ["units", _made], ["skippedVisible", _skipped],
        ["building", _bkey], ["pos", [getPosATL _b] call AIZ9_fnc_xy]]
};

// ------------------------------------------------------------------ hold actions (space bar)
AIZ9_icons = createHashMapFromArray [
    ["free", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_unbind_ca.paa"],
    ["search", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_search_ca.paa"],
    ["intel", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_search_ca.paa"],
    ["talk", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_talk_ca.paa"],
    ["disarm", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_hack_ca.paa"],
    ["use", "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_hack_ca.paa"]
];
// [object, title, kind, seconds] - added on every machine (JIP), done once (object variable AIZ9_done)
AIZ9_fnc_addHold = {
    params ["_o", "_title", ["_kind", "use"], ["_sec", 4]];
    private _icon = AIZ9_icons getOrDefault [_kind, AIZ9_icons get "use"];
    _o setVariable ["AIZ9_done", false, true];
    _o setVariable ["AIZ9_holdKind", _kind];
    [_o, _title, _icon, _icon,
        "alive _target && {!(_target getVariable ['AIZ9_done', false])} && {_this distance _target < 3}",
        "alive _target && {_caller distance _target < 3}",
        {}, {},
        { params ["_target", "_caller"]; [_target, _caller] remoteExec ["AIZ9_fnc_actionDone", 2] },
        {}, [], _sec, 10, true, false] remoteExec ["BIS_fnc_holdActionAdd", 0, _o];
};

// runs on the server when a player finishes a hold action
AIZ9_fnc_actionDone = {
    params ["_o", "_caller"];
    if (isNull _o || {_o getVariable ["AIZ9_done", false]}) exitWith {};
    _o setVariable ["AIZ9_done", true, true];
    private _kind = _o getVariable ["AIZ9_holdKind", "use"];
    private _key = _o getVariable ["AIZ5_key", ""];
    private _who = if (isNull _caller) then {""} else { name _caller };
    switch (_kind) do {
        case "free": {
            [_o, "Acts_AidlPsitMstpSsurWnonDnon_out"] remoteExec ["switchMove", 0, _o];
            [_o] spawn {
                params ["_h"];
                sleep 2.5;
                [_h, ""] remoteExec ["switchMove", 0, _h];
                _h enableAI "MOVE"; _h enableAI "ANIM"; _h enableAI "PATH";
                _h setCaptive true;
                _h setUnitPos "UP";
            };
            if (!isNull _caller) then { [_o] joinSilent (group _caller) };
            if (!isNil "AIZ10_fnc_onFreed") then { [_o, _caller] call AIZ10_fnc_onFreed };     // V010: boards vehicles with you
            ["hostage_freed", createHashMapFromArray [["key", _key], ["name", _o getVariable ["AIZ5_name", name _o]], ["by", _who],
                ["pos", [getPosATL _o] call AIZ9_fnc_xy]]] call AIZ5_fnc_event;
            [format ["%1 is free and now follows %2 (command them like a squad member: get in vehicles with you).",
                _o getVariable ["AIZ5_name", name _o], _who]] remoteExec ["hint", _caller];
        };
        case "intel": {
            private _text = _o getVariable ["AIZ9_intelText", ""];
            private _rp = _o getVariable ["AIZ9_revealPos", []];
            private _title = _o getVariable ["AIZ9_intelTitle", "Intel"];
            if (_rp isNotEqualTo []) then {
                AIZ9_seq = AIZ9_seq + 1;
                private _m = createMarker [format ["AIZ9_intel_%1", AIZ9_seq], [_rp select 0, _rp select 1]];
                _m setMarkerType "hd_unknown"; _m setMarkerColor "ColorRed"; _m setMarkerText (_title select [0, 40]);
            };
            [format ["INTEL (%1): %2", _who, _text]] remoteExec ["hint", 0];
            ["intel_found", createHashMapFromArray [["key", _key], ["title", _title], ["text", _text], ["by", _who],
                ["revealPos", _rp]]] call AIZ5_fnc_event;
            deleteVehicle _o;
        };
        default {
            private _res = _o getVariable ["AIZ9_resultText", ""];
            if (_res isNotEqualTo "") then { [_res] remoteExec ["hint", _caller] };
            ["action_done", createHashMapFromArray [["key", _key], ["kind", _kind], ["title", _o getVariable ["AIZ9_holdTitle", ""]],
                ["by", _who], ["pos", [getPosATL _o] call AIZ9_fnc_xy]]] call AIZ5_fnc_event;
        };
    };
};

// [targetKey, title, kind search|talk|disarm|use|free, seconds, resultText] -> {ok, key}
AIZ9_fnc_holdAction = {
    params ["_t", "_title", ["_kind", "use"], ["_sec", 4], ["_result", ""]];
    private _o = [_t] call AIZ8_fnc_target;
    if (_o isEqualType grpNull) then { _o = leader _o };
    if (isNull _o) exitWith { ["TARGET_NOT_FOUND"] call AIZ9_fnc_fail };
    if (isPlayer _o) exitWith { ["NOT_ON_PLAYERS"] call AIZ9_fnc_fail };
    _o setVariable ["AIZ9_resultText", _result];
    _o setVariable ["AIZ9_holdTitle", _title];
    [_o, _title, _kind, (_sec max 1) min 15] call AIZ9_fnc_addHold;
    createHashMapFromArray [["ok", true], ["key", [_o, "K"] call AIZ5_fnc_key], ["name", [_o] call AIZ5_fnc_dispName]]
};

// ------------------------------------------------------------------ hostages
AIZ9_hostageClasses = createHashMapFromArray [
    ["civilian", ["C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_4_F", "C_man_1"]],
    ["woman", ["C_Woman_01_F", "C_Woman_02_F", "C_man_polo_1_F"]],
    ["journalist", ["C_journalist_F", "C_man_polo_1_F"]],
    ["pilot", ["B_Pilot_F", "B_Helipilot_F"]],
    ["soldier", ["B_Soldier_F"]],
    ["aid_worker", ["C_IDAP_Man_AidWorker_01_F", "C_man_polo_1_F"]]
];
// [buildingKey, kind, name, guardClasses[], guardSide] -> {ok, hostage, name, guards, building}
AIZ9_fnc_hostage = {
    params ["_bkey", ["_kind", "civilian"], ["_name", ""], ["_guards", []], ["_sideName", "east"]];
    private _b = [_bkey] call AIZ5_fnc_obj;
    if (isNull _b) exitWith { ["BUILDING_NOT_FOUND"] call AIZ9_fnc_fail };
    private _spots = _b buildingPos -1;
    if (_spots isEqualTo []) exitWith { ["BUILDING_HAS_NO_ROOMS"] call AIZ9_fnc_fail };
    private _cls = ((AIZ9_hostageClasses getOrDefault [toLower _kind, AIZ9_hostageClasses get "civilian"]) select { isClass (configFile >> "CfgVehicles" >> _x) });
    if (_cls isEqualTo []) then { _cls = ["C_man_1"] };
    private _ctr = call AIZ3_fnc_playersCenter;
    private _sorted = _spots apply { [_x distance2D _ctr, _x] };
    _sorted sort false;                                         // the room farthest from the players
    private _hp = (_sorted select 0) select 1;
    private _hg = createGroup [civilian, true];
    private _h = _hg createUnit [selectRandom _cls, _hp, [], 0, "CAN_COLLIDE"];
    _h setPosATL _hp;
    removeAllWeapons _h;
    _h setCaptive true;
    _h disableAI "MOVE"; _h disableAI "ANIM"; _h disableAI "PATH";
    [_h, "Acts_AidlPsitMstpSsurWnonDnon_loop"] remoteExec ["switchMove", 0, _h];
    if (_name isEqualTo "") then { _name = selectRandom AIZ5_civNames };
    _h setVariable ["AIZ5_name", _name, true];
    _h setVariable ["AIZ5_npc", true];
    _h setVariable ["AIZ5_owned", true];
    _h setVariable ["AIZ9_hostage", true];
    AIZ5_npcs pushBack _h;
    private _hkey = [_h, "N"] call AIZ5_fnc_key;
    [_h, format ["Free %1 (hostage)", _name], "free", 5] call AIZ9_fnc_addHold;
    private _g = createHashMap;
    if (_guards isNotEqualTo []) then { _g = [_bkey, _sideName, _guards, true] call AIZ9_fnc_garrisonBuilding };
    { _x addCuratorEditableObjects [[_h], true] } forEach allCurators;
    // V010: make the hostage obvious (blindfold, task + marker, calls for help, hint up close)
    private _mk = if (isNil "AIZ10_fnc_hostageMark") then { createHashMap } else { [_h, _b, _kind] call AIZ10_fnc_hostageMark };
    createHashMapFromArray [["ok", true], ["hostage", _hkey], ["name", _name], ["building", _bkey],
        ["guards", _g getOrDefault ["group", ""]], ["guardUnits", _g getOrDefault ["units", 0]], ["pos", [_hp] call AIZ9_fnc_xy],
        ["task", _mk getOrDefault ["task", ""]], ["description", _mk getOrDefault ["description", ""]]]
};

// ------------------------------------------------------------------ intel items
AIZ9_intelClasses = createHashMapFromArray [
    ["documents", ["Land_File1_F", "Land_File2_F"]], ["photos", ["Land_FilePhotos_F", "Land_File1_F"]],
    ["laptop", ["Land_Laptop_unfolded_F"]], ["phone", ["Land_MobilePhone_smart_F", "Land_SatellitePhone_F"]],
    ["map", ["Land_Map_F", "Land_Map_unfolded_F"]], ["briefcase", ["Land_Suitcase_F"]]
];
// [anchor ["building", key] | ["pos", [x,y]], item, title, text, revealPos or []] -> {ok, key, pos}
AIZ9_fnc_intel = {
    params ["_anchor", ["_item", "documents"], ["_title", "Intel"], ["_text", ""], ["_reveal", []]];
    private _cls = (AIZ9_intelClasses getOrDefault [toLower _item, AIZ9_intelClasses get "documents"]) select { isClass (configFile >> "CfgVehicles" >> _x) };
    if (_cls isEqualTo []) then { _cls = ["Land_File1_F"] };
    private _pos = [];
    if ((_anchor select 0) == "building") then {
        private _b = [_anchor select 1] call AIZ5_fnc_obj;
        if (isNull _b) exitWith {};
        private _sp = _b buildingPos -1;
        _pos = if (_sp isEqualTo []) then { _b getPos [((sizeOf typeOf _b) / 2) + 2, random 360] } else { selectRandom _sp };
    } else {
        private _q = _anchor select 1;
        _pos = [_q select 0, _q select 1, 0];
    };
    if (_pos isEqualTo []) exitWith { ["ANCHOR_NOT_FOUND"] call AIZ9_fnc_fail };
    private _table = objNull;
    if (isClass (configFile >> "CfgVehicles" >> "Land_CampingTable_small_F")) then {
        _table = createVehicle ["Land_CampingTable_small_F", _pos, [], 0, "CAN_COLLIDE"];
        _table setPosATL _pos; _table setDir (random 360);
    };
    private _o = createVehicle [selectRandom _cls, _pos, [], 0, "CAN_COLLIDE"];
    if (isNull _table) then { _o setPosATL (_pos vectorAdd [0, 0, 0.05]) } else { [_o, _table, 0, 0] call AIZ9_fnc_onTop };
    _o setVariable ["AIZ9_intelText", _text];
    _o setVariable ["AIZ9_intelTitle", _title];
    _o setVariable ["AIZ9_revealPos", _reveal];
    _o setVariable ["AIZ9_objs", [_table] select { !isNull _x }];
    [_o, format ["Take %1", _title], "intel", 3] call AIZ9_fnc_addHold;
    createHashMapFromArray [["ok", true], ["key", [_o, "K"] call AIZ5_fnc_key], ["pos", [_pos] call AIZ9_fnc_xy],
        ["floor", round ((_pos select 2) * 10) / 10]]
};

// put an object on top of a table-like object
AIZ9_fnc_onTop = {
    params ["_o", "_base", ["_dx", 0], ["_dy", 0]];
    private _top = ((boundingBoxReal _base) select 1) select 2;
    private _bottom = ((boundingBoxReal _o) select 0) select 2;
    _o attachTo [_base, [_dx, _dy, _top - _bottom - 0.02]];
    _o setDir (random 40 - 20);
};

// ------------------------------------------------------------------ compositions
// entries: [class, [right, forward, z], dirOffset, mode]   mode: static | sim | fire | top (on the last table) | lit
// %FLAG %BOX %NET become side-specific classes. Classes that don't exist (no DLC/mod) are skipped.
AIZ9_templates = createHashMapFromArray [
    ["fob", [
        ["%NET", [0, 6, 0], 0, "static"], ["Land_CampingTable_F", [0, 6, 0], 0, "static"],
        ["Land_Laptop_unfolded_F", [-0.4, 0, 0], 180, "top"], ["Land_Map_F", [0.4, 0, 0], 0, "top"],
        ["Land_CampingChair_V1_F", [-0.5, 5.1, 0], 170, "static"], ["Land_CampingChair_V1_F", [0.6, 5.2, 0], 200, "static"],
        ["Land_PortableLight_single_F", [3, 8.5, 0], 200, "sim"], ["Land_Portable_generator_F", [-3.5, 8.5, 0], 0, "static"],
        ["%BOX", [3.5, 3, 0], 20, "sim"], ["Land_PaperBox_closed_F", [-3.5, 3, 0], 0, "static"], ["Land_WaterBarrel_F", [-5, 6, 0], 0, "static"],
        ["Land_BagFence_Long_F", [-4, 0, 0], 0, "static"], ["Land_BagFence_Long_F", [4, 0, 0], 0, "static"],
        ["Land_BagFence_Round_F", [-7, 1, 0], 45, "static"], ["%FLAG", [6.5, 9, 0], 0, "sim"]]],
    ["command_post", [
        ["Land_CampingTable_F", [0, 1.5, 0], 0, "static"], ["Land_Laptop_unfolded_F", [-0.4, 0, 0], 180, "top"],
        ["Land_Map_F", [0.4, 0, 0], 0, "top"], ["Land_SatellitePhone_F", [0.1, 0.1, 0], 0, "top"],
        ["Land_CampingChair_V1_F", [0, 0.7, 0], 180, "static"], ["Land_PortableLight_single_F", [1.8, 2.5, 0], 200, "sim"]]],
    ["checkpoint", [
        ["Land_BarGate_F", [0, 0, 0], 0, "sim"], ["Land_BagFence_Round_F", [5.5, 2, 0], 225, "static"],
        ["Land_BagFence_Round_F", [-5.5, -2, 0], 45, "static"], ["Land_Sign_WarningMilitaryArea_F", [5.5, -7, 0], 180, "static"],
        ["RoadCone_F", [1.5, -6, 0], 0, "static"], ["RoadCone_F", [-1.5, -6, 0], 0, "static"], ["RoadCone_F", [0, -9, 0], 0, "static"],
        ["Land_PortableLight_single_F", [6.5, 0, 0], 270, "sim"]]],
    ["barricade", [
        ["Land_CncBarrierMedium_F", [-2.2, 0, 0], 0, "static"], ["Land_CncBarrierMedium_F", [2.2, 0, 0], 0, "static"],
        ["Land_Razorwire_F", [0, 4, 0], 0, "static"], ["Land_Wreck_Car_F", [4, -5, 0], 35, "static"]]],
    ["burning_tyres", [
        ["Land_Tyres_F", [0, 0, 0], 0, "static"], ["Land_Tyres_F", [0.9, 0.6, 0], 40, "static"],
        ["test_EmptyObjectForFireBig", [0.4, 0.3, 0], 0, "fire"], ["Land_GarbageBags_F", [3, 1, 0], 0, "static"]]],
    ["burning_wreck", [
        ["Land_Wreck_Offroad_F", [0, 0, 0], 20, "static"], ["test_EmptyObjectForFireBig", [0, 0, 0.5], 0, "fire"]]],
    ["campfire", [
        ["Land_Campfire_F", [0, 0, 0], 0, "lit"], ["Land_WoodPile_F", [1.8, 1, 0], 30, "static"],
        ["Land_Sleeping_bag_F", [2, -1.5, 0], 80, "static"], ["Land_Sleeping_bag_F", [-2, -1, 0], 280, "static"],
        ["Land_CampingChair_V1_F", [-1.5, 1.4, 0], 140, "static"]]],
    ["camp", [
        ["Land_TentA_F", [0, 4, 0], 0, "static"], ["Land_TentA_F", [4, 4, 0], 10, "static"], ["Land_Campfire_F", [2, 0, 0], 0, "lit"],
        ["Land_Sleeping_bag_F", [-1, 0, 0], 80, "static"], ["%BOX", [-3, 3, 0], 0, "sim"], ["Land_WaterBarrel_F", [6, 2, 0], 0, "static"]]],
    ["market", [
        ["Land_WoodenTable_large_F", [3, 0, 0], 90, "static"], ["Land_Sacks_heap_F", [3, 2.2, 0], 0, "static"],
        ["Land_Basket_F", [3, -0.3, 0], 0, "top"], ["Land_CratesWooden_F", [4.5, 2, 0], 20, "static"],
        ["Land_ChairPlastic_F", [2, -1.2, 0], 270, "static"], ["Land_Sack_F", [4, -1.5, 0], 0, "static"]]],
    ["trash", [
        ["Land_GarbageBags_F", [0, 0, 0], 0, "static"], ["Land_GarbagePallet_F", [1.5, 1, 0], 30, "static"],
        ["Land_BarrelTrash_F", [-1.2, 0.8, 0], 0, "static"], ["Land_Tyre_F", [2, -1, 0], 0, "static"]]],
    ["supply_dump", [
        ["Land_Pallet_MilBoxes_F", [0, 0, 0], 0, "static"], ["Land_Pallets_stack_F", [2.5, 0, 0], 0, "static"],
        ["%BOX", [-2, 1, 0], 0, "sim"], ["%BOX", [-2, -1, 0], 15, "sim"], ["Land_PaperBox_closed_F", [0, 2.5, 0], 0, "static"],
        ["CargoNet_01_box_F", [3, 3, 0], 0, "static"], ["%NET", [0, 1, 0], 0, "static"]]],
    ["sandbag_nest", [
        ["Land_BagFence_Round_F", [0, 1.5, 0], 180, "static"], ["Land_BagFence_Round_F", [-1.6, 0, 0], 90, "static"],
        ["Land_BagFence_Round_F", [1.6, 0, 0], 270, "static"]]],
    ["medical_point", [
        ["Land_TentA_F", [0, 3, 0], 0, "static"], ["Land_Stretcher_01_F", [2, 0, 0], 0, "static"],
        ["Land_CampingTable_F", [-2, 0, 0], 90, "static"], ["Land_FirstAidKit_01_closed_F", [0, 0, 0], 0, "top"],
        ["Land_PaperBox_closed_F", [-3, 2, 0], 0, "static"], ["Land_WaterBarrel_F", [3, 3, 0], 0, "static"]]]
];
AIZ9_needsSupport = ["fob", "command_post", "supply_dump", "medical_point", "checkpoint", "barricade", "sandbag_nest"];

// [template, anchor, sideName, force] -> {ok, key, objects, pos, dir}
//   anchor: ["pos", [x,y], dir] | ["building", key] (empty ground next to it, facing it) | ["inside", key] (ground floor)
AIZ9_fnc_composition = {
    params ["_tpl", "_anchor", ["_sideName", "west"], ["_force", false]];
    private _items = AIZ9_templates getOrDefault [toLower _tpl, []];
    if (_items isEqualTo []) exitWith { ["UNKNOWN_TEMPLATE", [["templates", keys AIZ9_templates]]] call AIZ9_fnc_fail };
    private _pos = []; private _dir = 0; private _inside = false;
    switch (_anchor select 0) do {
        case "pos": {
            private _q = _anchor select 1; _pos = [_q select 0, _q select 1, 0]; _dir = _anchor param [2, random 360];
        };
        case "building": {
            private _b = [_anchor select 1] call AIZ5_fnc_obj;
            if (isNull _b) exitWith {};
            private _r = (sizeOf typeOf _b) / 2;
            private _s = (getPosATL _b) findEmptyPosition [_r, _r + 30, "Land_Cargo_House_V1_F"];
            if (_s isEqualTo []) then { _s = (getPosATL _b) findEmptyPosition [_r, _r + 30, "C_Offroad_01_F"] };
            if (_s isNotEqualTo []) then { _pos = [_s select 0, _s select 1, 0]; _dir = _pos getDir _b };
        };
        case "inside": {
            private _b = [_anchor select 1] call AIZ5_fnc_obj;
            if (isNull _b) exitWith {};
            private _sp = (_b buildingPos -1) apply { [_x select 2, _x] };
            if (_sp isEqualTo []) exitWith {};
            _sp sort true;
            _pos = (_sp select 0) select 1; _dir = getDir _b; _inside = true;
        };
    };
    if (_pos isEqualTo []) exitWith { ["NO_ROOM_AT_ANCHOR"] call AIZ9_fnc_fail };
    if (surfaceIsWater _pos) exitWith { ["POSITION_IN_WATER"] call AIZ9_fnc_fail };
    if (!_force && {!_inside} && {(toLower _tpl) in AIZ9_needsSupport}) then {
        private _bld = (nearestObjects [_pos, ["House", "Building"], 45]) select { count (_x buildingPos -1) > 0 };
        if (_bld isEqualTo [] && {(_pos nearRoads 30) isEqualTo []}) then { _pos = [] };
    };
    if (_pos isEqualTo []) exitWith { ["OPEN_FIELD: a base/checkpoint must be next to buildings or a road - use a building or road anchor"] call AIZ9_fnc_fail };
    if (_inside) then {
        _items = _items select { (_x select 3) == "top" || {(_x select 0) in ["Land_CampingTable_F", "Land_CampingChair_V1_F", "Land_CampingTable_small_F", "%BOX", "Land_PaperBox_closed_F"]} };
        _items = _items apply { [_x select 0, (_x select 1) vectorMultiply 0.35, _x select 2, _x select 3] };
    };
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _sub = createHashMapFromArray [
        ["%FLAG", switch (_side) do { case east: {"Flag_CSAT_F"}; case independent: {"Flag_AAF_F"}; default {"Flag_NATO_F"} }],
        ["%BOX", switch (_side) do { case east: {"Box_East_Ammo_F"}; case independent: {"Box_IND_Ammo_F"}; default {"Box_NATO_Ammo_F"} }],
        ["%NET", switch (_side) do { case east: {"CamoNet_OPFOR_open_F"}; case independent: {"CamoNet_INDP_open_F"}; default {"CamoNet_BLUFOR_open_F"} }],
        // V010 templates
        ["%MORTAR", switch (_side) do { case east: {"O_Mortar_01_F"}; case independent: {"I_Mortar_01_F"}; default {"B_Mortar_01_F"} }],
        ["%AA", switch (_side) do { case east: {"O_static_AA_F"}; case independent: {"I_static_AA_F"}; default {"B_static_AA_F"} }],
        ["%HMG", switch (_side) do { case east: {"O_HMG_01_high_F"}; case independent: {"I_HMG_01_high_F"}; default {"B_HMG_01_high_F"} }]];
    private _objs = []; private _table = objNull;
    private _cs = cos _dir; private _sn = sin _dir;
    {
        _x params ["_cls", "_off", ["_dOff", 0], ["_mode", "static"]];
        _cls = _sub getOrDefault [_cls, _cls];
        if (isClass (configFile >> "CfgVehicles" >> _cls)) then {
            _off params ["_dx", "_dy", ["_dz", 0]];
            if (_mode == "top") then {
                if (!isNull _table) then {
                    private _o = createVehicle [_cls, _pos, [], 0, "CAN_COLLIDE"];
                    [_o, _table, _dx, _dy] call AIZ9_fnc_onTop;
                    _o setDir (_dir + _dOff);
                    _objs pushBack _o;
                };
            } else {
                private _wp = [(_pos select 0) + _dx * _cs + _dy * _sn, (_pos select 1) - _dx * _sn + _dy * _cs, (_pos select 2) + _dz];
                private _o = createVehicle [_cls, _wp, [], 0, "CAN_COLLIDE"];
                _o setDir (_dir + _dOff);
                _o setPosATL _wp;
                if (!_inside) then { _o setVectorUp (surfaceNormal _wp) };
                if (_mode == "static") then { _o enableSimulationGlobal false };
                if (_mode == "lit") then { _o inflame true };
                if ((toLower _cls) find "table" >= 0) then { _table = _o };
                _objs pushBack _o;
            };
        };
    } forEach _items;
    if (_objs isEqualTo []) exitWith { ["NO_OBJECTS_AVAILABLE"] call AIZ9_fnc_fail };
    private _main = _objs select 0;
    _main setVariable ["AIZ9_objs", _objs - [_main]];
    _main setVariable ["AIZ5_owned", true];
    { _x addCuratorEditableObjects [_objs, true] } forEach allCurators;
    createHashMapFromArray [["ok", true], ["key", [_main, "A"] call AIZ5_fnc_key], ["objects", count _objs],
        ["pos", [_pos] call AIZ9_fnc_xy], ["dir", round _dir], ["inside", _inside]]
};

// ------------------------------------------------------------------ sounds & music
AIZ9_soundFiles = createHashMapFromArray [
    ["radio_chatter", [["A3\Sounds_F\sfx\radio\ambient_radio2.wss", "A3\Sounds_F\sfx\radio\ambient_radio3.wss",
        "A3\Sounds_F\sfx\radio\ambient_radio4.wss", "A3\Sounds_F\sfx\radio\ambient_radio5.wss", "A3\Sounds_F\sfx\radio\ambient_radio8.wss"], 1.2, 45]],
    ["alarm", [["A3\Sounds_F\sfx\alarm_independent.wss", "A3\Sounds_F\sfx\alarm_opfor.wss", "A3\Sounds_F\sfx\alarm_blufor.wss"], 2, 700]],
    ["prayer_call", [["sounds\prayer_call.ogg"], 3, 1600]],
    ["church_bells", [["sounds\church_bells.ogg"], 3, 1300]],
    ["generator", [["sounds\generator.ogg"], 1, 60]]
];
// runs on every client: mission files ("sounds\...") are resolved on the client's own machine
AIZ9_fnc_soundLocal = {
    params ["_file", "_posASL", ["_vol", 1], ["_dist", 100]];
    private _f = if ((toLower _file) find "sounds\" == 0) then { getMissionPath _file } else { _file };
    playSound3D [_f, objNull, false, _posASL, _vol, 1, _dist, 0, true];
};
publicVariable "AIZ9_fnc_soundLocal";

// [kind | "file:sounds\x.ogg", [x,y], repeatEverySec (0 = once), forSec] -> {ok, id}
AIZ9_fnc_sound = {
    params ["_kind", "_pos", ["_every", 0], ["_for", 0]];
    private _spec = [];
    if ((toLower _kind) find "file:" == 0) then { _spec = [[_kind select [5]], 2, 400] } else { _spec = AIZ9_soundFiles getOrDefault [toLower _kind, []] };
    if (_spec isEqualTo []) exitWith { ["UNKNOWN_SOUND", [["sounds", keys AIZ9_soundFiles]]] call AIZ9_fnc_fail };
    _spec params ["_files", "_vol", "_dist"];
    _files = _files select { if ((toLower _x) find "sounds\" == 0) then { fileExists (getMissionPath _x) } else { true } };
    if (_files isEqualTo []) exitWith { ["NO_SOUND_FILE: put the .ogg into the mission's sounds folder (see sounds\README.txt)"] call AIZ9_fnc_fail };
    AIZ9_seq = AIZ9_seq + 1;
    private _id = format ["S%1", AIZ9_seq];
    AIZ9_sounds set [_id, true];
    private _asl = AGLToASL [_pos select 0, _pos select 1, 3];
    [_id, _files, _asl, _vol, _dist, _every, _for] spawn {
        params ["_id", "_files", "_asl", "_vol", "_dist", "_every", "_for"];
        private _end = time + (_for max 1);
        while { AIZ9_sounds getOrDefault [_id, false] } do {
            [selectRandom _files, _asl, _vol, _dist] remoteExec ["AIZ9_fnc_soundLocal", 0];
            if (_every <= 0 || {time > _end}) exitWith {};
            sleep (_every * (0.7 + random 0.6));
        };
        AIZ9_sounds deleteAt _id;
    };
    createHashMapFromArray [["ok", true], ["id", _id], ["files", count _files]]
};
AIZ9_fnc_stopSound = { params ["_id"]; AIZ9_sounds set [_id, false]; createHashMapFromArray [["ok", true]] };

// [mood calm|tension|action|stop] -> {ok, track}
AIZ9_fnc_music = {
    params [["_mood", "tension"]];
    _mood = toLower _mood;
    if (_mood == "stop") exitWith { [""] remoteExec ["playMusic", 0]; createHashMapFromArray [["ok", true], ["track", ""]] };
    private _want = switch (_mood) do { case "action": {["action", "combat"]}; case "calm": {["safe", "calm"]}; default {["stealth", "intro", "tension"]} };
    private _all = ("true" configClasses (configFile >> "CfgMusic")) apply { [configName _x, toLower getText (_x >> "theme"), getNumber (_x >> "duration")] };
    private _hit = _all select { (_x select 1) in _want && {(_x select 2) > 40} };
    if (_hit isEqualTo []) then { _hit = _all select { ((toLower (_x select 0)) find (if (_mood == "action") then {"lead"} else {"ambient"})) >= 0 } };
    if (_hit isEqualTo []) exitWith { ["NO_MUSIC"] call AIZ9_fnc_fail };
    private _t = (selectRandom _hit) select 0;
    [_t] remoteExec ["playMusic", 0];
    createHashMapFromArray [["ok", true], ["track", _t]]
};

// ------------------------------------------------------------------ ambient animations
AIZ9_anims = createHashMapFromArray [
    ["guard", ["GUARD", "WATCH1", "WATCH2"]], ["idle", ["STAND1", "STAND2"]], ["sit", ["SIT_LOW"]],
    ["briefing", ["BRIEFING", "LISTEN_BRIEFING", "LISTEN_BRIEFING"]], ["kneel", ["KNEEL"]],
    ["repair", ["REPAIR_VEH_KNEEL", "REPAIR_VEH_STAND"]], ["injured", ["PRONE_INJURED"]],
    ["civ_idle", ["STAND_U1", "STAND_U2", "STAND_U3"]], ["civ_sit", ["SIT_LOW_U"]]
];
// [target group/unit key, style] -> {ok, units}
AIZ9_fnc_ambientAnim = {
    params ["_t", ["_style", "idle"]];
    private _o = [_t] call AIZ8_fnc_target;
    if (isNull _o) exitWith { ["TARGET_NOT_FOUND"] call AIZ9_fnc_fail };
    private _us = (if (_o isEqualType grpNull) then { units _o } else { [_o] }) select { alive _x && {!isPlayer _x} && {vehicle _x == _x} };
    if (_us isEqualTo []) exitWith { ["NO_UNITS_ON_FOOT"] call AIZ9_fnc_fail };
    private _sets = AIZ9_anims getOrDefault [toLower _style, AIZ9_anims get "idle"];
    private _civ = (side group (_us select 0)) == civilian;
    if (_civ && {!((toLower _style) in ["civ_idle", "civ_sit", "injured"])}) then { _sets = AIZ9_anims get "civ_idle" };
    {
        if (_civ) then { [_x, selectRandom _sets, "ASIS"] call BIS_fnc_ambientAnim }
        else { [_x, selectRandom _sets, "ASIS", {false}, "COMBAT"] call BIS_fnc_ambientAnimCombat };
    } forEach (_us select [0, 8]);
    createHashMapFromArray [["ok", true], ["units", count (_us select [0, 8])], ["style", _style]]
};

// ------------------------------------------------------------------ aircraft pylons
AIZ9_pylonWords = createHashMapFromArray [
    ["at", ["agm", "scalpel", "skalpel", "dagr", "hellfire", "macer", "jian", "atgm", "_at_", "kh25", "vikhr"]],
    ["aa", ["_aa", "aa_", "zephyr", "sahr", "asraam", "falchion", "bim9", "aim9", "titan", "r73", "r77", "aim120", "amraam"]],
    ["rockets", ["rocket", "dar", "shrieker", "skyfire", "s8", "hydra", "zuni", "tratnyr", "_r_"]],
    ["bombs", ["bomb", "gbu", "lom", "kab", "cluster", "bl778", "mk82"]],
    ["guns", ["gun", "cannon", "gatling", "20mm", "30mm", "twin"]]
];
// [vehicle target, mode at|aa|cas|rockets|bombs|guns|empty|copy, copyFrom key, explicit magazines[]] -> {ok, pylons[]}
AIZ9_fnc_pylons = {
    params ["_t", ["_mode", "cas"], ["_from", ""], ["_mags", []]];
    private _v = [_t] call AIZ8_fnc_target;
    if (_v isEqualType grpNull) then { _v = vehicle leader _v };
    if (!isNull _v && {_v isKindOf "CAManBase"}) then { _v = vehicle _v };
    if (isNull _v) exitWith { ["VEHICLE_NOT_FOUND"] call AIZ9_fnc_fail };
    private _info = getAllPylonsInfo _v;
    if (_info isEqualTo []) exitWith { ["NO_PYLONS: this vehicle has no weapon pylons", [["vehicle", [_v] call AIZ5_fnc_dispName]]] call AIZ9_fnc_fail };
    _mode = toLower _mode;
    private _src = [];
    if (_mode == "copy") then {
        private _s = [_from] call AIZ8_fnc_target;
        if (!isNull _s && {!(_s isEqualType grpNull)}) then { _src = getPylonMagazines (vehicle _s) };
    };
    private _done = [];
    {
        _x params ["_idx", "_name", "_turret", "_cur"];
        private _compat = _v getCompatiblePylonMagazines _idx;
        private _pick = _cur;
        switch (true) do {
            case (_mode == "empty"): { _pick = "" };
            case (_mode == "copy"): { if (_forEachIndex < count _src) then { _pick = _src select _forEachIndex } };
            case (_mags isNotEqualTo []): { private _m = _mags select (_forEachIndex mod (count _mags)); if (_m in _compat) then { _pick = _m } };
            default {
                private _m = _mode;
                if (_mode == "cas") then { _m = if (_forEachIndex mod 2 == 0) then {"at"} else {"rockets"} };
                private _words = AIZ9_pylonWords getOrDefault [_m, []];
                private _hit = _compat select { private _c = toLower _x; (_words findIf { (_c find _x) >= 0 }) >= 0 };
                if (_hit isNotEqualTo []) then { _pick = _hit select 0 };
            };
        };
        if (_pick isEqualTo "" || {_pick in _compat}) then {
            [_v, [_idx, _pick, true, _turret]] remoteExec ["setPylonLoadout", _v];
            _done pushBack [_name, _pick];
        };
    } forEach _info;
    [_v, 1] remoteExec ["setVehicleAmmo", _v];
    createHashMapFromArray [["ok", true], ["vehicle", [_v] call AIZ5_fnc_dispName], ["pylons", _done apply { format ["%1=%2", _x select 0, _x select 1] }]]
};

// ------------------------------------------------------------------ time & weather
// [hour (-1 keep), minute, overcast (-1 keep), rain, fog, transitionSec] -> {ok, daytime}
AIZ9_fnc_environment = {
    params [["_h", -1], ["_m", 0], ["_ov", -1], ["_rain", -1], ["_fog", -1], ["_tr", 0]];
    if (_h >= 0) then {
        private _d = date;
        _d set [3, floor (_h min 23)]; _d set [4, floor (_m max 0 min 59)];
        setDate _d;
    };
    if (_ov >= 0) then { _tr setOvercast (_ov min 1); if (_tr <= 0) then { forceWeatherChange } };
    if (_rain >= 0) then { _tr setRain (_rain min 1) };
    if (_fog >= 0) then { _tr setFog (_fog min 1) };
    createHashMapFromArray [["ok", true], ["daytime", (round (daytime * 100)) / 100], ["date", date]]
};

// ------------------------------------------------------------------ players: heal, revive, respawn, stamina, Zeus
AIZ9_fnc_staminaLocal = {
    params ["_on"];
    AIZ9_staminaOn = _on;
    player enableStamina _on; player enableFatigue _on;
    if (isNil "AIZ9_staminaEH") then {
        AIZ9_staminaEH = player addEventHandler ["Respawn", { params ["_u"]; _u enableStamina AIZ9_staminaOn; _u enableFatigue AIZ9_staminaOn }];
    };
};
publicVariable "AIZ9_fnc_staminaLocal";

// [player name | "all", action heal|revive|respawn|stamina_off|stamina_on|zeus|unzeus] -> {ok, players}
AIZ9_fnc_playerState = {
    params ["_name", "_act"];
    _act = toLower _act;
    private _pls = if ((toLower _name) in ["all", "players", "everyone"]) then { allPlayers - entities "HeadlessClient_F" } else { [[_name] call AIZ5_fnc_player] select { !isNull _x } };
    if (_pls isEqualTo []) exitWith { ["PLAYER_NOT_FOUND"] call AIZ9_fnc_fail };
    private _bad = "";
    {
        private _u = _x;
        switch (_act) do {
            case "heal": { _u setDamage 0 };
            case "revive": { [_u, false] remoteExec ["setUnconscious", _u]; _u setDamage 0 };
            case "respawn": { if (alive _u) then { [_u] remoteExec ["forceRespawn", _u] } else { [0] remoteExec ["setPlayerRespawnTime", _u] } };
            case "stamina_off": { [false] remoteExec ["AIZ9_fnc_staminaLocal", _u] };
            case "stamina_on": { [true] remoteExec ["AIZ9_fnc_staminaLocal", _u] };
            case "zeus": {
                if (isNull (getAssignedCuratorLogic _u)) then {
                    if (isNil "AIZ9_curGroup") then { AIZ9_curGroup = createGroup sideLogic };
                    private _cur = AIZ9_curGroup createUnit ["ModuleCurator_F", [0, 0, 0], [], 0, "NONE"];
                    _cur setVariable ["Addons", 3, true];
                    _cur setVariable ["showNotification", false];
                    _u assignCurator _cur;
                    _cur addCuratorAddons activatedAddons;
                    _cur addCuratorEditableObjects [allUnits + vehicles, true];
                };
            };
            case "unzeus": { private _c = getAssignedCuratorLogic _u; if (!isNull _c) then { unassignCurator _c } };
            default { _bad = _act };
        };
    } forEach _pls;
    if (_bad isNotEqualTo "") exitWith { ["UNKNOWN_ACTION"] call AIZ9_fnc_fail };
    createHashMapFromArray [["ok", true], ["players", _pls apply { name _x }], ["action", _act]]
};

// ------------------------------------------------------------------ arsenal / supply boxes
// [[x,y], kind full|ammo|launchers|medical, side] -> {ok, vehicle}
AIZ9_fnc_arsenalBox = {
    params ["_pos", ["_kind", "full"], ["_sideName", "west"]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _cls = switch (toLower _kind) do {
        case "ammo": { switch (_side) do { case east: {"Box_East_Ammo_F"}; case independent: {"Box_IND_Ammo_F"}; default {"Box_NATO_Ammo_F"} } };
        case "launchers": { switch (_side) do { case east: {"Box_East_WpsLaunch_F"}; case independent: {"Box_IND_WpsLaunch_F"}; default {"Box_NATO_WpsLaunch_F"} } };
        case "medical": { "Box_NATO_Support_F" };
        default { "B_supplyCrate_F" };
    };
    if (!isClass (configFile >> "CfgVehicles" >> _cls)) then { _cls = "B_supplyCrate_F" };
    private _p = [_pos select 0, _pos select 1, 0];
    private _s = _p findEmptyPosition [0, 25, _cls];
    if (_s isEqualTo []) then { _s = _p };
    private _b = createVehicle [_cls, _s, [], 0, "NONE"];
    _b setVariable ["AIZ5_owned", true];
    if ((toLower _kind) == "full") then { ["AmmoboxInit", [_b, true]] remoteExec ["BIS_fnc_arsenal", 0, _b] };
    { _x addCuratorEditableObjects [[_b], true] } forEach allCurators;
    createHashMapFromArray [["ok", true], ["vehicle", [_b, "V"] call AIZ5_fnc_key], ["kind", _kind], ["pos", [_s] call AIZ9_fnc_xy]]
};

// ------------------------------------------------------------------ civilians / freed hostages
// [npc key, order get_in|get_out|follow|join|stay, vehicle target, player name] -> {ok}
AIZ9_fnc_civOrder = {
    params ["_k", "_order", ["_veh", ""], ["_pname", ""]];
    private _u = [_k] call AIZ8_fnc_target;
    if (_u isEqualType grpNull) then { _u = leader _u };
    if (isNull _u || {!alive _u}) exitWith { ["NPC_NOT_FOUND_OR_DEAD"] call AIZ9_fnc_fail };
    private _pl = if (_pname isEqualTo "") then { objNull } else { [_pname] call AIZ5_fnc_player };
    if (isNull _pl) then { private _ps = [allPlayers select { alive _x }, [_u], { _input0 distance _x }, "ASCEND"] call BIS_fnc_sortBy; if (_ps isNotEqualTo []) then { _pl = _ps select 0 } };
    _u setVariable ["AIZ9_err", ""];
    if (animationState _u find "acts_aidlpsitmstpssur" >= 0) then { [_u, ""] remoteExec ["switchMove", 0, _u] };
    { [_u, _x] remoteExec ["enableAI", _u] } forEach ["MOVE", "PATH", "ANIM"];
    _u setVariable ["AIZ9_follow", false];
    switch (toLower _order) do {
        case "get_in": {
            private _v = objNull;
            if (_veh isNotEqualTo "") then { _v = [_veh] call AIZ8_fnc_target };
            if (isNull _v && {!isNull _pl} && {vehicle _pl != _pl}) then { _v = vehicle _pl };
            if (isNull _v) then { private _vs = [_u nearEntities [["Car", "Tank", "Air", "Ship"], 60], [_u], { _input0 distance _x }, "ASCEND"] call BIS_fnc_sortBy; if (_vs isNotEqualTo []) then { _v = _vs select 0 } };
            if (isNull _v) exitWith { _u setVariable ["AIZ9_err", "NO_VEHICLE_NEAR"] };
            // V010: every free passenger seat (cargo, FFV and other turrets) - the old cargo-only count missed turret seats
            if (([_v] call AIZ10_fnc_freeSeats) isEqualTo []) exitWith { _u setVariable ["AIZ9_err", "VEHICLE_FULL"] };
            [[_u], true] remoteExec ["allowGetIn", _u];
            if (_u distance _v < 12) then { [_u, _v] call AIZ10_fnc_seatNow } else {
                [_u, _v] remoteExec ["assignAsCargo", _u]; [[_u], true] remoteExec ["orderGetIn", _u];
            };
        };
        case "get_out": { _u setVariable ["AIZ10_escort", objNull, true]; [_u] remoteExec ["unassignVehicle", _u]; [_u] remoteExec ["moveOut", _u] };
        case "join": { if (!isNull _pl) then { [_u] joinSilent (group _pl); _u setCaptive true } };
        case "stay": { _u setVariable ["AIZ10_escort", objNull, true]; doStop _u; if (!isNull _pl && {group _u == group _pl}) then { [_u] joinSilent (createGroup [civilian, true]) } };
        default {
            if (isNull _pl) exitWith {};
            if (!isNil "AIZ10_fnc_escort") exitWith { [_u, _pl] call AIZ10_fnc_escort };     // V010: boards vehicles with you
            _u setVariable ["AIZ9_follow", true];
            [_u, _pl] spawn {
                params ["_u", "_pl"];
                while { alive _u && {alive _pl} && {_u getVariable ["AIZ9_follow", false]} } do {
                    if (vehicle _pl != _pl && {_u distance _pl < 25} && {vehicle _u == _u}) then {
                        [_u, vehicle _pl] remoteExec ["assignAsCargo", _u]; [[_u], true] remoteExec ["orderGetIn", _u];
                    } else { if (vehicle _u == _u && {_u distance _pl > 4}) then { [_u, getPosATL _pl] remoteExec ["doMove", _u] } };
                    sleep 4;
                };
            };
        };
    };
    private _e = _u getVariable ["AIZ9_err", ""];
    if (_e isNotEqualTo "") exitWith { [_e] call AIZ9_fnc_fail };
    createHashMapFromArray [["ok", true], ["npc", _k], ["order", _order], ["name", _u getVariable ["AIZ5_name", name _u]]]
};

diag_log "AIZ9: loaded";
