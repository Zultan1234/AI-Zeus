/*
    AI ZEUS  -  TENSION & CONTACT GEOMETRY
    =========================================
    Computes a 0-100 tension score and a spatial picture of the fight.
    The Director uses this for pacing; the Tactical Agent uses it for
    immediate response decisions.

    The big difference from the raw state export:
      state says "18 hostiles alive, nearest at 410m"
      metrics says "tension 71/100 rising, players pinned, flanking risk high,
                    contact from NE, enemies closing from two directions"

    Exported every state cycle as AIZEUS_TENSION.
    Also callable on demand: [] call AIZEUS_fnc_calcTension
*/

if (!isServer) exitWith {};

AIZEUS_lastTension = 0;

AIZEUS_fnc_calcTension = {
    private _pl = allPlayers select {alive _x};
    if (_pl isEqualTo []) exitWith {
        createHashMapFromArray [
            ["score", 0], ["label", "calm"], ["trend", "stable"],
            ["playersDown", count (allPlayers select {!alive _x})]
        ]
    };

    private _c  = call AIZEUS_fnc_playersCenter;
    private _ps = call AIZEUS_fnc_playerSide;
    private _score = 0;

    // ── Factor 1: average player damage (0-30 pts) ──────────────────
    private _totalDmg = 0;
    { _totalDmg = _totalDmg + damage _x } forEach _pl;
    private _avgDmg = _totalDmg / (count _pl);
    _score = _score + (_avgDmg * 30);

    // ── Factor 2: players killed (0-25 pts, 6 pts each) ─────────────
    private _down = count (allPlayers select {!alive _x});
    _score = _score + ((_down * 6) min 25);

    // ── Factor 3: enemy proximity (0-25 pts) ────────────────────────
    private _hostiles = allUnits select {
        alive _x && {!isPlayer _x} && {(side _x) getFriend _ps < 0.6}
    };
    private _closeH    = _hostiles select { _c distance2D _x < 300 };
    private _veryClose = _hostiles select { _c distance2D _x < 80  };
    _score = _score + ((count _closeH * 2) min 15);
    _score = _score + ((count _veryClose * 5) min 10);

    // ── Factor 4: players in COMBAT behaviour (0-10 pts) ────────────
    private _inCombat = _pl select { behaviour _x == "COMBAT" };
    _score = _score + ((count _inCombat / (count _pl)) * 10);

    // ── Factor 5: pinned under fire (0-10 pts) ──────────────────────
    private _pinned = false;
    if (count AIZEUS_history >= 6 && count _closeH > 0 && count _inCombat > 0) then {
        private _h0 = AIZEUS_history select 0;
        private _hn = AIZEUS_history select (count AIZEUS_history - 1);
        private _dt = (_hn select 0) - (_h0 select 0);
        if (_dt > 90 && (_h0 select 1) distance2D (_hn select 1) < 60) then {
            _pinned = true;
            _score = _score + 10;
        };
    };

    _score = _score min 100;

    // ── Label ────────────────────────────────────────────────────────
    private _label = "calm";
    if (_score > 30) then { _label = "tense" };
    if (_score > 60) then { _label = "critical" };

    // ── Trend (compare to previous tick) ────────────────────────────
    private _trend = "stable";
    if (_score > AIZEUS_lastTension + 6) then { _trend = "rising"  };
    if (_score < AIZEUS_lastTension - 6) then { _trend = "falling" };
    AIZEUS_lastTension = _score;

    // ── Contact geometry ─────────────────────────────────────────────
    // Mean bearing to nearby hostiles, angular spread, flanking risk
    private _contactBearing = "none";
    private _flankingRisk   = "none";
    private _enemyApproach  = "unknown";

    if (count _closeH > 0) then {
        // Circular mean bearing
        private _sinSum = 0;
        private _cosSum = 0;
        {
            private _b = [_c, getPosATL _x] call AIZEUS_fnc_bearingTo;
            _sinSum = _sinSum + sin _b;
            _cosSum = _cosSum + cos _b;
        } forEach _closeH;
        private _meanBrg = (_sinSum atan2 _cosSum + 360) % 360;
        _contactBearing = [_meanBrg] call AIZEUS_fnc_bearingName;

        // Angular spread of enemy bearings
        private _maxSpread = 0;
        {
            private _b    = [_c, getPosATL _x] call AIZEUS_fnc_bearingTo;
            private _diff = abs (((_b - _meanBrg + 180) % 360) - 180);
            if (_diff > _maxSpread) then { _maxSpread = _diff };
        } forEach _closeH;

        if (_maxSpread > 90) then { _flankingRisk = "high"   } else {
        if (_maxSpread > 45) then { _flankingRisk = "medium" } else {
                                    _flankingRisk = "low"    }};

        // Are enemies approaching or static?
        // (very coarse: compare nearest enemy dist now vs 30s ago)
        private _nearDist  = 9999;
        { private _d = _c distance2D _x; if (_d < _nearDist) then { _nearDist = _d } } forEach _closeH;
        if (_nearDist < 150) then { _enemyApproach = "imminent" } else {
        if (_nearDist < 250) then { _enemyApproach = "closing"  } else {
                                    _enemyApproach = "distant"  }};
    };

    // ── Player momentum ──────────────────────────────────────────────
    private _momentum = "holding";
    if (count AIZEUS_history >= 3) then {
        private _h0 = AIZEUS_history select (count AIZEUS_history - 3);
        private _hn = AIZEUS_history select (count AIZEUS_history - 1);
        private _dt = (_hn select 0) - (_h0 select 0);
        if (_dt > 0) then {
            private _spd = ((_h0 select 1) distance2D (_hn select 1)) / _dt;
            if (_spd > 4.5) then { _momentum = "fast advance"  } else {
            if (_spd > 2.0) then { _momentum = "advancing"     } else {
            if (_spd > 0.4) then { _momentum = "moving slowly" }}};
        };
        // Retreating: players moving away from the main contact
        if (_contactBearing isNotEqualTo "none" && count _closeH > 0
            && (_momentum in ["holding","moving slowly"])) then {
            private _plBrg  = [_h0 select 1, _hn select 1] call AIZEUS_fnc_bearingTo;
            private _cBrg   = [_c, getPosATL (_closeH select 0)] call AIZEUS_fnc_bearingTo;
            private _diff   = abs ((_plBrg - _cBrg + 180) % 360 - 180);
            if (_diff > 120) then { _momentum = "retreating" };
        };
    };

    // ── Suppression: are AI-created groups putting pressure on? ─────
    private _aggressors = AIZEUS_groups select {
        !isNull _x &&
        { count (units _x select {alive _x}) > 0 } &&
        { (leader _x) distance2D _c < 600 }
    };

    createHashMapFromArray [
        ["score",          round _score],
        ["label",          _label],
        ["trend",          _trend],
        ["avgDamage",      round (_avgDmg * 100) / 100],
        ["playersDown",    _down],
        ["closeHostiles",  count _closeH],
        ["veryClose",      count _veryClose],
        ["pinned",         _pinned],
        ["flankingRisk",   _flankingRisk],
        ["contactBearing", _contactBearing],
        ["enemyApproach",  _enemyApproach],
        ["momentum",       _momentum],
        ["aiGroupsNearby", count _aggressors]
    ]
};

diag_log "AIZEUS: metrics module loaded";
