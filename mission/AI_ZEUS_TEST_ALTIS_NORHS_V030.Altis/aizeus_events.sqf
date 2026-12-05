/*
    AI ZEUS  -  FAST EVENT DETECTION
    ==================================
    Runs every 3 seconds on a dedicated loop, separate from the 15s
    state export. Detects tactically significant changes and fires them
    as AIZEUS_EVENT log lines so the Tactical Agent can respond in 5-10s
    rather than waiting up to 60s for the next Director cycle.

    Events exported (all go to AIZEUS_eventQueue + diag_log):
      PLAYER_DOWN     - a player was just killed
      PLAYER_HIT      - a player crossed 50% damage for the first time
      VEHICLE_LOST    - a player vehicle was just destroyed
      CONTACT_CLOSE   - enemy within 80m of any player
      PLAYERS_PINNED  - in combat + stationary for 90s
      BREAKTHROUGH    - advancing fast with no close contact
      AREA_CLEAR      - no enemy alive on map

    Back-pressure: events of the same type have a minimum re-fire
    interval so the Tactical Agent is not spammed on a busy firefight.
*/

if (!isServer) exitWith {};

AIZEUS_lastAlive      = [];
AIZEUS_lastDamage     = createHashMap;
AIZEUS_lastVehicles   = [];
AIZEUS_eventQueue     = [];
AIZEUS_eventCooldown  = createHashMap;   // type -> last fire time

AIZEUS_eventCooldowns = createHashMapFromArray [
    ["CONTACT_CLOSE",  25],
    ["PLAYERS_PINNED", 120],
    ["BREAKTHROUGH",   90],
    ["AREA_CLEAR",     120],
    ["VEHICLE_LOST",   20],
    ["PLAYER_HIT",     5],
    ["PLAYER_DOWN",    0]
];

// ── Snapshot current alive/damage state ──────────────────────────────
AIZEUS_fnc_snapshotPlayers = {
    AIZEUS_lastAlive = allPlayers select {alive _x};
    { AIZEUS_lastDamage set [netId _x, damage _x] } forEach allPlayers;
    AIZEUS_lastVehicles = (vehicles select {
        alive _x &&
        {!(_x isKindOf "CAManBase")} &&
        {!(_x isKindOf "StaticWeapon")} &&
        {count (crew _x select {isPlayer _x}) > 0}
    }) apply { typeOf _x };
};
call AIZEUS_fnc_snapshotPlayers;

// ── Throttled push ────────────────────────────────────────────────────
AIZEUS_fnc_pushEvent = {
    params ["_type", "_detail", ["_severity", "info"]];
    private _cool = AIZEUS_eventCooldowns getOrDefault [_type, 30];
    private _last = AIZEUS_eventCooldown getOrDefault [_type, -999];
    if ((time - _last) < _cool) exitWith {};

    AIZEUS_eventCooldown set [_type, time];
    private _ev = createHashMapFromArray [
        ["t",        round time],
        ["type",     _type],
        ["detail",   _detail],
        ["severity", _severity]
    ];
    AIZEUS_eventQueue pushBack _ev;
    if (count AIZEUS_eventQueue > 30) then { AIZEUS_eventQueue deleteAt 0 };
    diag_log format ["AIZEUS_EVENT %1", [_ev] call AIZEUS_fnc_json];
};

// ── Main tick ─────────────────────────────────────────────────────────
AIZEUS_fnc_eventTick = {
    private _pl  = allPlayers;
    private _c   = if (count _pl > 0) then { call AIZEUS_fnc_playersCenter } else { [0,0,0] };
    if (_c isEqualTo [0,0,0]) exitWith {};

    private _ps  = call AIZEUS_fnc_playerSide;
    private _alive = _pl select {alive _x};

    // 1 ── PLAYER DOWN
    {
        if (!alive _x && { (AIZEUS_lastAlive find _x) >= 0 }) then {
            ["PLAYER_DOWN",
             format ["%1 was killed", name _x],
             "critical"] call AIZEUS_fnc_pushEvent;
        };
    } forEach _pl;

    // 2 ── PLAYER NEWLY HIT BADLY (crossed 50%)
    {
        private _id  = netId _x;
        private _dmg = damage _x;
        private _prev = AIZEUS_lastDamage getOrDefault [_id, 0];
        if (alive _x && _dmg > 0.5 && _prev <= 0.5) then {
            ["PLAYER_HIT",
             format ["%1 badly wounded (damage %2%)", name _x, round (_dmg * 100)],
             "warning"] call AIZEUS_fnc_pushEvent;
        };
        AIZEUS_lastDamage set [_id, _dmg];
    } forEach _pl;

    AIZEUS_lastAlive = _alive;

    // 3 ── VEHICLE LOST
    private _nowVeh = (vehicles select {
        alive _x &&
        {!(_x isKindOf "CAManBase")} &&
        {!(_x isKindOf "StaticWeapon")} &&
        {count (crew _x select {isPlayer _x}) > 0}
    }) apply { typeOf _x };
    if (count _nowVeh < count AIZEUS_lastVehicles) then {
        ["VEHICLE_LOST",
         format ["Player vehicle destroyed (%1 remaining)", count _nowVeh],
         "warning"] call AIZEUS_fnc_pushEvent;
    };
    AIZEUS_lastVehicles = _nowVeh;

    // 4 ── CONTACT CLOSE
    private _hostiles = allUnits select {
        alive _x && {!isPlayer _x} && {(side _x) getFriend _ps < 0.6}
    };
    private _veryClose = _hostiles select { _c distance2D _x < 80 };
    if (count _veryClose > 0) then {
        ["CONTACT_CLOSE",
         format ["%1 enemies within 80m of player group", count _veryClose],
         "critical"] call AIZEUS_fnc_pushEvent;
    };

    // 5 ── PLAYERS PINNED (stationary under fire for 90s)
    if (count AIZEUS_history >= 6 && count _veryClose > 0) then {
        private _h0 = AIZEUS_history select 0;
        private _hn = AIZEUS_history select (count AIZEUS_history - 1);
        private _dt = (_hn select 0) - (_h0 select 0);
        private _moved = (_h0 select 1) distance2D (_hn select 1);
        private _inCombat = count (_alive select {behaviour _x == "COMBAT"});
        if (_dt > 90 && _moved < 60 && _inCombat > 0) then {
            ["PLAYERS_PINNED",
             format ["Stationary %1s under fire, %2 players in COMBAT", round _dt, _inCombat],
             "warning"] call AIZEUS_fnc_pushEvent;
        };
    };

    // 6 ── BREAKTHROUGH (fast advance, no close enemy)
    private _closeHostiles = _hostiles select { _c distance2D _x < 300 };
    if (count AIZEUS_history >= 4 && count _closeHostiles == 0 && count _alive > 0) then {
        private _h0 = AIZEUS_history select (count AIZEUS_history - 4);
        private _hn = AIZEUS_history select (count AIZEUS_history - 1);
        private _dt = (_hn select 0) - (_h0 select 0);
        if (_dt > 0) then {
            private _spd = ((_h0 select 1) distance2D (_hn select 1)) / _dt;
            if (_spd > 2.5) then {      // > 9 km/h
                ["BREAKTHROUGH",
                 format ["Advancing at %1 km/h with no nearby contact",
                         round (_spd * 3.6)],
                 "info"] call AIZEUS_fnc_pushEvent;
            };
        };
    };

    // 7 ── AREA CLEAR
    if (count _hostiles == 0 && count AIZEUS_groups > 0) then {
        private _place = ([(call AIZEUS_fnc_playersCenter)] call AIZEUS_fnc_nearestPlace) select 0;
        ["AREA_CLEAR",
         format ["No hostiles alive. Players near %1", _place],
         "info"] call AIZEUS_fnc_pushEvent;
    };
};

// ── Loop ──────────────────────────────────────────────────────────────
[] spawn {
    sleep 10;
    while {true} do {
        call AIZEUS_fnc_eventTick;
        sleep 3;
    };
};

diag_log "AIZEUS: events module loaded";
