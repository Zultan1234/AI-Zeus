/*
    AI ZEUS V008 - mission additions (server). Loaded after V7.
    General Zeus tools (one tool per KIND of job, not per vehicle):
      AIZ8_fnc_findClass    : "AH-6M", "little bird", "offroad", "ammo box"  -> best CfgVehicles classes (mods included)
      AIZ8_fnc_spawnVehicle : any vehicle/object, EMPTY or crewed, fuel/lock/direction
      AIZ8_fnc_spawnUnits   : any unit classes as one group with a posture
      AIZ8_fnc_setProps     : general property editor (fuel, damage, ammo, repair, lock, engine, captive, skill...)
      AIZ8_fnc_delete       : remove an object / group (and its crew)
      AIZ8_fnc_teleport     : move a player / unit / vehicle somewhere
      AIZ8_fnc_smite        : lightning (warning | lightning | wound | kill)
      AIZ8_fnc_rename       : a character's in-game name = registry name (V007 "Marek" was shown as "Nikos")
    Events (AIZ5_EVT type "killed"): players, agent-made entities, vehicles and civilians killed by players.
*/
if (!isServer) exitWith {};
if (!isNil "AIZ8_loaded") exitWith {};
AIZ8_loaded = true;

// ------------------------------------------------------------------ class search (cache built once, scheduled)
AIZ8_classes = [];
AIZ8_fnc_norm = {
    params ["_s"];
    private _o = [];
    { if ((_x >= 48 && _x <= 57) || (_x >= 97 && _x <= 122)) then { _o pushBack _x } } forEach (toArray (toLower _s));
    toString _o
};
[] spawn {
    private _list = [];
    {
        private _c = configName _x;
        private _dn = getText (_x >> "displayName");
        if (_dn isNotEqualTo "" && {!(_c isKindOf "Logic")} && {!(_c isKindOf "Bag_Base")}) then {
            private _kind = switch (true) do {
                case (_c isKindOf "CAManBase"): {"man"};
                case (_c isKindOf "Air"): {"air"};
                case (_c isKindOf "Ship"): {"boat"};
                case (_c isKindOf "LandVehicle"): {"land"};
                case (_c isKindOf "StaticWeapon"): {"static"};
                default {"object"};
            };
            _list pushBack [_c, _dn, [_dn] call AIZ8_fnc_norm, [_c] call AIZ8_fnc_norm, _kind, getNumber (_x >> "side")];
        };
    } forEach ("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles"));
    AIZ8_classes = _list;
    diag_log format ["AIZ8: class cache %1 entries", count _list];
};

// [text, kind any|vehicle|man|air|land|boat|static|object, max] -> [[class, displayName, kind], ...]
AIZ8_fnc_findClass = {
    params ["_text", ["_kind", "any"], ["_max", 5]];
    if (isClass (configFile >> "CfgVehicles" >> _text)) exitWith {
        [[_text, getText (configFile >> "CfgVehicles" >> _text >> "displayName"), "exact"]]
    };
    private _q = [_text] call AIZ8_fnc_norm;
    private _words = ((toLower _text) splitString " -_/,.") apply { [_x] call AIZ8_fnc_norm } select { count _x > 1 };
    private _scored = [];
    {
        private _i = _forEachIndex;
        _x params ["_c", "_dn", "_ndn", "_nc", "_k"];
        private _ok = switch (_kind) do {
            case "any": { true };
            case "vehicle": { _k in ["air", "land", "boat", "static"] };
            default { _k == _kind };
        };
        if (_ok) then {
            private _s = 0;
            if (_q isNotEqualTo "" && {(_ndn find _q) >= 0 || {(_nc find _q) >= 0}}) then { _s = _s + 100 };
            { if ((_ndn find _x) >= 0) then { _s = _s + 12 } else { if ((_nc find _x) >= 0) then { _s = _s + 8 } } } forEach _words;
            if (_s > 0) then { _scored pushBack [_s - ((count _ndn) / 20), _i] };
        };
    } forEach AIZ8_classes;
    _scored sort false;
    (_scored select [0, _max]) apply { private _e = AIZ8_classes select (_x select 1); [_e select 0, _e select 1, _e select 4] }
};

// ------------------------------------------------------------------ targets
// "V12" / "P3" / "N5" keys, "player:<name>", "vehicle_of:<name>", "nearest_vehicle:<name>"
AIZ8_fnc_target = {
    params ["_t"];
    private _low = toLower _t;
    if ((_low find "player:") == 0) exitWith { [_t select [7]] call AIZ5_fnc_player };
    if ((_low find "vehicle_of:") == 0) exitWith {
        private _p = [_t select [11]] call AIZ5_fnc_player;
        if (isNull _p || {vehicle _p == _p}) then { objNull } else { vehicle _p }
    };
    if ((_low find "nearest_vehicle:") == 0) exitWith {
        private _p = [_t select [16]] call AIZ5_fnc_player;
        if (isNull _p) exitWith { objNull };
        private _vs = (_p nearEntities [["LandVehicle", "Air", "Ship", "StaticWeapon"], 80]) apply { [_p distance _x, _x] };
        _vs sort true;
        if (_vs isEqualTo []) then { objNull } else { (_vs select 0) select 1 }
    };
    [_t] call AIZ5_fnc_obj
};

// ------------------------------------------------------------------ spawn vehicle / object
// [class, [x,y], crew none|ai, side, dir, fuel, locked, hidden] -> {ok, vehicle, name, class, pos, crew}
AIZ8_fnc_spawnVehicle = {
    params ["_cls", "_pos", ["_crew", "none"], ["_sideName", "west"], ["_dir", -1], ["_fuel", 1], ["_locked", false]];
    if (!isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_CLASS"], ["class", _cls]] };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) > 90) exitWith { createHashMapFromArray [["ok", false], ["code", "UNIT_BUDGET"]] };
    private _p = [_pos select 0, _pos select 1, 0];
    private _spot = _p findEmptyPosition [0, 60, _cls];
    if (_spot isEqualTo []) then { _spot = _p };
    if (surfaceIsWater _spot && {!(_cls isKindOf "Ship")}) exitWith { createHashMapFromArray [["ok", false], ["code", "POSITION_IN_WATER"]] };
    private _flying = (_crew == "ai") && {_cls isKindOf "Air"} && {(_p distance2D (call AIZ5_fnc_base)) > 3000};
    private _v = createVehicle [_cls, _spot, [], 0, if (_flying) then {"FLY"} else {"NONE"}];
    if (isNull _v) exitWith { createHashMapFromArray [["ok", false], ["code", "CREATE_FAILED"]] };
    _v setDir (if (_dir < 0) then { random 360 } else { _dir });
    if (!_flying) then { _v setPosATL [_spot select 0, _spot select 1, 0]; _v setVelocity [0, 0, 0] };
    _v setFuel (_fuel max 0 min 1);
    if (_locked) then { _v lock 2 };
    if (_crew == "ai") then {
        createVehicleCrew _v;
        private _s = [_sideName] call AIZ5_fnc_sideOf;
        if ((side group driver _v) != _s && {!isNull (driver _v)}) then {
            private _g = createGroup [_s, true];
            (crew _v) joinSilent _g;
        };
        { _x setVariable ["AIZ5_owned", true] } forEach (crew _v);
    };
    _v setVariable ["AIZ5_owned", true];
    { _x addCuratorEditableObjects [[_v] + (crew _v), true] } forEach allCurators;
    private _vp = getPosATL _v;
    createHashMapFromArray [["ok", true], ["vehicle", [_v, "V"] call AIZ5_fnc_key], ["name", [_v] call AIZ5_fnc_dispName],
        ["class", _cls], ["pos", [round (_vp select 0), round (_vp select 1)]], ["crew", count (crew _v)],
        ["group", if ((count crew _v) > 0) then { [group ((crew _v) select 0), "P"] call AIZ5_fnc_key } else {""}]]
};

// ------------------------------------------------------------------ spawn units (any classes) as one group
// [classes[], side, [x,y], posture, radius, hidden] -> {ok, group, units, pos, skippedVisible}
AIZ8_fnc_spawnUnits = {
    params ["_classes", ["_sideName", "east"], "_pos", ["_posture", "defend"], ["_radius", 60], ["_hidden", true]];
    _classes = (_classes select [0, 12]) select { isClass (configFile >> "CfgVehicles" >> _x) && {_x isKindOf "CAManBase"} };
    if (_classes isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_VALID_UNIT_CLASSES"]] };
    if ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + (count _classes) > 90) exitWith { createHashMapFromArray [["ok", false], ["code", "UNIT_BUDGET"]] };
    private _p = [_pos select 0, _pos select 1, 0];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    private _hostile = (_side getFriend (call AIZ3_fnc_playerSide)) < 0.6;
    private _spots = [];
    if (_posture == "garrison") then {
        { _spots append (_x buildingPos -1) } forEach (nearestObjects [_p, ["House"], _radius]);
        _spots = _spots call BIS_fnc_arrayShuffle;
    };
    private _grp = createGroup [_side, true];
    private _made = 0; private _skipped = 0;
    {
        private _spot = if (_spots isNotEqualTo []) then { _spots deleteAt 0 } else { _p getPos [random (_radius * 0.5), random 360] };
        if (_hostile && {_hidden} && {([_spot] call AIZ3_fnc_visibleCount) > 0}) then { _skipped = _skipped + 1 } else {
            private _u = _grp createUnit [_x, _spot, [], 0, "CAN_COLLIDE"];
            _u setPosATL _spot;
            _u setVariable ["AIZ5_owned", true];
            _u setSkill AIZ3_skill;
            _made = _made + 1;
        };
    } forEach _classes;
    if (_made == 0) exitWith { deleteGroup _grp; createHashMapFromArray [["ok", false], ["code", if (_skipped > 0) then {"ALL_SPOTS_VISIBLE_TO_PLAYERS"} else {"NO_UNITS_CREATED"}]] };
    switch (_posture) do {
        case "garrison": { { doStop _x; _x disableAI "PATH" } forEach (units _grp) };
        case "patrol":   { [_grp, _p, _radius max 50] call BIS_fnc_taskPatrol };
        case "ambush":   { _grp setBehaviour "STEALTH"; _grp setCombatMode "YELLOW"; { _x setUnitPos "MIDDLE"; doStop _x } forEach (units _grp) };
        case "hold":     { { doStop _x } forEach (units _grp) };
        default          { [_grp, _p] call BIS_fnc_taskDefend };
    };
    { _x addCuratorEditableObjects [units _grp, true] } forEach allCurators;
    createHashMapFromArray [["ok", true], ["group", [_grp, "P"] call AIZ5_fnc_key], ["units", _made], ["skippedVisible", _skipped],
        ["pos", [round (_p select 0), round (_p select 1)]]]
};

// ------------------------------------------------------------------ property editor
// [target, props hashmap] -> {ok, applied[], target}
AIZ8_fnc_setProps = {
    params ["_t", "_props"];
    private _o = [_t] call AIZ8_fnc_target;
    if (isNull _o) exitWith { createHashMapFromArray [["ok", false], ["code", "TARGET_NOT_FOUND"], ["target", _t]] };
    private _objs = if (_o isEqualType grpNull) then { units _o } else { [_o] };
    private _applied = [];
    {
        private _k = toLower _x; private _v = _y;
        {
            private _e = _x;
            switch (_k) do {
                case "fuel":        { _e setFuel (_v max 0 min 1) };
                case "refuel":      { if (_v) then { _e setFuel 1 } };
                case "damage":      { _e setDamage (_v max 0 min 1) };
                case "repair":      { if (_v) then { _e setDamage 0 } };
                case "heal":        { if (_v) then { if (isNil "AIZ29_fnc_heal") then { _e setDamage 0 } else { [_e] call AIZ29_fnc_heal } } };
                case "ammo":        { _e setVehicleAmmo (_v max 0 min 1) };
                case "rearm":       { if (_v) then { _e setVehicleAmmo 1 } };
                case "locked":      { _e lock (if (_v) then {2} else {0}) };
                case "engine":      { _e engineOn _v };
                case "captive":     { _e setCaptive _v };
                case "allowdamage": { _e allowDamage _v };
                case "skill":       { _e setSkill (_v max 0 min 1) };
                case "hidden":      { _e hideObjectGlobal _v };
                case "simulation":  { _e enableSimulationGlobal _v };
                default {};
            };
        } forEach _objs;
        if (_k in ["fuel", "refuel", "damage", "repair", "heal", "ammo", "rearm", "locked", "engine", "captive", "allowdamage", "skill", "hidden", "simulation"]) then { _applied pushBack _k };
        if (_o isEqualType grpNull) then {
            switch (_k) do {
                case "behaviour":  { _o setBehaviour _v; _applied pushBack _k };
                case "combatmode": { _o setCombatMode _v; _applied pushBack _k };
                case "speedmode":  { _o setSpeedMode _v; _applied pushBack _k };
                default {};
            };
        };
    } forEach _props;
    createHashMapFromArray [["ok", _applied isNotEqualTo []], ["applied", _applied], ["code", if (_applied isEqualTo []) then {"NOTHING_APPLIED"} else {""}],
        ["target", if (_o isEqualType grpNull) then { [_o, "P"] call AIZ5_fnc_key } else { [_o] call AIZ5_fnc_dispName }]]
};

// ------------------------------------------------------------------ delete / teleport
AIZ8_fnc_delete = {
    params ["_t"];
    private _o = [_t] call AIZ8_fnc_target;
    if (isNull _o) exitWith { createHashMapFromArray [["ok", false], ["code", "TARGET_NOT_FOUND"]] };
    if (_o isEqualType grpNull) exitWith { private _n = count units _o; { deleteVehicle _x } forEach (units _o); createHashMapFromArray [["ok", true], ["removed", _n]] };
    if (isPlayer _o) exitWith { createHashMapFromArray [["ok", false], ["code", "CANNOT_DELETE_PLAYER"]] };
    private _extra = _o getVariable ["AIZ9_objs", []];            // V009: compositions / intel tables go with their main object
    { deleteVehicle _x } forEach _extra;
    private _n = 1 + (count _extra) + count ((crew _o) select { !isPlayer _x });
    { if (!isPlayer _x) then { deleteVehicle _x } } forEach (crew _o);
    deleteVehicle _o;
    createHashMapFromArray [["ok", true], ["removed", _n]]
};

// [target, [x,y]] - players are moved on their own machine (setPos needs a local argument)
AIZ8_fnc_teleport = {
    params ["_t", "_pos"];
    private _o = [_t] call AIZ8_fnc_target;
    if (_o isEqualType grpNull) then { _o = leader _o };
    if (isNull _o) exitWith { createHashMapFromArray [["ok", false], ["code", "TARGET_NOT_FOUND"]] };
    private _v = vehicle _o;
    private _was = getPosATL _v;
    _v setVariable ["AIZ11_prev", [_was select 0, _was select 1, 0], true];      // V011: "put it back where it was"
    private _p = [_pos select 0, _pos select 1, 0];
    private _spot = _p findEmptyPosition [0, 40, typeOf _v];
    if (_spot isEqualTo []) then { _spot = _p };
    if (surfaceIsWater _spot) exitWith { createHashMapFromArray [["ok", false], ["code", "POSITION_IN_WATER"]] };
    [_v, [_spot select 0, _spot select 1, 0]] remoteExec ["setPosATL", _v];
    createHashMapFromArray [["ok", true], ["moved", [_v] call AIZ5_fnc_dispName], ["pos", [round (_spot select 0), round (_spot select 1)]]]
};

// ------------------------------------------------------------------ lightning
AIZ8_fnc_boltFx = {
    params ["_pos"];
    private _l = (selectRandom ["Lightning1_F", "Lightning2_F"]) createVehicleLocal _pos;
    _l setPosATL _pos; _l setDir (random 360);
    private _light = "#lightpoint" createVehicleLocal (_pos vectorAdd [0, 0, 10]);
    _light setLightBrightness 12; _light setLightAmbient [0.05, 0.05, 0.1]; _light setLightColor [1, 1, 2];
    sleep 0.15; deleteVehicle _light;
    sleep 0.8; deleteVehicle _l;
};
publicVariable "AIZ8_fnc_boltFx";

// [target, mode warning|lightning|wound|kill] -> {ok, mode, target}
AIZ8_fnc_smite = {
    params ["_t", ["_mode", "warning"]];
    private _o = [_t] call AIZ8_fnc_target;
    if (_o isEqualType grpNull) then { _o = leader _o };
    if (isNull _o || {!alive _o}) exitWith { createHashMapFromArray [["ok", false], ["code", "TARGET_NOT_FOUND_OR_DEAD"]] };
    _mode = toLower _mode;
    private _at = getPosATL _o;
    if (_mode == "warning") then { _at = _o getPos [8 + random 6, random 360]; _at set [2, 0] };
    [_at] remoteExec ["AIZ8_fnc_boltFx", 0];
    playSound3D [format ["A3\Sounds_F\ambient\thunder\thunder_0%1.wss", 1 + floor random 6], objNull, false, AGLToASL _at, 5, 1, 1500];
    switch (_mode) do {
        case "lightning": { private _b = createVehicle ["LightningBolt", _at, [], 0, "CAN_COLLIDE"]; _b setPosATL _at; _b setDamage 1 };
        case "wound": { _o setDamage ((damage _o) max 0.6) };
        case "kill": { _o setDamage 1 };
        default {};
    };
    createHashMapFromArray [["ok", true], ["mode", _mode], ["target", [_o] call AIZ5_fnc_dispName]]
};

// ------------------------------------------------------------------ names
AIZ8_fnc_rename = {
    params ["_key", "_name"];
    private _u = [_key] call AIZ5_fnc_obj;
    if (isNull _u || {!(_u isEqualType objNull)}) exitWith { createHashMapFromArray [["ok", false], ["code", "NOT_FOUND"]] };
    _u setVariable ["AIZ5_name", _name, true];
    _u setName _name;
    createHashMapFromArray [["ok", true], ["npc", _key], ["name", _name]]
};

// ------------------------------------------------------------------ real events: who died / what was destroyed
addMissionEventHandler ["EntityKilled", {
    params ["_unit", "_killer", "_instigator"];
    if (!isNil "AIZ12_journalOn") exitWith {};          // V012: the combat journal reports kills (with weapon, range, hit)
    if (isNull _instigator) then { _instigator = _killer };
    private _key = _unit getVariable ["AIZ5_key", ""];
    private _isMan = _unit isKindOf "CAManBase";
    private _civ = _isMan && {(side group _unit) == civilian || {(getNumber (configFile >> "CfgVehicles" >> typeOf _unit >> "side")) == 3}};
    private _report = isPlayer _unit || {_key isNotEqualTo ""} || {!_isMan} || {_civ && {isPlayer _instigator}};
    if (!_report) exitWith {};
    private _p = getPosATL _unit;
    ["killed", createHashMapFromArray [
        ["key", _key], ["name", _unit getVariable ["AIZ5_name", if (_isMan) then { name _unit } else { [_unit] call AIZ5_fnc_dispName }]],
        ["kind", if (_isMan) then {"man"} else {"vehicle"}], ["player", isPlayer _unit], ["civilian", _civ],
        ["by", if (isNull _instigator) then {""} else { name _instigator }], ["byPlayer", isPlayer _instigator],
        ["pos", [round (_p select 0), round (_p select 1)]]]] call AIZ5_fnc_event;
}];

diag_log "AIZ8: loaded";
