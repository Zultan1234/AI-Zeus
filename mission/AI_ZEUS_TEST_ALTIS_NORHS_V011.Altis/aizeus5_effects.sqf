/*
    AI ZEUS V5 - VOICES & GAME-MASTER EFFECTS (server)
      radio   : real side radio (sideChat from an HQ identity) - no "[Side]" prefix
      npcSay  : a civilian speaks; only players within 30 m read it ("Name: text")
      gm      : Zeus/game-master text: hint box (top right), global line, or centre title
      animate, civReact, attach, revealIntel : D&D-style consequences of player *actions*
    Every function returns a hashmap with "ok" and, on failure, a "code" the agent can narrate.
*/
if (!isServer) exitWith {};

AIZ5_fnc_sideOf = {
    params ["_n"];
    switch (toLower _n) do {
        case "west"; case "blufor": { west };
        case "east"; case "opfor": { east };
        case "independent"; case "guer"; case "indfor": { independent };
        case "civilian": { civilian };
        default { call AIZ3_fnc_playerSide };
    };
};

// [text, side, identity]   identity: HQ | Base | PAPA_BEAR | AirBase | BLU | OPF | IND | IND_G
AIZ5_fnc_radio = {
    params ["_text", ["_sideName", ""], ["_identity", "HQ"]];
    if (_text isEqualTo "" || {count _text > 400}) exitWith { createHashMapFromArray [["ok", false], ["code", "BAD_TEXT"]] };
    if (!(_identity in ["HQ", "Base", "PAPA_BEAR", "AirBase", "BLU", "OPF", "IND", "IND_G"])) then { _identity = "HQ" };
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    [[_side, _identity], _text] remoteExec ["sideChat", _side];
    diag_log format ["AIZEUS: RADIO %1/%2: %3", _side, _identity, _text];
    createHashMapFromArray [["ok", true], ["recipients", { side group _x == _side } count allPlayers]]
};

// [npcKey or "" (= nearest civilian to the player), text, playerName]
AIZ5_fnc_npcResolve = {
    params ["_key", "_playerName"];
    private _c = [_key] call AIZ5_fnc_obj;
    if (isNull _c) then {
        private _p = [_playerName] call AIZ5_fnc_player;
        if (!isNull _p) then {
            private _near = (_p nearEntities ["CAManBase", 30]) select { alive _x && {!isPlayer _x} && {(side group _x) == civilian} };
            _near = _near apply { [_p distance _x, _x] };
            _near sort true;
            if (_near isNotEqualTo []) then { _c = (_near select 0) select 1 };
            // V011: soldiers (enemy or friendly) can talk too - fall back to the nearest non-player man
            if (isNull _c) then {
                private _any = (_p nearEntities ["CAManBase", 30]) select { alive _x && {!isPlayer _x} };
                _any = _any apply { [_p distance _x, _x] };
                _any sort true;
                if (_any isNotEqualTo []) then { _c = (_any select 0) select 1 };
            };
        };
    };
    _c
};

AIZ5_fnc_npcSay = {
    params ["_key", "_text", ["_playerName", ""]];
    private _c = [_key, _playerName] call AIZ5_fnc_npcResolve;
    if (isNull _c || {!alive _c}) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_NPC_NEARBY"]] };
    private _nm = _c getVariable ["AIZ5_name", name _c];
    private _to = allPlayers select { (_x distance _c) < 30 };
    if (_to isEqualTo []) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_PLAYER_IN_EARSHOT"], ["npc", _nm]] };
    { [format ["%1: %2", _nm, _text]] remoteExec ["systemChat", _x] } forEach _to;
    private _p = [_playerName] call AIZ5_fnc_player;
    if (!isNull _p) then { _c doWatch _p; _c lookAt _p };
    [_c] spawn { params ["_c"]; _c setRandomLip true; sleep 3; _c setRandomLip false };
    diag_log format ["AIZEUS: NPC %1: %2", _nm, _text];
    createHashMapFromArray [["ok", true], ["npc", [_c, "N"] call AIZ5_fnc_key], ["name", _nm], ["heardBy", count _to]]
};

// [text, display hint|global|title, playerName or "" for everyone]
AIZ5_fnc_gm = {
    params ["_text", ["_display", "hint"], ["_target", ""]];
    private _to = 0;
    if (_target isNotEqualTo "") then {
        private _p = [_target] call AIZ5_fnc_player;
        if (!isNull _p) then { _to = _p };
    };
    switch (toLower _display) do {
        case "global": { [format ["Zeus: %1", _text]] remoteExec ["systemChat", _to] };
        case "title":  { [[_text, "PLAIN DOWN", 1.5]] remoteExec ["titleText", _to] };
        default        { [_text] remoteExec ["hint", _to] };
    };
    diag_log format ["AIZEUS: GM(%1) %2", _display, _text];
    createHashMapFromArray [["ok", true]]
};

// [targetKind player|npc, nameOrKey, preset, repetitions]
AIZ5_fnc_animate = {
    params ["_kind", "_who", ["_preset", "pushups"], ["_reps", 1]];
    private _anim = switch (toLower _preset) do {
        case "pushups":   { "AmovPercMstpSnonWnonDnon_exercisePushup" };
        case "squats":    { "AmovPercMstpSnonWnonDnon_exercisekneeBendA" };
        case "surrender": { "AmovPercMstpSsurWnonDnon" };
        default { "" };
    };
    if (_anim isEqualTo "") exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_PRESET"], ["allowed", ["pushups", "squats", "surrender"]]] };
    private _u = if (toLower _kind == "player") then { [_who] call AIZ5_fnc_player } else { [_who, ""] call AIZ5_fnc_npcResolve };
    if (isNull _u || {!alive _u}) exitWith { createHashMapFromArray [["ok", false], ["code", "TARGET_NOT_FOUND"]] };
    if (vehicle _u != _u) exitWith { createHashMapFromArray [["ok", false], ["code", "IN_VEHICLE"]] };
    [_u, _anim, (_reps max 1) min 5] spawn {
        params ["_u", "_anim", "_reps"];
        for "_i" from 1 to _reps do {
            [_u, _anim] remoteExec ["playMoveNow", _u];
            sleep 4;
        };
    };
    createHashMapFromArray [["ok", true], ["animation", _anim]]
};

// [npcKey or "", reaction flee|cower|surrender|calm|approach|follow, playerName]
AIZ5_fnc_civReact = {
    params ["_key", "_reaction", ["_playerName", ""]];
    private _c = [_key, _playerName] call AIZ5_fnc_npcResolve;
    if (isNull _c || {!alive _c}) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_NPC_NEARBY"]] };
    private _p = [_playerName] call AIZ5_fnc_player;
    switch (toLower _reaction) do {
        case "flee": {
            _c setUnitPos "UP"; _c forceSpeed -1; _c setSpeedMode "FULL";
            _c doMove (if (isNull _p) then { _c getPos [300, random 360] } else { _c getPos [300, _p getDir _c] });
        };
        case "cower": { doStop _c; _c setUnitPos "DOWN" };
        case "surrender": { doStop _c; _c playMoveNow "AmovPercMstpSsurWnonDnon" };
        case "approach": { if (!isNull _p) then { _c setUnitPos "UP"; _c doMove (getPosATL _p) } };
        case "follow": {
            if (!isNull _p) then {
                [_c, _p] spawn { params ["_c", "_p"]; for "_i" from 1 to 40 do { if (!alive _c || {!alive _p}) exitWith {}; _c doMove (getPosATL _p); sleep 4 } };
            };
        };
        default { _c setUnitPos "AUTO"; doStop _c };
    };
    createHashMapFromArray [["ok", true], ["npc", [_c, "N"] call AIZ5_fnc_key], ["reaction", _reaction]]
};

// Player tries to attach a carried object to a vehicle. [playerName, objectKey or "", vehicleKey or ""]
AIZ5_fnc_attach = {
    params ["_name", ["_objKey", ""], ["_vehKey", ""]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { createHashMapFromArray [["ok", false], ["code", "PLAYER_NOT_FOUND"]] };
    private _veh = [_vehKey] call AIZ5_fnc_obj;
    if (isNull _veh) then {
        private _v = (_p nearEntities [["LandVehicle", "Air", "Ship"], 15]) select { alive _x };
        if (_v isNotEqualTo []) then { _veh = _v select 0 };
    };
    if (isNull _veh) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_VEHICLE_NEARBY"]] };
    private _obj = [_objKey] call AIZ5_fnc_obj;
    private _cands = [];
    if (isNull _obj) then {
        _cands = (nearestObjects [_p, ["ThingX", "ReammoBox_F"], 6]) select { isNull (attachedTo _x) && {_x != _veh} };
        if (count _cands == 1) then { _obj = _cands select 0 };
    };
    if (isNull _obj) exitWith {
        createHashMapFromArray [["ok", false], ["code", if (_cands isEqualTo []) then {"NO_OBJECT_NEARBY"} else {"WHICH_OBJECT"}],
            ["candidates", _cands apply { [[_x, "T"] call AIZ5_fnc_key, [_x] call AIZ5_fnc_dispName, round (getMass _x)] }]]
    };
    if ((_obj distance _p) > 8) exitWith { createHashMapFromArray [["ok", false], ["code", "OBJECT_TOO_FAR"]] };
    private _mass = getMass _obj;
    if (_mass > AIZ5_liftLimit) exitWith {
        createHashMapFromArray [["ok", false], ["code", "TOO_HEAVY"], ["object", [_obj] call AIZ5_fnc_dispName], ["mass", round _mass]]
    };
    private _bb = boundingBoxReal _veh;
    _obj attachTo [_veh, [0, (((_bb select 0) select 1) + 0.4), 0.3]];
    ["attached", createHashMapFromArray [["object", [_obj] call AIZ5_fnc_dispName], ["vehicle", [_veh] call AIZ5_fnc_dispName]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["object", [_obj] call AIZ5_fnc_dispName], ["vehicle", [_veh] call AIZ5_fnc_dispName], ["mass", round _mass]]
};

// [[x,y], label] -> map marker for the players' side
AIZ5_fnc_revealIntel = {
    params ["_pos", ["_label", "Intel"]];
    AIZ5_intelSeq = (missionNamespace getVariable ["AIZ5_intelSeq", 0]) + 1;
    private _mk = format ["AIZ5_intel_%1", AIZ5_intelSeq];
    createMarker [_mk, [_pos select 0, _pos select 1, 0]];
    _mk setMarkerType "hd_unknown";
    _mk setMarkerColor "ColorOPFOR";
    _mk setMarkerText _label;
    createHashMapFromArray [["ok", true], ["marker", _mk]]
};

diag_log "AIZ5: effects loaded";
