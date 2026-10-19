/*
    AI ZEUS  -  LEGACY ACTION LIBRARY  (v1 functions, preserved verbatim)
    ------------------------------------------------------------------
    This is your original aizeus_init.sqf function library, with the
    exporter loop, the chat handler and the command importer removed
    (those now live in aizeus_init.sqf / aizeus_bridge).

    It is loaded FIRST. The v2 modules load afterwards and override the
    handful of functions that are now terrain-aware:

        AIZEUS_fnc_safePos      -> aizeus_world.sqf   (LOS + water + slope aware)
        AIZEUS_fnc_spawnInf     -> aizeus_actions.sqf (spot-based)
        AIZEUS_fnc_spawnVeh     -> aizeus_actions.sqf (road-aware)
        AIZEUS_fnc_townPos      -> aizeus_world.sqf   (gazetteer-based)
        AIZEUS_fnc_terrainReport-> aizeus_world.sqf   (full spatial model)
        AIZEUS_fnc_assetReport  -> aizeus_world.sqf

    Everything else here (garrison, arsenal, crate, artillery, smoke,
    flare, weather, timeSkip, teleport, mountWeapon, withdraw,
    markEnemies, setSkill, giveLauncher, carBomb, civilians, say...)
    stays exactly as you wrote it and is still callable by the AI.
*/

if (!isServer) exitWith {};

// ---------------- Core helpers ----------------

AIZEUS_fnc_liveCount = {
    AIZEUS_spawned = AIZEUS_spawned select {alive _x};
    count AIZEUS_spawned
};

AIZEUS_fnc_playersCenter = {
    private _c = [0,0,0];
    private _pl = allPlayers select {alive _x};
    if (count _pl == 0) exitWith {[0,0,0]};
    { _c = _c vectorAdd (getPosATL _x) } forEach _pl;
    _c vectorMultiply (1 / (count _pl))
};

AIZEUS_fnc_safePos = {
    params ["_pos"];
    private _p = [_pos, 0, 250, 8, 0, 0.6, 0] call BIS_fnc_findSafePos;
    private _idx = allPlayers findIf {alive _x && {_x distance2D _p < AIZEUS_minSpawnDist}};
    if (_idx > -1) then {
        private _pl  = allPlayers select _idx;
        private _dir = _pl getDir _p;
        _p = _pl getPos [AIZEUS_minSpawnDist + 150, _dir];
    };
    _p
};

// Returns [width, length, height] of any object, using its real bounding box.
AIZEUS_fnc_dims = {
    params ["_obj"];
    private _bb  = boundingBoxReal _obj;
    private _min = _bb select 0;
    private _max = _bb select 1;
    [
        (_max select 0) - (_min select 0),
        (_max select 1) - (_min select 1),
        (_max select 2) - (_min select 2)
    ]
};

// ---------------- Side-aware class helpers ----------------
// Everything below used to be hardcoded to CSAT ("O_...") classnames no matter
// what side was requested, which is why "spawn friendlies" never actually
// produced friendly (west) troops - the group's side was right but the models
// and gear were always the enemy faction's. These helpers pick classnames for
// whichever side was asked for and verify with isClass before using them, so
// a guessed classname that doesn't exist on this game version can never throw
// a scripting error - it just falls back to the CSAT set, which is always
// present in vanilla Arma 3.
AIZEUS_fnc_sidePrefix = {
    params [["_side", east]];
    switch (_side) do {
        case west:        {"B_"};
        case independent: {"I_"};
        default           {"O_"};
    };
};

AIZEUS_fnc_infClasses = {
    params [["_side", east]];
    private _prefix   = [_side] call AIZEUS_fnc_sidePrefix;
    private _suffixes = ["Soldier_TL_F","Soldier_F","Soldier_AR_F","Soldier_LAT_F","Soldier_GL_F","medic_F","soldier_M_F"];
    private _out = [];
    {
        private _cls = _prefix + _x;
        if (isClass (configFile >> "CfgVehicles" >> _cls)) then { _out pushBack _cls };
    } forEach _suffixes;
    if (_out isEqualTo []) then {
        _out = ["O_Soldier_TL_F","O_Soldier_F","O_Soldier_AR_F","O_Soldier_LAT_F","O_Soldier_GL_F","O_medic_F","O_soldier_M_F"];
    };
    _out
};

AIZEUS_fnc_vehClass = {
    params [["_side", east], ["_type","mrap"]];
    private _cls = "";
    if (toLower _type == "apc") then {
        _cls = switch (_side) do {
            case west:        {"B_APC_Wheeled_01_cannon_F"};
            case independent: {"I_APC_Wheeled_03_cannon_F"};
            default           {"O_APC_Wheeled_02_rcws_v2_F"};
        };
    } else {
        _cls = switch (_side) do {
            case west:        {"B_MRAP_01_hmg_F"};
            case independent: {"I_MRAP_03_hmg_F"};
            default           {"O_MRAP_02_hmg_F"};
        };
    };
    if (!(isClass (configFile >> "CfgVehicles" >> _cls))) then {
        _cls = ["O_MRAP_02_hmg_F", "O_APC_Wheeled_02_rcws_v2_F"] select (toLower _type == "apc");
    };
    _cls
};

// weapon: at|rpg|mg|hmg|mortar -> a real static weapon object for that side
AIZEUS_fnc_staticClass = {
    params [["_side", east], ["_weapon","at"]];
    private _prefix = [_side] call AIZEUS_fnc_sidePrefix;
    _weapon = toLower _weapon;
    private _suffix = "static_AT_F";
    if (_weapon in ["mg","hmg"]) then { _suffix = "HMG_01_F" };
    if (_weapon == "mortar") then { _suffix = "Mortar_01_F" };
    private _cls = _prefix + _suffix;
    if (!(isClass (configFile >> "CfgVehicles" >> _cls))) then { _cls = "O_" + _suffix; };
    if (!(isClass (configFile >> "CfgVehicles" >> _cls))) then { _cls = "O_Mortar_01_F"; };
    _cls
};

// Nearest vehicle to the players in a category: any|car|truck|heli|plane|armor
AIZEUS_fnc_nearVehicle = {
    params [["_category","any"], ["_radius",150]];
    private _c = call AIZEUS_fnc_playersCenter;
    private _vics = (_c nearEntities [["Car","Truck","Tank","Helicopter","Plane","Wheeled_APC_F"], _radius]) select {alive _x};
    if (toLower _category != "any") then {
        _vics = _vics select {
            switch (toLower _category) do {
                case "heli":  { _x isKindOf "Helicopter" };
                case "plane": { _x isKindOf "Plane" };
                case "truck": { _x isKindOf "Truck" };
                case "car":   { (_x isKindOf "Car") && {!(_x isKindOf "Truck")} };
                case "armor": { (_x isKindOf "Tank") || {_x isKindOf "Wheeled_APC_F"} };
                default { true };
            }
        };
    };
    if (_vics isEqualTo []) exitWith { objNull };
    private _best = objNull;
    private _bd   = 1e9;
    { private _d = _c distance _x; if (_d < _bd) then { _bd = _d; _best = _x }; } forEach _vics;
    _best
};

// ---------------- Spawning ----------------

AIZEUS_fnc_spawnInf = {
    params ["_side", "_size", "_pos", ["_behavior","patrol"]];
    private _live = call AIZEUS_fnc_liveCount;
    if (_live >= AIZEUS_maxUnits) exitWith {
        diag_log "AIZEUS: unit cap reached, infantry spawn skipped";
    };
    _size = 1 max (_size min (AIZEUS_maxUnits - _live));

    private _classes = [_side] call AIZEUS_fnc_infClasses;
    private _p   = [_pos] call AIZEUS_fnc_safePos;
    private _grp = createGroup [_side, true];
    for "_i" from 1 to _size do {
        private _u = _grp createUnit [_classes select ((_i - 1) mod (count _classes)), _p, [], 10, "FORM"];
        _u setSkill AIZEUS_skill;
        AIZEUS_spawned pushBack _u;
    };

    switch (toLower _behavior) do {
        case "attack":  { [_grp, call AIZEUS_fnc_playersCenter] call BIS_fnc_taskAttack; };
        case "defend":  { [_grp, _p] call BIS_fnc_taskDefend; };
        default         { [_grp, _p, 300] call BIS_fnc_taskPatrol; };
    };
    diag_log format ["AIZEUS: spawned %1 infantry at %2 (%3)", _size, _p, _behavior];
};

AIZEUS_fnc_spawnVeh = {
    params ["_side", "_type", "_pos", ["_behavior","patrol"]];
    private _live = call AIZEUS_fnc_liveCount;
    if (_live + 3 > AIZEUS_maxUnits) exitWith {
        diag_log "AIZEUS: unit cap reached, vehicle spawn skipped";
    };
    private _class = [_side, _type] call AIZEUS_fnc_vehClass;
    private _p = [_pos] call AIZEUS_fnc_safePos;
    private _res = [_p, random 360, _class, _side] call BIS_fnc_spawnVehicle;
    _res params ["_veh", "_crew", "_grp"];
    { _x setSkill AIZEUS_skill; AIZEUS_spawned pushBack _x } forEach _crew;

    switch (toLower _behavior) do {
        case "attack": { [_grp, call AIZEUS_fnc_playersCenter] call BIS_fnc_taskAttack; };
        default        { [_grp, _p, 600] call BIS_fnc_taskPatrol; };
    };
    diag_log format ["AIZEUS: spawned vehicle %1 at %2 (%3)", _class, _p, _behavior];
};

// ---------------- Terrain awareness ----------------

AIZEUS_fnc_townPos = {
    if (AIZEUS_lastTownPos isNotEqualTo [0,0,0]) exitWith { AIZEUS_lastTownPos };
    private _center = call AIZEUS_fnc_playersCenter;
    private _locs = nearestLocations [_center, ["NameCityCapital","NameCity","NameVillage","NameLocal"], 2000];
    if (count _locs > 0) exitWith { locationPosition (_locs select 0) };
    _center
};

AIZEUS_fnc_terrainReport = {
    private _players = allPlayers select {alive _x};
    if (_players isEqualTo []) exitWith {""};
    private _center = call AIZEUS_fnc_playersCenter;

    private _locs = nearestLocations [
        _center,
        ["NameCityCapital","NameCity","NameVillage","NameLocal","Hill","Mount","Airport"],
        1500
    ];
    // Terrain features like Hill/Mount often have no name at all - skip those so
    // the AI never gets fed a blank place name (that's what caused "near  (Mount)").
    _locs = _locs select { (text _x) isNotEqualTo "" };
    private _placeName = "open country";
    private _placeType = "none";
    private _townPos   = _center;
    if (count _locs > 0) then {
        private _loc = _locs select 0;
        _placeName = text _loc;
        _placeType = type _loc;
        _townPos   = locationPosition _loc;
    };

    private _bldgs = nearestTerrainObjects [_center, ["HOUSE","BUILDING","CHURCH"], 250];
    private _enter = _bldgs select { (count (_x buildingPos -1)) > 0 };

    private _roads  = _center nearRoads 200;
    private _onRoad = isOnRoad _center;

    private _waterHits = 0;
    for "_i" from 0 to 7 do {
        private _s = [_center, 200, _i * 45] call BIS_fnc_relPos;
        if (surfaceIsWater _s) then { _waterHits = _waterHits + 1 };
    };
    private _coast = "inland";
    if (_waterHits >= 8) then { _coast = "in/at water" } else {
        if (_waterHits > 0) then { _coast = "coastal" };
    };

    private _veg = count (nearestTerrainObjects [_center, ["TREE","SMALL TREE","BUSH"], 150]);
    private _cover = "open";
    if (_veg > 40) then { _cover = "dense/forest" } else {
        if (_veg > 8) then { _cover = "moderate" };
    };

    private _hmin = 99999;
    private _hmax = -99999;
    for "_i" from 0 to 7 do {
        private _sp = [_center, 120, _i * 45] call BIS_fnc_relPos;
        private _h  = getTerrainHeightASL _sp;
        _hmin = _hmin min _h;
        _hmax = _hmax max _h;
    };
    private _relief = _hmax - _hmin;
    private _ground = "flat";
    if (_relief > 40) then { _ground = "steep/hilly" } else {
        if (_relief > 12) then { _ground = "rolling" };
    };

    AIZEUS_lastTownPos  = _townPos;
    AIZEUS_lastTownName = _placeName;

    format [
        "near %1 (%2); %3; %4 ground; %5 cover; buildings=%6 (enterable=%7); roads=%8; onRoad=%9; townPos=%10",
        _placeName, _placeType, _coast, _ground, _cover,
        count _bldgs, count _enter, count _roads, _onRoad, (_townPos apply {round _x})
    ]
};

// Compact JSON of usable things near the players, so the AI can judge
// whether a player's request is actually possible.
AIZEUS_fnc_assetReport = {
    private _players = allPlayers select {alive _x};
    if (_players isEqualTo []) exitWith {""};
    private _c = call AIZEUS_fnc_playersCenter;

    private _vics = (_c nearEntities [["Car","Truck","Tank","Helicopter","Plane","Wheeled_APC_F"], 150]) select {alive _x};
    private _vlist = [];
    {
        private _cat = "car";
        if (_x isKindOf "Truck") then { _cat = "truck" };
        if (_x isKindOf "Helicopter") then { _cat = "heli" };
        if (_x isKindOf "Plane") then { _cat = "plane" };
        if ((_x isKindOf "Tank") || {_x isKindOf "Wheeled_APC_F"}) then { _cat = "armor" };
        _vlist pushBack [_cat, round (_c distance _x), (count crew _x == 0)];
    } forEach _vics;

    private _plLaunch = 0;
    { if (secondaryWeapon _x != "") then { _plLaunch = _plLaunch + 1 } } forEach _players;

    private _statics = count ((_c nearEntities [["StaticWeapon"], 150]) select {alive _x});
    private _civs    = count ((_c nearEntities [["Man"], 150]) select {alive _x && {side _x == civilian}});

    format [
        '{"vehicles":%1,"playerLaunchers":%2,"staticWeapons":%3,"civilians":%4}',
        str _vlist, _plLaunch, _statics, _civs
    ]
};

// ---------------- Garrison ----------------

AIZEUS_fnc_garrison = {
    params ["_side", "_size", "_pos", ["_radius", 120]];
    private _live = call AIZEUS_fnc_liveCount;
    if (_live >= AIZEUS_maxUnits) exitWith {
        diag_log "AIZEUS: unit cap reached, garrison skipped";
    };
    _size = 1 max (_size min (AIZEUS_maxUnits - _live));

    private _buildings = nearestTerrainObjects [_pos, ["HOUSE","BUILDING","CHURCH"], _radius];
    private _slots = [];
    { { _slots pushBack _x } forEach (_x buildingPos -1); } forEach _buildings;

    private _safeGap = 50;
    _slots = _slots select {
        private _s = _x;
        (allPlayers findIf {alive _x && {_x distance _s < _safeGap}}) < 0
    };

    if (_slots isEqualTo []) exitWith {
        diag_log format ["AIZEUS: no usable building positions within %1m of %2 - falling back to a defend spawn", _radius, _pos];
        [_side, _size, _pos, "defend"] call AIZEUS_fnc_spawnInf;
    };

    _slots = _slots call BIS_fnc_arrayShuffle;
    _size  = _size min (count _slots);

    private _classes = [_side] call AIZEUS_fnc_infClasses;
    private _grp = createGroup [_side, true];
    for "_i" from 1 to _size do {
        private _slot = _slots select (_i - 1);
        private _u = _grp createUnit [_classes select ((_i - 1) mod (count _classes)), _slot, [], 0, "CAN_COLLIDE"];
        _u setPosATL _slot;
        _u setDir (random 360);
        _u setSkill AIZEUS_skill;
        _u setUnitPos "AUTO";
        doStop _u;
        _u disableAI "PATH";
        AIZEUS_spawned pushBack _u;
    };
    _grp setBehaviourStrong "COMBAT";
    _grp setCombatMode "RED";
    diag_log format ["AIZEUS: garrisoned %1 soldiers across %2 building positions near %3", _size, count _slots, _pos];
};

AIZEUS_fnc_garrisonTown = {
    params [["_side", east], ["_size", 8], ["_radius", 150]];
    private _pos = call AIZEUS_fnc_townPos;
    [_side, _size, _pos, _radius] call AIZEUS_fnc_garrison;
};

// ---------------- Talking (fixes the "always HQ" problem) ----------------
// The ONLY talking function. "_name" is WHOEVER is speaking.
// HQ is just one possible name; civilians/characters use their own name.
//   ["HQ", "Armour inbound."] call AIZEUS_fnc_say;                      -> radio
//   ["Old Yiannis", "They took my truck!", "speech"] call AIZEUS_fnc_say;
AIZEUS_fnc_say = {
    params ["_name", "_text", ["_channel", "auto"]];

    if (toLower _channel == "auto") then {
        _channel = if ((toUpper _name) == "HQ") then {
            "radio"
        } else {
            "speech"
        };
    };

    private _message = format ["%1: %2", _name, _text];

    // Reliable display on all players without sideChat errors.
    _message remoteExec ["systemChat", 0];

    diag_log format [
        "AIZEUS: %1 (%2): %3",
        _name,
        _channel,
        _text
    ];
};
// Kept for compatibility: HQ radio message.
AIZEUS_fnc_hqMsg = {
    params ["_text"];
    ["HQ", _text, "radio"] call AIZEUS_fnc_say;
};

// ---------------- Civilians ----------------

AIZEUS_fnc_spawnCivilian = {
    params [["_count",1], ["_pos",[]], ["_name",""]];

    // Don't respawn a duplicate of a named character that's still alive - the AI
    // has no memory of what it already created, so without this it kept minting a
    // fresh "Old Yiannis" (or similar) every time it wanted that character to talk.
    if (_name != "" && {(AIZEUS_civs select {alive _x && {name _x == _name}}) isNotEqualTo []}) exitWith {
        diag_log format ["AIZEUS: spawnCivilian skipped - %1 is already alive", _name];
    };

    private _live = count (AIZEUS_civs select {alive _x});
    if (_live >= AIZEUS_maxCivs) exitWith {
        diag_log "AIZEUS: civilian cap reached, spawn skipped";
    };
    _count = 1 max (_count min (AIZEUS_maxCivs - _live));

    if (_pos isEqualTo [] || {_pos isEqualTo [0,0,0]}) then {
        _pos = [call AIZEUS_fnc_playersCenter, 30, random 360] call BIS_fnc_relPos;
    };
    private _classes = ["C_man_1","C_man_polo_1_F","C_man_hunter_1_F","C_Farmer_01_F","C_man_w_worker_F","C_man_p_beggar_F"];
    private _grp = createGroup [civilian, true];
    for "_i" from 1 to _count do {
        private _sp = [_pos, 6, random 360] call BIS_fnc_relPos;
        _sp set [2, 0];
        private _u = _grp createUnit [selectRandom _classes, _sp, [], 3, "NONE"];
        _u setSkill 0.3;
        if (_name != "" && {_i == 1}) then { _u setName _name };
        AIZEUS_civs pushBack _u;
    };
    // Give them a little default ambient movement so they don't just stand frozen
    // in place until an explicit civilian_action command comes in.
    ["wander"] call AIZEUS_fnc_civOrder;
    diag_log format ["AIZEUS: spawned %1 civilian(s) near %2", _count, _pos];
};

// action: flee | approach | stop | wander
// Only affects civilians currently within AIZEUS_civHearRange of the players -
// previously this touched every civilian ever spawned anywhere on the map.
AIZEUS_fnc_civOrder = {
    params [["_action","wander"]];
    private _center = call AIZEUS_fnc_playersCenter;
    private _civs = AIZEUS_civs select {alive _x && {_x distance _center < AIZEUS_civHearRange}};
    switch (toLower _action) do {
        case "flee": {
            {
                _x setBehaviourStrong "AWARE";
                _x setSpeedMode "FULL";
                _x doMove (_x getPos [400, (_center getDir _x)]);
            } forEach _civs;
        };
        case "approach": { { _x doMove _center } forEach _civs; };
        case "stop":     { { doStop _x } forEach _civs; };
        default          { { _x doMove ([getPosATL _x, 50, random 360] call BIS_fnc_relPos) } forEach _civs; };
    };
    diag_log format ["AIZEUS: %1 civilian(s) within %2m ordered to %3", count _civs, AIZEUS_civHearRange, _action];
};

// ---------------- Fire support / "modules" ----------------

// Virtual artillery: shells rain onto a position over a few seconds. type: he | smoke
AIZEUS_fnc_artillery = {
    params ["_pos", ["_rounds",6], ["_type","he"]];
    private _shell = ["Sh_82mm_AMOS","Sh_82mm_AMOS_Smoke"] select (toLower _type == "smoke");
    _rounds = 1 max (_rounds min 12);
    [_pos, _shell, _rounds] spawn {
        params ["_pos","_shell","_rounds"];
        for "_i" from 1 to _rounds do {
            private _lp = [_pos, random 35, random 360] call BIS_fnc_relPos;
            _lp set [2, 0];
            private _s = createVehicle [_shell, (_lp vectorAdd [0,0,120]), [], 0, "CAN_COLLIDE"];
            _s setVelocity [0,0,-90];
            sleep (0.6 + random 0.6);
        };
    };
    diag_log format ["AIZEUS: artillery %1x %2 on %3", _rounds, _type, _pos];
};

// color: white | red | green | blue
AIZEUS_fnc_smoke = {
    params ["_pos", ["_color","white"]];
    private _c = switch (toLower _color) do {
        case "red":   {"SmokeShellRed"};
        case "green": {"SmokeShellGreen"};
        case "blue":  {"SmokeShellBlue"};
        default       {"SmokeShell"};
    };
    _c createVehicle _pos;
    diag_log format ["AIZEUS: %1 smoke at %2", _color, _pos];
};

AIZEUS_fnc_flare = {
    params ["_pos"];
    private _f = "F_40mm_White" createVehicle (_pos vectorAdd [0,0,150]);
    _f setVelocity [0,0,-5];
    diag_log format ["AIZEUS: flare at %1", _pos];
};

// Each value 0..1, or -1 to leave that one unchanged. 30 s transition.
AIZEUS_fnc_weather = {
    params [["_overcast",-1], ["_fog",-1], ["_rain",-1]];
    if (_overcast >= 0) then { 30 setOvercast _overcast; forceWeatherChange; };
    if (_fog >= 0)      then { 30 setFog _fog; };
    if (_rain >= 0)     then { 30 setRain _rain; };
    diag_log format ["AIZEUS: weather overcast=%1 fog=%2 rain=%3", _overcast, _fog, _rain];
};

AIZEUS_fnc_timeSkip = {
    params [["_hours",1]];
    _hours = -24 max (_hours min 24);
    skipTime _hours;
    diag_log format ["AIZEUS: skipped %1 hours", _hours];
};

// ---------------- Teleport ----------------
// Moves every living player to a resolved position. Using this (instead of the
// AI writing raw setPos calls against markers that may not exist in the mission)
// is what makes teleport requests reliable.
AIZEUS_fnc_teleportPlayer = {
    params [["_pos",[0,0,0]]];
    private _players = allPlayers select {alive _x};
    {
        _x setPosATL _pos;
        _x setVelocity [0,0,0];
    } forEach _players;
    diag_log format ["AIZEUS: teleported %1 player(s) to %2", count _players, _pos];
};

// ---------------- Supply crate with an exact loadout ----------------
// Unlike createVehicle-ing a stock ammo box (which comes pre-loaded with
// whatever BI put in it - dozens of items, not "5 pistols"), this spawns an
// EMPTY crate and adds exactly the items requested.
//   _items: array of [classname, count] pairs
AIZEUS_fnc_giveCrate = {
    params [["_pos",[]], ["_items",[]]];
    if (_pos isEqualTo [] || {_pos isEqualTo [0,0,0]}) then {
        _pos = call AIZEUS_fnc_playersCenter;
    };
    // Nudge a few metres off whatever position we resolved to, so the crate
    // doesn't land exactly on top of (and clip into) the players.
    _pos = [_pos, 3, random 360] call BIS_fnc_relPos;
    private _crate = "Box_NATO_Wps_F" createVehicle _pos;
    clearWeaponCargoGlobal _crate;
    clearMagazineCargoGlobal _crate;
    clearItemCargoGlobal _crate;
    clearBackpackCargoGlobal _crate;
    {
        _x params [["_cls",""], ["_cnt",1]];
        if (_cls != "" && {isClass (configFile >> "CfgWeapons" >> _cls) || {isClass (configFile >> "CfgMagazines" >> _cls)} || {isClass (configFile >> "CfgVehicles" >> _cls)}}) then {
            if (isClass (configFile >> "CfgWeapons" >> _cls)) then {
                _crate addWeaponCargoGlobal [_cls, _cnt];
            } else {
                if (isClass (configFile >> "CfgMagazines" >> _cls)) then {
                    _crate addMagazineCargoGlobal [_cls, _cnt];
                } else {
                    _crate addItemCargoGlobal [_cls, _cnt];
                };
            };
        } else {
            diag_log format ["AIZEUS: giveCrate - unknown item class '%1' skipped", _cls];
        };
    } forEach _items;
    diag_log format ["AIZEUS: supply crate with %1 spawned at %2", _items, _pos];
};

// ---------------- Virtual Arsenal ----------------
// Drops an empty crate and enables the vanilla Virtual Arsenal on it via the
// built-in BIS_fnc_arsenal function - no mods/extensions needed. This was
// completely missing before; "spawn an arsenal" had no command at all.
AIZEUS_fnc_spawnArsenal = {
    params [["_pos",[]]];
    if (_pos isEqualTo [] || {_pos isEqualTo [0,0,0]}) then {
        _pos = call AIZEUS_fnc_playersCenter;
    };
    _pos = [_pos, 3, random 360] call BIS_fnc_relPos;
    private _crate = "Box_NATO_Wps_F" createVehicle _pos;
    clearWeaponCargoGlobal _crate;
    clearMagazineCargoGlobal _crate;
    clearItemCargoGlobal _crate;
    clearBackpackCargoGlobal _crate;
    [_crate, true] call BIS_fnc_arsenal;
    diag_log format ["AIZEUS: virtual arsenal placed at %1", _pos];
    ["HQ", "Arsenal crate dropped."] call AIZEUS_fnc_say;
};

// ---------------- Attach / mount a weapon onto a nearby vehicle ----------------
// Turns the nearest vehicle of a category into an improvised weapons platform.
//   category: any|car|truck|heli|armor      weapon: at|mg|mortar
//   _dx/_dy/_dz: optional offset in metres relative to the vehicle's centre
//   (left/right, front/back, up/down). Pass -999 for any axis to use the
//   built-in default for that axis - that's how the companion app signals
//   "no offset requested" for a given axis.
AIZEUS_fnc_mountWeapon = {
    params [["_category","any"], ["_weapon","at"], ["_dx",-999], ["_dy",-999], ["_dz",-999], ["_side", east]];
    private _veh = [_category] call AIZEUS_fnc_nearVehicle;
    // "car"/"truck"/"heli"/"armor" is a stricter engine classification than plain
    // English (e.g. a civilian offroad is a "car", not a "truck") - if the exact
    // category the AI asked for comes up empty, fall back to the nearest vehicle
    // of ANY kind rather than reporting a false "nothing nearby".
    if (isNull _veh && {toLower _category != "any"}) then {
        _veh = ["any"] call AIZEUS_fnc_nearVehicle;
    };
    if (isNull _veh) exitWith {
        ["HQ", format ["There's no %1 near you to bolt anything onto.", _category]] call AIZEUS_fnc_say;
        diag_log "AIZEUS: mountWeapon - no vehicle found";
        false
    };
    private _dims = [_veh] call AIZEUS_fnc_dims;
    private _len  = _dims select 1;
    private _hgt  = _dims select 2;
    private _grp  = createGroup [_side, true];
    private _weaponKey = toLower _weapon;

    // Every weapon type now gets a REAL static weapon object attached to the
    // vehicle (the same technique that already worked for mortar) - previously
    // anything other than "mortar" just spawned a rifleman/AT soldier and sat
    // him in the cargo seat or glued him to the hull, which looked and played
    // like "an enemy unit spawned inside," not an attached weapon.
    private _staticCls = [_side, _weaponKey] call AIZEUS_fnc_staticClass;
    private _offX = if (_dx == -999) then {0} else {_dx};
    private _offY = if (_dy == -999) then {-(_len/3)} else {_dy};
    private _offZ = if (_dz == -999) then {
        if (_weaponKey == "mortar") then {_hgt*0.55} else {_hgt*0.5}
    } else {_dz};

    private _static = _staticCls createVehicle [0,0,0];
    _static attachTo [_veh, [_offX, _offY, _offZ]];
    private _crewCls = ([_side] call AIZEUS_fnc_infClasses) select 0;
    private _g = _grp createUnit [_crewCls, [0,0,0], [], 0, "NONE"];
    _g moveInGunner _static;
    _g setSkill AIZEUS_skill;
    AIZEUS_spawned append [_g, _static];
    ["HQ", format ["%1 mounted on the vehicle.", toUpper _weapon]] call AIZEUS_fnc_say;
    diag_log format ["AIZEUS: mounted %1 (%2) on %3 (offset %4,%5,%6)", _weapon, _staticCls, typeOf _veh, _dx, _dy, _dz];
    true
};

// ---------------- Other actions ----------------

AIZEUS_fnc_withdraw = {
    private _c = call AIZEUS_fnc_playersCenter;
    private _done = [];
    {
        private _g = group _x;
        if (!(_g in _done)) then {
            _done pushBack _g;
            private _l = leader _g;
            private _dir = _c getDir _l;
            _g setBehaviourStrong "AWARE";
            _l doMove (_l getPos [1200, _dir]);
        };
    } forEach (AIZEUS_spawned select {alive _x && {side _x != civilian}});
    diag_log "AIZEUS: withdraw ordered";
};

AIZEUS_enemyMarkers = [];
AIZEUS_fnc_markEnemies = {
    params [["_withSmoke", true]];
    { deleteMarker _x } forEach AIZEUS_enemyMarkers;
    AIZEUS_enemyMarkers = [];
    private _enemies = AIZEUS_spawned select {alive _x && {side _x == east}};
    {
        private _p = getPosATL _x;
        private _m = createMarker [format ["aizeus_enemy_%1_%2", diag_tickTime, _forEachIndex], _p];
        _m setMarkerType "mil_warning";
        _m setMarkerColor "ColorRed";
        _m setMarkerText "Enemy contact";
        AIZEUS_enemyMarkers pushBack _m;
        if (_withSmoke) then { "SmokeShellRed" createVehicle _p; };
    } forEach _enemies;
    diag_log format ["AIZEUS: marked %1 enemies", count _enemies];
};

AIZEUS_fnc_setSkill = {
    params ["_lvl"];
    AIZEUS_skill = (_lvl max 0.1) min 1;
    { _x setSkill AIZEUS_skill } forEach (AIZEUS_spawned select {alive _x});
    diag_log format ["AIZEUS: skill set to %1", AIZEUS_skill];
};

AIZEUS_fnc_giveLauncher = {
    params [["_num", 2]];
    private _given = 0;
    {
        if (_given >= _num) exitWith {};
        if (_x isKindOf "Man" && {secondaryWeapon _x == ""}) then {
            _x addMagazine "RPG32_F";
            _x addMagazine "RPG32_F";
            _x addWeapon "launch_RPG32_F";
            _given = _given + 1;
        };
    } forEach (AIZEUS_spawned select {alive _x});
    diag_log format ["AIZEUS: gave launchers to %1 soldiers", _given];
};

AIZEUS_fnc_carBomb = {
    private _p = [call AIZEUS_fnc_playersCenter] call AIZEUS_fnc_safePos;
    private _res = [_p, random 360, "C_Van_01_transport_F", east] call BIS_fnc_spawnVehicle;
    _res params ["_veh", "_crew", "_grp"];
    { AIZEUS_spawned pushBack _x } forEach _crew;
    private _bomb = "DemoCharge_Remote_Ammo" createVehicle [0,0,0];
    _bomb attachTo [_veh, [0, 0, 0.4]];
    _grp setBehaviourStrong "CARELESS";
    _grp move (call AIZEUS_fnc_playersCenter);
    [_veh, _bomb] spawn {
        params ["_veh", "_bomb"];
        while {alive _veh && alive _bomb} do {
            if (allPlayers findIf {alive _x && _x distance _veh < 12} > -1) exitWith {
                _bomb setDamage 1;
            };
            sleep 1;
        };
        if (alive _bomb) then { _bomb setDamage 1; };
    };
    diag_log "AIZEUS: car bomb inbound";
};
