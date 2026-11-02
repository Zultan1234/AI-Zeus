/*
    AI ZEUS V5 - CORE (server)
    Fast command importer + replies + entity keys + world lookups.

    IN : V010 - extension / game-folder link / inbox / <mission>\aizeus5\c_<n>.sqf (see the importer below)
         Polled every 0.2 s from an EachFrame handler and executed UNSCHEDULED,
         so commands are never starved by the scheduler (V4 saw 20-30 s delays).
         Long behaviours (helicopter transport...) spawn their own script.
    OUT: AIZ5_BEGIN <n> / AIZ5_END <n>       around every command (errors in between belong to it)
         AIZ5_DONE <n>                       end of a spawned (long) command
         AIZ5_RES <id> <i> <n> <chunk>       query reply (JSON)
         AIZ5_EVT <seq> <i> <n> <chunk>      event (transport progress, attach...)
         AIZ5_HB <seq>                       heartbeat (10 s)
*/
if (!isServer) exitWith {};
if (!isNil "AIZ5_loaded") exitWith {};
AIZ5_loaded = true;
AIZ5_dir = "aizeus5\";
AIZ5_byKey = createHashMap;     // key -> object/group created or seen by V5
AIZ5_keySeq = 0;
AIZ5_evtSeq = 0;
AIZ5_npcs = [];                 // civilians placed by V5 (talkable)
AIZ5_liftLimit = 120;           // kg-ish PhysX mass a player can lift/attach by hand

AIZ5_fnc_reply = {
    params ["_id", "_v"];
    ["AIZ5_RES " + _id, [_v] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

AIZ5_fnc_event = {
    params ["_type", ["_data", createHashMap]];
    AIZ5_evtSeq = AIZ5_evtSeq + 1;
    private _e = createHashMapFromArray [["seq", AIZ5_evtSeq], ["t", round time], ["type", _type], ["data", _data]];
    ["AIZ5_EVT " + str AIZ5_evtSeq, [_e] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

// stable short keys for things the agent needs to refer to later
AIZ5_fnc_key = {
    params ["_o", ["_prefix", "K"]];
    private _k = _o getVariable ["AIZ5_key", ""];
    if (_k isEqualTo "") then {
        AIZ5_keySeq = AIZ5_keySeq + 1;
        _k = format ["%1%2", _prefix, AIZ5_keySeq];
        _o setVariable ["AIZ5_key", _k];
        AIZ5_byKey set [_k, _o];
    };
    _k
};

AIZ5_fnc_obj = {
    params ["_k"];
    AIZ5_byKey getOrDefault [_k, objNull]
};

AIZ5_fnc_player = {
    params [["_name", ""]];
    if (_name isEqualTo "") exitWith {
        private _pl = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
        if (_pl isEqualTo []) then { objNull } else { _pl select 0 }
    };
    [_name] call AIZ4_fnc_findPlayer
};

AIZ5_fnc_relDir = {
    // direction of _b as seen by _a: front / right / behind / left
    params ["_a", "_b"];
    private _r = (((_a getDir _b) - (getDir _a)) + 360) % 360;
    if (_r < 45 || _r >= 315) exitWith { "front" };
    if (_r < 135) exitWith { "right" };
    if (_r < 225) exitWith { "behind" };
    "left"
};

AIZ5_fnc_dispName = {
    params ["_o"];
    private _n = getText (configFile >> "CfgVehicles" >> typeOf _o >> "displayName");
    if (_n isEqualTo "") then { typeOf _o } else { _n }
};

// ---------------------------------------------------------------- world lookups
AIZ5_fnc_places = {
    private _all = nearestLocations [[worldSize / 2, worldSize / 2, 0], ["NameCityCapital", "NameCity", "NameVillage", "NameLocal", "Airport", "NameMarine"], worldSize];
    createHashMapFromArray [["ok", true], ["places", _all apply {
        private _p = locationPosition _x;
        [text _x, type _x, [round (_p select 0), round (_p select 1)]]
    } select { (_x select 0) isNotEqualTo "" }]]
};

AIZ5_fnc_base = {
    if (!isNil "AIZ5_basePos") exitWith { AIZ5_basePos };
    private _pos = [];
    { if (_pos isEqualTo [] && {(getMarkerType _x) isNotEqualTo "" || {(markerShape _x) isNotEqualTo ""}} && {(toLower _x) find "respawn" == 0}) then { _pos = getMarkerPos _x } } forEach allMapMarkers;
    if (_pos isEqualTo []) then {
        private _r = [west] call BIS_fnc_getRespawnPositions;
        if (_r isNotEqualTo []) then {
            private _f = _r select 0;
            _pos = if (_f isEqualType objNull) then { getPosATL _f } else { if (_f isEqualType "") then { getMarkerPos _f } else { _f } };
        };
    };
    if (_pos isEqualTo []) then { _pos = call AIZ3_fnc_playersCenter };
    AIZ5_basePos = [round (_pos select 0), round (_pos select 1)];
    AIZ5_basePos
};

// What one player perceives right now: used for adjudicating *actions*,
// civilian conversations and grounded "gut feeling" hints.
AIZ5_fnc_context = {
    params [["_name", ""]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { createHashMapFromArray [["ok", false], ["code", "PLAYER_NOT_FOUND"]] };
    private _ps = if (isNil "AIZ12_fnc_sideOfPlayer") then { side group _p } else { [_p] call AIZ12_fnc_sideOfPlayer };
    private _pos = getPosATL _p;
    private _enemies = [];
    // V012: an EMPTY vehicle has no group (side unknown) - it used to count as an enemy ("hostiles left and right of
    // you" at the motor pool). Only living men and CREWED vehicles count, and the side is the crew's side.
    {
        private _cr = if (_x isKindOf "CAManBase") then { [_x] } else { (crew _x) select { alive _x } };
        if (_cr isNotEqualTo []) then {
            private _s = side group (_cr select 0);
            if (_s != civilian && {_s != sideUnknown} && {(_s getFriend _ps) < 0.6}) then {
                _enemies pushBack [round (_p distance _x), [_p, _x] call AIZ5_fnc_relDir, (_p knowsAbout _x) > 1.5, [_x] call AIZ5_fnc_dispName];
            };
        };
    } forEach ((_p nearEntities [["CAManBase", "LandVehicle"], 400]) select { alive _x && {!isPlayer _x} });
    _enemies sort true;
    private _civs = [];
    // V010: allUnits also returns people sitting in vehicles (nearEntities ["CAManBase"] skipped them, so a rescued
    // civilian in your car "could not hear you"). A freed hostage in the player's group counts as a civilian too.
    private _myVeh = vehicle _p;
    {
        private _k = [_x, "N"] call AIZ5_fnc_key;
        _civs pushBack createHashMapFromArray [
            ["npc", _k], ["name", _x getVariable ["AIZ5_name", name _x]], ["dist", round (_p distance _x)],
            ["dir", [_p, _x] call AIZ5_fnc_relDir], ["placedByZeus", (_x getVariable ["AIZ5_npc", false])],
            ["inMyVehicle", _myVeh != _p && {vehicle _x == _myVeh}], ["hostage", _x getVariable ["AIZ9_hostage", false]]];
    } forEach (allUnits select { alive _x && {!isPlayer _x} && {(_x distance _p) < 40}
        && {(side group _x) == civilian || {_x getVariable ["AIZ9_hostage", false]}} });
    _civs = [_civs, [], { (if (_x get "inMyVehicle") then { -1 } else { _x get "dist" }) }, "ASCEND"] call BIS_fnc_sortBy;
    private _vehs = [];
    {
        _vehs pushBack createHashMapFromArray [
            ["vehicle", [_x, "V"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName],
            ["kind", if (_x isKindOf "Helicopter") then {"helicopter"} else { if (_x isKindOf "Plane") then {"plane"} else { if (_x isKindOf "Ship") then {"boat"} else {"car"} } }],
            ["dist", round (_p distance _x)], ["crew", { alive _x } count (crew _x)], ["alive", alive _x],
            ["empty", ({ alive _x } count (crew _x)) == 0]];
    } forEach ((_p nearEntities [["LandVehicle", "Air", "Ship"], 40]) select { _x != vehicle _p });
    private _things = [];
    {
        _things pushBack createHashMapFromArray [
            ["object", [_x, "T"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName],
            ["dist", round (_p distance _x)], ["mass", round (getMass _x)], ["attached", !isNull (attachedTo _x)]];
    } forEach ((nearestObjects [_p, ["ThingX", "ReammoBox_F", "Land_Suitcase_F", "Land_Sack_F"], 8]) select { !(_x isKindOf "CAManBase") });
    private _loc = nearestLocations [_pos, ["NameCityCapital", "NameCity", "NameVillage", "NameLocal"], 3000];
    private _place = if (_loc isEqualTo []) then {""} else { format ["%1 (%2 m)", text (_loc select 0), round (_pos distance2D (locationPosition (_loc select 0)))] };
    private _bld = nearestBuilding _p;
    createHashMapFromArray [
        ["ok", true], ["player", name _p], ["pos", [round (_pos select 0), round (_pos select 1)]],
        ["heading", round (getDir _p)], ["inVehicle", if (vehicle _p == _p) then {""} else { [vehicle _p] call AIZ5_fnc_dispName }],
        ["stance", stance _p], ["damage", (round ((damage _p) * 100)) / 100], ["place", _place],
        ["indoors", (!isNull _bld) && {(_p distance _bld) < 8}], ["daytime", (round (daytime * 10)) / 10],
        ["enemies", _enemies select [0, 6]], ["civilians", _civs select [0, 6]],
        ["vehicles", _vehs select [0, 6]], ["objects", _things select [0, 6]]
    ]
};

AIZ5_fnc_findVehicles = {
    params [["_kind", "any"], ["_center", []], ["_radius", 3000]];
    if (_center isEqualTo []) then { _center = call AIZ5_fnc_base };
    private _cls = switch (toLower _kind) do {
        case "helicopter": { ["Helicopter"] };
        case "plane": { ["Plane"] };
        case "boat": { ["Ship"] };
        case "car": { ["Car", "Tank"] };
        default { ["LandVehicle", "Air", "Ship"] };
    };
    private _c3 = [_center select 0, _center select 1, 0];
    private _list = (nearestObjects [_c3, _cls, _radius]) select { alive _x && {!(_x isKindOf "ParachuteBase")} };
    createHashMapFromArray [["ok", true], ["vehicles", (_list select [0, 8]) apply {
        private _p = getPosATL _x;
        createHashMapFromArray [["vehicle", [_x, "V"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName],
            ["pos", [round (_p select 0), round (_p select 1)]], ["dist", round (_x distance2D _c3)],
            ["crew", { alive _x } count (crew _x)], ["fuel", (round ((fuel _x) * 100)) / 100],
            ["side", if ((count crew _x) > 0) then { str (side group ((crew _x) select 0)) } else {"EMPTY"}]]
    }]]
};

// ---------------------------------------------------------------- importer (V010)
// Three channels, polled every 0.2 s from an EachFrame handler, executed UNSCHEDULED. Batch N runs from whichever
// channel has it first; AIZ5_seq only goes up, so nothing runs twice and a broken batch can never block the queue.
//   dll   : aizeus_x64.dll in the Arma 3 folder reads %LOCALAPPDATA%\AIZeus\bridge\c_N.sqf with plain file I/O
//   root  : the same folder through the <Arma 3>\aizeus_cmd junction (file patching reads the game folder fresh)
//   inbox : inbox.sqf - one file whose CONTENT changes ([[n,"code"],...])
//   file  : <mission>\aizeus5\c_N.sqf (V5 importer)
// A batch missing for 3 s while a later one exists is skipped (AIZ5_GAP N) and the agent resends it.
AIZ5_fnc_extOk = {
    private _v = "aizeus" callExtension "version";
    if (_v isEqualTo "") exitWith { AIZ5_extNote = "not loaded (BattlEye on, or aizeus_x64.dll missing in the Arma 3 folder)"; false };
    if ((_v find "AIZeusBridge 2") != 0) exitWith { AIZ5_extNote = format ["old extension '%1' loaded - untick the @AIZeus mod", _v]; false };
    AIZ5_extNote = _v + " " + ("aizeus" callExtension "dir");
    true
};

// [n] -> the text of c_n.sqf straight from disk through the extension, "" if it does not exist (yet)
AIZ5_fnc_extRead = {
    params ["_n"];
    private _out = "";
    private _off = 0;
    private _guard = 0;
    while { _guard < 600 } do {
        _guard = _guard + 1;
        private _r = "aizeus" callExtension format ["read|%1|%2", _n, _off];
        if (_r isEqualTo "" || {_r isEqualTo "-1"}) exitWith { _out = "" };
        private _i = _r find "|";
        private _total = parseNumber (_r select [0, _i]);
        private _rest = _r select [_i + 1];
        private _j = _rest find "|";
        private _next = parseNumber (_rest select [0, _j]);
        _out = _out + (_rest select [_j + 1]);
        if (_next <= _off || {_next >= _total}) exitWith {};
        _off = _next;
    };
    _out
};

// same path, different letter case: Windows doesn't care, an engine path cache might
AIZ5_fnc_caseVariant = {
    params ["_s", "_k"];
    private _a = toArray _s;
    private _bit = 0;
    {
        if (_x >= 97 && {_x <= 122} && {_bit < 20}) then {
            if ((floor (_k / (2 ^ _bit))) % 2 == 1) then { _a set [_forEachIndex, _x - 32] };
            _bit = _bit + 1;
        };
    } forEach _a;
    toString _a
};

AIZ5_fnc_inboxPaths = {
    private _p = [AIZ5_dir + "inbox.sqf"];
    if (AIZ5_rootDir isNotEqualTo "") then { _p pushBack (AIZ5_rootDir + "inbox.sqf") };
    _p
};

// one (path, reader) combination per call; new entries land in AIZ5_inboxMap
AIZ5_fnc_inboxPoll = {
    private _paths = call AIZ5_fnc_inboxPaths;
    private _nr = 3;
    private _k = AIZ5_pollK % ((count _paths) * _nr);
    AIZ5_pollK = AIZ5_pollK + 1;
    private _path = _paths select (floor (_k / _nr));
    private _r = _k % _nr;
    private _raw = "";
    if (_r == 0) then { _raw = loadFile _path };
    if (_r == 1) then { _raw = preprocessFile _path };
    if (_r == 2) then { AIZ5_caseK = AIZ5_caseK + 1; _raw = loadFile ([_path, AIZ5_caseK] call AIZ5_fnc_caseVariant) };
    private _key = format ["%1|%2", _path, _r];
    if (_raw isEqualTo "" || {_raw isEqualTo (AIZ5_inboxSeen getOrDefault [_key, ""])}) exitWith {};
    AIZ5_inboxSeen set [_key, _raw];
    private _list = call compile _raw;
    if (isNil "_list" || {!(_list isEqualType [])}) exitWith {};
    { if ((_x select 0) >= AIZ5_seq) then { AIZ5_inboxMap set [_x select 0, _x select 1] } } forEach _list;
};

// batch _n is not there: is a LATER one there? then skip _n after 3 s
AIZ5_fnc_gapCheck = {
    params ["_n"];
    private _later = -1;
    if (AIZ5_dll) then { _later = parseNumber ("aizeus" callExtension format ["next|%1", _n + 1]) };
    if (_later < 0) then { { if (_x > _n && {_later < 0 || {_x < _later}}) then { _later = _x } } forEach (keys AIZ5_inboxMap) };
    if (_later < 0) then {
        if (fileExists (AIZ5_dir + "c_" + str (_n + 1) + ".sqf")) then { _later = _n + 1 } else {
            if (fileExists (AIZ5_dir + "c_" + str (_n + 2) + ".sqf")) then { _later = _n + 2 } };
    };
    if (_later < 0) exitWith { AIZ5_gapN = -1 };
    if (AIZ5_gapN != _n) exitWith { AIZ5_gapN = _n; AIZ5_gapT = diag_tickTime };
    if (diag_tickTime - AIZ5_gapT > 3) then {
        for "_g" from _n to ((_later - 1) min (_n + 20)) do { diag_log format ["AIZ5_GAP %1", _g] };
        AIZ5_seq = _later;
        AIZ5_gapN = -1;
    };
};

AIZ5_fnc_startImporter = {
    diag_log "AIZ5_DIAG importer starting (V010: dll + game-folder link + inbox + mission files)";
    AIZ5_dll = call AIZ5_fnc_extOk;
    AIZ5_rootDir = if ((loadFile "\aizeus_cmd\probe.sqf") isNotEqualTo "") then { "\aizeus_cmd\" } else { "" };
    AIZ5_bridgeMode = "none";
    AIZ5_inboxMap = createHashMap;
    AIZ5_inboxSeen = createHashMap;
    AIZ5_pollK = 0;
    AIZ5_caseK = 1;
    AIZ5_gapN = -1;
    AIZ5_gapT = 0;
    AIZ5_seq = 1;
    // skip everything left over from an earlier session, on every channel
    while { fileExists (AIZ5_dir + "c_" + (str AIZ5_seq) + ".sqf") } do { AIZ5_seq = AIZ5_seq + 1 };
    {
        private _raw = loadFile _x;
        if (_raw isNotEqualTo "") then {
            private _l = call compile _raw;
            if (!isNil "_l" && {_l isEqualType []}) then { { AIZ5_seq = AIZ5_seq max ((_x select 0) + 1) } forEach _l };
        };
    } forEach (call AIZ5_fnc_inboxPaths);
    if (AIZ5_dll) then { AIZ5_seq = AIZ5_seq max ((parseNumber ("aizeus" callExtension "last")) + 1) };
    AIZ5_nextPoll = 0;
    AIZ5_nextHb = 0;
    AIZ5_nextProbe = diag_tickTime + 10;
    diag_log format ["AIZ5_DIAG extension: %1 | game-folder link: %2", AIZ5_extNote, if (AIZ5_rootDir isEqualTo "") then {"off"} else {"on"}];
    diag_log format ["AIZ5_READY %1 %2", AIZ5_seq, AIZ5_bridgeMode];
    diag_log "AIZ5_DIAG installing the EachFrame poller";
    AIZ5_importerEH = addMissionEventHandler ["EachFrame", {
        if (diag_tickTime < AIZ5_nextPoll) exitWith {};
        AIZ5_nextPoll = diag_tickTime + 0.2;
        if (diag_tickTime > AIZ5_nextHb) then {
            AIZ5_nextHb = diag_tickTime + 10;
            diag_log format ["AIZ5_HB %1 %2", AIZ5_seq, AIZ5_bridgeMode];
        };
        if (isNil "AIZ5_firstPoll") then { AIZ5_firstPoll = true; diag_log format ["AIZ5_DIAG first poll (dll %1)", AIZ5_dll] };
        // started the agent after the mission, or the link came later? look again every 10 s
        if (diag_tickTime > AIZ5_nextProbe) then {
            AIZ5_nextProbe = diag_tickTime + 10;
            if (!AIZ5_dll && {call AIZ5_fnc_extOk}) then { AIZ5_dll = true; diag_log format ["AIZ5_DIAG extension ON: %1", AIZ5_extNote] };
            if (AIZ5_rootDir isEqualTo "" && {(loadFile "\aizeus_cmd\probe.sqf") isNotEqualTo ""}) then {
                AIZ5_rootDir = "\aizeus_cmd\"; diag_log "AIZ5_DIAG game-folder link ON" };
            { if (_x < AIZ5_seq) then { AIZ5_inboxMap deleteAt _x } } forEach (keys AIZ5_inboxMap);
        };
        if (!AIZ5_dll || {AIZ5_gapN >= 0}) then { call AIZ5_fnc_inboxPoll };
        for "_k" from 1 to 4 do {
            private _n = AIZ5_seq;
            private _code = "";
            private _via = "";
            if (AIZ5_dll) then { _code = [_n] call AIZ5_fnc_extRead; _via = "dll" };
            if (_code isEqualTo "" && {AIZ5_rootDir isNotEqualTo ""}) then {
                private _f = AIZ5_rootDir + "c_" + (str _n) + ".sqf";
                if (fileExists _f) then { _code = preprocessFileLineNumbers _f; _via = "root" };
            };
            if (_code isEqualTo "") then { _code = AIZ5_inboxMap getOrDefault [_n, ""]; _via = "inbox" };
            if (_code isEqualTo "") then {
                private _f = AIZ5_dir + "c_" + (str _n) + ".sqf";
                if (fileExists _f) then { _code = preprocessFileLineNumbers _f; _via = "file" };
            };
            if (_code isEqualTo "") exitWith { [_n] call AIZ5_fnc_gapCheck };
            AIZ5_seq = _n + 1;                    // advance FIRST: a broken batch can never block the queue
            AIZ5_gapN = -1;
            AIZ5_inboxMap deleteAt _n;
            if (_via isNotEqualTo AIZ5_bridgeMode) then {
                AIZ5_bridgeMode = _via;
                diag_log format ["AIZ5_BRIDGE %1 %2", _via, if (_via isEqualTo "dll") then { AIZ5_extNote } else { AIZ5_rootDir }];
            };
            diag_log format ["AIZ5_BEGIN %1", _n];
            call compile _code;
            diag_log format ["AIZ5_END %1", _n];
        };
    }];
};

diag_log "AIZ5: core loaded";
