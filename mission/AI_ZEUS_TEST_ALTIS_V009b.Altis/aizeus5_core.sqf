/*
    AI ZEUS V5 - CORE (server)
    Fast command importer + replies + entity keys + world lookups.

    IN : <mission>\aizeus5\c_<n>.sqf  (written atomically by Agent_V5)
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
    private _ps = side group _p;
    private _pos = getPosATL _p;
    private _enemies = [];
    {
        _enemies pushBack [round (_p distance _x), [_p, _x] call AIZ5_fnc_relDir, (_p knowsAbout _x) > 1.5, [_x] call AIZ5_fnc_dispName];
    } forEach ((_p nearEntities [["CAManBase", "LandVehicle"], 400]) select {
        alive _x && {!isPlayer _x} && {((side group _x) getFriend _ps) < 0.6} && {(side group _x) != civilian}
    });
    _enemies sort true;
    private _civs = [];
    {
        private _k = [_x, "N"] call AIZ5_fnc_key;
        _civs pushBack createHashMapFromArray [
            ["npc", _k], ["name", _x getVariable ["AIZ5_name", name _x]], ["dist", round (_p distance _x)],
            ["dir", [_p, _x] call AIZ5_fnc_relDir], ["placedByZeus", (_x getVariable ["AIZ5_npc", false])]];
    } forEach ((_p nearEntities ["CAManBase", 40]) select { alive _x && {!isPlayer _x} && {(side group _x) == civilian} });
    private _vehs = [];
    {
        _vehs pushBack createHashMapFromArray [
            ["vehicle", [_x, "V"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName],
            ["kind", if (_x isKindOf "Helicopter") then {"helicopter"} else { if (_x isKindOf "Plane") then {"plane"} else { if (_x isKindOf "Ship") then {"boat"} else {"car"} } }],
            ["dist", round (_p distance _x)], ["crew", { alive _x } count (crew _x)], ["alive", alive _x]];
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

// ---------------------------------------------------------------- importer
AIZ5_fnc_startImporter = {
    // V009b: with the @AIZeus mod loaded, commands are read through the aizeus extension (plain Windows file
    // access, works while Arma has focus). Without the mod: the V5 file importer below, as before.
    diag_log "AIZ5_DIAG importer starting - calling the @AIZeus extension";
    private _init = "aizeus" callExtension "init";
    diag_log format ["AIZ5_DIAG extension init answered: '%1'", _init];
    AIZ5_dll = (_init select [0, 3]) isEqualTo "OK|";
    AIZ5_bridgeMode = if (AIZ5_dll) then {"dll"} else {"files"};
    AIZ5_seq = 1;
    if (!AIZ5_dll) then {
        while { (preprocessFileLineNumbers (AIZ5_dir + "c_" + (str AIZ5_seq) + ".sqf")) isNotEqualTo "" } do { AIZ5_seq = AIZ5_seq + 1 };
    };
    AIZ5_nextPoll = 0;
    AIZ5_nextHb = 0;
    diag_log format ["AIZ5_BRIDGE %1 %2", AIZ5_bridgeMode, if (AIZ5_dll) then { _init select [3] } else {
        format ["extension answered '%1' (version '%2') - is @AIZeus loaded and BattlEye OFF?", _init, "aizeus" callExtension "version"] }];
    diag_log format ["AIZ5_READY %1 %2", AIZ5_seq, AIZ5_bridgeMode];
    diag_log "AIZ5_DIAG installing the EachFrame poller";
    AIZ5_importerEH = addMissionEventHandler ["EachFrame", {
        if (diag_tickTime < AIZ5_nextPoll) exitWith {};
        AIZ5_nextPoll = diag_tickTime + 0.2;
        if (diag_tickTime > AIZ5_nextHb) then {
            AIZ5_nextHb = diag_tickTime + 10;
            diag_log format ["AIZ5_HB %1 %2", AIZ5_seq, AIZ5_bridgeMode];
        };
        if (isNil "AIZ5_firstPoll") then { AIZ5_firstPoll = true; diag_log format ["AIZ5_DIAG first poll (%1 mode)", AIZ5_bridgeMode] };
        for "_k" from 1 to 4 do {
            private _n = AIZ5_seq;
            private _code = "";
            if (AIZ5_dll) then {
                _n = parseNumber ("aizeus" callExtension format ["next|%1", AIZ5_seq]);
                if (_n >= 0) then {
                    private _c = parseNumber ("aizeus" callExtension format ["chunks|%1", _n]);
                    for "_i" from 0 to (_c - 1) do { _code = _code + ("aizeus" callExtension format ["chunk|%1", _i]) };
                    "aizeus" callExtension format ["done|%1", _n];
                };
            } else {
                _code = preprocessFileLineNumbers (AIZ5_dir + "c_" + (str AIZ5_seq) + ".sqf");
            };
            if (_n < 0 || {_code isEqualTo ""}) exitWith { if (_n >= 0 && {AIZ5_dll}) then { AIZ5_seq = _n + 1 } };
            AIZ5_seq = _n + 1;
            diag_log format ["AIZ5_BEGIN %1", _n];
            call compile _code;
            diag_log format ["AIZ5_END %1", _n];
        };
    }];
};

diag_log "AIZ5: core loaded";
