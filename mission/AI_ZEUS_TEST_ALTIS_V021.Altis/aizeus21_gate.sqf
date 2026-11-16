/*
    AI ZEUS V021 - THE GATE (server). New, additive file; loaded by aizeus21_init.sqf. D4 §3.

    Every world-changing command from the agent arrives as one fixed call:
        [1, id, epoch, controller, notAfter, verb, args] call AIZ21_fnc_gate;
    The gate checks, in this order: epoch, claim, ledger (an id runs at most once per epoch), cancel, expiry,
    verb / enabled / arguments, the single world lock, the verb's guards. Then it stores the id as running, emits
    AIZG_ACK and runs the verb body in a SPAWNED script under a supervisor with a time limit. The result is stored
    and emitted as AIZG_END (done / error / aborted). A terminal id is never run again: a duplicate gets the stored
    END back with replay = true.

    Called from the importer's EachFrame handler (unscheduled): nothing here sleeps; bodies run in their own script.

    Lines: "<prefix> <key> <i> <n> <json chunk>" through AIZ3_fnc_emitChunked, as the existing reports.
*/
if (!isServer) exitWith {};

AIZ21_claim = "";
AIZ21_ledger = createHashMap;     // id -> hashmap: verb, st, t0, t1, res, prod
AIZ21_lock = "";
AIZ21_results = createHashMap;    // id -> [ok, res, prod] written by the body's wrapper

AIZ21_fnc_emit = {
    params ["_prefix", "_key", "_h"];
    [format ["%1 %2", _prefix, _key], [_h] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

AIZ21_fnc_ref = {
    params ["_id", "_why"];
    ["AIZG_REF", _id, createHashMapFromArray [["id", _id], ["why", _why], ["t", time]]] call AIZ21_fnc_emit;
};

AIZ21_fnc_endLine = {
    params ["_id", "_e", ["_replay", false]];
    ["AIZG_END", _id, createHashMapFromArray [["id", _id], ["st", _e get "st"], ["t", _e getOrDefault ["t1", time]],
        ["res", _e getOrDefault ["res", createHashMap]], ["prod", _e getOrDefault ["prod", []]], ["replay", _replay]]] call AIZ21_fnc_emit;
};

// [pos, d] -> "" when every player is at least d away and nobody can see it, else "unseen"
AIZ21_fnc_guardUnseen = {
    params ["_pos", "_d"];
    if (([_pos] call AIZ3_fnc_nearestPlayerDist) < _d) exitWith { "unseen" };
    if (([_pos] call AIZ3_fnc_visibleCount) > 0) exitWith { "unseen" };
    ""
};

// [verb, args] -> "" or the failed guard's name. The verb table says which guard applies (D4 §3.3).
AIZ21_fnc_guards = {
    params ["_spec", "_args"];
    private _kind = _spec select 4;
    if (_kind isEqualTo "") exitWith { "" };
    if (_kind isEqualTo "group") exitWith {
        private _g = [_args select 0] call AIZ21_fnc_group;
        if (isNull _g) exitWith { "group_ok" };
        if (({ alive _x } count (units _g)) == 0) exitWith { "group_ok" };
        if (((units _g) findIf { isPlayer _x }) >= 0) exitWith { "group_ok" };
        ""
    };
    // "create": the position is at argument index (_spec select 6); the guard is the LAST argument [kind, d]
    private _pos = _args select (_spec select 6);
    private _g = _args select ((count _args) - 1);
    if (!(_g isEqualType []) || {(count _g) < 2}) exitWith { "bad_guard" };
    _g params ["_gk", "_gd"];
    if !(_gd isEqualType 0) exitWith { "bad_guard" };
    if (_gd < (_spec select 5)) exitWith { "bad_guard" };
    if (_gk isEqualTo "unseen") exitWith { [_pos, _gd] call AIZ21_fnc_guardUnseen };
    // at_base (owner 2026-11-16): a vehicle a player asked for at base may appear in front of him, in view, but only
    // inside the base area (distance d from the base position, at most 800 m) and only for spawn_vehicle
    if (_gk isEqualTo "at_base" && {(_spec select 7)}) exitWith {
        if (_gd > 800) exitWith { "bad_guard" };
        if ((_pos distance2D (call AIZ5_fnc_base)) > _gd) exitWith { "at_base" };
        ""
    };
    if (_gk isEqualTo "los_only" && {(_spec select 7)}) exitWith {
        if (([_pos] call AIZ3_fnc_nearestPlayerDist) < _gd) exitWith { "los_only" };
        if (([_pos] call AIZ3_fnc_visibleCount) > 0) exitWith { "los_only" };
        ""
    };
    "bad_guard"
};

// argument count and types (spec select 3: list of type names, "ANY" accepted)
AIZ21_fnc_argsOk = {
    params ["_types", "_args"];
    if !(_args isEqualType []) exitWith { false };
    if ((count _args) != (count _types)) exitWith { false };
    private _ok = true;
    { if (_x isNotEqualTo "ANY" && {(typeName (_args select _forEachIndex)) isNotEqualTo _x}) exitWith { _ok = false } } forEach _types;
    _ok
};

AIZ21_fnc_gate = {
    params [["_v", 0], ["_id", ""], ["_epoch", ""], ["_ctl", ""], ["_notAfter", 0], ["_verb", ""], ["_args", []]];
    if (_v != 1 || {_id isEqualTo ""}) exitWith { ["AIZG_ERR", "gate", createHashMapFromArray [["where", "gate"], ["what", "bad header"]]] call AIZ21_fnc_emit };
    // 1. epoch
    if (_epoch isNotEqualTo AIZP_epoch) exitWith { [_id, "WRONG_EPOCH"] call AIZ21_fnc_ref };
    // 2. claim
    if (AIZ21_claim isEqualTo "") then {
        AIZ21_claim = _ctl;
        ["AIZG_CLAIM", "claim", createHashMapFromArray [["e", AIZP_epoch], ["c", AIZ21_claim], ["t", time]]] call AIZ21_fnc_emit;
    };
    if (AIZ21_claim isNotEqualTo _ctl) exitWith { [_id, "WRONG_CONTROLLER"] call AIZ21_fnc_ref };
    // 3. ledger: never run an id twice
    private _old = AIZ21_ledger getOrDefault [_id, createHashMap];
    if ((count _old) > 0) exitWith {
        private _st = _old get "st";
        switch (true) do {
            case (_st isEqualTo "running"): { ["AIZG_ACK", _id, createHashMapFromArray [["id", _id], ["t", time]]] call AIZ21_fnc_emit };
            case (_st in ["expired", "cancelled"]): { [_id, toUpper _st] call AIZ21_fnc_ref };
            default { [_id, _old, true] call AIZ21_fnc_endLine };
        };
    };
    // 4. cancel (tombstone)
    if (_verb isEqualTo "cancel") exitWith {
        private _tgt = if (_args isEqualType [] && {(count _args) > 0}) then { _args select 0 } else { "" };
        private _te = AIZ21_ledger getOrDefault [_tgt, createHashMap];
        private _e = createHashMapFromArray [["verb", "cancel"], ["t0", time], ["t1", time], ["prod", []]];
        if ((count _te) == 0) then {
            AIZ21_ledger set [_tgt, createHashMapFromArray [["verb", "?"], ["st", "cancelled"], ["t0", time], ["t1", time]]];
            _e set ["st", "done"]; _e set ["res", createHashMapFromArray [["cancelled", _tgt]]];
        } else {
            _e set ["st", "error"]; _e set ["res", createHashMapFromArray [["why", "target " + (_te get "st")]]];
        };
        AIZ21_ledger set [_id, _e];
        [_id, _e] call AIZ21_fnc_endLine;
    };
    // 5. expiry, on the mission clock
    if (time > _notAfter) exitWith {
        AIZ21_ledger set [_id, createHashMapFromArray [["verb", _verb], ["st", "expired"], ["t0", time], ["t1", time]]];
        [_id, "EXPIRED"] call AIZ21_fnc_ref;
    };
    // 6. verb, enabled, arguments (nothing stored)
    private _spec = AIZ21_verbs getOrDefault [_verb, []];
    if (_spec isEqualTo []) exitWith { [_id, "UNKNOWN_VERB"] call AIZ21_fnc_ref };
    if !(AIZ21_enabled getOrDefault [_verb, false]) exitWith { [_id, "DISABLED"] call AIZ21_fnc_ref };
    if !([_spec select 3, _args] call AIZ21_fnc_argsOk) exitWith { [_id, "BAD_ARGS"] call AIZ21_fnc_ref };
    // 7. the single world lock (not stored: the same id may come again)
    private _world = (_spec select 1) isEqualTo "world";
    if (_world && {AIZ21_lock isNotEqualTo ""}) exitWith { [_id, "BUSY"] call AIZ21_fnc_ref };
    // 8. guards, judged now on the mission's own data
    private _why = [_spec, _args] call AIZ21_fnc_guards;
    if (_why isNotEqualTo "") exitWith { [_id, "GUARD:" + _why] call AIZ21_fnc_ref };
    // 9. store, lock, acknowledge, take the "before" lists for product diffs
    private _e = createHashMapFromArray [["verb", _verb], ["st", "running"], ["t0", time], ["prod", []]];
    AIZ21_ledger set [_id, _e];
    if (_world) then { AIZ21_lock = _id };
    ["AIZG_ACK", _id, createHashMapFromArray [["id", _id], ["t", time]]] call AIZ21_fnc_emit;
    private _before = [+allGroups, +vehicles, +allMines];
    // 10. run the body in its own script under a supervisor
    private _h = [_id, _spec select 0, _args] spawn {
        params ["_id", "_code", "_args"];
        private _r = [_args, _id] call _code;
        if (!isNil "_r") then { AIZ21_results set [_id, _r] };
    };
    [_id, _h, (_spec select 2), _before, _world] spawn AIZ21_fnc_supervise;
};

// 11-12: wait for the body or its time limit; store and emit the end; tag products; release the lock
AIZ21_fnc_supervise = {
    params ["_id", "_h", "_maxS", "_before", "_world"];
    private _t0 = time;
    waitUntil { sleep 0.1; (scriptDone _h) || {(time - _t0) > _maxS} };
    private _e = AIZ21_ledger get _id;
    private _r = AIZ21_results getOrDefault [_id, []];
    AIZ21_results deleteAt _id;
    private _prod = [];
    private _st = "aborted";
    private _res = createHashMap;
    if (!(scriptDone _h)) then {
        terminate _h;
        _res set ["why", "time limit"];
    } else {
        if (_r isEqualType [] && {(count _r) >= 2}) then {
            if (_r select 0) then {
                _st = "done";
                _res = _r select 1;
                if ((count _r) > 2) then { _prod = _r select 2 };
            } else {
                _st = "error";
                _res = createHashMapFromArray [["why", str (_r select 1)]];
            };
        } else {
            _res set ["why", "body ended without a result"];
        };
    };
    // products the body did not return: groups and vehicles that appeared while it ran (only one world action runs)
    if (_world) then {
        _before params ["_g0", "_v0", ["_m0", []]];
        {
            if (!(_x in _m0)) then {                             // mines placed by the body (ied, minefield)
                AIZ21_objSeq = AIZ21_objSeq + 1;
                private _ref = format ["O21_%1", AIZ21_objSeq];
                AIZ21_objects set [_ref, _x];
                _x setVariable ["AIZ21_ref", _ref];
                _prod pushBack createHashMapFromArray [["k", "object"], ["ref", _ref]];
            };
        } forEach allMines;
        private _known = _prod apply { _x get "ref" };
        {
            private _gid = _x call AIZP_fnc_id;
            if (!(_x in _g0) && {!(_gid in _known)} && {((units _x) findIf { isPlayer _x }) < 0}) then {
                _prod pushBack createHashMapFromArray [["k", "group"], ["ref", _gid]];
            };
        } forEach allGroups;
        {
            private _vid = _x call AIZP_fnc_id;
            // a spawn_object product is already returned under its own reference (Arma lists it in `vehicles` too)
            if (!(_x in _v0) && {!(_vid in _known)} && {(_x getVariable ["AIZ21_ref", ""]) isEqualTo ""}) then { _prod pushBack createHashMapFromArray [["k", "vehicle"], ["ref", _vid]] };
        } forEach vehicles;
    };
    { [_x, _id] call AIZ21_fnc_tagProduct } forEach _prod;
    _e set ["st", _st]; _e set ["t1", time]; _e set ["res", _res]; _e set ["prod", _prod];
    if (AIZ21_lock isEqualTo _id) then { AIZ21_lock = "" };
    [_id, _e] call AIZ21_fnc_endLine;
    call AIZ21_fnc_tags;
};

// a product {k, ref} -> set AIZ21_tag on the group and its units, the vehicle and its crew, or the object
AIZ21_fnc_tagProduct = {
    params ["_p", "_id"];
    private _k = _p get "k";
    private _ref = _p get "ref";
    if (_k isEqualTo "marker") exitWith { AIZ21_markerTags set [_ref, _id] };
    private _o = [_ref] call AIZ21_fnc_find;
    if (_o isEqualType grpNull) then {
        if (!isNull _o) then { _o setVariable ["AIZ21_tag", _id]; { _x setVariable ["AIZ21_tag", _id] } forEach (units _o) };
    } else {
        if (!isNull _o) then { _o setVariable ["AIZ21_tag", _id]; { _x setVariable ["AIZ21_tag", _id] } forEach (crew _o) };
    };
};

// a reference -> the group or object: an AIZP id (netId / str) of a group or vehicle, an AIZ5 key, or a V021 object
AIZ21_fnc_group = {
    params ["_ref"];
    private _o = [_ref] call AIZ21_fnc_find;
    if (_o isEqualType objNull) then { if (isNull _o) then { grpNull } else { group _o } } else { _o }
};

AIZ21_fnc_find = {
    params ["_ref"];
    if !(_ref isEqualType "") exitWith { objNull };
    private _o = AIZ5_byKey getOrDefault [_ref, objNull];
    if (!isNull _o) exitWith { _o };
    private _i = allGroups findIf { (_x call AIZP_fnc_id) isEqualTo _ref };
    if (_i >= 0) exitWith { allGroups select _i };
    private _j = vehicles findIf { (_x call AIZP_fnc_id) isEqualTo _ref };
    if (_j >= 0) exitWith { vehicles select _j };
    private _m = AIZ21_objects getOrDefault [_ref, objNull];
    _m
};

// the heartbeat: every 2 s
AIZ21_fnc_heartbeat = {
    ["AIZG_HB", "hb", createHashMapFromArray [["e", AIZP_epoch], ["t", time], ["c", AIZ21_claim], ["f", AIZ21_lock]]] call AIZ21_fnc_emit;
};

diag_log "AIZ5_DIAG V021 gate loaded";
