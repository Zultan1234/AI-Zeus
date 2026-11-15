// AI ZEUS V020P - Curator prototype, stage P0: the READ-ONLY part of the mission-side control plane.
//
// What this file does (and nothing else):
//   1. EPOCH: one token made once per mission start (AIZP_epoch). A restarted mission has a new epoch.
//   2. LOOP SWITCHES (handoff M8), applied once at mission start:
//        dig-in loop (AIZ13_fnc_digInTick) off  -> AIZ13_digIn = false
//        unit check loop (AIZ15_fnc_checkLoop) off -> AIZ15_checkOn = false
//        V2 auto-cleanup (deletes "distant unseen AI") off -> AIZEUS_autoCleanup = false
//      The switches are set by aizeus20p_init.sqf AFTER the files that assign their defaults have loaded.
//   3. STATUS every 10 s: AIZP_STATUS <seq> <i> <n> <json chunk>
//        epoch, mission clock, every switch AS THE LOOP READS IT, and the size of every list a loop acts on
//        (play groups, puppets, towns with life, objectives, AIZ3 action ledger). A value that cannot be read is
//        reported as "missing", never as off.
//   4. CENSUS every 60 s: AIZP_CENSUS <seq> <i> <n> <json chunk>
//        every non-player group (net id, side, alive units, waypoints, unit net ids) and every crewable vehicle.
//        Python compares censuses to find units that appear, disappear or get replaced with no action behind them.
//
// Nothing here creates, deletes, orders, moves or shows text to players. It only reads globals and writes the .rpt.
// The controller claim (handoff M2) is NOT here yet: AIZP_controller stays "" until stage P2.
if (!isServer) exitWith {};

AIZP_epoch = format ["E%1-%2", (floor (random 1000000)) toFixed 0, (diag_tickTime * 1000) toFixed 0];
AIZP_controller = "";
AIZP_statusSeq = 0;
AIZP_censusSeq = 0;
AIZP_statusEvery = 10;
AIZP_censusEvery = 60;

// a global read that never throws and never invents a value: "missing" when the variable does not exist
AIZP_fnc_read = {
    params ["_name"];
    private _v = missionNamespace getVariable _name;
    if (isNil "_v") then { "missing" } else { _v }
};

// a stable id for a group / unit / vehicle: netId in multiplayer; in single player netId may not be unique, so the
// engine's text name is used instead
AIZP_fnc_id = {
    private _n = netId _this;
    if (_n isEqualTo "" || {_n isEqualTo "0:0"}) then { str _this } else { _n }
};

AIZP_fnc_switches = {
    // what each loop really checks, read the same way the loop reads it
    private _dig = missionNamespace getVariable ["AIZ13_digIn", true];            // aizeus13.sqf: getVariable [.., true]
    private _chk = ["AIZ15_checkOn"] call AIZP_fnc_read;                          // aizeus15.sqf: plain global
    private _cln = ["AIZEUS_autoCleanup"] call AIZP_fnc_read;                     // aizeus_init.sqf export loop
    private _leg = missionNamespace getVariable ["AIZ12_legacyImport", true];     // aizeus_init / aizeus3_core
    createHashMapFromArray [
        ["digIn", _dig], ["unitCheck", _chk], ["autoCleanup", _cln], ["legacyImport", _leg],
        ["digInLoaded", !isNil "AIZ13_fnc_digInTick"], ["unitCheckLoaded", !isNil "AIZ15_fnc_checkLoop"],
        ["lifeLoaded", !isNil "AIZ13_fnc_life"], ["playTickLoaded", !isNil "AIZ12_fnc_playTick"]
    ]
};

AIZP_fnc_lists = {
    // the lists the always-running loops act on; an empty list means that loop has nothing to do right now
    private _towns = ["AIZ13_towns"] call AIZP_fnc_read;
    // a HashMap cannot be counted with a condition ({..} count _hashmap is a script error); walk it like V020 does
    private _townsOn = "missing";
    if (_towns isEqualType createHashMap) then {
        _townsOn = 0;
        { if ((_y getOrDefault ["level", "none"]) != "none") then { _townsOn = _townsOn + 1 } } forEach _towns;
    };
    private _pg = ["AIZ12_playGroups"] call AIZP_fnc_read;
    private _pp = ["AIZ12_puppets"] call AIZP_fnc_read;
    private _ob = ["AIZ3_objectives"] call AIZP_fnc_read;
    private _lg = ["AIZ3_ledger"] call AIZP_fnc_read;
    createHashMapFromArray [
        ["playGroups", if (_pg isEqualType []) then { count (_pg select { !isNull _x }) } else { "missing" }],
        ["puppets", if (_pp isEqualType []) then { count (_pp select { !isNull _x }) } else { "missing" }],
        ["townsWithLife", _townsOn],
        ["objectives", if (_ob isEqualType createHashMap) then { count _ob } else { "missing" }],
        ["ledgerEntries", if (_lg isEqualType createHashMap) then { count _lg } else { "missing" }],
        ["aiz3Busy", ["AIZ3_busy"] call AIZP_fnc_read]
    ]
};

AIZP_fnc_status = {
    AIZP_statusSeq = AIZP_statusSeq + 1;
    private _np = allUnits select { !isPlayer _x };
    private _s = createHashMapFromArray [
        ["seq", AIZP_statusSeq], ["epoch", AIZP_epoch], ["controller", AIZP_controller],
        ["time", time], ["tick", diag_tickTime], ["mission", missionName], ["world", worldName],
        ["bridge", ["AIZ5_bridgeMode"] call AIZP_fnc_read],
        ["switches", call AIZP_fnc_switches], ["lists", call AIZP_fnc_lists],
        ["players", count (allPlayers select { !(_x isKindOf "HeadlessClient_F") })],
        ["units", count _np], ["groups", count (allGroups select { (units _x) findIf { isPlayer _x } < 0 && {(units _x) isNotEqualTo []} })],
        ["census", AIZP_censusSeq]
    ];
    ["AIZP_STATUS " + str AIZP_statusSeq, [_s] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

// ---- P3 situation report (read-only): what the shadow Zeus needs to read the situation ---------------------------
// Players: position, vehicle, speed, stance, damage, airborne / upright (for stunts). Groups (non-player, not civilian):
// position, strength, behaviour, combat mode, speed mode, formation, waypoints, what the group knows about the
// players (knows) and what the players' side knows about the group (seen), both 0..4 as the engine reports them.
// Emitted on its own line and in its own script, so an error here never stops AIZP_STATUS.
AIZP_situationSeq = 0;

AIZP_fnc_max = { private _m = 0; { if (_x > _m) then { _m = _x } } forEach _this; _m };

AIZP_fnc_players = {
    private _out = [];
    {
        private _p = _x;
        private _v = vehicle _p;
        private _inV = !(_v isEqualTo _p);
        private _pa = getPosATL _v;
        _out pushBack createHashMapFromArray [
            ["name", name _p], ["side", str (side (group _p))], ["pos", [round (_pa select 0), round (_pa select 1)]], ["alive", alive _p],
            ["damage", (round ((damage _p) * 100)) / 100], ["stance", stance _p],
            ["vehicle", if (_inV) then { typeOf _v } else { "" }], ["speed", round (speed _v)],
            ["vkind", if (!_inV) then { "" } else { if (_v isKindOf "Air") then { "air" } else { if (_v isKindOf "Ship") then { "ship" } else { "land" } } }],
            ["air", _inV && {!(isTouchingGround _v)} && {(_pa select 2) > 1.5}],
            ["upright", (round (((vectorUp _v) select 2) * 100)) / 100],
            ["role", roleDescription _p], ["type", typeOf _p],
            ["drone", (((assignedItems _p) findIf { ((toLower _x) find "uavterminal") >= 0 }) >= 0) || {((toLower (backpack _p)) find "uav") >= 0}]
        ];
    } forEach (allPlayers select { !(_x isKindOf "HeadlessClient_F") });
    _out
};

AIZP_fnc_groupsQuick = {
    private _players = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
    private _pside = if (_players isEqualTo []) then { west } else { side (group (_players select 0)) };
    private _out = [];
    {
        private _g = _x;
        private _us = units _g;
        if (_us isNotEqualTo [] && {_us findIf { isPlayer _x } < 0} && {(side _g) != civilian}) then {
            private _l = leader _g;
            private _lp = getPosATL _l;
            private _knows = (_players apply { _g knowsAbout _x }) call AIZP_fnc_max;
            _out pushBack createHashMapFromArray [
                ["id", _g call AIZP_fnc_id], ["name", groupId _g], ["side", str (side _g)],
                ["alive", { alive _x } count _us], ["pos", [round (_lp select 0), round (_lp select 1)]],
                ["beh", behaviour _l], ["cm", combatMode _g], ["spd", speedMode _g], ["form", formation _g],
                ["wps", count (waypoints _g)], ["wp", currentWaypoint _g],
                ["veh", if ((vehicle _l) isEqualTo _l) then { "" } else { typeOf (vehicle _l) }],
                ["knows", (round (_knows * 10)) / 10], ["seen", (round ((_pside knowsAbout _l) * 10)) / 10]
            ];
        };
    } forEach (allGroups select [0, 60]);
    _out
};

AIZP_fnc_situation = {
    AIZP_situationSeq = AIZP_situationSeq + 1;
    private _s = createHashMapFromArray [
        ["seq", AIZP_situationSeq], ["epoch", AIZP_epoch], ["time", time],
        ["players", call AIZP_fnc_players], ["groups", call AIZP_fnc_groupsQuick]
    ];
    ["AIZP_SITUATION " + str AIZP_situationSeq, [_s] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

AIZP_fnc_census = {
    AIZP_censusSeq = AIZP_censusSeq + 1;
    private _gs = [];
    {
        private _g = _x;
        private _us = units _g;
        if (_us isNotEqualTo [] && {_us findIf { isPlayer _x } < 0}) then {
            private _l = leader _g;
            _gs pushBack createHashMapFromArray [
                ["id", _g call AIZP_fnc_id], ["name", groupId _g], ["side", str (side _g)],
                ["key", _g getVariable ["AIZ5_key", _g getVariable ["AIZ3_key", ""]]],
                ["alive", { alive _x } count _us], ["wps", count (waypoints _g)],
                ["pos", if (isNull _l) then { [] } else { [round ((getPosATL _l) select 0), round ((getPosATL _l) select 1)] }],
                ["play", _g getVariable ["AIZ12_play", ""]],
                ["units", (_us select [0, 40]) apply { _x call AIZP_fnc_id }]
            ];
        };
    } forEach (allGroups select [0, 200]);
    private _vs = (vehicles select { alive _x && {(_x isKindOf "LandVehicle") || {_x isKindOf "Air"} || {_x isKindOf "Ship"}} }) select [0, 200];
    private _c = createHashMapFromArray [
        ["seq", AIZP_censusSeq], ["epoch", AIZP_epoch], ["time", time],
        ["groups", _gs], ["vehicles", _vs apply { [_x call AIZP_fnc_id, typeOf _x] }]
    ];
    ["AIZP_CENSUS " + str AIZP_censusSeq, [_c] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

diag_log format ["AIZP_EPOCH %1 %2", AIZP_epoch, round time];
