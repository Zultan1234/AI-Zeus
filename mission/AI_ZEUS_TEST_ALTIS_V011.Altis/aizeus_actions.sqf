/*
    AI ZEUS  -  TERRAIN-AWARE ACTIONS
    =================================
    These override the v1 spawn functions. The difference is that v1 took
    a bearing and a distance and dropped units there; these take an INTENT
    and let aizeus_world find ground that supports it.

        v1:  spawn 4 infantry 400 m at bearing 180
        v2:  set an ambush ahead of the players' line of advance, in cover,
             out of their line of sight, on ground that actually has trees

    Everything registers what it created in AIZEUS_spawned and respects
    AIZEUS_maxUnits, AIZEUS_minSpawnDist and the rate limiter, because an
    LLM will occasionally ask for something silly and the mission should
    survive that.
*/

if (!isServer) exitWith {};

AIZEUS_groups     = [];   // groups the AI created
AIZEUS_spawnLog   = [];   // [time, count] for rate limiting
AIZEUS_actionLog  = [];   // human-readable record, fed back to the model

AIZEUS_fnc_note = {
    params ["_text"];
    AIZEUS_actionLog pushBack [round time, _text];
    if (count AIZEUS_actionLog > 60) then { AIZEUS_actionLog deleteAt 0 };
    diag_log format ["AIZEUS_ACT %1", _text];
};

// Refuse to spawn more than AIZEUS_maxPerMinute units in a rolling minute.
AIZEUS_fnc_rateOk = {
    params [["_n", 1]];
    AIZEUS_spawnLog = AIZEUS_spawnLog select { (time - (_x select 0)) < 60 };
    private _recent = 0;
    { _recent = _recent + (_x select 1) } forEach AIZEUS_spawnLog;
    if (_recent + _n > AIZEUS_maxPerMinute) exitWith {
        ["REFUSED: spawn rate limit (" + str _recent + "/" + str AIZEUS_maxPerMinute + " in the last minute)"] call AIZEUS_fnc_note;
        false
    };
    AIZEUS_spawnLog pushBack [time, _n];
    true
};

AIZEUS_fnc_budgetOk = {
    params [["_n", 1]];
    private _live = call AIZEUS_fnc_liveCount;
    if (_live + _n > AIZEUS_maxUnits) exitWith {
        ["REFUSED: unit cap (" + str _live + "/" + str AIZEUS_maxUnits + ")"] call AIZEUS_fnc_note;
        false
    };
    [_n] call AIZEUS_fnc_rateOk
};

AIZEUS_fnc_register = {
    params ["_grp"];
    if (isNull _grp) exitWith {};
    AIZEUS_groups pushBack _grp;
    {
        _x setSkill AIZEUS_skill;
        _x setVariable ["AIZEUS_owned", true, true];
        AIZEUS_spawned pushBack _x;
    } forEach (units _grp);
    _grp setVariable ["AIZEUS_owned", true, true];
};

// =====================================================================
// CORE SPAWN  -  mod-aware composition, terrain-aware placement
// =====================================================================
/*
    [_side, _size, _pos, _behaviour, _faction, _category] call AIZEUS_fnc_spawnInf

    Same signature as v1 (so legacy command files still run), but:
      - uses CfgGroups for the composition when the faction provides one,
        which means correct modded squads with correct gear
      - places via the terrain-aware safePos
      - never spawns inside a player's line of sight
*/
AIZEUS_fnc_spawnInf = {
    params ["_side", "_size", "_pos", ["_behavior","patrol"], ["_faction",""], ["_category","infantry"]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    _size = 1 max (_size min 12);
    if (!([_size] call AIZEUS_fnc_budgetOk)) exitWith { grpNull };

    private _p = [_pos] call AIZEUS_fnc_safePos;
    private _grp = grpNull;

    // Preferred path: a real CfgGroups squad from whatever faction is loaded.
    private _cfg = [_side, _category, _size, _faction] call AIZEUS_fnc_pickGroup;
    if (!(_cfg isEqualTo [])) then {
        _grp = [_p, _side, _cfg] call BIS_fnc_spawnGroup;
    };

    // Fallback: individual classnames from the content index, or the
    // legacy vanilla list if the index somehow found nothing.
    if (isNull _grp || {count (units _grp) == 0}) then {
        private _pool = ([ "infantry", ([_side] call AIZEUS_fnc_sideName), _faction, "", 40 ] call AIZEUS_fnc_searchContent) apply { _x select 0 };
        if (_pool isEqualTo []) then { _pool = [_side] call AIZEUS_fnc_infClasses };
        _grp = createGroup [_side, true];
        for "_i" from 1 to _size do {
            _grp createUnit [_pool select ((_i - 1) mod (count _pool)), _p, [], 12, "FORM"];
        };
    };

    [_grp] call AIZEUS_fnc_register;
    [_grp, _behavior, _p] call AIZEUS_fnc_setTask;

    private _d = [_p] call AIZEUS_fnc_describePos;
    [format ["spawned %1 %2 infantry (%3) %4m %5 of players, %6 near %7 - %8 cover, seen by %9 players",
        count (units _grp), _side, _behavior, _d get "fromPlayers", _d get "bearing",
        _d get "ground", _d get "place", _d get "cover", _d get "seenByPlayers"]] call AIZEUS_fnc_note;
    _grp
};

// Behaviour presets. Kept in one place so every action is consistent.
AIZEUS_fnc_setTask = {
    params ["_grp", ["_behavior","patrol"], ["_pos", []]];
    if (isNull _grp) exitWith {};
    if (_pos isEqualTo []) then { _pos = getPos (leader _grp) };
    private _target = call AIZEUS_fnc_playersCenter;

    switch (toLower _behavior) do {
        case "attack": {
            _grp setBehaviourStrong "AWARE";
            _grp setCombatMode "RED";
            _grp setSpeedMode "NORMAL";
            [_grp, _target] call BIS_fnc_taskAttack;
        };
        case "assault": {
            _grp setBehaviourStrong "COMBAT";
            _grp setCombatMode "RED";
            _grp setSpeedMode "FULL";
            [_grp, _target] call BIS_fnc_taskAttack;
        };
        case "defend": {
            _grp setBehaviourStrong "COMBAT";
            _grp setCombatMode "YELLOW";
            [_grp, _pos] call BIS_fnc_taskDefend;
        };
        case "ambush": {
            // Hold, hidden, weapons tight until the players are close.
            _grp setBehaviourStrong "STEALTH";
            _grp setCombatMode "YELLOW";
            { _x setUnitPos "MIDDLE"; doStop _x } forEach (units _grp);
            [_grp, _pos] spawn {
                params ["_grp", "_pos"];
                waitUntil {
                    sleep 3;
                    isNull _grp ||
                    {count (units _grp) == 0} ||
                    {(allPlayers findIf {alive _x && {_x distance2D _pos < 180}}) > -1}
                };
                if (!isNull _grp) then {
                    _grp setBehaviourStrong "COMBAT";
                    _grp setCombatMode "RED";
                    { _x setUnitPos "AUTO"; _x doFollow (leader _grp) } forEach (units _grp);
                    [_grp, call AIZEUS_fnc_playersCenter] call BIS_fnc_taskAttack;
                };
            };
        };
        case "overwatch": {
            _grp setBehaviourStrong "COMBAT";
            _grp setCombatMode "RED";
            { _x setUnitPos "DOWN"; doStop _x } forEach (units _grp);
        };
        case "hold": {
            _grp setBehaviourStrong "AWARE";
            { doStop _x } forEach (units _grp);
        };
        default {
            _grp setBehaviourStrong "SAFE";
            _grp setCombatMode "YELLOW";
            [_grp, _pos, 250] call BIS_fnc_taskPatrol;
        };
    };
};

// =====================================================================
// VEHICLES  -  spawned on roads, not in ditches
// =====================================================================
AIZEUS_fnc_spawnVeh = {
    params ["_side", "_type", "_pos", ["_behavior","patrol"], ["_faction",""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    if (!([4] call AIZEUS_fnc_budgetOk)) exitWith { objNull };

    // Resolve the class from the live content index, so "apc" means the
    // right thing whichever modpack is loaded.
    private _class = "";
    if (_type isKindOf "AllVehicles") then {
        _class = _type;                                   // caller gave a real classname
    } else {
        private _hits = ["vehicles", ([_side] call AIZEUS_fnc_sideName), _faction, toLower _type, 30] call AIZEUS_fnc_searchContent;
        _hits = _hits select { (_x select 4) == toLower _type };
        if (count _hits > 0) then { _class = (selectRandom _hits) select 0 };
    };
    if (_class isEqualTo "") then { _class = [_side, _type] call AIZEUS_fnc_vehClass };  // legacy fallback

    // Wheels want a road; tracks and air do not care as much.
    private _wantRoad = (_class isKindOf "Car") || {_class isKindOf "Truck"} || {_class isKindOf "Wheeled_APC_F"};
    private _p = _pos;
    if (_wantRoad) then {
        private _roads = _pos nearRoads 250;
        if (count _roads > 0) then { _p = getPos (_roads select 0) } else { _p = [_pos] call AIZEUS_fnc_safePos };
    } else {
        _p = [_pos] call AIZEUS_fnc_safePos;
    };

    private _res = [_p, random 360, _class, _side] call BIS_fnc_spawnVehicle;
    _res params ["_veh", "_crew", "_grp"];
    [_grp] call AIZEUS_fnc_register;
    [_grp, _behavior, _p] call AIZEUS_fnc_setTask;

    private _d = [_p] call AIZEUS_fnc_describePos;
    [format ["spawned %1 (%2) %3m %4 of players near %5, on road: %6",
        getText (configFile >> "CfgVehicles" >> _class >> "displayName"), _class,
        _d get "fromPlayers", _d get "bearing", _d get "place", _d get "onRoad"]] call AIZEUS_fnc_note;
    _veh
};

// =====================================================================
// HIGH-LEVEL ZEUS MOVES
// =====================================================================
// These are the things a human Zeus actually does. Each one finds its own
// ground, so the model only has to supply intent.

// Ambush ahead of the players' line of advance, in cover, unseen.
AIZEUS_fnc_ambush = {
    params [["_side", east], ["_size", 4], ["_range", 500], ["_faction", ""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    ([] call AIZEUS_fnc_playerVector) params ["_hdg", "_hdgName"];
    // If they are static, put it on the side they are least likely watching.
    if (_hdg < 0) then { _hdg = random 360 };

    private _spots = [[], "ambush", _range * 0.6, _range * 1.4, _hdg, 70, 1,
        [["concealed", true]]] call AIZEUS_fnc_findSpots;
    if (_spots isEqualTo []) exitWith {
        ["REFUSED: no concealed ambush ground found ahead of the players"] call AIZEUS_fnc_note; grpNull
    };
    private _d = _spots select 0;
    private _p = _d get "pos";
    private _grp = [_side, _size, [_p select 0, _p select 1, 0], "ambush", _faction] call AIZEUS_fnc_spawnInf;
    [format ["AMBUSH set %1m %2 (players heading %3), in %4 near %5",
        _d get "fromPlayers", _d get "bearing", _hdgName, _d get "ground", _d get "place"]] call AIZEUS_fnc_note;
    _grp
};

// Put a support element on dominating ground with eyes on the players.
AIZEUS_fnc_overwatch = {
    params [["_side", east], ["_size", 2], ["_range", 700], ["_faction", ""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    private _spots = [[], "overwatch", _range * 0.7, _range * 1.5, -1, 360, 1, []] call AIZEUS_fnc_findSpots;
    if (_spots isEqualTo []) exitWith {
        ["REFUSED: no dominating ground within range"] call AIZEUS_fnc_note; grpNull
    };
    private _d = _spots select 0;
    private _p = _d get "pos";
    private _grp = [_side, _size, [_p select 0, _p select 1, 0], "overwatch", _faction, "support"] call AIZEUS_fnc_spawnInf;
    [format ["OVERWATCH placed %1m %2, %3m above surroundings near %4",
        _d get "fromPlayers", _d get "bearing", _d get "dominance", _d get "place"]] call AIZEUS_fnc_note;
    _grp
};

// Come at them from a flank they are not facing.
AIZEUS_fnc_flank = {
    params [["_side", east], ["_size", 4], ["_range", 600], ["_faction", ""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    ([] call AIZEUS_fnc_playerVector) params ["_hdg"];
    if (_hdg < 0) then { _hdg = random 360 };
    private _side90 = _hdg + (selectRandom [90, -90]);
    private _spots = [[], "hide", _range * 0.7, _range * 1.3, _side90, 80, 1,
        [["concealed", true]]] call AIZEUS_fnc_findSpots;
    if (_spots isEqualTo []) exitWith { ["REFUSED: no flanking ground"] call AIZEUS_fnc_note; grpNull };
    private _d = _spots select 0;
    private _p = _d get "pos";
    private _grp = [_side, _size, [_p select 0, _p select 1, 0], "attack", _faction] call AIZEUS_fnc_spawnInf;
    [format ["FLANK from %1 at %2m near %3", _d get "bearing", _d get "fromPlayers", _d get "place"]] call AIZEUS_fnc_note;
    _grp
};

// Reinforcements that arrive from somewhere plausible and drive/walk in,
// instead of materialising on top of the players.
AIZEUS_fnc_reinforce = {
    params [["_side", east], ["_size", 6], ["_byVehicle", true], ["_faction", ""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    private _purpose = if (_byVehicle) then {"vehicle"} else {"hide"};
    private _spots = [[], _purpose, 900, 2000, -1, 360, 1,
        [["concealed", true], ["nearRoad", _byVehicle]]] call AIZEUS_fnc_findSpots;
    if (_spots isEqualTo []) exitWith { ["REFUSED: nowhere to stage reinforcements"] call AIZEUS_fnc_note; grpNull };
    private _d = _spots select 0;
    private _p = _d get "pos";
    private _pos = [_p select 0, _p select 1, 0];

    if (_byVehicle) then {
        private _veh = [_side, "truck", _pos, "hold", _faction] call AIZEUS_fnc_spawnVeh;
        private _grp = [_side, _size, _pos, "hold", _faction] call AIZEUS_fnc_spawnInf;
        if (!isNull _grp && {!isNull _veh}) then {
            { _x assignAsCargo _veh; _x moveInCargo _veh } forEach (units _grp);
            private _wp = _grp addWaypoint [call AIZEUS_fnc_playersCenter, 200];
            _wp setWaypointType "GETOUT";
            _wp setWaypointBehaviour "AWARE";
        };
        [format ["REINFORCEMENTS mounted up %1m %2 near %3, driving in (ETA a few minutes)",
            _d get "fromPlayers", _d get "bearing", _d get "place"]] call AIZEUS_fnc_note;
        _grp
    } else {
        private _grp = [_side, _size, _pos, "attack", _faction] call AIZEUS_fnc_spawnInf;
        [format ["REINFORCEMENTS moving in on foot from %1, %2m out", _d get "bearing", _d get "fromPlayers"]] call AIZEUS_fnc_note;
        _grp
    };
};

// Garrison the nearest settlement, or a named one, using real building
// positions. Works on any map because it reads buildingPos at runtime.
AIZEUS_fnc_garrisonNearest = {
    params [["_side", east], ["_size", 8], ["_placeName", ""], ["_faction", ""]];
    if (_side isEqualType "") then { _side = [_side] call AIZEUS_fnc_sideFromName };
    private _pos = [];
    if (_placeName isNotEqualTo "") then {
        call AIZEUS_fnc_buildWorldIndex;
        {
            if ((toLower (_x select 0)) == toLower _placeName) exitWith {
                private _p = _x select 2;
                _pos = [_p select 0, _p select 1, 0];
            };
        } forEach (AIZEUS_world get "places");
    };
    if (_pos isEqualTo []) then { _pos = [] call AIZEUS_fnc_townPos };
    if (!([_size] call AIZEUS_fnc_budgetOk)) exitWith {};
    [_side, _size, _pos, 180] call AIZEUS_fnc_garrison;    // legacy garrison, still good
    private _d = [_pos] call AIZEUS_fnc_describePos;
    [format ["GARRISONED %1 troops in %2 (%3m %4 of players)",
        _size, _d get "place", _d get "fromPlayers", _d get "bearing"]] call AIZEUS_fnc_note;
};

// Pull AI-owned units back toward cover, away from the players.
AIZEUS_fnc_pullBack = {
    params [["_radius", 800], ["_distance", 700]];
    private _c = call AIZEUS_fnc_playersCenter;
    private _n = 0;
    {
        private _grp = _x;
        if (!isNull _grp && {count (units _grp) > 0}) then {
            if ((leader _grp) distance2D _c < _radius) then {
                private _away = [_c, leader _grp] call AIZEUS_fnc_bearingTo;
                private _spot = [_c, "retreat", _distance, _distance + 500, _away, 90, 1, []] call AIZEUS_fnc_findSpot;
                if (!(_spot isEqualTo [])) then {
                    _grp setBehaviourStrong "AWARE";
                    _grp setSpeedMode "FULL";
                    private _wps = waypoints _grp;
                    for "_i" from (count _wps - 1) to 0 step -1 do { deleteWaypoint (_wps select _i) };
                    private _wp = _grp addWaypoint [_spot, 50];
                    _wp setWaypointType "MOVE";
                    _n = _n + 1;
                };
            };
        };
    } forEach AIZEUS_groups;
    [format ["PULLED BACK %1 AI groups to cover", _n]] call AIZEUS_fnc_note;
};

// Delete AI-created units that are far away and out of sight. Keeps the
// unit budget free for things that matter without popping units in view.
AIZEUS_fnc_cleanup = {
    params [["_minDist", 1800]];
    private _removed = 0;
    {
        private _u = _x;
        if (!alive _u) then { _removed = _removed + 1 } else {
            ([getPosATL _u] call AIZEUS_fnc_exposure) params ["_seen", "_dist"];
            if (_seen == 0 && _dist > _minDist) then {
                deleteVehicle _u;
                _removed = _removed + 1;
            };
        };
    } forEach (+AIZEUS_spawned);
    AIZEUS_spawned = AIZEUS_spawned select { alive _x };
    AIZEUS_groups  = AIZEUS_groups  select { !isNull _x && {count (units _x) > 0} };
    if (_removed > 0) then { [format ["cleaned up %1 distant AI units", _removed]] call AIZEUS_fnc_note };
};

// =====================================================================
// GENERIC PERSON SPAWN + MOD-AWARE LOADOUT CHANGES
// =====================================================================

// [kind, side, count, role, pos, behavior, faction, name, range]
// kind: military | civilian
// role: rifleman | medic | leader | mg | at | marksman | grenadier |
//       engineer | crew | pilot | civilian
AIZEUS_fnc_spawnUnit = {
    params [
        ["_kind", "military"], ["_sideName", "east"], ["_count", 1],
        ["_role", "rifleman"], ["_pos", []], ["_behavior", "patrol"],
        ["_faction", ""], ["_name", ""], ["_range", 500]
    ];

    _kind = toLower _kind;
    _sideName = toLower _sideName;
    _role = toLower _role;
    _behavior = toLower _behavior;
    _count = 1 max (_count min 12);

    if (_kind == "civilian" || {_sideName == "civilian"} || {_role == "civilian"}) exitWith {
        private _before = count AIZEUS_civs;
        [_count, _pos, _name] call AIZEUS_fnc_spawnCivilian;
        private _added = (count AIZEUS_civs) - _before;
        private _new = if (_added > 0) then {
            AIZEUS_civs select [_before, _added]
        } else {
            []
        };
        private _center = call AIZEUS_fnc_playersCenter;

        switch (_behavior) do {
            case "approach": {
                {
                    _x setBehaviourStrong "CARELESS";
                    _x setSpeedMode "LIMITED";
                    _x doMove _center;
                } forEach _new;
            };
            case "stop": { { doStop _x } forEach _new; };
            case "flee": {
                {
                    _x setBehaviourStrong "AWARE";
                    _x setSpeedMode "FULL";
                    _x doMove (_x getPos [400, (_center getDir _x)]);
                } forEach _new;
            };
            default {};
        };

        if (_new isEqualTo []) then {
            ["REFUSED: no civilian was spawned"] call AIZEUS_fnc_note;
            objNull
        } else {
            [format ["spawn_unit created %1 civilian(s), behavior=%2", count _new, _behavior]] call AIZEUS_fnc_note;
            _new select 0
        }
    };

    if (!([_count] call AIZEUS_fnc_budgetOk)) exitWith { grpNull };
    private _side = [_sideName] call AIZEUS_fnc_sideFromName;

    if (_pos isEqualTo []) then {
        private _minRange = 300 max (_range - 200);
        private _maxRange = _range + 200;
        _pos = [[], "hide", _minRange, _maxRange, -1, 360, 1,
            [["concealed", true]]] call AIZEUS_fnc_findSpot;
    };
    if (_pos isEqualTo []) exitWith {
        ["REFUSED: no safe concealed spawn position found"] call AIZEUS_fnc_note;
        grpNull
    };
    _pos = [_pos] call AIZEUS_fnc_safePos;

    private _hits = ["infantry", _sideName, _faction, _role, 60] call AIZEUS_fnc_searchContent;
    private _exact = _hits select { toLower (_x select 4) == _role };
    if (_exact isNotEqualTo []) then { _hits = _exact };
    if (_hits isEqualTo []) then {
        _hits = ["infantry", _sideName, _faction, "", 60] call AIZEUS_fnc_searchContent;
    };

    private _class = "";
    if (_hits isNotEqualTo []) then {
        _class = (selectRandom _hits) select 0;
    } else {
        private _fallback = [_side] call AIZEUS_fnc_infClasses;
        if (_fallback isNotEqualTo []) then { _class = _fallback select 0 };
    };
    if (_class isEqualTo "") exitWith {
        [format ["REFUSED: no infantry class found for %1/%2", _sideName, _role]] call AIZEUS_fnc_note;
        grpNull
    };

    private _grp = createGroup [_side, true];
    for "_i" from 1 to _count do {
        private _u = _grp createUnit [_class, _pos, [], 8, "FORM"];
        if (_name != "" && {_i == 1}) then { _u setName _name };
    };
    [_grp] call AIZEUS_fnc_register;
    [_grp, _behavior, _pos] call AIZEUS_fnc_setTask;
    [format ["spawn_unit created %1 %2/%3 unit(s), behavior=%4", count units _grp, _sideName, _role, _behavior]] call AIZEUS_fnc_note;
    _grp
};

// [target, role, targetName, sourceSide, faction]
// target: last_spawned | nearest_spawned | all_spawned | named
// Copies a default loadout from a real loaded unit class. Players are never
// included in the target pool.
AIZEUS_fnc_changeLoadout = {
    params [
        ["_target", "last_spawned"], ["_role", "rifleman"],
        ["_targetName", ""], ["_sourceSide", ""], ["_faction", ""]
    ];

    _target = toLower _target;
    _role = toLower _role;
    private _pool = [];
    {
        if (alive _x && {_x isKindOf "Man"} && {!isPlayer _x}) then {
            _pool pushBackUnique _x;
        };
    } forEach (AIZEUS_spawned + AIZEUS_civs);

    private _targets = [];
    if (_target == "named") then {
        private _wanted = toLower _targetName;
        _targets = _pool select { toLower (name _x) == _wanted };
    } else {
        switch (_target) do {
            case "all_spawned": { _targets = +_pool; };
            case "nearest_spawned": {
                private _center = call AIZEUS_fnc_playersCenter;
                private _nearest = objNull;
                private _best = 1e12;
                {
                    private _d = _x distance2D _center;
                    if (_d < _best) then { _best = _d; _nearest = _x };
                } forEach _pool;
                if (!isNull _nearest) then { _targets = [_nearest] };
            };
            default {
                if (_pool isNotEqualTo []) then {
                    _targets = [_pool select ((count _pool) - 1)];
                };
            };
        };
    };

    if (_targets isEqualTo []) exitWith {
        [format ["REFUSED: change_arsenal found no target (%1/%2)", _target, _targetName]] call AIZEUS_fnc_note;
        false
    };

    if (_role == "unarmed") exitWith {
        {
            removeAllWeapons _x;
            removeAllItems _x;
            removeAllAssignedItems _x;
            removeVest _x;
            removeBackpack _x;
        } forEach _targets;
        [format ["change_arsenal made %1 unit(s) unarmed", count _targets]] call AIZEUS_fnc_note;
        true
    };

    if (_sourceSide == "") then {
        _sourceSide = [side (_targets select 0)] call AIZEUS_fnc_sideName;
        if (_sourceSide == "civilian") then { _sourceSide = "east" };
    };
    _sourceSide = toLower _sourceSide;

    private _hits = ["infantry", _sourceSide, _faction, _role, 60] call AIZEUS_fnc_searchContent;
    private _exact = _hits select { toLower (_x select 4) == _role };
    if (_exact isNotEqualTo []) then { _hits = _exact };
    if (_hits isEqualTo []) exitWith {
        [format ["REFUSED: no loaded %1 loadout found for side %2", _role, _sourceSide]] call AIZEUS_fnc_note;
        false
    };

    private _class = (selectRandom _hits) select 0;
    private _tmp = createAgent [_class, getPosATL (_targets select 0), [], 0, "NONE"];
    if (isNull _tmp) exitWith {
        [format ["REFUSED: could not create temporary loadout source %1", _class]] call AIZEUS_fnc_note;
        false
    };
    _tmp hideObjectGlobal true;
    private _loadout = getUnitLoadout _tmp;
    deleteVehicle _tmp;

    { _x setUnitLoadout _loadout } forEach _targets;
    [format ["change_arsenal applied %1 (%2) to %3 unit(s)", _role, _class, count _targets]] call AIZEUS_fnc_note;
    true
};

// Public tool-facing name. Kept as an alias so older command files that call
// AIZEUS_fnc_changeLoadout remain compatible.
AIZEUS_fnc_changeArsenal = AIZEUS_fnc_changeLoadout;

diag_log "AIZEUS: actions module loaded";
