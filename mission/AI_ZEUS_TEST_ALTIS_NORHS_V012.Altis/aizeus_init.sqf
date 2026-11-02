/*
    AI ZEUS  v2  -  MISSION-SIDE ENTRY POINT
    ========================================
    SETUP
      1. Copy all aizeus_*.sqf files into your mission folder.
      2. init.sqf:            [] execVM "aizeus_init.sqf";
      3. Launch Arma 3 with   -filePatching
      4. Do NOT use           -noLogs
      5. Run zeus_companion.py alongside the game.

    CHANNELS (all over the .rpt log + the aizeus\ command folder)

      OUT (game -> companion, via diag_log)
        AIZEUS_WORLD   <json>            once, at start: map + content index
        AIZEUS_STATE   <json>            every AIZEUS_stateInterval seconds
        AIZEUS_TERRAIN <json>            spatial model, every 2nd tick
        AIZEUS_ASSETS  <json>            usable things nearby, every 2nd tick
        AIZEUS_CHAT    from|text         a player said something
        AIZEUS_EVENT   <json>            kills, vehicle losses, objectives
        AIZEUS_ACT     <text>            what the AI actually did
        AIZEUS_REPLY   <id> <i> <n> <chunk>   answer to a companion query

      IN (companion -> game)
        aizeus\cmd_N.sqf                 numbered so the preprocessor cache
                                         can never serve a stale file

    The query channel (AIZEUS_REPLY) is what turns this from a one-way
    command pipe into a real agent loop: the model can ASK the game
    something and get an answer before it decides what to do.
*/

// Client-side Arma chat receiver
if (hasInterface && {isNil "AIZEUS_chatEH"}) then {
    AIZEUS_chatEH = addMissionEventHandler ["HandleChatMessage", {
        params [
            "_channel",
            "_owner",
            "_from",
            "_text",
            "_person",
            "_name",
            "_strID",
            "_forced",
            "_isPlayerMessage",
            ["_sentenceType", 0]
        ];

    if (
        _sentenceType != 1 &&
        {_text isNotEqualTo ""} &&
        {_from isNotEqualTo "HQ"}
    ) then {
            diag_log format ["AIZEUS_CHAT %1|%2", _from, _text];
        };

        false
    }];

    diag_log "AIZEUS: client chat handler loaded";
};

if (!isServer) exitWith {};
if (!isNil "AIZEUS_loaded") exitWith { diag_log "AIZEUS: already loaded, skipping" };
AIZEUS_loaded  = true;
AIZEUS_version = "2.0";

// =====================================================================
// SETTINGS  (the companion can overwrite any of these at runtime)
// =====================================================================
AIZEUS_dir           = "aizeus\";   // command folder, relative to the mission
AIZEUS_maxUnits      = 32;          // hard ceiling on live AI-spawned units
AIZEUS_maxPerMinute  = 16;          // rolling spawn rate limit
AIZEUS_maxCivs       = 6;
AIZEUS_civHearRange  = 250;
AIZEUS_minSpawnDist  = 300;         // never spawn closer than this to a player
AIZEUS_skill         = 0.45;
AIZEUS_stateInterval = 15;          // seconds between state exports
AIZEUS_autoCleanup   = true;        // delete distant unseen AI units

AIZEUS_spawned       = [];
AIZEUS_civs          = [];
AIZEUS_lastTownPos   = [0,0,0];
AIZEUS_lastTownName  = "";
AIZEUS_events        = [];

// =====================================================================
// JSON  (no native encoder in SQF, so here is a small correct one)
// =====================================================================
AIZEUS_fnc_jsonStr = {
    params ["_s"];
    if !(_s isEqualType "") then { _s = str _s };
    private _out = "";
    {
        switch (_x) do {
            case 34: { _out = _out + (toString [92, 34]) };      //  "
            case 92: { _out = _out + (toString [92, 92]) };      //  \
            case 10: { _out = _out + (toString [92]) + "n" };
            case 13: { };
            case  9: { _out = _out + (toString [92]) + "t" };
            default { if (_x >= 32) then { _out = _out + (toString [_x]) } };
        };
    } forEach (toArray _s);
    """" + _out + """"
};

AIZEUS_fnc_json = {
    params ["_v"];
    switch (typeName _v) do {
        case "STRING":  { [_v] call AIZEUS_fnc_jsonStr };
        case "BOOL":    { if (_v) then {"true"} else {"false"} };
        case "SCALAR":  {
            if (!finite _v) exitWith { "0" };
            if (_v % 1 == 0) then { str (round _v) } else { str ((round (_v * 100)) / 100) };
        };
        case "ARRAY":   { "[" + ((_v apply { [_x] call AIZEUS_fnc_json }) joinString ",") + "]" };
        case "HASHMAP": {
            private _parts = [];
            { _parts pushBack (([_x] call AIZEUS_fnc_jsonStr) + ":" + ([_y] call AIZEUS_fnc_json)) } forEach _v;
            "{" + (_parts joinString ",") + "}"
        };
        case "OBJECT";
        case "GROUP";
        case "SIDE";
        case "CONFIG":  { [str _v] call AIZEUS_fnc_jsonStr };
        case "CODE":    { [str _v] call AIZEUS_fnc_jsonStr };
        default         { "null" };
    };
};

// Long payloads get chunked: .rpt lines are not unlimited.
AIZEUS_fnc_emit = {
    params ["_tag", "_json"];
    private _size = 700;
    private _len = count _json;
    private _n = (ceil (_len / _size)) max 1;
    for "_i" from 0 to (_n - 1) do {
        diag_log format ["%1 %2 %3 %4", _tag, _i, _n, (_json select [_i * _size, _size])];
    };
};

AIZEUS_fnc_reply = {
    params ["_id", ["_value", "OK"]];
    private _json = [_value] call AIZEUS_fnc_json;
    private _size = 700;
    private _len = count _json;
    private _n = (ceil (_len / _size)) max 1;
    for "_i" from 0 to (_n - 1) do {
        diag_log format ["AIZEUS_REPLY %1 %2 %3 %4", _id, _i, _n, (_json select [_i * _size, _size])];
    };
};

// =====================================================================
// LOAD MODULES
// =====================================================================
// call (not execVM) so everything is defined before the loops start.
AIZEUS_fnc_loadModule = {
    params ["_file"];
    private _code = preprocessFileLineNumbers _file;
    if (_code isEqualTo "") exitWith {
        diag_log format ["AIZEUS: FAILED to load %1 - is it in the mission folder?", _file];
        false
    };
    call compile _code;
    true
};

["aizeus_legacy.sqf"]  call AIZEUS_fnc_loadModule;
["aizeus_content.sqf"] call AIZEUS_fnc_loadModule;
["aizeus_world.sqf"]   call AIZEUS_fnc_loadModule;
["aizeus_actions.sqf"] call AIZEUS_fnc_loadModule;
["aizeus_metrics.sqf"] call AIZEUS_fnc_loadModule;   // tension + contact geometry
["aizeus_tactics.sqf"] call AIZEUS_fnc_loadModule;   // squad behaviour primitives
["aizeus_events.sqf"]  call AIZEUS_fnc_loadModule;   // fast 3s event detection

// =====================================================================
// EVENTS
// =====================================================================
AIZEUS_fnc_logEvent = {
    params ["_type", "_detail"];
    AIZEUS_events pushBack (createHashMapFromArray [
        ["t", round time], ["type", _type], ["detail", _detail]
    ]);
    if (count AIZEUS_events > 40) then { AIZEUS_events deleteAt 0 };
};

// Never reference "player" here - this runs on the server, where it is null.
AIZEUS_fnc_playerSide = {
    private _pl = allPlayers select {alive _x};
    if (_pl isEqualTo []) exitWith { west };
    // V012: the GROUP's side - a player's own side turns ENEMY after team-kills (negative rating), and then every
    // friendly unit was counted as a hostile
    if (!isNil "AIZ12_fnc_sideOfPlayer") exitWith { [_pl select 0] call AIZ12_fnc_sideOfPlayer };
    side group (_pl select 0)
};

addMissionEventHandler ["EntityKilled", {
    params ["_killed", "_killer", "_instigator"];
    if (!(_killed isKindOf "CAManBase")) exitWith {};
    private _what = "unit_killed";
    if (isPlayer _killed) then { _what = "player_down" } else {
        if (_killed getVariable ["AIZEUS_owned", false]) then { _what = "ai_unit_killed" } else {
            if ((side _killed) != (call AIZEUS_fnc_playerSide)) then { _what = "hostile_killed" };
        };
    };
    ["kill", format ["%1: %2 (%3), killer %4",
        _what, name _killed, str (side _killed),
        if (isNull _instigator) then {"unknown"} else {name _instigator}]] call AIZEUS_fnc_logEvent;
}];

// =====================================================================
// STATE EXPORT
// =====================================================================
AIZEUS_fnc_stateReport = {
    private _pl = allPlayers select {alive _x};
    private _players = [];
    {
        private _p = getPosATL _x;
        _players pushBack (createHashMapFromArray [
            ["name",    name _x],
            ["pos",     [round (_p select 0), round (_p select 1)]],
            ["grid",    mapGridPosition _x],
            ["damage",  round ((damage _x) * 100) / 100],
            ["stance",  stance _x],
            ["vehicle", if (vehicle _x == _x) then {""} else {typeOf (vehicle _x)}],
            ["inCombat", behaviour _x == "COMBAT"]
        ]);
    } forEach _pl;

    private _dmg = 0;
    { _dmg = _dmg + damage _x } forEach _pl;
    if (count _pl > 0) then { _dmg = _dmg / (count _pl) };

    private _c = call AIZEUS_fnc_playersCenter;
    private _ps = call AIZEUS_fnc_playerSide;
    private _hostiles = [];
    if (count _pl > 0) then {
        _hostiles = allUnits select { alive _x && {!isPlayer _x} && {(side _x) getFriend _ps < 0.6} };
    };

    private _nearest = -1;
    private _within500 = 0;
    {
        private _d = _c distance2D _x;
        if (_nearest < 0 || _d < _nearest) then { _nearest = _d };
        if (_d < 500) then { _within500 = _within500 + 1 };
    } forEach _hostiles;

    // Tension from the metrics module (if loaded)
    private _tensnap = if (!isNil "AIZEUS_fnc_calcTension") then {
        call AIZEUS_fnc_calcTension
    } else { createHashMap };

    // Live AI group summary for the Tactical Agent
    private _groupList = [];
    {
        if (!isNull _x && { count (units _x select {alive _x}) > 0 }) then {
            private _ldr = leader _x;
            private _lp  = getPosATL _ldr;
            _groupList pushBack (createHashMapFromArray [
                ["idx",      AIZEUS_groups find _x],
                ["units",    count (units _x select {alive _x})],
                ["side",     str (side _x)],
                ["pos",      [round (_lp select 0), round (_lp select 1)]],
                ["behavior", behaviour _ldr],
                ["combatMode", combatMode _ldr]
            ]);
        };
    } forEach AIZEUS_groups;

    createHashMapFromArray [
        ["t",              round time],
        ["daytime",        round (daytime * 100) / 100],
        ["players",        _players],
        ["playerCount",    count _pl],
        ["avgPlayerDamage",round (_dmg * 100) / 100],
        ["playersDown",    count (allPlayers select {!alive _x})],
        ["hostilesAlive",  count _hostiles],
        ["hostilesWithin500", _within500],
        ["nearestHostile", round _nearest],
        ["aiUnitsAlive",   call AIZEUS_fnc_liveCount],
        ["aiUnitBudget",   AIZEUS_maxUnits],
        ["aiGroups",       count AIZEUS_groups],
        ["totalDead",      count allDeadMen],
        ["recentEvents",   +AIZEUS_events],
        ["recentActions",  +AIZEUS_actionLog],
        ["tensionSnapshot", _tensnap],
        ["aiGroupList",    _groupList]
    ]
};

// =====================================================================
// STARTUP: publish the world + content index once
// =====================================================================
[] spawn {
    sleep 5;
    call AIZEUS_fnc_buildWorldIndex;
    call AIZEUS_fnc_buildContent;

    private _w = AIZEUS_world;
    private _c = AIZEUS_content;

    // Only a SUMMARY goes out automatically. A big modpack has tens of
    // thousands of classnames - the companion pulls what it needs on
    // demand through the query channel instead.
    private _summary = createHashMapFromArray [
        ["world",        _w get "world"],
        ["worldName",    _w get "worldName"],
        ["worldSize",    _w get "size"],
        ["namedPlaces",  count (_w get "places")],
        ["places",       ((_w get "places") select [0, 120]) apply { [_x select 0, _x select 1, _x select 2] }],
        ["mods",         _c get "mods"],
        ["factionCount", count (_c get "factions")],
        ["groupCount",   count (_c get "groups")],
        ["vehicleCount", count (_c get "vehicles")],
        ["missionFactions", call AIZEUS_fnc_missionFactions],
        ["bands",        AIZEUS_bands],
        ["version",      AIZEUS_version]
    ];
    ["AIZEUS_WORLD", [_summary] call AIZEUS_fnc_json] call AIZEUS_fnc_emit;
};

// =====================================================================
// MAIN EXPORT LOOP
// =====================================================================
[] spawn {
    sleep 10;
    private _tick = 0;
    while {true} do {
        call AIZEUS_fnc_liveCount;
        call AIZEUS_fnc_trackPlayers;

        ["AIZEUS_STATE", [call AIZEUS_fnc_stateReport] call AIZEUS_fnc_json] call AIZEUS_fnc_emit;

        _tick = _tick + 1;
        if (_tick % 2 == 0) then {
            ["AIZEUS_TERRAIN", [call AIZEUS_fnc_terrainReport] call AIZEUS_fnc_json] call AIZEUS_fnc_emit;
            ["AIZEUS_ASSETS",  [call AIZEUS_fnc_assetReport]  call AIZEUS_fnc_json] call AIZEUS_fnc_emit;
            if (!isNil "AIZEUS_fnc_calcTension") then {
                ["AIZEUS_TENSION", [call AIZEUS_fnc_calcTension] call AIZEUS_fnc_json] call AIZEUS_fnc_emit;
            };
        };
        if (_tick % 8 == 0 && AIZEUS_autoCleanup) then { call AIZEUS_fnc_cleanup };

        sleep AIZEUS_stateInterval;
    };
};

// =====================================================================
// COMMAND IMPORTER
// =====================================================================
private _probe = loadFile (AIZEUS_dir + "probe.sqf");
if (_probe isEqualTo "") then {
    diag_log format ["AIZEUS: PROBE FAILED - cannot read %1 - check the folder path and that File Patching is ON", AIZEUS_dir];
} else {
    call compile _probe;
};

// V012: the V2 file importer is off unless AIZ12_legacyImport is true (init.sqf). The agent has not written
// aizeus\cmd_N.sqf files since V5; polling them made ~5,000 "Script not found" warnings per session.
if (missionNamespace getVariable ["AIZ12_legacyImport", true]) then {
[] spawn {
    AIZEUS_n = 1;
    // Skip past anything left over from a previous session.
    while { (preprocessFileLineNumbers (AIZEUS_dir + "cmd_" + (str AIZEUS_n) + ".sqf")) isNotEqualTo "" } do {
        AIZEUS_n = AIZEUS_n + 1;
    };
    diag_log format ["AIZEUS: command importer running (waiting for batch %1)", AIZEUS_n];

    while {true} do {
        private _file = AIZEUS_dir + "cmd_" + (str AIZEUS_n) + ".sqf";
        private _code = preprocessFileLineNumbers _file;
        if (_code isNotEqualTo "") then {
            diag_log format ["AIZEUS: importing batch %1", AIZEUS_n];
            try {
                call compile _code;
                diag_log format ["AIZEUS: batch %1 done", AIZEUS_n];
            } catch {
                diag_log format ["AIZEUS_ERROR batch %1: %2", AIZEUS_n, _exception];
            };
            AIZEUS_n = AIZEUS_n + 1;
        } else {
            sleep 2;
        };
    };
};
} else { diag_log "AIZEUS: V2 file importer off (V012)" };

// ──────────────────────────────────────────────────────────────────────
// HELPER STUBS  (safe defaults; real implementations are in legacy/content)
// ──────────────────────────────────────────────────────────────────────
if (isNil "AIZEUS_fnc_sideFromName") then {
    AIZEUS_fnc_sideFromName = {
        params ["_n"];
        switch (toLower _n) do {
            case "west";  case "blufor": { west };
            case "east";  case "opfor":  { east };
            case "independent"; case "guer"; case "indfor": { independent };
            case "civilian"; case "civ": { civilian };
            default { east };
        };
    };
};

if (isNil "AIZEUS_fnc_infClasses") then {
    // Vanilla fallbacks — the content index will override these.
    AIZEUS_fnc_infClasses = {
        params ["_side"];
        switch (str _side) do {
            case "WEST":  { ["B_Soldier_F","B_Soldier_AR_F","B_Soldier_LAT_F","B_medic_F"] };
            case "GUER":  { ["I_Soldier_F","I_Soldier_AR_F","I_Soldier_LAT_F","I_medic_F"] };
            default       { ["O_Soldier_F","O_Soldier_AR_F","O_Soldier_LAT_F","O_medic_F"] };
        };
    };
};

if (isNil "AIZEUS_fnc_vehClass") then {
    AIZEUS_fnc_vehClass = {
        params ["_side", "_type"];
        switch (toLower _type) do {
            case "truck":    { if (str _side == "WEST") then {"B_Truck_01_transport_F"} else {"O_Truck_03_transport_F"} };
            case "apc":      { if (str _side == "WEST") then {"B_APC_Wheeled_01_cannon_F"} else {"O_APC_Wheeled_02_rcws_F"} };
            case "tank":     { if (str _side == "WEST") then {"B_MBT_01_cannon_F"} else {"O_MBT_02_cannon_F"} };
            case "heli":     { if (str _side == "WEST") then {"B_Heli_Attack_01_F"} else {"O_Heli_Attack_02_F"} };
            case "boat":     { if (str _side == "WEST") then {"B_Boat_Armed_01_minigun_F"} else {"O_Boat_Armed_01_hmg_F"} };
            default          { if (str _side == "WEST") then {"B_MRAP_01_F"} else {"O_MRAP_02_F"} };
        };
    };
};

if (isNil "AIZEUS_fnc_liveCount") then {
    AIZEUS_fnc_liveCount = {
        AIZEUS_spawned = AIZEUS_spawned select {alive _x};
        count AIZEUS_spawned
    };
};

if (isNil "AIZEUS_fnc_playersCenter") then {
    AIZEUS_fnc_playersCenter = {
        private _pl = allPlayers select {alive _x};
        if (_pl isEqualTo []) exitWith { [0,0,0] };
        private _x = 0; private _y = 0;
        { _x = _x + (getPos _x select 0); _y = _y + (getPos _x select 1) } forEach _pl;
        [_x / count _pl, _y / count _pl, 0]
    };
};

diag_log format ["AIZEUS: v%1 initialised on %2", AIZEUS_version, worldName];
