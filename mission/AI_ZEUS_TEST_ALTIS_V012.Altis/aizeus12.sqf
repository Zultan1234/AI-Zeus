/*
    AI ZEUS V012 - mission additions (server), part 1 of 3. Loaded after V011 by aizeus12_init.sqf.
      AIZ12_fnc_unit           : any key (N5, P3 group, V7, player:<name>) -> ONE unit (a group gives its leader)
      AIZ12_fnc_sideOfPlayer   : the side a player started on (team-kills can't turn him into "the enemy")
      AIZ12_fnc_puppet         : the PUPPET CONTROLLER - one state per controlled civilian / hostage / prisoner:
                                 idle | follow | lead | goto | board | disembark | hands_up | captive | kneel | cower |
                                 flee | sit | talk | pose | release. Arma's group AI no longer moves these people:
                                 a single server loop does (leash follow, boarding, catching up, clean transitions).
      AIZ12_fnc_puppetStatus   : what a puppet is really doing (state, moved metres, distance, in vehicle)
      AIZ12_fnc_pose           : any unit / group plays a pose from a tested library (guards, sitting, briefing...)
      AIZ12_fnc_buildSet       : a composition WITH PEOPLE: objects + actors (posed units) + manned statics,
                                 anchored to a road direction, open ground or a building
    Overrides (same names, so every older caller gets the fix): AIZ5_fnc_npcResolve, AIZ8_fnc_rename,
    AIZ10_fnc_escort, AIZ9_fnc_civOrder, AIZ5_fnc_civReact, AIZ10_fnc_surrender.
    Every function returns a hashmap with "ok" and, on failure, a "code".
*/
if (!isServer) exitWith {};
if (!isNil "AIZ12_loaded") exitWith {};
AIZ12_loaded = true;

AIZ12_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ12_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };
AIZ12_fnc_ev = { params ["_type", "_pairs"]; [_type, createHashMapFromArray _pairs] call AIZ5_fnc_event };

// ------------------------------------------------------------------ resolving keys to ONE unit
// V011 bug: the liaison was a GROUP key (P49) -> "alive Group" script error, rename NOT_FOUND ("Kyle Wood").
AIZ12_fnc_unit = {
    params ["_k"];
    private _o = if (_k isEqualType "") then { [_k] call AIZ8_fnc_target } else { _k };
    if (_o isEqualType grpNull) exitWith {
        if (isNull _o) then { objNull } else {
            private _l = leader _o;
            if (alive _l) then { _l } else { private _a = (units _o) select { alive _x }; if (_a isEqualTo []) then { objNull } else { _a select 0 } }
        }
    };
    if (isNil "_o") then { objNull } else { _o }
};

AIZ12_fnc_playersSide = {
    private _pl = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
    if (_pl isEqualTo []) then { west } else { [_pl select 0] call AIZ12_fnc_sideOfPlayer }
};

AIZ12_fnc_sideOfPlayer = {
    params ["_p"];
    private _s = _p getVariable ["AIZ12_side", sideUnknown];
    if (_s == sideUnknown) then {
        _s = side group _p;
        if (_s in [west, east, independent]) then { _p setVariable ["AIZ12_side", _s] };
    };
    if (_s in [sideEnemy, sideUnknown, civilian]) then { west } else { _s }
};

// ------------------------------------------------------------------ overrides of older functions
AIZ5_fnc_npcResolve = {
    params ["_key", "_playerName"];
    private _c = if (_key isEqualTo "") then { objNull } else { [_key] call AIZ12_fnc_unit };
    if (isNull _c) then {
        private _p = [_playerName] call AIZ5_fnc_player;
        if (!isNull _p) then {
            private _near = (_p nearEntities ["CAManBase", 30]) select { alive _x && {!isPlayer _x} && {(side group _x) == civilian} };
            if (_near isEqualTo []) then { _near = (_p nearEntities ["CAManBase", 30]) select { alive _x && {!isPlayer _x} } };
            _near = _near apply { [_p distance _x, _x] };
            _near sort true;
            if (_near isNotEqualTo []) then { _c = (_near select 0) select 1 };
        };
    };
    _c
};

AIZ8_fnc_rename = {
    params ["_key", "_name"];
    private _u = [_key] call AIZ12_fnc_unit;
    if (isNull _u || {!(_u isKindOf "CAManBase")}) exitWith { ["NOT_FOUND"] call AIZ12_fnc_fail };
    _u setVariable ["AIZ5_name", _name, true];
    _u setName _name;
    createHashMapFromArray [["ok", true], ["npc", [_u, "N"] call AIZ5_fnc_key], ["name", _name]]
};

// ================================================================== PUPPET CONTROLLER
AIZ12_puppets = [];
AIZ12_captiveAnims = ["acts_aidlpsitmstpssurwnondnon", "amovpercmstpssurwnondnon", "acts_executionvictim", "acts_aidlpsitmstpssurwnondnon_loop"];
AIZ12_poseSets = createHashMapFromArray [
    ["guard", ["GUARD", "WATCH1", "WATCH2"]], ["watch", ["WATCH", "WATCH1", "WATCH2"]], ["idle", ["STAND1", "STAND2"]],
    ["sit_ground", ["SIT_LOW"]], ["sit_chair", ["SIT", "SIT1", "SIT2", "SIT3"]], ["sit_table", ["SIT_AT_TABLE"]],
    ["sit_high", ["SIT_HIGH", "SIT_HIGH1"]], ["lean", ["LEAN"]], ["lean_table", ["LEAN_ON_TABLE"]],
    ["briefing", ["BRIEFING"]], ["briefing_point", ["BRIEFING_POINT_LEFT", "BRIEFING_POINT_RIGHT", "BRIEFING_POINT_TABLE"]],
    ["listen", ["LISTEN_BRIEFING"]], ["kneel", ["KNEEL"]], ["repair", ["REPAIR_VEH_KNEEL", "REPAIR_VEH_STAND"]],
    ["repair_prone", ["REPAIR_VEH_PRONE"]], ["injured", ["PRONE_INJURED", "PRONE_INJURED_U1", "PRONE_INJURED_U2"]],
    ["medic", ["KNEEL_TREAT", "KNEEL_TREAT2"]], ["civ_idle", ["STAND_U1", "STAND_U2", "STAND_U3"]],
    ["civ_sit", ["SIT_LOW_U"]], ["civ_sit_chair", ["SIT_U1", "SIT_U2", "SIT_U3"]], ["sad", ["SIT_SAD1", "SIT_SAD2"]]
];
AIZ12_poseChair = ["sit_chair", "sit_table", "civ_sit_chair", "sit_high"];

// a unit ends any pose / captive animation / ambient animation and can move again
AIZ12_fnc_pFree = {
    params ["_u"];
    if (!isNil { _u getVariable "BIS_fnc_ambientAnim__animset" } || {_u getVariable ["AIZ11_anim", false]} || {_u getVariable ["AIZ12_posed", false]}) then {
        _u call BIS_fnc_ambientAnim__terminate;
        _u setVariable ["AIZ11_anim", false];
        _u setVariable ["AIZ12_posed", false];
    };
    if (!isNull attachedTo _u && {!((attachedTo _u) isKindOf "AllVehicles")}) then { detach _u };
    private _st = toLower (animationState _u);
    if ((AIZ12_captiveAnims findIf { (_st find _x) >= 0 }) >= 0 || {_u getVariable ["AIZ12_animLocked", false]}) then {
        [_u, ""] remoteExec ["switchMove", 0];
        _u playMoveNow "AmovPercMstpSnonWnonDnon";
    };
    _u setVariable ["AIZ12_animLocked", false];
    { _u enableAI _x } forEach ["MOVE", "PATH", "ANIM"];
    _u setUnitPos "UP";
    _u doWatch objNull;
};

// take a unit away from its group AI: own server-local group, no waypoints, calm, never fights
AIZ12_fnc_pPrepare = {
    params ["_u"];
    private _g = group _u;
    if (isNull _g || {count (units _g) > 1} || {(leader _g) != _u} || {(units _g) findIf { isPlayer _x } >= 0} || {!local _u}) then {
        private _s = side group _u;
        if (_s in [sideEnemy, sideUnknown, sideLogic]) then { _s = civilian };
        private _ng = createGroup [_s, true];
        [_u] joinSilent _ng;
        _g = _ng;
    };
    [_g] call AIZ10_fnc_clearWps;
    _g setBehaviour "CARELESS";
    _g setCombatMode "BLUE";
    _u allowFleeing 0;
    _u disableAI "AUTOCOMBAT";
    _u disableAI "TARGET";
    _u disableAI "AUTOTARGET";
    if !(_u in AIZ12_puppets) then { AIZ12_puppets pushBack _u };
};

// [unit or key, state, arg (player name | [x,y] | vehicle key | pose style), arg2] -> {ok, npc, name, state}
AIZ12_fnc_puppet = {
    params ["_k", ["_state", "idle"], ["_arg", ""], ["_arg2", ""]];
    private _u = [_k] call AIZ12_fnc_unit;
    if (isNull _u || {!alive _u}) exitWith { ["NPC_NOT_FOUND_OR_DEAD"] call AIZ12_fnc_fail };
    if (isPlayer _u) exitWith { ["IS_A_PLAYER"] call AIZ12_fnc_fail };
    _state = toLower _state;
    private _pl = objNull; private _pos = []; private _veh = objNull;
    if (_arg isEqualType "" && {_arg isNotEqualTo ""}) then {
        _pl = [_arg] call AIZ5_fnc_player;
        if (isNull _pl && {_state in ["board"]}) then { _veh = [_arg] call AIZ11_fnc_objOf };
    };
    if (_arg isEqualType [] && {count _arg >= 2}) then { _pos = [_arg select 0, _arg select 1, 0] };
    if (_arg2 isEqualType [] && {count _arg2 >= 2}) then { _pos = [_arg2 select 0, _arg2 select 1, 0] };
    if (isNull _pl && {_state in ["follow", "lead", "talk", "flee"]}) then {
        private _ps = (allPlayers select { alive _x }) apply { [_x distance _u, _x] };
        _ps sort true;
        if (_ps isNotEqualTo []) then { _pl = (_ps select 0) select 1 };
    };
    if (_state in ["follow", "lead", "talk"] && {isNull _pl}) exitWith { ["NO_PLAYER"] call AIZ12_fnc_fail };
    if (_state in ["lead", "goto"] && {_pos isEqualTo []}) exitWith { ["NEED_A_DESTINATION"] call AIZ12_fnc_fail };
    if (_state == "board") then {
        if (isNull _veh && {!isNull _pl} && {vehicle _pl != _pl}) then { _veh = vehicle _pl };
        if (isNull _veh) then {
            private _vs = (_u nearEntities [["Car", "Tank", "Air", "Ship"], 80]) select { alive _x && {([_x] call AIZ10_fnc_freeSeats) isNotEqualTo []} };
            _vs = _vs apply { [_x distance _u, _x] }; _vs sort true;
            if (_vs isNotEqualTo []) then { _veh = (_vs select 0) select 1 };
        };
    };
    if (_state == "board" && {isNull _veh}) exitWith { ["NO_VEHICLE_NEAR"] call AIZ12_fnc_fail };
    if (_state == "board" && {([_veh] call AIZ10_fnc_freeSeats) isEqualTo []}) exitWith { ["VEHICLE_FULL"] call AIZ12_fnc_fail };
    if (_state == "release") exitWith {
        [_u] call AIZ12_fnc_pFree;
        _u setVariable ["AIZ12_p", nil];
        _u setVariable ["AIZ12_follow", objNull, true];
        _u setVariable ["AIZ10_escort", objNull, true];
        AIZ12_puppets = AIZ12_puppets - [_u];
        { _u enableAI _x } forEach ["AUTOCOMBAT", "TARGET", "AUTOTARGET"];
        (group _u) setBehaviour "SAFE";
        createHashMapFromArray [["ok", true], ["npc", [_u, "N"] call AIZ5_fnc_key], ["state", "released"]]
    };
    // ---- clean transition: whatever the unit did before stops here
    [_u] call AIZ12_fnc_pPrepare;
    [_u] call AIZ12_fnc_pFree;
    if (vehicle _u != _u && {!(_state in ["board", "idle", "talk"])} && {!(_state == "follow" && {vehicle _pl == vehicle _u})}) then {
        unassignVehicle _u; [_u] orderGetIn false; moveOut _u;
    };
    if (_state == "disembark") then { _state = "idle" };
    _u setVariable ["AIZ12_follow", if (_state == "follow") then { _pl } else { objNull }, true];
    _u setVariable ["AIZ10_escort", if (_state == "follow") then { _pl } else { objNull }, true];
    // captives stay captive (a freed prisoner being escorted isn't a target); a surrendering soldier becomes one
    _u setCaptive (_state in ["hands_up", "captive"] || {captive _u});
    private _c = getPosATL _u;
    _u setVariable ["AIZ12_p", [_state, _pl, _pos, _veh, time, _c, time, _c, "", _arg2]];
    switch (_state) do {
        case "hands_up": {
            _u disableAI "MOVE"; doStop _u;
            [_u, "AmovPercMstpSsurWnonDnon"] remoteExec ["switchMove", 0];
            _u disableAI "ANIM"; _u setVariable ["AIZ12_animLocked", true];
        };
        case "captive": {
            _u disableAI "MOVE"; doStop _u;
            [_u, "Acts_AidlPsitMstpSsurWnonDnon_loop"] remoteExec ["switchMove", 0];
            _u disableAI "ANIM"; _u setVariable ["AIZ12_animLocked", true];
        };
        case "kneel": { doStop _u; _u setUnitPos "MIDDLE" };
        case "cower": { doStop _u; _u setUnitPos "DOWN" };
        case "sit": { doStop _u; [_u, if (side group _u == civilian) then {"civ_sit"} else {"sit_ground"}] call AIZ12_fnc_poseUnit };
        case "pose": { doStop _u; [_u, if (_arg2 isEqualType "" && {_arg2 isNotEqualTo ""}) then { _arg2 } else { if (_arg isEqualType "") then { _arg } else { "idle" } }] call AIZ12_fnc_poseUnit };
        case "talk": { doStop _u; _u doWatch _pl; _u lookAt _pl };
        case "idle": { doStop _u };
        case "flee": {
            (group _u) setSpeedMode "FULL"; _u forceSpeed -1;
            private _from = if (isNull _pl) then { getPosATL _u } else { getPosATL _pl };
            private _d = _u getPos [150, _from getDir _u];
            _u setVariable ["AIZ12_p", [_state, _pl, _d, _veh, time, _c, time, _c, "", _arg2]];
            _u doMove _d;
        };
        default {};
    };
    if (_state in ["follow", "lead", "goto", "board"]) then { [_u] call AIZ12_fnc_pTick };       // first move right now
    ["puppet", [["npc", [_u, "N"] call AIZ5_fnc_key], ["name", _u getVariable ["AIZ5_name", name _u]], ["state", _state], ["stage", "started"]]] call AIZ12_fnc_ev;
    createHashMapFromArray [["ok", true], ["npc", [_u, "N"] call AIZ5_fnc_key], ["name", _u getVariable ["AIZ5_name", name _u]], ["state", _state],
        ["player", if (isNull _pl) then {""} else { name _pl }], ["vehicle", if (isNull _veh) then {""} else { [_veh] call AIZ5_fnc_dispName }]]
};

// put the unit in the first free seat now (close) or walk to the vehicle
AIZ12_fnc_pBoard = {
    params ["_u", "_v", "_since"];
    if (vehicle _u == _v) exitWith { true };
    if (([_v] call AIZ10_fnc_freeSeats) isEqualTo []) exitWith { false };
    [_u] allowGetIn true;
    if ((_u distance _v) < 7 || {(time - _since) > 8 && {(_u distance _v) < 14}}) exitWith { [_u, _v] call AIZ10_fnc_seatNow; false };
    _u assignAsCargo _v;
    [_u] orderGetIn true;
    _u doMove (getPosATL _v);
    false
};

// doMove without spamming the path finder: only when the target moved 3 m or every 5 s
AIZ12_fnc_pMove = {
    params ["_u", "_t"];
    private _last = _u getVariable ["AIZ12_mv", [-100, [0, 0, 0]]];
    if (time - (_last select 0) > 5 || {((_last select 1) distance2D _t) > 3}) then {
        _u doMove _t;
        _u setVariable ["AIZ12_mv", [time, _t]];
    };
};

// one control step for one puppet (called every second by the loop)
AIZ12_fnc_pTick = {
    params ["_u"];
    private _p = _u getVariable ["AIZ12_p", []];
    if (_p isEqualTo []) exitWith {};
    _p params ["_state", "_pl", "_pos", "_veh", "_t0", "_c0", "_tProg", "_cProg", "_note", "_arg2"];
    private _me = getPosATL _u;
    private _emit = {
        params ["_stage", ["_extra", ""]];
        ["puppet", [["npc", [_u, "N"] call AIZ5_fnc_key], ["name", _u getVariable ["AIZ5_name", name _u]], ["state", _state],
            ["stage", _stage], ["note", _extra]]] call AIZ12_fnc_ev;
    };
    switch (_state) do {
        case "follow": {
            if (isNull _pl || {!alive _pl}) exitWith { _p set [0, "idle"]; doStop _u };
            private _pv = vehicle _pl; private _uv = vehicle _u;
            if (_pv != _pl) then {
                if (_uv != _pv) then {
                    if (_uv != _u) then { unassignVehicle _u; moveOut _u };
                    private _since = _u getVariable ["AIZ12_boardT", -1];
                    if (_since < 0) then { _since = time; _u setVariable ["AIZ12_boardT", time] };
                    if (([_pv] call AIZ10_fnc_freeSeats) isEqualTo []) then {
                        if (_note != "full") then {
                            [format ["%1 can't get in - %2 is full.", _u getVariable ["AIZ5_name", name _u], [_pv] call AIZ5_fnc_dispName]] remoteExec ["hint", _pl];
                            _p set [8, "full"];
                        };
                    } else {
                        if ([_u, _pv, _since] call AIZ12_fnc_pBoard) then { _u setVariable ["AIZ12_boardT", -1] };
                        if ((time - _since) > 20 && {(_u distance _pv) < 60} && {vehicle _u != _pv}) then { [_u, _pv] call AIZ10_fnc_seatNow };
                    };
                } else {
                    if (_u getVariable ["AIZ12_boardT", -1] >= 0) then { _u setVariable ["AIZ12_boardT", -1]; ["boarded", [_pv] call AIZ5_fnc_dispName] call _emit };
                };
            } else {
                _u setVariable ["AIZ12_boardT", -1];
                if (_uv != _u) then {
                    if (speed _uv < 3) then { unassignVehicle _u; [_u] orderGetIn false; moveOut _u; ["left_vehicle"] call _emit };
                } else {
                    private _d = _u distance _pl;
                    if (_d > 5) then {
                        private _tgt = _pl getPos [3.5, _pl getDir _u];
                        [_u, _tgt] call AIZ12_fnc_pMove;
                        (group _u) setSpeedMode (if (_d > 20 || {speed _pl > 13}) then {"FULL"} else {"NORMAL"});
                        _u forceSpeed (if (_d > 20 || {speed _pl > 13}) then { -1 } else { if (speed _pl < 2) then { 2.5 } else { -1 } });
                        // stuck: no progress for 6 s -> other side; 15 s and far -> caught up out of sight
                        if ((_me distance _cProg) > 1.5) then { _p set [6, time]; _p set [7, _me] } else {
                            if (time - _tProg > 6 && {time - _tProg < 7.5}) then { _u setVariable ["AIZ12_mv", [time, _pl getPos [4, (_pl getDir _u) + 90]]]; _u doMove (_pl getPos [4, (_pl getDir _u) + 90]) };
                            if (time - _tProg > 15 && {_d > 12}) then {
                                private _np = (_pl getPos [7, (getDir _pl) + 180]) findEmptyPosition [0, 10, "C_man_1"];
                                if (_np isNotEqualTo [] && {([_np] call AIZ3_fnc_visibleCount) == 0 || {_d > 80}}) then {
                                    _u setPosATL _np; _p set [6, time]; _p set [7, _np]; ["caught_up", "was stuck"] call _emit;
                                };
                            };
                        };
                    } else {
                        if (speed _u > 0.5 && {_d < 3}) then { doStop _u };
                        _p set [6, time]; _p set [7, _me];
                    };
                };
            };
        };
        case "lead": {
            if (isNull _pl || {!alive _pl}) exitWith { doStop _u };
            if ((_me distance2D _pos) < 6) exitWith { doStop _u; _u doWatch _pl; _p set [0, "talk"]; ["arrived"] call _emit };
            if ((_u distance _pl) > 18) then {
                doStop _u; _u doWatch _pl;
                if (time - _tProg > 15) then { _p set [6, time]; ["waiting", "the player fell behind"] call _emit };
            } else {
                [_u, _pos] call AIZ12_fnc_pMove; (group _u) setSpeedMode "NORMAL"; _u forceSpeed -1;
                if ((_me distance _cProg) > 1.5) then { _p set [6, time]; _p set [7, _me] } else {
                    if (time - _tProg > 10) then { _p set [6, time]; private _rr = _me getPos [6, random 360]; _u setVariable ["AIZ12_mv", [time, _rr]]; _u doMove _rr; ["stuck", "re-routing"] call _emit };
                };
            };
        };
        case "goto": {
            if ((_me distance2D _pos) < 5) exitWith { doStop _u; _p set [0, "idle"]; ["arrived"] call _emit };
            [_u, _pos] call AIZ12_fnc_pMove; _u forceSpeed -1;
            if ((_me distance _cProg) > 1.5) then { _p set [6, time]; _p set [7, _me] } else {
                if (time - _tProg > 12) then { _p set [6, time]; private _rr = _me getPos [6, random 360]; _u setVariable ["AIZ12_mv", [time, _rr]]; _u doMove _rr; ["stuck", "re-routing"] call _emit };
            };
        };
        case "board": {
            if (isNull _veh || {!alive _veh}) exitWith { _p set [0, "idle"]; ["failed", "vehicle gone"] call _emit };
            if (vehicle _u == _veh) exitWith { _p set [0, "idle"]; ["boarded", [_veh] call AIZ5_fnc_dispName] call _emit };
            [_u, _veh, _t0] call AIZ12_fnc_pBoard;
            if (time - _t0 > 30) then { [_u, _veh] call AIZ10_fnc_seatNow };
        };
        case "flee": {
            if ((_me distance2D _pos) < 8 || {time - _t0 > 60}) exitWith { doStop _u; _p set [0, "cower"]; _u setUnitPos "MIDDLE" };
        };
        case "talk": { if (!isNull _pl && {alive _pl} && {(_u distance _pl) < 15}) then { _u doWatch _pl } };
        case "hands_up": { if !((toLower (animationState _u)) find "amovpercmstpssurwnondnon" >= 0) then { [_u, "AmovPercMstpSsurWnonDnon"] remoteExec ["switchMove", 0] } };
        default {};
    };
};

// the one loop that drives every puppet (1 s)
[] spawn {
    while { true } do {
        AIZ12_puppets = AIZ12_puppets select { !isNull _x && {alive _x} };
        { [_x] call AIZ12_fnc_pTick } forEach AIZ12_puppets;
        sleep 1;
    };
};

// [key] -> {ok, state, moved (m since the order), dist (to the player or destination), inVehicle, note}
AIZ12_fnc_puppetStatus = {
    params ["_k"];
    private _u = [_k] call AIZ12_fnc_unit;
    if (isNull _u) exitWith { ["NOT_FOUND"] call AIZ12_fnc_fail };
    private _p = _u getVariable ["AIZ12_p", []];
    if (_p isEqualTo []) exitWith { createHashMapFromArray [["ok", true], ["state", "none"], ["alive", alive _u], ["controlled", false]] };
    _p params ["_state", "_pl", "_pos", "_veh", "_t0", "_c0"];
    private _dist = if (!isNull _pl) then { round (_u distance _pl) } else { if (_pos isNotEqualTo []) then { round (_u distance2D _pos) } else { -1 } };
    createHashMapFromArray [["ok", true], ["state", _state], ["alive", alive _u], ["controlled", true], ["moved", round ((getPosATL _u) distance2D _c0)],
        ["secs", round (time - _t0)], ["dist", _dist], ["inVehicle", if (vehicle _u == _u) then {""} else { [vehicle _u] call AIZ5_fnc_dispName }],
        ["speed", round (speed _u)], ["name", _u getVariable ["AIZ5_name", name _u]]]
};

// ---- older entry points now go through the puppet controller
AIZ10_fnc_escort = {
    params ["_u", "_pl"];
    if (isNull _u || {isNull _pl} || {!alive _u}) exitWith { ["NO_UNIT_OR_PLAYER"] call AIZ12_fnc_fail };
    [_u, "follow", name _pl] call AIZ12_fnc_puppet
};

AIZ9_fnc_civOrder = {
    params ["_k", "_order", ["_veh", ""], ["_pname", ""]];
    private _st = switch (toLower _order) do {
        case "get_in": { "board" }; case "get_out": { "disembark" }; case "stay": { "idle" }; case "join": { "follow" };
        default { "follow" };
    };
    if (_st == "disembark") exitWith {
        private _u = [_k] call AIZ12_fnc_unit;
        if (isNull _u) exitWith { ["NPC_NOT_FOUND_OR_DEAD"] call AIZ12_fnc_fail };
        unassignVehicle _u; [_u] orderGetIn false; moveOut _u;
        [_u, "idle"] call AIZ12_fnc_puppet
    };
    [_k, _st, if (_st == "board" && {_veh isNotEqualTo ""}) then { _veh } else { _pname }] call AIZ12_fnc_puppet
};

AIZ5_fnc_civReact = {
    params ["_key", "_reaction", ["_playerName", ""]];
    private _c = [_key, _playerName] call AIZ5_fnc_npcResolve;
    if (isNull _c || {!alive _c}) exitWith { createHashMapFromArray [["ok", false], ["code", "NO_NPC_NEARBY"]] };
    private _st = switch (toLower _reaction) do {
        case "flee": { "flee" }; case "cower": { "cower" }; case "surrender": { "hands_up" };
        case "approach": { "talk" }; case "follow": { "follow" }; default { "idle" };
    };
    private _r = [_c, _st, _playerName] call AIZ12_fnc_puppet;
    _r set ["reaction", toLower _reaction];
    if (toLower _reaction == "approach") then {
        private _p = [_playerName] call AIZ5_fnc_player;
        if (!isNull _p && {(_c distance _p) > 4}) then { _c doMove (_p getPos [2.5, _p getDir _c]) };
    };
    _r
};

// a broken enemy group gives up: weapons dropped, hands up (puppet state: no more stuck surrender loops)
AIZ10_fnc_surrender = {
    params ["_k"];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ12_fnc_fail };
    private _us = (units _g) select { alive _x && {!isPlayer _x} };
    {
        private _u = _x;
        if (vehicle _u != _u) then { moveOut _u };
        private _wh = createVehicle ["GroundWeaponHolder", getPosATL _u, [], 0, "CAN_COLLIDE"];
        { _wh addWeaponCargoGlobal [_x, 1] } forEach (weapons _u);
        removeAllWeapons _u;
        _u setVariable ["AIZ10_surrendered", true, true];
        [_u, "hands_up"] call AIZ12_fnc_puppet;
    } forEach _us;
    ["group_surrendered", createHashMapFromArray [["group", _k], ["units", count _us]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["units", _us apply { [_x, "N"] call AIZ5_fnc_key }]]
};

// ================================================================== POSES (decoration controls animations)
// [unit, style] -> true if posed. Soldiers break out of it in combat; civilians keep it.
AIZ12_fnc_poseUnit = {
    params ["_u", ["_style", "idle"]];
    _style = toLower _style;
    if (!alive _u || {vehicle _u != _u}) exitWith { false };
    if (_style in ["hands_up", "captive", "kneel", "cower"]) exitWith { [_u, _style] call AIZ12_fnc_puppet; true };
    private _sets = AIZ12_poseSets getOrDefault [_style, []];
    if (_sets isEqualTo []) exitWith { false };
    private _set = selectRandom _sets;
    if (_style in AIZ12_poseChair) then {
        // a chair to sit on (the pose needs one): the nearest free chair within 3 m, else a new one
        private _ch = (nearestObjects [_u, ["Land_CampingChair_V1_F", "Land_CampingChair_V2_F", "Land_ChairPlastic_F", "Land_ChairWood_F", "Land_OfficeChair_01_F"], 3])
            select { !(_x getVariable ["AIZ12_used", false]) };
        if (_ch isEqualTo []) then {
            private _o = createVehicle ["Land_CampingChair_V1_F", getPosATL _u, [], 0, "CAN_COLLIDE"];
            _o setDir (getDir _u + 180); _o setPosATL (getPosATL _u);
            _ch = [_o];
        };
        (_ch select 0) setVariable ["AIZ12_used", true];
        _u setPosATL (getPosATL (_ch select 0));
        _u setDir (getDir (_ch select 0) + 180);
    };
    if (!isNil { _u getVariable "BIS_fnc_ambientAnim__animset" }) then { _u call BIS_fnc_ambientAnim__terminate };
    if ((side group _u) == civilian || {captive _u}) then { [_u, _set, "ASIS"] call BIS_fnc_ambientAnim }
    else { [_u, _set, "ASIS", {false}, "COMBAT"] call BIS_fnc_ambientAnimCombat };
    _u setVariable ["AIZ12_posed", true];
    _u setVariable ["AIZ11_anim", true];
    true
};

// [unit or group key, style or [styles], max units] -> {ok, units, style}. "none" ends the poses.
AIZ12_fnc_pose = {
    params ["_k", ["_style", "idle"], ["_max", 4]];
    private _o = [_k] call AIZ8_fnc_target;
    if (isNil "_o" || {isNull _o}) exitWith { ["TARGET_NOT_FOUND"] call AIZ12_fnc_fail };
    private _us = (if (_o isEqualType grpNull) then { units _o } else { [_o] }) select { alive _x && {!isPlayer _x} && {vehicle _x == _x} };
    if (_us isEqualTo []) exitWith { ["NO_UNITS_ON_FOOT"] call AIZ12_fnc_fail };
    private _styles = if (_style isEqualType []) then { _style } else { [_style] };
    if ((_styles select 0) == "none") exitWith {
        { [_x] call AIZ12_fnc_pFree } forEach _us;
        createHashMapFromArray [["ok", true], ["units", count _us], ["style", "none"]]
    };
    private _n = 0;
    {
        if (_forEachIndex >= _max) exitWith {};
        if ([_x, _styles select (_forEachIndex mod (count _styles))] call AIZ12_fnc_poseUnit) then { _n = _n + 1 };
    } forEach _us;
    if (_n == 0) exitWith { ["UNKNOWN_STYLE", [["styles", keys AIZ12_poseSets]]] call AIZ12_fnc_fail };
    createHashMapFromArray [["ok", true], ["units", _n], ["style", _styles joinString ","]]
};

// [building key] -> {ok, pos, dir}: free ground next to a building, facing it (for sets that belong by a building)
AIZ12_fnc_besideBuilding = {
    params ["_k"];
    private _b = [_k] call AIZ5_fnc_obj;
    if (isNil "_b" || {isNull _b}) exitWith { ["BUILDING_NOT_FOUND"] call AIZ12_fnc_fail };
    private _r = (sizeOf typeOf _b) / 2;
    private _s = (getPosATL _b) findEmptyPosition [_r, _r + 30, "Land_Cargo_House_V1_F"];
    if (_s isEqualTo []) then { _s = (getPosATL _b) findEmptyPosition [_r, _r + 30, "C_Offroad_01_F"] };
    if (_s isEqualTo []) exitWith { ["NO_ROOM_BESIDE_BUILDING"] call AIZ12_fnc_fail };
    createHashMapFromArray [["ok", true], ["pos", [_s] call AIZ12_fnc_xy], ["dir", round (_s getDir _b)]]
};

// ================================================================== SETS: compositions with people
// items: [class, [right, forward, z], dirOffset, mode, label, extra]
//   mode: static | sim | lit | top (on the last table) | actor (a person of the side, extra = pose style) |
//         manned (a static weapon with its gunner) | prop_road (put across the road: dir follows the road)
// %FLAG %BOX %NET %MORTAR %AA %HMG %GMG %AT %MAN %OFFICER %CAR %TRUCK become side-specific classes.
// [name, items, [x,y], dir, sideName, actorGroupKey ("" = new group), force] -> {ok, key, pos, objects, actors, group}
AIZ12_fnc_sideClass = {
    params ["_cls", "_side"];
    if ((_cls select [0, 1]) != "%") exitWith { _cls };
    private _e = _side == east; private _i = _side == independent;
    private _pick = { params ["_w", "_ea", "_in"]; if (_e) then { _ea } else { if (_i) then { _in } else { _w } } };
    switch (_cls) do {
        case "%FLAG": { ["Flag_NATO_F", "Flag_CSAT_F", "Flag_AAF_F"] call _pick };
        case "%BOX": { ["Box_NATO_Ammo_F", "Box_East_Ammo_F", "Box_IND_Ammo_F"] call _pick };
        case "%NET": { ["CamoNet_BLUFOR_open_F", "CamoNet_OPFOR_open_F", "CamoNet_INDP_open_F"] call _pick };
        case "%MORTAR": { ["B_Mortar_01_F", "O_Mortar_01_F", "I_Mortar_01_F"] call _pick };
        case "%AA": { ["B_static_AA_F", "O_static_AA_F", "I_static_AA_F"] call _pick };
        case "%HMG": { ["B_HMG_01_high_F", "O_HMG_01_high_F", "I_HMG_01_high_F"] call _pick };
        case "%GMG": { ["B_GMG_01_high_F", "O_GMG_01_high_F", "I_GMG_01_high_F"] call _pick };
        case "%AT": { ["B_static_AT_F", "O_static_AT_F", "I_static_AT_F"] call _pick };
        case "%MAN": { ["B_Soldier_F", "O_Soldier_F", "I_soldier_F"] call _pick };
        case "%GUNNER": { ["B_support_MG_F", "O_support_MG_F", "I_support_MG_F"] call _pick };
        case "%AA_MAN": { ["B_soldier_AA_F", "O_Soldier_AA_F", "I_Soldier_AA_F"] call _pick };
        case "%AT_MAN": { ["B_soldier_LAT_F", "O_Soldier_LAT_F", "I_Soldier_LAT_F"] call _pick };
        case "%OFFICER": { ["B_officer_F", "O_officer_F", "I_officer_F"] call _pick };
        case "%CAR": { ["B_MRAP_01_F", "O_MRAP_02_F", "I_MRAP_03_F"] call _pick };
        case "%TRUCK": { ["B_Truck_01_covered_F", "O_Truck_03_covered_F", "I_Truck_02_covered_F"] call _pick };
        case "%CIV": { selectRandom ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_4_F"] };
        default { _cls select [1] };
    };
};

AIZ12_setSeq = 0;
AIZ12_fnc_buildSet = {
    params ["_name", "_items", "_pos", ["_dir", 0], ["_sideName", "east"], ["_gk", ""], ["_force", false]];
    if (_items isEqualTo []) exitWith { ["NO_ITEMS"] call AIZ12_fnc_fail };
    _pos = [_pos select 0, _pos select 1, 0];
    if (surfaceIsWater _pos) exitWith { ["POSITION_IN_WATER"] call AIZ12_fnc_fail };
    private _side = if (toLower _sideName == "civilian") then { civilian } else { [_sideName] call AIZ5_fnc_sideOf };
    if (!_force && {_side != civilian} && {(_side getFriend (call AIZ12_fnc_playersSide)) < 0.6}
        && {([_pos] call AIZ3_fnc_visibleCount) > 0}) exitWith { ["VISIBLE_TO_PLAYERS: hostile sets are built out of sight - pick another spot"] call AIZ12_fnc_fail };
    private _grp = if (_gk isEqualTo "") then { grpNull } else { [_gk] call AIZ10_fnc_grp };
    private _reuse = if (isNull _grp) then { [] } else { (units _grp) select { alive _x && {vehicle _x == _x} && {!isPlayer _x} && {(_x distance2D _pos) < 150} } };
    private _cs = cos _dir; private _sn = sin _dir;
    private _objs = []; private _actors = []; private _table = objNull; private _lastStatic = objNull;
    private _ag = grpNull;
    {
        _x params ["_cls0", "_off", ["_dOff", 0], ["_mode", "static"], ["_label", ""], ["_extra", ""]];
        private _cls = [_cls0, _side] call AIZ12_fnc_sideClass;
        if (isClass (configFile >> "CfgVehicles" >> _cls)) then {
            _off params ["_dx", "_dy", ["_dz", 0]];
            private _wp = [(_pos select 0) + _dx * _cs + _dy * _sn, (_pos select 1) - _dx * _sn + _dy * _cs, _dz];
            switch (_mode) do {
                case "top": {
                    if (!isNull _table) then {
                        private _o = createVehicle [_cls, _pos, [], 0, "CAN_COLLIDE"];
                        [_o, _table, _dx, _dy] call AIZ9_fnc_onTop;
                        _objs pushBack _o;
                    };
                };
                case "actor": {
                    private _u = objNull;
                    if (_reuse isNotEqualTo []) then { _u = _reuse deleteAt 0; [_u] call AIZ12_fnc_pFree; doStop _u };
                    if (isNull _u) then {
                        if (isNull _ag) then { _ag = if (!isNull _grp) then { _grp } else { createGroup [_side, true] } };
                        _u = _ag createUnit [_cls, _wp, [], 0, "CAN_COLLIDE"];
                        _u setVariable ["AIZ5_owned", true];
                        if (!isNil "AIZ3_skill") then { _u setSkill AIZ3_skill };
                    };
                    if (!isNull _u) then {
                        _u setPosATL _wp; _u setDir (_dir + _dOff);
                        _actors pushBack _u;
                        if (_extra isEqualType "" && {_extra isNotEqualTo ""}) then { [_u, _extra] spawn { params ["_u", "_s"]; sleep 1; [_u, _s] call AIZ12_fnc_poseUnit } };
                    };
                };
                default {
                    private _o = createVehicle [_cls, _wp, [], 0, "CAN_COLLIDE"];
                    _o setDir (_dir + _dOff);
                    _o setPosATL _wp;
                    _o setVectorUp (surfaceNormal _wp);
                    if (_mode == "static") then { _o enableSimulationGlobal false };
                    if (_mode == "lit") then { _o inflame true };
                    if ((toLower _cls) find "table" >= 0) then { _table = _o };
                    if (_mode == "manned" && {_o isKindOf "StaticWeapon"} && {_side != civilian}) then {
                        if (isNull _ag) then { _ag = if (!isNull _grp) then { _grp } else { createGroup [_side, true] } };
                        private _gun = objNull;
                        if (_reuse isNotEqualTo []) then { _gun = _reuse deleteAt 0; [_gun] call AIZ12_fnc_pFree };
                        if (isNull _gun) then { _gun = _ag createUnit [[ "%GUNNER", _side] call AIZ12_fnc_sideClass, _wp, [], 0, "CAN_COLLIDE"]; _gun setVariable ["AIZ5_owned", true] };
                        _gun moveInGunner _o;
                        _actors pushBack _gun;
                    };
                    _objs pushBack _o;
                };
            };
        };
    } forEach _items;
    if (_objs isEqualTo [] && {_actors isEqualTo []}) exitWith { ["NO_OBJECTS_AVAILABLE"] call AIZ12_fnc_fail };
    private _main = if (_objs isNotEqualTo []) then { _objs select 0 } else { _actors select 0 };
    _main setVariable ["AIZ9_objs", _objs - [_main]];
    _main setVariable ["AIZ12_actors", _actors];
    private _key = [_main, "C"] call AIZ5_fnc_key;
    { _x addCuratorEditableObjects [_objs + _actors, true] } forEach allCurators;
    private _gkey = "";
    if (!isNull _ag && {_actors isNotEqualTo []}) then {
        _ag setBehaviour "SAFE"; _ag setCombatMode "YELLOW";
        { doStop _x } forEach (_actors select { vehicle _x == _x });
        _gkey = [_ag, "P"] call AIZ5_fnc_key;
    };
    AIZ12_setSeq = AIZ12_setSeq + 1;
    ["set_built", [["name", _name], ["key", _key], ["pos", [_pos] call AIZ12_fnc_xy], ["objects", count _objs], ["actors", count _actors]]] call AIZ12_fnc_ev;
    createHashMapFromArray [["ok", true], ["key", _key], ["pos", [_pos] call AIZ12_fnc_xy], ["dir", round _dir], ["objects", count _objs],
        ["actors", _actors apply { [_x, "N"] call AIZ5_fnc_key }], ["group", _gkey]]
};


// ================================================================== INTEL where it would really be
// V011: a "dropped bag" was put in the middle of the street. Anchors now: ["building", B] (top floor, on a small
// table), ["table", T] (ON an existing table/desk), ["body", unit key] (next to a body / person), ["pos", [x,y]]
// (never on a road: moved into the nearest building or under a bush).
AIZ12_fnc_intelV9 = AIZ9_fnc_intel;
AIZ9_fnc_intel = {
    params ["_anchor", ["_item", "documents"], ["_title", "Intel"], ["_text", ""], ["_reveal", []]];
    private _kind = _anchor select 0;
    if (_kind == "table") exitWith {
        private _t = [_anchor select 1] call AIZ5_fnc_obj;
        if (isNull _t) exitWith { ["TABLE_NOT_FOUND"] call AIZ12_fnc_fail };
        private _cls = (AIZ9_intelClasses getOrDefault [toLower _item, AIZ9_intelClasses get "documents"]) select { isClass (configFile >> "CfgVehicles" >> _x) };
        if (_cls isEqualTo []) then { _cls = ["Land_File1_F"] };
        private _o = createVehicle [selectRandom _cls, getPosATL _t, [], 0, "CAN_COLLIDE"];
        [_o, _t, random 0.3 - 0.15, random 0.2 - 0.1] call AIZ9_fnc_onTop;
        _o setVariable ["AIZ9_intelText", _text]; _o setVariable ["AIZ9_intelTitle", _title]; _o setVariable ["AIZ9_revealPos", _reveal];
        [_o, format ["Take %1", _title], "intel", 3] call AIZ9_fnc_addHold;
        createHashMapFromArray [["ok", true], ["key", [_o, "K"] call AIZ5_fnc_key], ["pos", [getPosATL _t] call AIZ12_fnc_xy], ["where", "on a table indoors"]]
    };
    if (_kind == "body") exitWith {
        private _u = [_anchor select 1] call AIZ12_fnc_unit;
        if (isNull _u) then { _u = [_anchor select 1] call AIZ5_fnc_obj };
        if (isNull _u) exitWith { ["BODY_NOT_FOUND"] call AIZ12_fnc_fail };
        private _q = (getPosATL _u) getPos [0.8, random 360];
        private _r = [["pos", [_q select 0, _q select 1]], _item, _title, _text, _reveal] call AIZ12_fnc_intelV9;
        _r set ["where", "next to " + (_u getVariable ["AIZ5_name", name _u])];
        _r
    };
    if (_kind == "pos") then {
        private _q = _anchor select 1;
        private _p3 = [_q select 0, _q select 1, 0];
        if (isOnRoad _p3 || {(_p3 nearRoads 6) isNotEqualTo []}) then {
            private _bs = (nearestObjects [_p3, ["House"], 60]) select { count (_x buildingPos -1) >= 2 };
            if (_bs isNotEqualTo []) then { _anchor = ["building", [_bs select 0, "B"] call AIZ5_fnc_key] } else {
                private _bu = nearestTerrainObjects [_p3, ["BUSH", "TREE", "SMALL TREE", "ROCK"], 40];
                if (_bu isNotEqualTo []) then { private _b = getPosATL (_bu select 0); _anchor = ["pos", [(_b select 0) + 0.8, (_b select 1) + 0.5]] };
            };
        };
    };
    private _r = [_anchor, _item, _title, _text, _reveal] call AIZ12_fnc_intelV9;
    if (_r getOrDefault ["ok", false]) then { _r set ["where", if ((_anchor select 0) == "building") then { "inside a building" } else { "on the ground off the road" }] };
    _r
};

diag_log "AIZ12: puppets, poses, sets loaded";
