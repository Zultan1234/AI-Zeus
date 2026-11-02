/*
    AI ZEUS  -  MOD-AWARE CONTENT INDEX
    ===================================
    Nothing here knows what a "CSAT" is. It asks the running game what
    factions, groups, vehicles and weapons actually exist, so the same
    code works on vanilla, RHS, CUP, 3CB, Global Mobilization, or a
    private community modpack nobody else has.

    Built once, cached in AIZEUS_content, and queried by the AI through
    search tools rather than dumped wholesale into the prompt (a big
    modpack has tens of thousands of classnames - that is a search
    problem, not a context problem).

    Structure of AIZEUS_content:
      mods      [[name, id], ...]
      factions  HashMap  factionClass -> [displayName, sideString]
      groups    array of [groupCfgPath, displayName, faction, side, category, unitCount]
      vehicles  array of [class, displayName, faction, side, category]
      infantry  array of [class, displayName, faction, side, role]
*/

if (!isServer) exitWith {};

AIZEUS_fnc_sideName = {
    params ["_s"];
    switch (str _s) do {
        case "WEST":        {"west"};
        case "EAST":        {"east"};
        case "GUER":        {"independent"};
        case "CIV":         {"civilian"};
        default             {"unknown"};
    };
};

AIZEUS_fnc_sideFromName = {
    params ["_n"];
    switch (toLower _n) do {
        case "west"; case "blufor"; case "nato":         {west};
        case "east"; case "opfor";  case "csat":         {east};
        case "independent"; case "guer"; case "indfor":  {independent};
        case "civilian"; case "civ":                     {civilian};
        default                                          {east};
    };
};

// CfgGroups side container names -> real sides
AIZEUS_fnc_cfgSideToSide = {
    params ["_n"];
    switch (toLower _n) do {
        case "west":   {west};
        case "east":   {east};
        case "indep":  {independent};
        case "guer":   {independent};
        case "civ":    {civilian};
        default        {sideUnknown};
    };
};

// Broad vehicle category from inheritance - works for modded vehicles too,
// because every mod ultimately inherits from these engine base classes.
AIZEUS_fnc_vehCategory = {
    params ["_cls"];
    if (_cls isKindOf "Helicopter")    exitWith { "heli" };
    if (_cls isKindOf "Plane")         exitWith { "plane" };
    if (_cls isKindOf "UAV")           exitWith { "uav" };
    if (_cls isKindOf "Ship")          exitWith { "boat" };
    if (_cls isKindOf "Tank")          exitWith { "tank" };
    if (_cls isKindOf "Wheeled_APC_F") exitWith { "apc" };
    if (_cls isKindOf "StaticWeapon")  exitWith { "static" };
    if (_cls isKindOf "Truck")         exitWith { "truck" };
    if (_cls isKindOf "Car")           exitWith { "car" };
    if (_cls isKindOf "Motorcycle")    exitWith { "bike" };
    "other"
};

// Rough infantry role from the config's weapon/backpack loadout.
AIZEUS_fnc_infRole = {
    params ["_cfg"];
    private _n = toLower (configName _cfg);
    if (_n find "medic"   > -1) exitWith { "medic" };
    if (_n find "_tl"     > -1 || {_n find "leader" > -1} || {_n find "_sl" > -1}) exitWith { "leader" };
    if (_n find "_ar"     > -1 || {_n find "autorifle" > -1} || {_n find "mg" > -1}) exitWith { "mg" };
    if (_n find "_lat"    > -1 || {_n find "_at" > -1} || {_n find "aa" > -1}) exitWith { "at" };
    if (_n find "marksman"> -1 || {_n find "sniper" > -1} || {_n find "_m_" > -1}) exitWith { "marksman" };
    if (_n find "_gl"     > -1 || {_n find "grenad" > -1}) exitWith { "grenadier" };
    if (_n find "engineer"> -1 || {_n find "exp" > -1}) exitWith { "engineer" };
    if (_n find "crew"    > -1) exitWith { "crew" };
    if (_n find "pilot"   > -1) exitWith { "pilot" };
    "rifleman"
};

AIZEUS_fnc_buildContent = {
    if (!isNil "AIZEUS_content") exitWith { AIZEUS_content };
    private _t0 = diag_tickTime;

    // ---- loaded mods -------------------------------------------------
    private _mods = [];
    {
        // [name, id, isDefault, isOfficial, ...]  - read defensively,
        // the array has grown between Arma versions.
        private _name = if (count _x > 0) then { _x select 0 } else { "?" };
        private _official = if (count _x > 3) then { _x select 3 } else { true };
        if (!_official) then { _mods pushBack _name };
    } forEach getLoadedModsInfo;

    // ---- factions ----------------------------------------------------
    private _factions = createHashMap;
    {
        private _c = configName _x;
        private _side = getNumber (_x >> "side");
        private _sideStr = switch (_side) do {
            case 0: {"east"}; case 1: {"west"}; case 2: {"independent"};
            case 3: {"civilian"}; default {"unknown"};
        };
        _factions set [_c, [getText (_x >> "displayName"), _sideStr]];
    } forEach ("true" configClasses (configFile >> "CfgFactionClasses"));

    // ---- groups (CfgGroups >> Side >> Faction >> Category >> Group) ---
    // This is the single best mod-aware spawn source: a modded faction
    // that ships proper CfgGroups gives us correct, balanced squads for
    // free, with the right gear, without us knowing any classnames.
    private _groups = [];
    {
        private _sideCfg = _x;
        private _side = [configName _sideCfg] call AIZEUS_fnc_cfgSideToSide;
        if (_side != sideUnknown) then {
            {
                private _facCfg = _x;
                private _facName = getText (_facCfg >> "name");
                if (_facName isEqualTo "") then { _facName = configName _facCfg };
                {
                    private _catCfg = _x;
                    private _catName = getText (_catCfg >> "name");
                    if (_catName isEqualTo "") then { _catName = configName _catCfg };
                    {
                        private _grpCfg = _x;
                        private _units = count ("true" configClasses _grpCfg);
                        if (_units > 0) then {
                            _groups pushBack [
                                configName _grpCfg,
                                getText (_grpCfg >> "name"),
                                configName _facCfg,
                                [_side] call AIZEUS_fnc_sideName,
                                _catName,
                                _units,
                                // full path so BIS_fnc_spawnGroup can use it directly
                                [configName _sideCfg, configName _facCfg, configName _catCfg, configName _grpCfg]
                            ];
                        };
                    } forEach ("true" configClasses _catCfg);
                } forEach ("true" configClasses _facCfg);
            } forEach ("true" configClasses _sideCfg);
        };
    } forEach ("true" configClasses (configFile >> "CfgGroups"));

    // ---- vehicles + infantry ----------------------------------------
    // scope 2 = fully public (editor placeable). Filters out base classes
    // and dev leftovers on every mod that follows the standard.
    private _vehicles = [];
    private _infantry = [];
    {
        private _cfg = _x;
        private _cls = configName _cfg;
        private _fac = getText (_cfg >> "faction");
        private _dn  = getText (_cfg >> "displayName");
        private _sideN = getNumber (_cfg >> "side");
        private _sideStr = switch (_sideN) do {
            case 0: {"east"}; case 1: {"west"}; case 2: {"independent"};
            case 3: {"civilian"}; default {"unknown"};
        };
        if (_cls isKindOf "CAManBase") then {
            if (_fac isNotEqualTo "") then {
                _infantry pushBack [_cls, _dn, _fac, _sideStr, [_cfg] call AIZEUS_fnc_infRole];
            };
        } else {
            if (_cls isKindOf "AllVehicles" && {_dn isNotEqualTo ""}) then {
                _vehicles pushBack [_cls, _dn, _fac, _sideStr, [_cls] call AIZEUS_fnc_vehCategory];
            };
        };
    } forEach ("getNumber (_x >> 'scope') == 2" configClasses (configFile >> "CfgVehicles"));

    AIZEUS_content = createHashMapFromArray [
        ["mods",     _mods],
        ["factions", _factions],
        ["groups",   _groups],
        ["vehicles", _vehicles],
        ["infantry", _infantry]
    ];

    diag_log format ["AIZEUS: content index built in %1s - %2 mods, %3 factions, %4 groups, %5 vehicles, %6 infantry",
        round ((diag_tickTime - _t0) * 10) / 10,
        count _mods, count _factions, count _groups, count _vehicles, count _infantry];

    AIZEUS_content
};

// ---------------------------------------------------------------------
// Search API - this is what the AI actually calls.
// ---------------------------------------------------------------------
/*
    ["groups", "east", "", "squad", 15] call AIZEUS_fnc_searchContent
      kind    groups | vehicles | infantry | factions | mods
      side    west|east|independent|civilian|"" for any
      faction faction classname filter, "" for any
      query   substring matched against classname + display name, "" for any
      limit   max results
*/
AIZEUS_fnc_searchContent = {
    params [["_kind","groups"], ["_side",""], ["_faction",""], ["_query",""], ["_limit",20]];
    call AIZEUS_fnc_buildContent;
    _side = toLower _side;
    _faction = toLower _faction;
    _query = toLower _query;

    switch (toLower _kind) do {
        case "mods":     { AIZEUS_content get "mods" };
        case "factions": {
            private _out = [];
            {
                _y params ["_dn", "_sd"];
                if ((_side isEqualTo "" || {_sd == _side}) &&
                    {_query isEqualTo "" || {(toLower _x) find _query > -1 || (toLower _dn) find _query > -1}}) then {
                    _out pushBack [_x, _dn, _sd];
                };
            } forEach (AIZEUS_content get "factions");
            _out select [0, _limit]
        };
        default {
            private _src = AIZEUS_content getOrDefault [toLower _kind, []];
            private _out = [];
            {
                private _e = _x;
                private _cls = toLower (_e select 0);
                private _dn  = toLower (_e select 1);
                private _fac = toLower (_e select 2);
                private _sd  = toLower (_e select 3);
                private _cat = toLower (_e select 4);
                if ((_side    isEqualTo "" || {_sd  == _side}) &&
                    {_faction isEqualTo "" || {_fac find _faction > -1}} &&
                    {_query   isEqualTo "" || {_cls find _query > -1 || _dn find _query > -1 || _cat find _query > -1}}) then {
                    _out pushBack _e;
                };
            } forEach _src;
            _out select [0, _limit]
        };
    };
};

// Which factions are actually PRESENT in this mission right now?
// Far more useful to the AI than "here are 400 factions in the modpack" -
// it tells it what the mission author intended to be fighting whom.
AIZEUS_fnc_missionFactions = {
    call AIZEUS_fnc_buildContent;
    private _seen = createHashMap;
    {
        private _f = faction _x;
        private _s = [side _x] call AIZEUS_fnc_sideName;
        private _k = _f + "|" + _s;
        _seen set [_k, (_seen getOrDefault [_k, 0]) + 1];
    } forEach (allUnits + (vehicles select {alive _x}));
    private _out = [];
    {
        private _p = _x splitString "|";
        private _fc = _p select 0;
        private _fd = (AIZEUS_content get "factions") getOrDefault [_fc, [_fc, "?"]];
        _out pushBack (createHashMapFromArray [
            ["faction", _fc],
            ["name",    _fd select 0],
            ["side",    _p select 1],
            ["count",   _y]
        ]);
    } forEach _seen;
    _out
};

// Pick a sensible group config path for a side, preferring the faction
// already fighting in this mission, so reinforcements match the enemy
// the players are already engaging.
//   [east, "infantry", 8] call AIZEUS_fnc_pickGroup  ->  config path or []
AIZEUS_fnc_pickGroup = {
    params [["_side", east], ["_category", "infantry"], ["_maxSize", 8], ["_faction", ""]];
    call AIZEUS_fnc_buildContent;
    private _sideStr = [_side] call AIZEUS_fnc_sideName;

    // Default to whichever faction of that side is already on the map.
    if (_faction isEqualTo "") then {
        private _units = allUnits select {alive _x && {side _x == _side} && {!isPlayer _x}};
        if (count _units > 0) then { _faction = faction (_units select 0) };
    };

    private _cands = (AIZEUS_content get "groups") select {
        ((_x select 3) == _sideStr) &&
        {(_x select 5) <= _maxSize} &&
        {(toLower (_x select 4)) find (toLower _category) > -1}
    };
    if (_faction isNotEqualTo "") then {
        private _f = _cands select { (_x select 2) == _faction };
        if (count _f > 0) then { _cands = _f };
    };
    if (_cands isEqualTo []) exitWith { [] };

    private _pick = selectRandom _cands;
    (_pick select 6) params ["_s", "_f", "_c", "_g"];
    configFile >> "CfgGroups" >> _s >> _f >> _c >> _g
};

diag_log "AIZEUS: content module loaded";
