/*
    AI ZEUS  -  WORLD / TERRAIN INTELLIGENCE
    ========================================
    Everything in here is MAP AGNOSTIC. There is not a single hardcoded
    place name, coordinate or map assumption. It works on Altis, Livonia,
    Malden, Chernarus, Takistan, Sahrani, or any modded terrain, because
    it only ever asks the *engine* about the terrain it is currently on:

      configFile >> CfgLocationTypes  -> what kinds of places exist here
      nearestLocations                -> the actual named places (gazetteer)
      selectBestPlaces                -> terrain character sampling
                                         (forest/trees/meadow/hills/houses/sea)
      nearestTerrainObjects           -> vegetation, buildings, rocks
      nearRoads / roadsConnectedTo    -> the road network
      getTerrainHeightASL             -> relief and dominance
      terrainIntersectASL / lineIntersectsSurfaces -> line of sight
      isFlatEmpty / BIS_fnc_findSafePos            -> placement validity

    selectBestPlaces is the key: it reads the terrain's OWN ambient
    parameters, so "find me forest" means the same thing on every map
    without us shipping any per-map data.
*/

if (!isServer) exitWith {};

// =====================================================================
// 1. RANGE BANDS + BEARINGS  (the "near / close / far" vocabulary)
// =====================================================================
// Tune these once; every description in the whole system uses them,
// so the AI's sense of distance stays consistent across maps.
AIZEUS_bands = [
    [50,   "immediate"],     // contact range, inside the players' bubble
    [150,  "very close"],    // they will see/hear this happen
    [400,  "close"],         // one bound away
    [1000, "near"],          // a few minutes on foot
    [2500, "medium"],        // vehicle move
    [1e9,  "far"]            // other end of the AO
];

AIZEUS_fnc_rangeBand = {
    params ["_d"];
    private _r = "far";
    {
        if (_d <= (_x select 0)) exitWith { _r = _x select 1 };
    } forEach AIZEUS_bands;
    _r
};

AIZEUS_fnc_bearingName = {
    params ["_deg"];
    _deg = _deg % 360;
    if (_deg < 0) then { _deg = _deg + 360 };
    private _pts = ["N","NNE","NE","ENE","E","ESE","SE","SSE","S","SSW","SW","WSW","W","WNW","NW","NNW"];
    _pts select (floor ((_deg + 11.25) / 22.5) % 16)
};

// True 2D bearing from A to B, in degrees.
AIZEUS_fnc_bearingTo = {
    params ["_a", "_b"];
    private _d = [(_b select 0) - (_a select 0), (_b select 1) - (_a select 1)];
    private _deg = (_d select 0) atan2 (_d select 1);
    if (_deg < 0) then { _deg = _deg + 360 };
    _deg
};

// Is a bearing inside an arc? [-1 arc] means "any direction".
AIZEUS_fnc_inArc = {
    params ["_bearing", "_center", "_arc"];
    if (_center < 0) exitWith { true };
    private _diff = abs ((((_bearing - _center) + 180) % 360) - 180);
    _diff <= (_arc / 2)
};

// =====================================================================
// 2. WORLD INDEX  (built once at mission start, cached)
// =====================================================================
// A gazetteer of every named place on whatever map is loaded, plus the
// map's own metadata. This is what lets the AI say "the village of X"
// instead of "grid 038038" on a map it has never seen.

AIZEUS_fnc_buildWorldIndex = {
    if (!isNil "AIZEUS_world") exitWith { AIZEUS_world };

    private _center = getArray (configFile >> "CfgWorlds" >> worldName >> "centerPosition");
    if (count _center < 2) then { _center = [worldSize / 2, worldSize / 2, 0] };
    _center = [_center select 0, _center select 1, 0];

    // Every location TYPE this terrain declares - never hardcoded.
    private _allTypes = ("true" configClasses (configFile >> "CfgLocationTypes")) apply { configName _x };

    // Types that carry a human-usable name (settlements + landmarks).
    private _nameTypes = _allTypes select {
        private _t = toLower _x;
        (_t find "name" == 0) || {_t in ["hill","mount","airport","strategic","strongpointarea","viewpoint","namemarine","namecoast"]}
    };
    if (_nameTypes isEqualTo []) then { _nameTypes = _allTypes };

    private _radius = worldSize * 0.75;
    private _locs = nearestLocations [_center, _nameTypes, _radius];

    private _gazetteer = [];   // [name, type, [x,y], size]
    {
        private _txt = text _x;
        if (_txt isNotEqualTo "") then {
            private _p = locationPosition _x;
            private _s = size _x;
            _gazetteer pushBack [
                _txt,
                type _x,
                [round (_p select 0), round (_p select 1)],
                round (((_s select 0) max (_s select 1)))
            ];
        };
    } forEach _locs;

    AIZEUS_world = createHashMapFromArray [
        ["world",      worldName],
        ["worldName",  getText (configFile >> "CfgWorlds" >> worldName >> "description")],
        ["size",       worldSize],
        ["center",     _center],
        ["locationTypes", _allTypes],
        ["places",     _gazetteer]
    ];

    diag_log format ["AIZEUS: world index built for %1 (%2) - %3 named places, %4 location types",
        worldName, AIZEUS_world get "worldName", count _gazetteer, count _allTypes];

    AIZEUS_world
};

// Nearest named place to a position -> [name, type, distance, bearingName]
AIZEUS_fnc_nearestPlace = {
    params ["_pos"];
    call AIZEUS_fnc_buildWorldIndex;
    private _best = ["", "", -1, ""];
    private _bd = 1e9;
    {
        _x params ["_n", "_t", "_p"];
        private _d = _pos distance2D [_p select 0, _p select 1, 0];
        if (_d < _bd) then {
            _bd = _d;
            _best = [_n, _t, round _d, [[ _p select 0, _p select 1, 0], _pos] call AIZEUS_fnc_bearingTo];
        };
    } forEach (AIZEUS_world get "places");
    if ((_best select 2) < 0) exitWith { ["open country", "none", -1, ""] };
    // bearing above is FROM the place TO the pos, which is how you'd say it
    [_best select 0, _best select 1, _best select 2, [_best select 3] call AIZEUS_fnc_bearingName]
};

// Replaces the v1 townPos: nearest *settlement* (not a hill) to the players.
AIZEUS_fnc_townPos = {
    params [["_pos", []]];
    if (_pos isEqualTo []) then { _pos = call AIZEUS_fnc_playersCenter };
    call AIZEUS_fnc_buildWorldIndex;
    private _best = _pos;
    private _bd = 1e9;
    {
        _x params ["_n", "_t", "_p"];
        if ((toLower _t) find "name" == 0) then {
            private _d = _pos distance2D [_p select 0, _p select 1, 0];
            if (_d < _bd) then { _bd = _d; _best = [_p select 0, _p select 1, 0] };
        };
    } forEach (AIZEUS_world get "places");
    AIZEUS_lastTownPos = _best;
    _best
};

// =====================================================================
// 3. LINE OF SIGHT
// =====================================================================
// terrainIntersectASL is documented as CPU-heavy and it returns TRUE for
// anything below sea level, so we clamp and we only ever run a handful
// of these per decision cycle.

AIZEUS_fnc_eyeASL = {
    params ["_pos", ["_h", 1.65]];
    private _p = +_pos;
    if (count _p < 3) then { _p = [_p select 0, _p select 1, 0] };
    private _asl = AGLToASL [_p select 0, _p select 1, 0];
    [_asl select 0, _asl select 1, ((_asl select 2) max 0.5) + _h]
};

// Clear line of sight between two ground positions? Terrain first (cheap
// reject), then objects (buildings, walls, tree trunks).
AIZEUS_fnc_hasLOS = {
    params ["_a", "_b", ["_checkObjects", true]];
    private _e1 = [_a] call AIZEUS_fnc_eyeASL;
    private _e2 = [_b] call AIZEUS_fnc_eyeASL;
    if (terrainIntersectASL [_e1, _e2]) exitWith { false };
    if (!_checkObjects) exitWith { true };
    private _hits = lineIntersectsSurfaces [_e1, _e2, objNull, objNull, true, 1, "VIEW", "GEOM"];
    (count _hits) == 0
};

// How exposed is this position to the players right now?
// -> [playersWhoCanSeeIt, minDistanceToAnyPlayer]
AIZEUS_fnc_exposure = {
    params ["_pos"];
    private _pl = allPlayers select { alive _x && {!isNull _x} };
    if (_pl isEqualTo []) exitWith { [0, 99999] };
    private _seen = 0;
    private _min = 99999;
    {
        private _d = _x distance2D _pos;
        _min = _min min _d;
        // Beyond ~1200 m an unaided player is not meaningfully "seeing" a
        // spawn, so skip the expensive raycast.
        if (_d < 1200 && {[getPosATL _x, _pos] call AIZEUS_fnc_hasLOS}) then { _seen = _seen + 1 };
    } forEach _pl;
    [_seen, round _min]
};

// =====================================================================
// 4. TERRAIN CHARACTER SAMPLING
// =====================================================================
// selectBestPlaces with a tiny radius and sourcesCount 1 is the cheapest
// honest way to ask "what is the ground like exactly here", and it is
// identical in meaning on every terrain.

AIZEUS_fnc_sample = {
    params ["_pos", "_expr", ["_radius", 30]];
    private _r = selectBestPlaces [_pos, _radius, _expr, _radius, 1];
    if (_r isEqualTo []) exitWith { 0 };
    (_r select 0) select 1
};

// Terrain character of a point, as words. Costs 3 samples.
AIZEUS_fnc_groundType = {
    params ["_pos"];
    if (surfaceIsWater _pos) exitWith { "water" };
    private _forest = [_pos, "forest + trees", 40] call AIZEUS_fnc_sample;
    private _houses = [_pos, "houses", 40] call AIZEUS_fnc_sample;
    private _hills  = [_pos, "hills",  40] call AIZEUS_fnc_sample;
    if (_houses > 0.35) exitWith { "built-up" };
    if (_forest > 0.55) exitWith { "forest" };
    if (_forest > 0.2)  exitWith { "scattered trees" };
    if (_hills  > 0.5)  exitWith { "hillside" };
    "open"
};

// Local relief: how much the ground moves within _r metres.
// -> [reliefMetres, dominanceMetres, slopeDegrees]
// dominance > 0 means this spot looks DOWN on its surroundings.
AIZEUS_fnc_relief = {
    params ["_pos", ["_r", 150]];
    private _h = getTerrainHeightASL _pos;
    private _min = _h; private _max = _h; private _sum = 0; private _n = 0;
    for "_i" from 0 to 7 do {
        private _s = _pos getPos [_r, _i * 45];
        private _sh = getTerrainHeightASL _s;
        _min = _min min _sh; _max = _max max _sh;
        _sum = _sum + _sh; _n = _n + 1;
    };
    private _avg = _sum / _n;
    private _slope = atan ((_max - _min) / (_r * 2));
    [round (_max - _min), round (_h - _avg), round _slope]
};

// =====================================================================
// 5. describePos - the single most important function in the file
// =====================================================================
// Turns a raw [x,y] into everything a Zeus operator would take in at a
// glance. Returned as a HashMap so aizeus_init's JSON encoder can ship
// it straight to the model.

AIZEUS_fnc_describePos = {
    params ["_pos", ["_anchor", []]];
    if (count _pos < 3) then { _pos = [_pos select 0, _pos select 1, 0] };
    if (_anchor isEqualTo []) then { _anchor = call AIZEUS_fnc_playersCenter };

    ([_pos] call AIZEUS_fnc_nearestPlace) params ["_plName", "_plType", "_plDist", "_plBrg"];
    ([_pos] call AIZEUS_fnc_relief) params ["_relief", "_dominance", "_slope"];
    ([_pos] call AIZEUS_fnc_exposure) params ["_seenBy", "_playerDist"];

    private _veg    = count (nearestTerrainObjects [_pos, ["TREE","SMALL TREE","BUSH"], 60, false]);
    private _bldgs  = nearestTerrainObjects [_pos, ["HOUSE","BUILDING","CHURCH","HOSPITAL","FORTRESS"], 100, false];
    private _enter  = 0;
    { _enter = _enter + count (_x buildingPos -1) } forEach _bldgs;

    private _roads  = _pos nearRoads 150;
    private _roadD  = -1;
    if (count _roads > 0) then { _roadD = round (_pos distance2D (getPos (_roads select 0))) };

    private _cover = "open";
    if (_veg > 60) then { _cover = "dense" } else {
        if (_veg > 20) then { _cover = "moderate" } else {
            if (_veg > 5) then { _cover = "light" };
        };
    };

    private _bearing = [_anchor, _pos] call AIZEUS_fnc_bearingTo;
    private _dist    = round (_anchor distance2D _pos);

    createHashMapFromArray [
        ["pos",         [round (_pos select 0), round (_pos select 1)]],
        ["grid",        mapGridPosition _pos],
        ["place",       _plName],
        ["placeType",   _plType],
        ["placeDist",   _plDist],
        ["placeBearing",_plBrg],                                  // "620m NW of Kavala"
        ["fromPlayers", _dist],
        ["bearing",     [_bearing] call AIZEUS_fnc_bearingName],
        ["band",        [_dist] call AIZEUS_fnc_rangeBand],       // immediate/close/near/far
        ["ground",      [_pos] call AIZEUS_fnc_groundType],
        ["cover",       _cover],
        ["vegetation",  _veg],
        ["buildings",   count _bldgs],
        ["buildingSlots", _enter],
        ["roadDist",    _roadD],
        ["onRoad",      isOnRoad _pos],
        ["water",       surfaceIsWater _pos],
        ["elevation",   round (getTerrainHeightASL _pos)],
        ["relief",      _relief],
        ["dominance",   _dominance],                              // +ve = high ground
        ["slope",       _slope],
        ["seenByPlayers", _seenBy],
        ["nearestPlayer", _playerDist]
    ]
};

// =====================================================================
// 6. SECTOR SCAN - the AI's "radar"
// =====================================================================
// 8 compass sectors x 3 range bands. Cheap, and it gives the model a
// mental picture of the whole AO on any map without dumping the map.

AIZEUS_fnc_scanSectors = {
    params [["_anchor", []], ["_ranges", [250, 700, 1500]]];
    if (_anchor isEqualTo []) then { _anchor = call AIZEUS_fnc_playersCenter };
    private _out = [];
    for "_s" from 0 to 7 do {
        private _brg = _s * 45;
        private _cells = [];
        {
            private _p = _anchor getPos [_x, _brg];
            ([_p] call AIZEUS_fnc_nearestPlace) params ["_pn", "", "_pd"];
            _cells pushBack (createHashMapFromArray [
                ["range",  _x],
                ["band",   [_x] call AIZEUS_fnc_rangeBand],
                ["ground", [_p] call AIZEUS_fnc_groundType],
                ["elev",   round (getTerrainHeightASL _p)],
                ["place",  if (_pd < 400) then {_pn} else {""}],
                ["pos",    [round (_p select 0), round (_p select 1)]]
            ]);
        } forEach _ranges;
        _out pushBack (createHashMapFromArray [
            ["bearing", [_brg] call AIZEUS_fnc_bearingName],
            ["cells",   _cells]
        ]);
    };
    _out
};

// =====================================================================
// 7. PLAYER MOVEMENT TRACKING
// =====================================================================
// Where are they going? An ambush is only an ambush if it is ahead of them.
AIZEUS_history = [];

AIZEUS_fnc_trackPlayers = {
    private _c = call AIZEUS_fnc_playersCenter;
    if (_c isEqualTo [0,0,0]) exitWith {};
    AIZEUS_history pushBack [time, _c];
    if (count AIZEUS_history > 40) then { AIZEUS_history deleteAt 0 };
};

// -> [headingDeg, headingName, speedKmh, distanceMovedLast2min]
AIZEUS_fnc_playerVector = {
    if (count AIZEUS_history < 2) exitWith { [-1, "static", 0, 0] };
    private _new = AIZEUS_history select (count AIZEUS_history - 1);
    // look back ~120 s
    private _old = AIZEUS_history select 0;
    {
        if (((_new select 0) - (_x select 0)) <= 120) exitWith { _old = _x };
    } forEach AIZEUS_history;
    private _dt = (_new select 0) - (_old select 0);
    if (_dt <= 0) exitWith { [-1, "static", 0, 0] };
    private _d = (_old select 1) distance2D (_new select 1);
    if (_d < 40) exitWith { [-1, "holding position", round ((_d / _dt) * 3.6), round _d] };
    private _brg = [_old select 1, _new select 1] call AIZEUS_fnc_bearingTo;
    [round _brg, [_brg] call AIZEUS_fnc_bearingName, round ((_d / _dt) * 3.6), round _d]
};

// =====================================================================
// 8. findSpots - purpose-driven, terrain-scored placement
// =====================================================================
// This is what replaces "BIS_fnc_relPos 400m at bearing 180" guessing.
// The AI asks for a PURPOSE and a range band; the engine finds ground
// that actually supports it, on whatever map is loaded.

// Purpose -> selectBestPlaces expression. Map agnostic by construction.
AIZEUS_fnc_purposeExpr = {
    params [["_purpose", "generic"]];
    switch (toLower _purpose) do {
        // concealed, close to nothing, good for jumping someone
        case "ambush":      { "(2 * forest) + (1.5 * trees) - meadow - houses - (10 * sea)" };
        // dominating ground with a view
        case "overwatch":   { "(3 * hills) - forest - trees - houses - (10 * sea)" };
        case "sniper":      { "(3 * hills) + trees - houses - (10 * sea)" };
        // urban fighting / garrison
        case "garrison":    { "(3 * houses) - forest - (10 * sea)" };
        case "urban":       { "(3 * houses) - (10 * sea)" };
        // flat and clear: helicopter LZ, vehicle drop, artillery position
        case "lz":          { "(1 - forest) * (1 - hills) * (1 - trees) * (1 + meadow) * (1 - houses) - (10 * sea)" };
        case "flat":        { "(1 - forest) * (1 - hills) * (1 - trees) * (1 + meadow) - (10 * sea)" };
        case "vehicle":     { "(1 - forest) * (1 - hills) + (0.5 * houses) - (10 * sea)" };
        // somewhere to pull back to
        case "retreat":     { "forest + trees + hills - houses - (10 * sea)" };
        case "hide":        { "(2 * forest) + trees - meadow - (10 * sea)" };
        case "beach":       { "coast - forest - houses" };
        default             { "(1 - sea) * (1 + meadow + trees)" };
    };
};

/*
    [_anchor, _purpose, _minDist, _maxDist, _bearing, _arc, _count, _opts] call AIZEUS_fnc_findSpots

      _anchor   position to measure from (default: players' centre)
      _purpose  ambush|overwatch|sniper|garrison|urban|lz|flat|vehicle|retreat|hide|beach
      _minDist  metres, hard floor (also never below AIZEUS_minSpawnDist from a player)
      _maxDist  metres
      _bearing  compass degrees to search toward, or -1 for all round
      _arc      width of that search wedge in degrees (default 90)
      _count    how many spots to return
      _opts     hashmap-ish array of extra flags:
                  ["concealed", true]   reject anything a player can see
                  ["nearRoad",  true]   require a road within 80 m
                  ["flat",      true]   require isFlatEmpty to pass

    Returns an array of describePos hashmaps, best first, each with an
    extra "score" and "purpose" key.
*/
AIZEUS_fnc_findSpots = {
    params [
        ["_anchor", []], ["_purpose", "generic"], ["_minDist", 300], ["_maxDist", 900],
        ["_bearing", -1], ["_arc", 90], ["_count", 3], ["_opts", []]
    ];
    if (_anchor isEqualTo []) then { _anchor = call AIZEUS_fnc_playersCenter };
    if (_anchor isEqualTo [0,0,0]) exitWith { [] };

    private _o = createHashMapFromArray _opts;
    private _needConcealed = _o getOrDefault ["concealed", false];
    private _needRoad      = _o getOrDefault ["nearRoad",  false];
    private _needFlat      = _o getOrDefault ["flat",      false];

    _minDist = _minDist max AIZEUS_minSpawnDist;
    if (_maxDist <= _minDist) then { _maxDist = _minDist + 400 };

    // Centre the sampling window on the wedge we actually care about, so
    // selectBestPlaces spends its samples where they matter.
    private _mid = (_minDist + _maxDist) / 2;
    private _searchCenter = _anchor;
    private _searchRadius = _maxDist;
    if (_bearing >= 0) then {
        _searchCenter = _anchor getPos [_mid, _bearing];
        _searchRadius = ((_maxDist - _minDist) / 2) max ((_mid * (_arc / 114.6)) max 200);
    };

    // Keep the sample count roughly constant (~900) regardless of radius.
    // n = (2 * radius / precision)^2, so precision = radius / 15.
    private _precision = 20 max (_searchRadius / 15);

    private _expr = [_purpose] call AIZEUS_fnc_purposeExpr;
    private _raw = selectBestPlaces [_searchCenter, _searchRadius, _expr, _precision, 40];

    private _cands = [];
    {
        _x params ["_p2", "_val"];
        private _p = [_p2 select 0, _p2 select 1, 0];
        private _d = _anchor distance2D _p;
        private _brg = [_anchor, _p] call AIZEUS_fnc_bearingTo;

        private _ok = true;
        if (_d < _minDist || _d > _maxDist) then { _ok = false };
        if (_ok && {!([_brg, _bearing, _arc] call AIZEUS_fnc_inArc)}) then { _ok = false };
        if (_ok && {surfaceIsWater _p}) then { _ok = false };
        if (_ok && _needFlat && {(_p isFlatEmpty [8, 0, 0.4, 12, 0, false, objNull]) isEqualTo []}) then { _ok = false };
        if (_ok && _needRoad && {count (_p nearRoads 80) == 0}) then { _ok = false };

        if (_ok) then { _cands pushBack [_p, _val] };
    } forEach _raw;

    // If the terrain simply does not offer what was asked for, fall back to
    // a plain safe position so the AI still gets *something* usable.
    if (_cands isEqualTo []) then {
        private _fb = [_anchor, _minDist, _maxDist, 10, 0, 0.45, 0] call BIS_fnc_findSafePos;
        if (count _fb >= 2) then { _cands pushBack [[_fb select 0, _fb select 1, 0], 0] };
    };

    // Score. Raycasts are expensive, so only score the top handful.
    private _scored = [];
    private _keys   = [];
    private _limit = (count _cands) min 12;
    for "_i" from 0 to (_limit - 1) do {
        (_cands select _i) params ["_p", "_val"];
        private _desc = [_p, _anchor] call AIZEUS_fnc_describePos;
        private _seen = _desc get "seenByPlayers";
        private _score = _val;

        if (_needConcealed && _seen > 0) then { _score = _score - 100 };
        if (_seen > 0) then { _score = _score - (_seen * 2) };

        switch (toLower _purpose) do {
            case "overwatch";
            case "sniper":   { _score = _score + ((_desc get "dominance") / 10); if (_seen > 0) then { _score = _score + 3 } };
            case "ambush";
            case "hide";
            case "retreat":  { _score = _score + ((_desc get "vegetation") / 30) };
            case "garrison";
            case "urban":    { _score = _score + ((_desc get "buildingSlots") / 8) };
            case "lz";
            case "flat":     { _score = _score - ((_desc get "relief") / 10) };
            case "vehicle":  { if ((_desc get "roadDist") >= 0) then { _score = _score + 3 } };
            default {};
        };

        _desc set ["score",   round (_score * 100) / 100];
        _desc set ["purpose", _purpose];
        _scored pushBack _desc;
        _keys pushBack [_score, _i];
    };

    // Sort numbers only - never sort an array containing HashMaps.
    _keys sort false;                                   // descending by score
    private _out = [];
    { _out pushBack (_scored select (_x select 1)) } forEach (_keys select [0, _count]);
    _out
};

// One spot, or [] - convenience wrapper for action code.
AIZEUS_fnc_findSpot = {
    private _r = _this call AIZEUS_fnc_findSpots;
    if (_r isEqualTo []) exitWith { [] };
    private _d = _r select 0;
    private _p = _d get "pos";
    [_p select 0, _p select 1, 0]
};

// =====================================================================
// 9. SAFE POSITION  (overrides the v1 version)
// =====================================================================
// Same signature as before so all your legacy functions keep working,
// but now it refuses water, steep ground and anything in a player's view.
AIZEUS_fnc_safePos = {
    params ["_pos", ["_forceHidden", true]];
    if (count _pos < 3) then { _pos = [_pos select 0, _pos select 1, 0] };

    private _blacklist = [];
    { _blacklist pushBack [getPosATL _x, AIZEUS_minSpawnDist] } forEach (allPlayers select {alive _x});

    private _p = _pos;
    private _good = false;
    for "_try" from 0 to 5 do {
        if (!_good) then {
            private _c = [_pos, 0, 220, 8, 0, 0.5, 0, _blacklist] call BIS_fnc_findSafePos;
            if (count _c >= 2) then {
                private _cand = [_c select 0, _c select 1, 0];
                ([_cand] call AIZEUS_fnc_exposure) params ["_seen", "_dist"];
                if (_dist >= AIZEUS_minSpawnDist && {!_forceHidden || _seen == 0}) then {
                    _p = _cand; _good = true;
                };
            };
        };
    };

    // Last resort: push it away from the nearest player, behind them.
    if (!_good) then {
        private _pl = allPlayers select {alive _x};
        if (count _pl > 0) then {
            private _near = _pl select 0;
            { if (_x distance2D _p < _near distance2D _p) then { _near = _x } } forEach _pl;
            _p = _near getPos [AIZEUS_minSpawnDist + 150, (getDir _near) + 180];
        };
    };
    _p
};

// =====================================================================
// 10. REPORTS  (override the v1 flat-string versions)
// =====================================================================

AIZEUS_fnc_terrainReport = {
    private _pl = allPlayers select {alive _x};
    if (_pl isEqualTo []) exitWith { createHashMap };
    private _c = call AIZEUS_fnc_playersCenter;
    call AIZEUS_fnc_trackPlayers;
    ([] call AIZEUS_fnc_playerVector) params ["_hdg", "_hdgName", "_kmh", "_moved"];

    private _here = [_c, _c] call AIZEUS_fnc_describePos;

    createHashMapFromArray [
        ["world",     worldName],
        ["at",        _here],
        ["heading",   _hdgName],
        ["headingDeg",_hdg],
        ["speedKmh",  _kmh],
        ["movedLast2min", _moved],
        ["sectors",   [_c] call AIZEUS_fnc_scanSectors]
    ]
};

AIZEUS_fnc_assetReport = {
    private _pl = allPlayers select {alive _x};
    if (_pl isEqualTo []) exitWith { createHashMap };
    private _c = call AIZEUS_fnc_playersCenter;

    private _vics = (_c nearEntities [["Car","Truck","Tank","Helicopter","Plane","Ship","Wheeled_APC_F"], 300]) select {alive _x};
    private _vlist = [];
    {
        private _cat = "car";
        if (_x isKindOf "Truck")      then { _cat = "truck" };
        if (_x isKindOf "Helicopter") then { _cat = "heli" };
        if (_x isKindOf "Plane")      then { _cat = "plane" };
        if (_x isKindOf "Ship")       then { _cat = "boat" };
        if ((_x isKindOf "Tank") || {_x isKindOf "Wheeled_APC_F"}) then { _cat = "armor" };
        _vlist pushBack (createHashMapFromArray [
            ["type",  _cat],
            ["class", typeOf _x],
            ["dist",  round (_c distance _x)],
            ["empty", count crew _x == 0],
            ["side",  str (side _x)]
        ]);
    } forEach _vics;

    private _launchers = 0;
    { if (secondaryWeapon _x != "") then { _launchers = _launchers + 1 } } forEach _pl;

    createHashMapFromArray [
        ["vehicles",        _vlist],
        ["playerLaunchers", _launchers],
        ["staticWeapons",   count ((_c nearEntities [["StaticWeapon"], 300]) select {alive _x})],
        ["civilians",       count ((_c nearEntities [["Man"], 300]) select {alive _x && {side _x == civilian}})]
    ]
};

diag_log "AIZEUS: world module loaded";
