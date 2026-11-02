/*
    AI ZEUS V3 - CORE  (server only)
    =================================
    Action ledger, structured results, command importer, query channel.

    TRANSPORT (same proven mechanism as V2, separate folder):
      IN  : <mission>\aizeus3\c_<seq>.sqf   written atomically by the Python agent
      OUT : diag_log lines in the .rpt that the Python agent tails

    OUT LINE TAGS
      AIZ3_READY <seq>                  importer started, waiting for c_<seq>
      AIZ3_HB <seq> <time> <busyAction> importer heartbeat (every 10 s)
      AIZ3_RX <seq>                     command file read (before compile)
      AIZ3_DONE <seq>                   command script reached its end
      AIZ3_RES <reqId> <i> <n> <chunk>  chunked JSON reply to a query
      AIZ3_ACT <actionId> <i> <n> <chunk>  action lifecycle record (begin/end/reject)
      AIZ3_SNAP <snapId> <i> <n> <chunk>   chunked JSON world snapshot
      AIZ3_EVT <seq> <i> <n> <chunk>       mission event

    ERROR MODEL (verified against BIKI 'try'):
      try/catch only catches values passed to `throw`. Engine runtime errors
      ("Error in expression") are NOT catchable and the script usually keeps
      running. Therefore:
        * every primitive validates its own inputs and throws a structured
          error array  [category, code, message, stepKey]
        * every created entity is written to the ledger IMMEDIATELY after
          creation, so partial side effects survive any later failure
        * the Python agent also scans the .rpt for engine errors between an
          action's begin/end markers and treats a missing end marker as
          TIMEOUT_UNKNOWN (then queries AIZ3_fnc_qActionStatus).
*/
if (!isServer) exitWith {};
if (!isNil "AIZ3_loaded") exitWith { diag_log "AIZ3: core already loaded" };
AIZ3_loaded     = true;
AIZ3_apiVersion = "3.0.0";
AIZ3_dir        = "aizeus3\";

// ---------------------------------------------------------------- limits
AIZ3_maxUnitsTotal     = 40;    // live units owned by V3 actions
AIZ3_maxUnitsPerAction = 16;
AIZ3_maxVehPerAction   = 2;
AIZ3_visRange          = 1200;  // beyond this a spawn point counts as not visible
AIZ3_skill             = 0.45;
AIZ3_snapInterval      = 10;
AIZ3_staleBusy         = 90;    // seconds before a 'running' action no longer blocks others

// ---------------------------------------------------------------- state
AIZ3_ledger      = createHashMap;  // actionId -> hashmap (see AIZ3_fnc_ledgerNew)
AIZ3_groupsByKey = createHashMap;  // "G12" -> group
AIZ3_vehByKey    = createHashMap;  // "V3"  -> vehicle
AIZ3_objectives  = createHashMap;  // objId -> hashmap
AIZ3_events      = [];
AIZ3_eventSeq    = 0;
AIZ3_groupSeq    = 0;
AIZ3_vehSeq      = 0;
AIZ3_snapSeq     = 0;
AIZ3_busy        = "";
AIZ3_busySince   = 0;
AIZ3_curAction   = "";
AIZ3_faults      = createHashMap;  // test-only fault injection: primitive -> remaining count

// =====================================================================
// JSON (copied from the proven V2 encoder so V3 is self-contained)
// =====================================================================
AIZ3_fnc_jsonStr = {
    params ["_s"];
    if !(_s isEqualType "") then { _s = str _s };
    private _out = "";
    {
        switch (_x) do {
            case 34: { _out = _out + (toString [92, 34]) };
            case 92: { _out = _out + (toString [92, 92]) };
            case 10: { _out = _out + (toString [92]) + "n" };
            case 13: { };
            case  9: { _out = _out + (toString [92]) + "t" };
            default { if (_x >= 32) then { _out = _out + (toString [_x]) } };
        };
    } forEach (toArray _s);
    """" + _out + """"
};

AIZ3_fnc_json = {
    params ["_v"];
    if (isNil "_v") exitWith { "null" };
    switch (typeName _v) do {
        case "STRING":  { [_v] call AIZ3_fnc_jsonStr };
        case "BOOL":    { if (_v) then {"true"} else {"false"} };
        case "SCALAR":  {
            if (!finite _v) exitWith { "0" };
            // str() switches to exponent notation (1e+006) above ~1e6 - not valid JSON
            if (abs _v >= 999999) exitWith { if (_v > 0) then {"999999"} else {"-999999"} };
            if (_v % 1 == 0) then { str (round _v) } else { str ((round (_v * 100)) / 100) };
        };
        case "ARRAY":   { "[" + ((_v apply { [_x] call AIZ3_fnc_json }) joinString ",") + "]" };
        case "HASHMAP": {
            private _parts = [];
            { _parts pushBack (([_x] call AIZ3_fnc_jsonStr) + ":" + ([_y] call AIZ3_fnc_json)) } forEach _v;
            "{" + (_parts joinString ",") + "}"
        };
        case "GROUP":   { [_v getVariable ["AIZ3_key", str _v]] call AIZ3_fnc_jsonStr };
        case "OBJECT":  { [_v getVariable ["AIZ3_key", str _v]] call AIZ3_fnc_jsonStr };
        default         { [str _v] call AIZ3_fnc_jsonStr };
    };
};

AIZ3_fnc_emitChunked = {
    params ["_prefix", "_json"];
    private _size = 700;
    private _n = (ceil ((count _json) / _size)) max 1;
    for "_i" from 0 to (_n - 1) do {
        diag_log format ["%1 %2 %3 %4", _prefix, _i, _n, (_json select [_i * _size, _size])];
    };
};

// AIZ3_ACT <actionId> <i> <n> <chunk>   (chunked: summaries can be long)
AIZ3_fnc_emitAct = {
    params ["_h"];
    ["AIZ3_ACT " + (_h getOrDefault ["action", "?"]), [_h] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

// =====================================================================
// SMALL HELPERS (used by translated skills - keep sqflint-compatible names)
// =====================================================================
AIZ3_fnc_ok = {
    params [["_data", createHashMap]];
    _data set ["ok", true];
    _data
};

// structured failure: throws [category, code, message, step]
AIZ3_fnc_fail = {
    params ["_cat", "_code", "_msg", ["_step", ""]];
    throw [_cat, _code, _msg, _step];
};

// safe field access for translated skills: [hashmap, "field"] call AIZ3_fnc_get
AIZ3_fnc_get = {
    params ["_h", "_k"];
    if (!(_h isEqualType createHashMap)) exitWith {
        ["RUNTIME", "BAD_RECORD", format ["field '%1' requested from a non-record value", _k], ""] call AIZ3_fnc_fail;
    };
    if (!(_k in _h)) exitWith {
        ["RUNTIME", "MISSING_FIELD", format ["record has no field '%1'", _k], ""] call AIZ3_fnc_fail;
    };
    _h get _k
};

AIZ3_fnc_pos3 = {
    params ["_p"];
    if (!(_p isEqualType []) || {count _p < 2}) exitWith {
        ["INVALID_ARGUMENT", "BAD_POSITION", format ["expected [x,y] got %1", _p], ""] call AIZ3_fnc_fail;
    };
    [_p select 0, _p select 1, 0]
};

// [pos, distance, bearingDeg] -> pos   (SQF sin/cos take degrees)
AIZ3_fnc_offset = {
    params ["_p", "_d", "_b"];
    _p = [_p] call AIZ3_fnc_pos3;
    [(_p select 0) + _d * (sin _b), (_p select 1) + _d * (cos _b), 0]
};

AIZ3_fnc_dist2d = {
    params ["_a", "_b"];
    ([_a] call AIZ3_fnc_pos3) distance2D ([_b] call AIZ3_fnc_pos3)
};

AIZ3_fnc_bearing = {
    params ["_a", "_b"];
    ([_a] call AIZ3_fnc_pos3) getDir ([_b] call AIZ3_fnc_pos3)
};

AIZ3_fnc_playerSide = {
    private _pl = allPlayers select { alive _x };
    if (_pl isEqualTo []) exitWith { west };
    side group (_pl select 0)
};

AIZ3_fnc_playersCenter = {
    private _pl = allPlayers select { alive _x };
    if (_pl isEqualTo []) exitWith { [0, 0, 0] };
    private _sx = 0; private _sy = 0;
    { private _p = getPosATL _x; _sx = _sx + (_p select 0); _sy = _sy + (_p select 1) } forEach _pl;
    [_sx / (count _pl), _sy / (count _pl), 0]
};

AIZ3_fnc_sideFromName = {
    params ["_n"];
    switch (toLower _n) do {
        case "west"; case "blufor": { west };
        case "east"; case "opfor": { east };
        case "independent"; case "guer"; case "indfor": { independent };
        default { sideUnknown };
    };
};

AIZ3_fnc_ownedUnitsAlive = {
    private _n = 0;
    {
        private _a = _y;
        {
            if (!isNull _x) then { _n = _n + ({ alive _x } count (units _x)) };
        } forEach ((_a get "groups") apply { AIZ3_groupsByKey getOrDefault [_x, grpNull] });
    } forEach AIZ3_ledger;
    _n
};

// =====================================================================
// LEDGER
// =====================================================================
AIZ3_fnc_ledgerNew = {
    params ["_aid", "_skill", "_ver"];
    createHashMapFromArray [
        ["id", _aid], ["skill", _skill], ["version", _ver],
        ["status", "new"], ["attempt", 0],
        ["steps", createHashMap],          // stepKey -> [signature, resultHashmap, createdRefs]
        ["groups", []], ["vehicles", []], ["markers", []], ["tasks", []],
        ["outputs", createHashMap],
        ["error", []], ["started", -1], ["finished", -1],
        ["unitsCreated", 0]
    ]
};

AIZ3_fnc_cur = {
    if (AIZ3_curAction isEqualTo "" || {!(AIZ3_curAction in AIZ3_ledger)}) exitWith {
        ["LOCALITY_BRIDGE", "NO_ACTIVE_ACTION", "mutating primitive called outside AIZ3_fnc_runAction", ""] call AIZ3_fnc_fail;
    };
    AIZ3_ledger get AIZ3_curAction
};

// Returns the cached result hashmap if this step already completed with the
// same signature, otherwise nil. If the step completed with a DIFFERENT
// signature (implementation changed after a repair), its entities are cleaned
// up first so the new version starts from a known state.
AIZ3_fnc_stepCached = {
    params ["_step", "_sig"];
    private _a = call AIZ3_fnc_cur;
    private _steps = _a get "steps";
    if (!(_step in _steps)) exitWith { nil };
    private _e = _steps get _step;
    // only a COMPLETED step with the same signature is reused; a partial
    // (crashed mid-way) or re-parameterised step is cleaned up and redone
    if ((_e select 0) isEqualTo _sig && {(_e select 1) getOrDefault ["ok", false]}) exitWith { _e select 1 };
    [_a, _step] call AIZ3_fnc_cleanupStep;
    nil
};

AIZ3_fnc_stepStore = {
    params ["_step", "_sig", "_res", ["_refs", []]];
    private _a = call AIZ3_fnc_cur;
    (_a get "steps") set [_step, [_sig, _res, _refs]];
    _res
};

AIZ3_fnc_recordGroup = {
    params ["_a", "_grp", "_step"];
    AIZ3_groupSeq = AIZ3_groupSeq + 1;
    private _key = format ["G%1", AIZ3_groupSeq];
    _grp setVariable ["AIZ3_key", _key];
    _grp setVariable ["AIZ3_action", _a get "id"];
    _grp setVariable ["AIZ3_step", _step];
    AIZ3_groupsByKey set [_key, _grp];
    (_a get "groups") pushBack _key;
    _key
};

AIZ3_fnc_recordVehicle = {
    params ["_a", "_veh", "_step"];
    AIZ3_vehSeq = AIZ3_vehSeq + 1;
    private _key = format ["V%1", AIZ3_vehSeq];
    _veh setVariable ["AIZ3_key", _key];
    _veh setVariable ["AIZ3_action", _a get "id"];
    _veh setVariable ["AIZ3_step", _step];
    AIZ3_vehByKey set [_key, _veh];
    (_a get "vehicles") pushBack _key;
    _key
};

AIZ3_fnc_deleteGroupKey = {
    params ["_key"];
    private _grp = AIZ3_groupsByKey getOrDefault [_key, grpNull];
    private _n = 0;
    if (!isNull _grp) then {
        {
            private _v = vehicle _x;
            if (_v != _x && {(_v getVariable ["AIZ3_key", ""]) isEqualTo ""}) then { moveOut _x };
            deleteVehicle _x; _n = _n + 1;
        } forEach (units _grp);
        deleteGroup _grp;
    };
    AIZ3_groupsByKey deleteAt _key;
    _n
};

AIZ3_fnc_deleteVehKey = {
    params ["_key"];
    private _veh = AIZ3_vehByKey getOrDefault [_key, objNull];
    if (!isNull _veh) then {
        { deleteVehicle _x } forEach ((crew _veh) select { !isPlayer _x });
        deleteVehicle _veh;
    };
    AIZ3_vehByKey deleteAt _key;
    1
};

AIZ3_fnc_cleanupStep = {
    params ["_a", "_step"];
    private _steps = _a get "steps";
    if (!(_step in _steps)) exitWith { 0 };
    private _refs = (_steps get _step) select 2;
    private _n = 0;
    {
        _x params ["_kind", "_key"];
        switch (_kind) do {
            case "group":   { _n = _n + ([_key] call AIZ3_fnc_deleteGroupKey); _a set ["groups", (_a get "groups") - [_key]] };
            case "vehicle": { _n = _n + ([_key] call AIZ3_fnc_deleteVehKey);   _a set ["vehicles", (_a get "vehicles") - [_key]] };
            case "marker":  { deleteMarker _key; _a set ["markers", (_a get "markers") - [_key]] };
        };
    } forEach _refs;
    _steps deleteAt _step;
    diag_log format ["AIZ3: cleaned step %1 of %2 (%3 entities)", _step, _a get "id", _n];
    _n
};

// =====================================================================
// ACTION RUNNER
// [actionId, skillId, version, bodyCode, paramPairs] call AIZ3_fnc_runAction
// =====================================================================
AIZ3_fnc_runAction = {
    params ["_aid", "_skill", "_ver", "_body", ["_pairs", []]];
    private _a = AIZ3_ledger getOrDefault [_aid, createHashMap];

    // Idempotent re-submission: a finished action is reported, never re-run.
    if ((count _a) > 0 && {(_a get "status") in ["done", "cleaned"]}) exitWith {
        [createHashMapFromArray [["event", "reject"], ["action", _aid], ["code", "ALREADY_" + toUpper (_a get "status")]]] call AIZ3_fnc_emitAct;
    };
    // Serialise world mutations: one action at a time (stale lock expires).
    if (AIZ3_busy isNotEqualTo "" && {AIZ3_busy isNotEqualTo _aid} && {time - AIZ3_busySince < AIZ3_staleBusy}) exitWith {
        [createHashMapFromArray [["event", "reject"], ["action", _aid], ["code", "BUSY"], ["busy", AIZ3_busy]]] call AIZ3_fnc_emitAct;
    };
    if ((count _a) > 0 && {(_a get "status") isEqualTo "running"} && {AIZ3_busy isEqualTo _aid}) exitWith {
        [createHashMapFromArray [["event", "reject"], ["action", _aid], ["code", "ALREADY_RUNNING"]]] call AIZ3_fnc_emitAct;
    };
    if ((count _a) == 0) then {
        _a = [_aid, _skill, _ver] call AIZ3_fnc_ledgerNew;
        AIZ3_ledger set [_aid, _a];
    };
    _a set ["skill", _skill];
    _a set ["version", _ver];
    _a set ["status", "running"];
    _a set ["attempt", (_a get "attempt") + 1];
    _a set ["started", time];
    _a set ["error", []];
    AIZ3_busy = _aid; AIZ3_busySince = time; AIZ3_curAction = _aid;

    [createHashMapFromArray [["event", "begin"], ["action", _aid], ["skill", _skill], ["version", _ver], ["attempt", _a get "attempt"]]] call AIZ3_fnc_emitAct;

    private _in = createHashMapFromArray _pairs;
    private _err = [];
    try {
        [_in] call _body;
    } catch {
        _err = _exception;
        if (!(_err isEqualType [])) then { _err = ["RUNTIME", "THROWN", str _err, ""] };
    };

    _a set ["finished", time];
    if (_err isEqualTo []) then {
        _a set ["status", "done"];
        if (!isNil "AIZ3_fnc_registerEditable") then { [_a] call AIZ3_fnc_registerEditable };
    } else {
        _a set ["status", "failed"];
        _a set ["error", _err];
    };
    AIZ3_busy = ""; AIZ3_curAction = "";

    private _end = [_aid] call AIZ3_fnc_actionSummary;
    _end set ["event", "end"];
    [_end] call AIZ3_fnc_emitAct;
    ["action_" + (_a get "status"), createHashMapFromArray [["action", _aid], ["skill", _skill], ["error", _err]]] call AIZ3_fnc_pushEvent;
};

AIZ3_fnc_actionSummary = {
    params ["_aid"];
    private _a = AIZ3_ledger getOrDefault [_aid, createHashMap];
    if ((count _a) == 0) exitWith {
        createHashMapFromArray [["action", _aid], ["exists", false]]
    };
    private _groups = (_a get "groups") apply {
        private _g = AIZ3_groupsByKey getOrDefault [_x, grpNull];
        createHashMapFromArray [
            ["key", _x],
            ["exists", !isNull _g],
            ["alive", if (isNull _g) then {0} else { { alive _x } count (units _g) }],
            ["waypoints", if (isNull _g) then {0} else { (count (waypoints _g)) - 1 }]
        ]
    };
    private _vehs = (_a get "vehicles") apply {
        private _v = AIZ3_vehByKey getOrDefault [_x, objNull];
        createHashMapFromArray [["key", _x], ["exists", !isNull _v], ["alive", alive _v]]
    };
    // [stepKey, ok, resultHashmap] - results are small and carry the
    // spawn-time safety evidence used by technical verification
    private _steps = [];
    { _steps pushBack [_x, (_y select 1) getOrDefault ["ok", false], _y select 1] } forEach (_a get "steps");
    createHashMapFromArray [
        ["action", _aid], ["exists", true],
        ["skill", _a get "skill"], ["version", _a get "version"],
        ["status", _a get "status"], ["attempt", _a get "attempt"],
        ["steps", _steps], ["groups", _groups], ["vehicles", _vehs],
        ["markers", _a get "markers"], ["outputs", _a get "outputs"],
        ["unitsCreated", _a get "unitsCreated"],
        ["error", _a get "error"],
        ["started", _a get "started"], ["finished", _a get "finished"],
        ["busy", AIZ3_busy], ["now", time]
    ]
};

// collect skill outputs:  ["key", value] call AIZ3_fnc_out
AIZ3_fnc_out = {
    params ["_k", "_v"];
    private _a = call AIZ3_fnc_cur;
    (_a get "outputs") set [_k, _v];
};

// bounded list access for translated skills: [list, index] call AIZ3_fnc_item
AIZ3_fnc_item = {
    params ["_l", "_i"];
    if (!(_l isEqualType []) || {_i < 0} || {_i >= count _l}) exitWith {
        ["RUNTIME", "INDEX_OUT_OF_RANGE", format ["index %1 of list size %2", _i, if (_l isEqualType []) then {count _l} else {-1}], ""] call AIZ3_fnc_fail;
    };
    _l select _i
};

// assertion inside translated skills
AIZ3_fnc_assert = {
    params ["_cond", "_code", "_msg", "_step"];
    if (!_cond) then { ["POSTCONDITION", _code, _msg, _step] call AIZ3_fnc_fail };
};

// =====================================================================
// QUERY CHANNEL   ["Q12", { expression }] call AIZ3_fnc_query
// =====================================================================
AIZ3_fnc_query = {
    params ["_id", "_code"];
    private _r = createHashMap;
    try {
        _r = call _code;
    } catch {
        _r = createHashMapFromArray [["ok", false], ["error", _exception]];
    };
    if (isNil "_r") then { _r = createHashMapFromArray [["ok", false], ["error", ["RUNTIME", "NIL_RESULT", "query returned nil", ""]]] };
    ["AIZ3_RES " + _id, [_r] call AIZ3_fnc_json] call AIZ3_fnc_emitChunked;
};

// =====================================================================
// CONTROL COMMANDS (not skill steps)
// =====================================================================
// Remove every entity created by an action. _onlyUnseen keeps groups that a
// player can currently see (fairness: no visible despawning).
AIZ3_fnc_cleanupAction = {
    params ["_aid", ["_onlyUnseen", true]];
    private _a = AIZ3_ledger getOrDefault [_aid, createHashMap];
    if ((count _a) == 0) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_ACTION"]] };
    if (AIZ3_busy isEqualTo _aid) exitWith { createHashMapFromArray [["ok", false], ["code", "ACTION_RUNNING"]] };
    private _kept = [];
    private _deleted = 0;
    {
        private _g = AIZ3_groupsByKey getOrDefault [_x, grpNull];
        private _visible = false;
        if (_onlyUnseen && {!isNull _g}) then {
            _visible = ({ ([getPosATL _x] call AIZ3_fnc_visibleCount) > 0 } count ((units _g) select { alive _x })) > 0;
        };
        if (_visible) then { _kept pushBack _x } else { _deleted = _deleted + ([_x] call AIZ3_fnc_deleteGroupKey) };
    } forEach (+(_a get "groups"));
    { [_x] call AIZ3_fnc_deleteVehKey } forEach (_a get "vehicles");
    { deleteMarker _x } forEach (_a get "markers");
    _a set ["groups", _kept];
    _a set ["vehicles", []];
    _a set ["markers", []];
    // steps whose entities are gone are forgotten so a later retry re-creates them
    { if (((_y select 2) findIf { (_x select 1) in _kept }) < 0) then { (_a get "steps") deleteAt _x } } forEach (+(_a get "steps"));
    if (_kept isEqualTo []) then { _a set ["status", "cleaned"] };
    ["action_cleaned", createHashMapFromArray [["action", _aid], ["deleted", _deleted], ["keptVisible", _kept]]] call AIZ3_fnc_pushEvent;
    createHashMapFromArray [["ok", true], ["deleted", _deleted], ["keptVisible", _kept], ["status", _a get "status"]]
};

// Mark a stuck 'running' action failed so the lock is released.
AIZ3_fnc_abortAction = {
    params ["_aid"];
    private _a = AIZ3_ledger getOrDefault [_aid, createHashMap];
    if ((count _a) == 0) exitWith { createHashMapFromArray [["ok", false], ["code", "UNKNOWN_ACTION"]] };
    if ((_a get "status") isEqualTo "running") then {
        _a set ["status", "failed"];
        _a set ["error", ["TIMEOUT_UNKNOWN", "ABORTED", "aborted by agent after timeout", ""]];
    };
    if (AIZ3_busy isEqualTo _aid) then { AIZ3_busy = ""; AIZ3_curAction = "" };
    [_aid] call AIZ3_fnc_actionSummary
};

// test-only: make the next N calls of a primitive fail with RUNTIME/FAULT_INJECTED
AIZ3_fnc_injectFault = {
    params ["_prim", ["_count", 1]];
    AIZ3_faults set [_prim, _count];
    createHashMapFromArray [["ok", true], ["primitive", _prim], ["count", _count]]
};

AIZ3_fnc_checkFault = {
    params ["_prim", "_step"];
    private _n = AIZ3_faults getOrDefault [_prim, 0];
    if (_n > 0) then {
        AIZ3_faults set [_prim, _n - 1];
        ["RUNTIME", "FAULT_INJECTED", format ["test fault injected into %1", _prim], _step] call AIZ3_fnc_fail;
    };
};

AIZ3_fnc_setLimits = {
    params ["_pairs"];
    {
        _x params ["_k", "_v"];
        switch (_k) do {
            case "maxUnitsTotal":     { AIZ3_maxUnitsTotal = _v };
            case "maxUnitsPerAction": { AIZ3_maxUnitsPerAction = _v };
            case "maxVehPerAction":   { AIZ3_maxVehPerAction = _v };
            case "visRange":          { AIZ3_visRange = _v };
            case "skill":             { AIZ3_skill = _v };
            case "snapInterval":      { AIZ3_snapInterval = _v };
        };
    } forEach _pairs;
    createHashMapFromArray [["ok", true], ["maxUnitsTotal", AIZ3_maxUnitsTotal], ["maxUnitsPerAction", AIZ3_maxUnitsPerAction]]
};

// =====================================================================
// COMMAND IMPORTER
// Each command file runs in its own spawned script, so an engine error in
// one command can never kill the importer loop.
// =====================================================================
AIZ3_fnc_startImporter = {
    // V012: the V3 file importer is off unless AIZ12_legacyImport is true (init.sqf): the agent writes no
    // aizeus3\c_N.sqf files any more, and polling them made ~10,000 "Script not found" warnings per session.
    // The V3 heartbeat line stays.
    if !(missionNamespace getVariable ["AIZ12_legacyImport", true]) exitWith {
        [] spawn { AIZ3_seq = 1; while { true } do { sleep 10; diag_log format ["AIZ3_HB %1 %2 %3", AIZ3_seq, round time, if (AIZ3_busy isEqualTo "") then {"-"} else {AIZ3_busy}] } };
        diag_log "AIZ3: file importer off (V012)";
    };
    [] spawn {
        AIZ3_seq = 1;
        while { (preprocessFileLineNumbers (AIZ3_dir + "c_" + (str AIZ3_seq) + ".sqf")) isNotEqualTo "" } do {
            AIZ3_seq = AIZ3_seq + 1;
        };
        diag_log format ["AIZ3_READY %1", AIZ3_seq];
        private _lastHb = -100;
        while { true } do {
            private _code = preprocessFileLineNumbers (AIZ3_dir + "c_" + (str AIZ3_seq) + ".sqf");
            if (_code isNotEqualTo "") then {
                private _n = AIZ3_seq;
                AIZ3_seq = AIZ3_seq + 1;
                diag_log format ["AIZ3_RX %1", _n];
                private _fn = compile _code;
                [_n, _fn] spawn {
                    params ["_n", "_fn"];
                    call _fn;
                    diag_log format ["AIZ3_DONE %1", _n];
                };
            } else {
                sleep 0.5;
            };
            if (time - _lastHb > 10) then {
                _lastHb = time;
                diag_log format ["AIZ3_HB %1 %2 %3", AIZ3_seq, round time, if (AIZ3_busy isEqualTo "") then {"-"} else {AIZ3_busy}];
            };
        };
    };
};

diag_log format ["AIZ3: core %1 loaded", AIZ3_apiVersion];
