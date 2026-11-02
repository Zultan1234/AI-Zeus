/*
    AI ZEUS V012 - mission additions (server), part 3 of 3: THE COMMANDER (direct control of enemy groups).
    Arma's group AI is replaced, for groups the agent hands over, by PLAYS that a server loop runs every 1.5 s:
      bound           : half the group suppresses the last KNOWN player position, the other half moves 30-50 m; swap
      flank           : move around the side the players can't see, then assault
      ambush          : hold fire, lie low; spring all together when players come close / spot them / shoot one
      hunt            : go to where the players were last SEEN (not where they are), then search the area
      fall_back       : at heavy losses: one man covers, the rest pull back to a building away from the threat
      sniper_relocate : after two shots, move to a new firing position
      suppress        : pin the players down for a while
      clear_building  : stack at the door, go room to room, a grenade first when someone is inside
      assault         : straight at the last known position
      hold / release  : stop, or hand the group back to Arma (and the tactics officer)
    FAIR: plays only use what the group KNOWS (targetKnowledge: last seen position, with its error), not where the
    players really are. Aim and reaction are human-level while a play runs.
*/
if (!isServer) exitWith {};
if (!isNil "AIZ12_cmdLoaded") exitWith {};
AIZ12_cmdLoaded = true;
AIZ12_playGroups = [];
AIZ12_plays = ["bound", "flank", "ambush", "hunt", "fall_back", "sniper_relocate", "suppress", "clear_building", "assault", "hold", "release"];

// what the group KNOWS about the players: [player, knownPos (ATL), secondsSinceSeen, knowsAbout] or []
AIZ12_fnc_known = {
    params ["_g"];
    private _l = leader _g;
    if (isNull _l) exitWith { [] };
    private _best = []; private _bk = 0;
    {
        private _k = _g knowsAbout _x;
        if (_k > _bk && {_k > 0.5}) then {
            private _tk = _l targetKnowledge _x;
            private _kp = _tk select 6;
            if (_kp isEqualType [] && {count _kp >= 2} && {(_kp select 0) != 0}) then {
                _bk = _k;
                _best = [_x, [_kp select 0, _kp select 1, 0], round (time - (_tk select 2)), _k];
            };
        };
    } forEach (allPlayers select { alive _x });
    _best
};

AIZ12_fnc_pev = {
    params ["_g", "_stage", ["_note", ""]];
    private _p = _g getVariable ["AIZ12_play", []];
    ["play", [["group", [_g, "P"] call AIZ5_fnc_key], ["play", if (_p isEqualTo []) then {""} else { _p select 0 }], ["stage", _stage], ["note", _note]]] call AIZ12_fnc_ev;
};

AIZ12_fnc_humanSkill = {
    params ["_g"];
    { _x setSkill ["aimingAccuracy", 0.22 + random 0.12]; _x setSkill ["aimingShake", 0.35]; _x setSkill ["aimingSpeed", 0.45];
      _x setSkill ["spotTime", 0.55]; _x setSkill ["reloadSpeed", 0.6]; _x setSkill ["courage", 0.7] } forEach (units _g);
};

// [group key, play, target (player name | [x,y] | building key | ""), trigger metres (ambush)] -> {ok, group, play}
AIZ12_fnc_play = {
    params ["_k", ["_play", "assault"], ["_target", ""], ["_trig", 60]];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g || {({ alive _x } count (units _g)) == 0}) exitWith { ["GROUP_NOT_FOUND"] call AIZ12_fnc_fail };
    _play = toLower _play;
    if !(_play in AIZ12_plays) exitWith { ["UNKNOWN_PLAY", [["plays", AIZ12_plays]]] call AIZ12_fnc_fail };
    if ((units _g) findIf { isPlayer _x } >= 0) exitWith { ["PLAYER_GROUP"] call AIZ12_fnc_fail };
    if (_play == "release") exitWith {
        _g setVariable ["AIZ12_play", nil];
        AIZ12_playGroups = AIZ12_playGroups - [_g];
        _g setVariable ["lambs_danger_disableGroupAI", false, true];
        { _x enableAI "AUTOCOMBAT"; _x setUnitPos "AUTO"; _x forceSpeed -1 } forEach (units _g);
        _g setCombatMode "YELLOW";
        createHashMapFromArray [["ok", true], ["group", _k], ["play", "released"]]
    };
    private _tpos = [];
    if (_target isEqualType [] && {count _target >= 2}) then { _tpos = [_target select 0, _target select 1, 0] };
    if (_target isEqualType "" && {_target isNotEqualTo ""}) then {
        private _o = [_target] call AIZ8_fnc_target;
        if (isNil "_o") then { _o = objNull };
        if (_o isEqualType grpNull) then { _o = leader _o };
        if (isNull _o) then { _o = [_target] call AIZ5_fnc_player };
        if (!isNull _o) then { _tpos = getPosATL _o; if (isPlayer _o) then { _g reveal [_o, 1.5] } };
    };
    [_g] call AIZ10_fnc_clearWps;
    _g setVariable ["lambs_danger_disableGroupAI", true, true];
    { _x setVariable ["lambs_danger_disableAI", true, true]; [_x] call AIZ12_fnc_pFree } forEach (units _g);
    [_g] call AIZ12_fnc_humanSkill;
    _g setVariable ["AIZ12_play", [_play, _tpos, time, "start", _trig, time, count (units _g)]];
    if !(_g in AIZ12_playGroups) then { AIZ12_playGroups pushBack _g };
    switch (_play) do {
        case "ambush": {
            _g setCombatMode "BLUE"; _g setBehaviour "STEALTH";
            { doStop _x; _x setUnitPos (selectRandom ["DOWN", "MIDDLE"]) } forEach (units _g);
        };
        case "hold": { _g setCombatMode "YELLOW"; { doStop _x } forEach (units _g) };
        case "sniper_relocate": {
            { if !(_x getVariable ["AIZ12_shotEH", false]) then { _x setVariable ["AIZ12_shotEH", true];
                _x addEventHandler ["Fired", { params ["_u"]; _u setVariable ["AIZ10_shots", (_u getVariable ["AIZ10_shots", 0]) + 1] }] } } forEach (units _g);
            _g setCombatMode "YELLOW"; _g setBehaviour "STEALTH";
        };
        default { _g setCombatMode "YELLOW"; _g setBehaviour "AWARE" };
    };
    [_g, "started", _play] call AIZ12_fnc_pev;
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["play", _play], ["units", { alive _x } count (units _g)]]
};

// one step of one group's play
AIZ12_fnc_playTick = {
    params ["_g"];
    private _p = _g getVariable ["AIZ12_play", []];
    if (_p isEqualTo []) exitWith {};
    _p params ["_play", "_tpos", "_t0", "_stage", "_trig", "_tStage", "_size0"];
    private _us = (units _g) select { alive _x && {!captive _x} };
    if (_us isEqualTo []) exitWith { AIZ12_playGroups = AIZ12_playGroups - [_g] };
    private _l = leader _g;
    private _kn = [_g] call AIZ12_fnc_known;
    private _kpos = if (_kn isNotEqualTo []) then { _kn select 1 } else { _tpos };
    private _set = { params ["_s", ["_n", ""]]; _p set [3, _s]; _p set [5, time]; [_g, _s, _n] call AIZ12_fnc_pev };
    // heavy losses: any play (except ambush before it is sprung) becomes a fall back once
    if (_play != "fall_back" && {count _us <= (_size0 / 2) max 1} && {_size0 >= 3} && {!(_play == "ambush" && {_stage == "start"})}) exitWith {
        _p set [0, "fall_back"]; _p set [3, "start"]; ["fall_back", "heavy losses"] call _set;
    };
    switch (_play) do {
        case "ambush": {
            if (_stage == "start") then {
                private _close = (allPlayers select { alive _x && {(_x distance _l) < _trig} }) isNotEqualTo [];
                private _spotted = (allPlayers select { alive _x && {(_x knowsAbout _l) > 2} }) isNotEqualTo [];
                private _hit = _us findIf { time - ((_x getVariable ["AIZ12_lastHit", [-100]]) select 0) < 5 } >= 0;
                if (_close || {_spotted} || {_hit}) then {
                    { _g reveal [_x, 3] } forEach (allPlayers select { alive _x && {(_x distance _l) < 400} });
                    [_g] spawn { params ["_g"]; sleep (0.4 + random 0.8); _g setCombatMode "RED"; _g setBehaviour "COMBAT"; { _x setUnitPos "MIDDLE" } forEach (units _g) };
                    ["sprung", if (_close) then {"players walked in"} else { if (_hit) then {"one of them was shot"} else {"spotted"} }] call _set;
                };
            } else {
                if (time - _tStage > 45 && {_kpos isNotEqualTo []}) then { _p set [0, "bound"]; ["bound", "pressing the ambush"] call _set };
            };
        };
        case "assault": {
            if (_kpos isNotEqualTo []) then { { _x doMove (_kpos getPos [random 15, random 360]) } forEach _us; _g setBehaviour "COMBAT" };
        };
        case "bound": {
            if (_kpos isEqualTo []) exitWith {};
            if ((_l distance2D _kpos) < 60) exitWith { _p set [0, "assault"]; ["assault", "close enough to rush"] call _set };
            if (time - _tStage > 9 || {_stage == "start"}) then {
                private _team = if (_stage == "A") then {"B"} else {"A"};
                ["move_" + _team] call _set; _p set [3, _team];
                {
                    private _mine = if (_team == "A") then { _forEachIndex % 2 == 0 } else { _forEachIndex % 2 == 1 };
                    if (_mine) then {
                        _x setUnitPos "UP"; _x forceSpeed -1;
                        _x doMove ((getPosATL _x) getPos [30 + random 20, (_x getDir _kpos) + (random 30 - 15)]);
                    } else {
                        doStop _x; _x setUnitPos "MIDDLE"; _x doSuppressiveFire (AGLToASL (_kpos vectorAdd [0, 0, 1]));
                    };
                } forEach _us;
            };
        };
        case "flank": {
            if (_kpos isEqualTo []) exitWith {};
            if (_stage == "start") then {
                private _side = 0; private _pt = [];
                {
                    private _q = _kpos getPos [130, (_kpos getDir _l) + _x];
                    if (!(surfaceIsWater _q) && {[_q] call AIZ12_fnc_hidden} && {_pt isEqualTo []}) then { _pt = _q; _side = _x };
                } forEach ([90, -90] call BIS_fnc_arrayShuffle);
                if (_pt isEqualTo []) then { _pt = _kpos getPos [130, (_kpos getDir _l) + 90] };
                _p set [1, _pt];
                { _x disableAI "AUTOCOMBAT"; _x setUnitPos "UP"; _x doMove (_pt getPos [random 10, random 360]) } forEach _us;
                _g setBehaviour "AWARE"; _g setSpeedMode "FULL";
                ["moving", format ["around the %1 side", if (_side > 0) then {"right"} else {"left"}]] call _set;
            } else {
                if (_stage == "moving" && {((_l distance2D _tpos) < 25) || {time - _tStage > 120}}) then {
                    { _x enableAI "AUTOCOMBAT" } forEach _us;
                    _p set [0, "assault"]; ["assault", "in position, attacking from the flank"] call _set;
                };
            };
        };
        case "hunt": {
            if (_kn isNotEqualTo [] && {(_kn select 2) < 20}) then {
                if (_stage != "chase" || {time - _tStage > 15}) then { ["chase", "fresh sighting"] call _set; { _x doMove (_kpos getPos [random 20, random 360]) } forEach _us };
            } else {
                if (_kpos isEqualTo []) exitWith {};
                if (_stage in ["start", "chase"]) then { ["to_last_seen"] call _set; { _x doMove (_kpos getPos [random 20, random 360]) } forEach _us };
                if (_stage == "to_last_seen" && {(_l distance2D _kpos) < 30}) then { ["searching", "players not here any more"] call _set };
                if (_stage == "searching" && {time - _tStage > 20}) then {
                    _p set [5, time]; { _x doMove (_kpos getPos [20 + random 50, random 360]) } forEach _us;
                    if (time - _t0 > 300) then { _p set [0, "hold"]; ["gave_up", "searched 5 min"] call _set; { doStop _x } forEach _us };
                };
            };
        };
        case "fall_back": {
            if (_stage == "start") then {
                private _from = if (_kpos isNotEqualTo []) then { _kpos } else { getPosATL _l };
                private _bs = (nearestObjects [(getPosATL _l) getPos [200, _from getDir _l], ["House"], 150]) select { count (_x buildingPos -1) >= 2 };
                private _dest = if (_bs isEqualTo []) then { (getPosATL _l) getPos [200, _from getDir _l] } else { getPosATL (_bs select 0) };
                _p set [1, _dest];
                private _cover = _us select 0;
                doStop _cover; _cover setUnitPos "MIDDLE"; _cover doSuppressiveFire (AGLToASL (_from vectorAdd [0, 0, 1]));
                private _bp = if (_bs isEqualTo []) then { [] } else { (_bs select 0) buildingPos -1 };
                { if (_x != _cover) then { _x disableAI "AUTOCOMBAT"; _x setUnitPos "UP"; _x doMove (if (_bp isNotEqualTo []) then { selectRandom _bp } else { _dest getPos [random 10, random 360] }) } } forEach _us;
                ["moving", "one covers, the rest pull back"] call _set;
            } else {
                if (_stage == "moving" && {time - _tStage > 20}) then {
                    { _x enableAI "AUTOCOMBAT"; _x doMove (_tpos getPos [random 8, random 360]) } forEach _us;
                    ["regrouped"] call _set; _p set [0, "hold"];
                };
            };
        };
        case "sniper_relocate": {
            private _shots = 0; { _shots = _shots + (_x getVariable ["AIZ10_shots", 0]) } forEach _us;
            if (_stage == "start") then { _p set [4, _shots]; ["watching"] call _set; { _x setUnitPos "DOWN" } forEach _us };
            if (_stage == "watching" && {_shots >= _trig + 2}) then {
                private _ref = if (_kpos isNotEqualTo []) then { _kpos } else { getPosATL _l };
                private _r = ["sniper", _ref, 300, 800, 0, true] call AIZ12_fnc_placeFor;
                private _dest = if (_r getOrDefault ["ok", false]) then { _r get "pos" } else { (getPosATL _l) getPos [80, (_ref getDir _l) + 90] };
                { _x setUnitPos "MIDDLE"; _x doMove [_dest select 0, _dest select 1, 0] } forEach _us;
                _p set [1, [_dest select 0, _dest select 1, 0]]; ["relocating"] call _set;
            };
            if (_stage == "relocating" && {((_l distance2D _tpos) < 15) || {time - _tStage > 90}}) then { _p set [4, _shots]; ["watching", "new firing position"] call _set; { _x setUnitPos "DOWN" } forEach _us };
        };
        case "suppress": {
            if (_kpos isNotEqualTo [] && {time - _tStage > 6 || {_stage == "start"}}) then {
                ["firing"] call _set; { _x setUnitPos "MIDDLE"; _x doSuppressiveFire (AGLToASL (_kpos vectorAdd [random 6 - 3, random 6 - 3, 1])) } forEach _us;
            };
            if (time - _t0 > 40) then { _p set [0, "hold"]; ["done", "suppression over"] call _set };
        };
        case "clear_building": {
            private _b = objNull;
            if (_tpos isNotEqualTo []) then { _b = nearestBuilding _tpos };
            if (isNull _b && {_kpos isNotEqualTo []}) then { _b = nearestBuilding _kpos };
            if (isNull _b) exitWith {};
            private _bp = _b buildingPos -1;
            if (_stage == "start") then {
                private _door = _b buildingExit 0;
                { _x doMove (_door getPos [2 + random 3, random 360]) } forEach _us;
                _p set [4, 0]; ["stacking", [_b] call AIZ5_fnc_dispName] call _set;
            };
            if (_stage == "stacking" && {time - _tStage > 12}) then { ["clearing"] call _set };
            if (_stage == "clearing") then {
                private _i = _p select 4;
                if (_i < count _bp) then {
                    private _room = _bp select _i;
                    private _inside = allPlayers select { alive _x && {(_x distance _room) < 6} };
                    if (_inside isNotEqualTo [] && {time - (_g getVariable ["AIZ12_nade", -100]) > 30}) then {
                        private _thr = _us select { "HandGrenade" in (magazines _x) || {"MiniGrenade" in (magazines _x)} };
                        if (_thr isNotEqualTo []) then {
                            private _u = _thr select 0;
                            _g setVariable ["AIZ12_nade", time];
                            _u doWatch _room;
                            [_u] spawn { params ["_u"]; sleep 1.2; _u forceWeaponFire ["HandGrenadeMuzzle", "HandGrenadeMuzzle"] };
                        };
                    };
                    { _x doMove _room } forEach (_us select [0, 2]);
                    if (((_us select 0) distance _room) < 2.5 || {time - _tStage > 10}) then { _p set [4, _i + 1]; _p set [5, time] };
                } else { _p set [0, "hold"]; ["cleared", [_b] call AIZ5_fnc_dispName] call _set };
            };
        };
        default {};
    };
};

[] spawn {
    while { true } do {
        AIZ12_playGroups = AIZ12_playGroups select { !isNull _x && {({ alive _x } count (units _x)) > 0} };
        { [_x] call AIZ12_fnc_playTick } forEach AIZ12_playGroups;
        sleep 1.5;
    };
};

// [group key] -> {ok, play, stage, alive, known (does it know where a player is, how old)}
AIZ12_fnc_playStatus = {
    params ["_k"];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ12_fnc_fail };
    private _p = _g getVariable ["AIZ12_play", []];
    private _kn = [_g] call AIZ12_fnc_known;
    createHashMapFromArray [["ok", true], ["play", if (_p isEqualTo []) then {"none"} else { _p select 0 }], ["stage", if (_p isEqualTo []) then {""} else { _p select 3 }],
        ["alive", { alive _x } count (units _g)], ["knows", if (_kn isEqualTo []) then {"nothing"} else { format ["%1, seen %2 s ago", name (_kn select 0), _kn select 2] }]]
};

// the groups near the players and what they know - for the agent's commander ($0)
AIZ12_fnc_groupsBrief = {
    params [["_range", 1500]];
    private _ps = call AIZ12_fnc_playersSide;
    private _pl = allPlayers select { alive _x };
    private _out = [];
    {
        private _g = _x;
        private _l = leader _g;
        if (alive _l && {!isPlayer _l} && {(side _g) != civilian} && {((side _g) getFriend _ps) < 0.6}
            && {(_pl findIf { (_x distance _l) < _range }) >= 0}) then {
            private _kn = [_g] call AIZ12_fnc_known;
            private _p = _g getVariable ["AIZ12_play", []];
            private _near = selectMin (_pl apply { _x distance _l });
            _out pushBack createHashMapFromArray [["group", [_g, "P"] call AIZ5_fnc_key], ["alive", { alive _x } count (units _g)],
                ["size0", _g getVariable ["AIZ12_size0", { alive _x } count (units _g)]], ["dist", round _near],
                ["inVehicle", vehicle _l != _l], ["static", (vehicle _l) isKindOf "StaticWeapon"], ["garrison", !(_l checkAIFeature "PATH")],
                ["knows", _kn isNotEqualTo []], ["seenAgo", if (_kn isEqualTo []) then {-1} else { _kn select 2 }],
                ["combat", behaviour _l == "COMBAT"], ["play", if (_p isEqualTo []) then {""} else { _p select 0 }],
                ["stage", if (_p isEqualTo []) then {""} else { _p select 3 }],
                ["sniper", ((units _g) findIf { (toLower (typeOf _x)) find "sniper" >= 0 || {(toLower (typeOf _x)) find "marksman" >= 0} }) >= 0],
                ["indoors", [_l] call AIZ12_fnc_indoors], ["hidden", (_pl findIf { [_l, _x] call AIZ12_fnc_canSee }) < 0]];
            if (isNil { _g getVariable "AIZ12_size0" }) then { _g setVariable ["AIZ12_size0", { alive _x } count (units _g)] };
        };
    } forEach allGroups;
    createHashMapFromArray [["ok", true], ["groups", _out select [0, 12]]]
};

diag_log "AIZ12: commander loaded";
