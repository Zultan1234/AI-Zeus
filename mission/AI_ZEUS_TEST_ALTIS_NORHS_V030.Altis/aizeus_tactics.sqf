/*
    AI ZEUS  -  SQUAD TACTICS PRIMITIVES
    =======================================
    The biggest gap in v1 was that spawned AI walked straight at the
    players in a line. These functions give spawned groups behaviours
    that read as deliberate military action rather than game-script.

    The Tactical Agent calls these through the `tactical_action` tool
    or via run_sqf. The Director can also embed them in scripted beats.

    AIZEUS_fnc_suppress        — area suppressive fire
    AIZEUS_fnc_smokeCover      — create a smoke screen
    AIZEUS_fnc_boundForward    — two-element bounding overwatch
    AIZEUS_fnc_casualtyWatch   — auto-retreat on casualty threshold
    AIZEUS_fnc_coordAttack     — two groups from different angles simultaneously
    AIZEUS_fnc_dynamicAmbush   — ambush that springs on the players entering the kill zone
    AIZEUS_fnc_tacticalAction  — dispatch wrapper called by the Python tools
*/

if (!isServer) exitWith {};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_suppress
// Have units fire suppressive fire at a position.
// After _dur seconds they resume normal behaviour.
// [_units, _targetPos, _dur] call AIZEUS_fnc_suppress
AIZEUS_fnc_suppress = {
    params ["_units", "_pos", ["_dur", 25]];
    private _alive = _units select {alive _x};
    if (_alive isEqualTo []) exitWith {};

    {
        _x setUnitPos "DOWN";
        _x doSuppressiveFire _pos;
    } forEach _alive;

    [_alive, _dur] spawn {
        params ["_units", "_dur"];
        sleep _dur;
        {
            if (alive _x) then {
                _x setUnitPos "MIDDLE";
                _x doFollow (leader (group _x));
            };
        } forEach _units;
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_smokeCover
// Drop a line of smoke shells between two positions.
// Useful for retreats, advances and obscuring objectives.
// [_from, _to, _count] call AIZEUS_fnc_smokeCover
AIZEUS_fnc_smokeCover = {
    params ["_from", "_to", ["_count", 3]];
    private _dir  = [_from, _to] call AIZEUS_fnc_bearingTo;
    private _dist = _from distance2D _to;
    private _step = if (_count > 1) then { _dist / (_count - 1) } else { 0 };

    for "_i" from 0 to (_count - 1) do {
        private _p = _from getPos [_step * _i, _dir];
        createVehicle ["SmokeShell", _p, [], 0, "NONE"];
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_casualtyWatch
// Spawn a background monitor that retreats the group if it takes
// heavy casualties. Attach to any freshly-spawned group.
// [_grp, _threshold, _retreatPos] call AIZEUS_fnc_casualtyWatch
// _threshold : fraction DEAD before retreat triggers (default 0.5)
// _retreatPos: explicit position, or [] to find one automatically
AIZEUS_fnc_casualtyWatch = {
    params ["_grp", ["_threshold", 0.5], ["_retreatPos", []]];
    [_grp, _threshold, _retreatPos] spawn {
        params ["_grp", "_threshold", "_retreatPos"];
        private _origCount = count (units _grp);
        if (_origCount == 0) exitWith {};

        while {!isNull _grp && {count (units _grp select {alive _x}) > 0}} do {
            sleep 8;
            private _liveCount  = count (units _grp select {alive _x});
            private _deadFrac   = 1 - (_liveCount / _origCount);

            if (_deadFrac >= _threshold) then {
                // Find retreat destination
                private _rPos = _retreatPos;
                if (_rPos isEqualTo []) then {
                    _rPos = [[], "retreat", 500, 900, -1, 360, 1, []] call AIZEUS_fnc_findSpot;
                };

                if (!(_rPos isEqualTo [])) then {
                    // Lay smoke between the group and the players
                    if (count (units _grp select {alive _x}) > 0) then {
                        [getPos (leader _grp), call AIZEUS_fnc_playersCenter, 3] call AIZEUS_fnc_smokeCover;
                    };

                    // Break contact
                    _grp setBehaviourStrong "AWARE";
                    _grp setSpeedMode "FULL";
                    _grp setCombatMode "GREEN";

                    private _wps = waypoints _grp;
                    for "_i" from (count _wps - 1) to 0 step -1 do {
                        deleteWaypoint (_wps select _i);
                    };

                    private _wp = _grp addWaypoint [_rPos, 40];
                    _wp setWaypointType "MOVE";

                    ["casualty threshold — group retreating under smoke"] call AIZEUS_fnc_note;
                };
                _grp = grpNull;
            };
        };
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_boundForward
// Move a group toward _target using two-element bounding overwatch:
// element A suppresses while element B advances, then swap.
// Runs as a spawned script so the caller does not block.
// [_grp, _target, _boundDist, _bounds] call AIZEUS_fnc_boundForward
AIZEUS_fnc_boundForward = {
    params ["_grp", "_target", ["_boundDist", 90], ["_bounds", 2]];
    private _units = units _grp select {alive _x};
    if (count _units < 2) exitWith {
        // Too small to split — just attack
        _grp setBehaviourStrong "COMBAT";
        _grp setCombatMode "RED";
        [_grp, _target] call BIS_fnc_taskAttack;
    };

    [_grp, _units, _target, _boundDist, _bounds] spawn {
        params ["_grp", "_units", "_target", "_boundDist", "_bounds"];

        private _half = floor ((count _units) / 2);
        private _elemA = _units select [0, _half];
        private _elemB = _units select [_half, (count _units) - _half];

        for "_b" from 1 to _bounds do {
            private _frac = _b / _bounds;
            // Intermediate waypoint along the axis toward the target
            private _advPos = (getPos (leader _grp)) getPos [
                _boundDist,
                [(getPos (leader _grp)), _target] call AIZEUS_fnc_bearingTo
            ];

            // ── Element A suppresses while B moves ──
            [_elemA select {alive _x}, _target, 15] call AIZEUS_fnc_suppress;
            { if (alive _x) then { _x setUnitPos "MIDDLE"; _x doMove _advPos } } forEach (_elemB select {alive _x});

            // Wait for element B to arrive (max 25s)
            private _t0 = time;
            waitUntil {
                sleep 2;
                (time - _t0) > 25 ||
                { (_elemB select {alive _x}) findIf { _x distance2D _advPos > 35 } == -1 }
            };

            // ── Swap: B suppresses, A moves ──
            [_elemB select {alive _x}, _target, 15] call AIZEUS_fnc_suppress;
            { if (alive _x) then { _x setUnitPos "MIDDLE"; _x doMove _advPos } } forEach (_elemA select {alive _x});

            _t0 = time;
            waitUntil {
                sleep 2;
                (time - _t0) > 25 ||
                { (_elemA select {alive _x}) findIf { _x distance2D _advPos > 35 } == -1 }
            };
        };

        // Final: full-group assault
        private _liveUnits = units _grp select {alive _x};
        if (count _liveUnits > 0) then {
            _grp setBehaviourStrong "COMBAT";
            _grp setCombatMode "RED";
            _grp setSpeedMode "NORMAL";
            [_grp, _target] call BIS_fnc_taskAttack;
        };
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_coordAttack
// Direct two AI groups to converge on the same target from angles
// separated by _separation degrees, attacking simultaneously.
// A pincer from 90° either side of the players' position is typical.
// [_grp1, _grp2, _targetPos, _separation] call AIZEUS_fnc_coordAttack
AIZEUS_fnc_coordAttack = {
    params ["_grp1", "_grp2", "_target", ["_separation", 90]];

    // Reference: bearing from the players to the target
    private _c    = call AIZEUS_fnc_playersCenter;
    private _base = [_c, _target] call AIZEUS_fnc_bearingTo;

    // Staging positions: 250m from the target, offset left and right
    private _stg1 = _target getPos [250, (_base + 180 - _separation * 0.5 + 360) % 360];
    private _stg2 = _target getPos [250, (_base + 180 + _separation * 0.5) % 360];

    // Move both groups to staging quietly
    {
        private _pair = _x;
        [_pair select 0, _pair select 1] spawn {
            params ["_grp", "_stg"];
            _grp setBehaviourStrong "STEALTH";
            _grp setSpeedMode "NORMAL";
            _grp setCombatMode "YELLOW";

            private _wps = waypoints _grp;
            for "_i" from (count _wps - 1) to 0 step -1 do { deleteWaypoint (_wps select _i) };

            private _wp = _grp addWaypoint [_stg, 30];
            _wp setWaypointType "MOVE";
        };
    } forEach [[_grp1, _stg1], [_grp2, _stg2]];

    // After positioning window, attack together
    [_grp1, _grp2, _target] spawn {
        params ["_g1", "_g2", "_tgt"];
        // Wait until both groups are near their staging spots, max 90s
        private _t0 = time;
        waitUntil {
            sleep 5;
            (time - _t0) > 90 ||
            {
                (count (units _g1 select {alive _x}) == 0) ||
                (count (units _g2 select {alive _x}) == 0)
            } || {
                (leader _g1) distance2D _tgt < 350 &&
                (leader _g2) distance2D _tgt < 350
            }
        };

        {
            if (!isNull _x && {count (units _x select {alive _x}) > 0}) then {
                _x setBehaviourStrong "COMBAT";
                _x setCombatMode "RED";
                _x setSpeedMode "NORMAL";
                [_x, _tgt] call BIS_fnc_taskAttack;
            };
        } forEach [_g1, _g2];

        ["coordinated attack launched from two angles"] call AIZEUS_fnc_note;
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_dynamicAmbush
// An ambush that springs the moment the lead player enters the kill
// zone — not when the group is within some arbitrary distance.
// Compare to setTask "ambush" which triggers at a fixed radius.
// [_grp, _ambushPos, _triggerDist, _killZone] call AIZEUS_fnc_dynamicAmbush
AIZEUS_fnc_dynamicAmbush = {
    params ["_grp", "_ambushPos", ["_triggerDist", 160], ["_killZone", 70]];

    // Put the group in stealth hold at their position
    _grp setBehaviourStrong "STEALTH";
    _grp setCombatMode "HOLD";
    { _x setUnitPos "DOWN"; doStop _x } forEach (units _grp);

    [_grp, _ambushPos, _killZone] spawn {
        params ["_grp", "_pos", "_kz"];
        private _sprung = false;

        while {
            !_sprung &&
            { !isNull _grp } &&
            { count (units _grp select {alive _x}) > 0 }
        } do {
            sleep 1;
            {
                if (alive _x && (_x distance2D _pos) < _kz) exitWith {
                    _sprung = true;

                    _grp setBehaviourStrong "COMBAT";
                    _grp setCombatMode "RED";

                    {
                        if (alive _x) then {
                            _x setUnitPos "AUTO";
                            _x reveal _x;        // force immediate awareness
                            _x doFollow (leader _grp);
                        };
                    } forEach (units _grp);

                    [_grp, call AIZEUS_fnc_playersCenter] call BIS_fnc_taskAttack;
                    ["dynamic ambush sprung — player entered kill zone"] call AIZEUS_fnc_note;
                };
            } forEach allPlayers;
        };
    };
};

// ─────────────────────────────────────────────────────────────────────
// AIZEUS_fnc_tacticalAction
// Dispatch wrapper called by the Python layer's `tactical_action` tool.
// Finds the most tactically relevant AI group automatically when one
// is not specified, so the model only has to name an intent.
//
// [_action, _targetPos, _grpHint] call AIZEUS_fnc_tacticalAction
//   _action    : "bound" | "suppress" | "smoke" | "watch" |
//                "coord" | "dynamic_ambush"
//   _targetPos : the position to act toward (usually players or a spot)
//   _grpHint   : optional index into AIZEUS_groups (default: nearest to target)
AIZEUS_fnc_tacticalAction = {
    params ["_action", ["_targetPos", []], ["_grpHint", -1]];
    if (_targetPos isEqualTo []) then { _targetPos = call AIZEUS_fnc_playersCenter };

    private _liveGroups = AIZEUS_groups select {
        !isNull _x && { count (units _x select {alive _x}) > 0 }
    };
    if (_liveGroups isEqualTo []) exitWith {
        ["tactical_action: no live AI groups to act with"] call AIZEUS_fnc_note;
    };

    // Pick group: explicit hint, or nearest to target
    private _grp = _liveGroups select 0;
    if (_grpHint >= 0 && _grpHint < count _liveGroups) then {
        _grp = _liveGroups select _grpHint;
    } else {
        private _bestDist = 9999;
        {
            private _d = (leader _x) distance2D _targetPos;
            if (_d < _bestDist) then { _bestDist = _d; _grp = _x };
        } forEach _liveGroups;
    };

    switch (toLower _action) do {
        case "bound": {
            [_grp, _targetPos, 90, 2] call AIZEUS_fnc_boundForward;
        };
        case "suppress": {
            [(units _grp select {alive _x}), _targetPos, 30] call AIZEUS_fnc_suppress;
        };
        case "smoke": {
            [getPos (leader _grp), _targetPos, 3] call AIZEUS_fnc_smokeCover;
        };
        case "watch": {
            [_grp, 0.5, []] call AIZEUS_fnc_casualtyWatch;
        };
        case "dynamic_ambush": {
            [_grp, _targetPos, 150, 70] call AIZEUS_fnc_dynamicAmbush;
        };
        case "coord": {
            // Needs two groups
if (count _liveGroups < 2) exitWith {
    private _msg = format [
        "coord_attack needs 2+ groups; only %1 available",
        count _liveGroups
    ];
    [_msg] call AIZEUS_fnc_note;
};
            private _g2 = _liveGroups select 1;
            [_grp, _g2, _targetPos, 90] call AIZEUS_fnc_coordAttack;
        };
        default {
            [format ["tactical_action: unknown action '%1'", _action]] call AIZEUS_fnc_note;
        };
    };
};

diag_log "AIZEUS: tactics module loaded";
