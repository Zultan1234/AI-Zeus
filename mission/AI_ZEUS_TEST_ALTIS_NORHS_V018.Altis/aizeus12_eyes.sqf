/*
    AI ZEUS V012 - mission additions (server), part 2 of 3: THE EYES.
      Combat journal   : every kill with weapon, range, headshot, whether the victim saw it coming, the killer's
                         stance / building / vehicle; players hit (from where); players' shooting (aggregated).
                         -> "killed" (richer than V8's), "player_hit", "shots" events. Ring buffer for sitreps.
      AIZ12_fnc_sitrep : what ONE player's situation really is: where (place, building, vehicle seat), what he looks
                         at, who can see him and whom he can see, health / ammo, what he is doing, vehicles around
                         him (EMPTY ones are "parked", never enemies), his last combat lines.
      AIZ12_fnc_scanArea : a survey of an area for the agent's map catalog: helipads, airfields, checkpoint-ready
                         road segments, hilltops, open landing ground, buildings by kind, tables (for intel).
      AIZ12_fnc_placeFor : the RIGHT spot for a thing: aa | sniper | overwatch | checkpoint | roadblock | lz | mortar |
                         intel | camp | ambush | hostage - with an HQ exclusion zone and a one-line report the
                         agent can judge ("AA on a ridge 2.1 km from HQ, sees the route, hidden from players").
*/
if (!isServer) exitWith {};
if (!isNil "AIZ12_eyesLoaded") exitWith {};
AIZ12_eyesLoaded = true;
AIZ12_journalOn = true;
AIZ12_journal = [];

AIZ12_fnc_jpush = {
    params ["_line"];
    AIZ12_journal pushBack [round time, _line];
    if (count AIZ12_journal > 80) then { AIZ12_journal deleteRange [0, (count AIZ12_journal) - 80] };
};

AIZ12_fnc_compass = {
    params ["_deg"];
    ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"] select (floor ((((_deg % 360) + 360) % 360 + 22.5) / 45) % 8)
};

AIZ12_fnc_weaponName = {
    params ["_w"];
    if (_w isEqualTo "") exitWith { "" };
    private _n = getText (configFile >> "CfgWeapons" >> _w >> "displayName");
    if (_n isEqualTo "") then { _w } else { _n }
};

AIZ12_fnc_indoors = {
    params ["_u"];
    private _e = eyePos _u;
    private _hit = lineIntersectsSurfaces [_e, _e vectorAdd [0, 0, 12], _u, objNull, true, 1, "GEOM", "NONE"];
    (_hit isNotEqualTo []) && {!isNull ((_hit select 0) select 2)} && {((_hit select 0) select 2) isKindOf "Building"}
};

// --- hits: every unit gets one "Dammaged" handler (loop below); the last hit is remembered for the kill line
AIZ12_fnc_watchUnit = {
    params ["_u"];
    if (_u getVariable ["AIZ12_watched", false]) exitWith {};
    _u setVariable ["AIZ12_watched", true];
    _u addEventHandler ["Dammaged", {
        params ["_u", "_sel", "_dmg", "_idx", "_hp", "_shooter", "_proj"];
        if (_dmg < 0.05 && {!(alive _u)}) exitWith {};
        _u setVariable ["AIZ12_lastHit", [time, toLower _hp, toLower _sel, _shooter, _proj]];
        if (isPlayer _u && {!isNull _shooter} && {_shooter != _u} && {time - (_u getVariable ["AIZ12_hitT", -100]) > 10}) then {
            _u setVariable ["AIZ12_hitT", time];
            private _line = format ["%1 was hit (%2) by fire from the %3, %4 m%5", name _u, if (_hp isEqualTo "") then {_sel} else {_hp},
                [_u getDir _shooter] call AIZ12_fnc_compass, round (_u distance _shooter),
                if (isPlayer _shooter) then { format [" - %1 shot him", name _shooter] } else { "" }];
            [_line] call AIZ12_fnc_jpush;
            ["player_hit", [["player", name _u], ["from", [_u getDir _shooter] call AIZ12_fnc_compass], ["dist", round (_u distance _shooter)],
                ["byPlayer", isPlayer _shooter], ["by", if (isPlayer _shooter) then { name _shooter } else { "" }], ["damage", (round ((damage _u) * 100)) / 100],
                ["text", _line]]] call AIZ12_fnc_ev;
        };
    }];
};

// --- players' shooting, aggregated every 15 s per player
AIZ12_shots = createHashMap;
AIZ12_fnc_watchPlayer = {
    params ["_p"];
    if (_p getVariable ["AIZ12_firedEH", false]) exitWith {};
    _p setVariable ["AIZ12_firedEH", true];
    _p addEventHandler ["FiredMan", {
        params ["_u", "_w", "_m", "_mode", "_ammo", "_mag", "_proj", "_veh"];
        private _n = name _u;
        private _e = AIZ12_shots getOrDefault [_n, [0, createHashMap, 0]];
        _e set [0, (_e select 0) + 1];
        private _wn = if (!isNull _veh) then { [_veh] call AIZ5_fnc_dispName } else { [_w] call AIZ12_fnc_weaponName };
        (_e select 1) set [_wn, ((_e select 1) getOrDefault [_wn, 0]) + 1];
        _e set [2, time];
        AIZ12_shots set [_n, _e];
        _u setVariable ["AIZ12_lastShot", time];
    }];
};

[] spawn {
    while { true } do {
        { [_x] call AIZ12_fnc_watchUnit } forEach (allUnits select { !(_x getVariable ["AIZ12_watched", false]) });
        { [_x] call AIZ12_fnc_watchPlayer } forEach (allPlayers select { !(_x getVariable ["AIZ12_firedEH", false]) });
        sleep 5;
    };
};
[] spawn {
    while { true } do {
        sleep 15;
        {
            private _n = _x; _y params ["_cnt", "_ws"];
            if (_cnt > 0) then {
                private _wl = (keys _ws) apply { format ["%1 x%2", _x, _ws get _x] };
                private _line = format ["%1 fired %2 shots (%3)", _n, _cnt, _wl joinString ", "];
                [_line] call AIZ12_fnc_jpush;
                ["shots", [["player", _n], ["shots", _cnt], ["weapons", _wl], ["text", _line]]] call AIZ12_fnc_ev;
            };
        } forEach AIZ12_shots;
        AIZ12_shots = createHashMap;
    };
};

// --- kills (replaces V8's handler; same event type "killed", more detail)
addMissionEventHandler ["EntityKilled", {
    params ["_unit", "_killer", "_instigator"];
    if (isNull _instigator) then { _instigator = _killer };
    if (!isNull _instigator && {!(_instigator isKindOf "CAManBase")}) then { _instigator = effectiveCommander _instigator };
    private _key = _unit getVariable ["AIZ5_key", ""];
    private _isMan = _unit isKindOf "CAManBase";
    if (!_isMan && {!(_unit isKindOf "AllVehicles")}) exitWith {};
    private _civ = _isMan && {(side group _unit) == civilian || {(getNumber (configFile >> "CfgVehicles" >> typeOf _unit >> "side")) == 3}};
    private _byPl = !isNull _instigator && {isPlayer _instigator};
    private _report = isPlayer _unit || {_key isNotEqualTo ""} || {!_isMan} || {_byPl} || {_civ};
    if (!_report) exitWith {};
    private _p = getPosATL _unit;
    private _hit = _unit getVariable ["AIZ12_lastHit", []];
    private _head = (_hit isNotEqualTo []) && {time - (_hit select 0) < 3} && {((_hit select 1) in ["hithead", "hitface", "hitneck"]) || {(_hit select 2) in ["head", "face_hub", "neck"]}};
    private _wName = ""; private _from = ""; private _dist = -1; private _aware = false; private _stance = ""; private _inB = false;
    if (!isNull _instigator && {_instigator != _unit}) then {
        _dist = round (_instigator distance _unit);
        private _iv = vehicle _instigator;
        if (_iv != _instigator) then { _from = [_iv] call AIZ5_fnc_dispName; _wName = _from } else {
            _wName = [currentWeapon _instigator] call AIZ12_fnc_weaponName;
            _stance = toLower (stance _instigator);
            _inB = [_instigator] call AIZ12_fnc_indoors;
        };
        _aware = _isMan && {!isNull (group _unit)} && {((group _unit) knowsAbout _instigator) > 1.5};
    };
    private _name = _unit getVariable ["AIZ5_name", if (_isMan) then { name _unit } else { [_unit] call AIZ5_fnc_dispName }];
    private _line = if (isNull _instigator || {_instigator == _unit}) then { format ["%1 %2", _name, if (_isMan) then {"died"} else {"was destroyed"}] } else {
        format ["%1 %2 %3%4%5%6%7", name _instigator, if (_isMan) then {"killed"} else {"destroyed"}, _name,
            if (_wName isEqualTo "") then {""} else { " with " + _wName }, if (_dist >= 0) then { format [", %1 m", _dist] } else {""},
            if (_head) then {", headshot"} else {""},
            if (_isMan && {!_aware} && {!isPlayer _unit}) then {", he never saw it coming"} else {""}]
    };
    if (_inB) then { _line = _line + ", shot from inside a building" };
    if (_stance in ["prone"]) then { _line = _line + ", from prone" };
    [_line] call AIZ12_fnc_jpush;
    ["killed", createHashMapFromArray [
        ["key", _key], ["name", _name], ["kind", if (_isMan) then {"man"} else {"vehicle"}], ["player", isPlayer _unit], ["civilian", _civ],
        ["side", str (side group _unit)], ["empty", !_isMan && {({ alive _x } count (crew _unit)) == 0}],
        ["by", if (isNull _instigator || {_instigator == _unit}) then {""} else { name _instigator }], ["byPlayer", _byPl],
        ["weapon", _wName], ["dist", _dist], ["head", _head], ["aware", _aware], ["stance", _stance], ["indoors", _inB], ["from", _from],
        ["text", _line], ["pos", [round (_p select 0), round (_p select 1)]]]] call AIZ5_fnc_event;
}];

// [since seconds ago, max lines] -> {ok, lines}
AIZ12_fnc_journal = {
    params [["_ago", 300], ["_max", 12]];
    private _l = (AIZ12_journal select { (_x select 0) >= time - _ago }) apply { format ["%1 s ago: %2", round (time - (_x select 0)), _x select 1] };
    if (count _l > _max) then { _l = _l select [(count _l) - _max, _max] };
    createHashMapFromArray [["ok", true], ["lines", _l]]
};

// ================================================================== SITREP
AIZ12_fnc_canSee = {
    // can A (unit) see B (unit / object)? eye to eye, with the engine's visibility (smoke, foliage, buildings)
    params ["_a", "_b", ["_range", 900]];
    if ((_a distance _b) > _range) exitWith { false };
    private _ea = eyePos _a;
    private _eb = if (_b isKindOf "CAManBase") then { eyePos _b } else { (getPosASL _b) vectorAdd [0, 0, 1.5] };
    if (terrainIntersectASL [_ea, _eb]) exitWith { false };
    ([vehicle _a, "VIEW", vehicle _b] checkVisibility [_ea, _eb]) > 0.25
};

AIZ12_fnc_sitrep = {
    params [["_name", ""]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ12_fnc_fail };
    private _pos = getPosATL _p;
    private _ps = [_p] call AIZ12_fnc_sideOfPlayer;
    private _v = vehicle _p;
    private _role = if (_v == _p) then { "on foot" } else {
        if (driver _v == _p) then { if (_v isKindOf "Air") then {"pilot"} else {"driver"} } else {
            if (gunner _v == _p) then {"gunner"} else { if (commander _v == _p) then {"commander"} else {"passenger"} } }
    };
    private _where = "open country";
    private _loc = nearestLocations [_pos, ["NameCityCapital", "NameCity", "NameVillage", "NameLocal"], 4000];
    if (_loc isNotEqualTo []) then {
        private _lp = locationPosition (_loc select 0);
        _where = if ((_lp distance2D _pos) < 300) then { "in " + (text (_loc select 0)) }
            else { format ["%1 m %2 of %3", round (_lp distance2D _pos), [_lp getDir _pos] call AIZ12_fnc_compass, text (_loc select 0)] };
    };
    private _indoors = [_p] call AIZ12_fnc_indoors;
    private _bld = if (_indoors) then { [nearestBuilding _p] call AIZ5_fnc_dispName } else { "" };
    // what he looks at (head direction, 400 m)
    private _ed = eyeDirection _p;
    private _eye = eyePos _p;
    private _look = lineIntersectsSurfaces [_eye, _eye vectorAdd (_ed vectorMultiply 400), _p, _v, true, 1, "VIEW", "FIRE"];
    private _lookTxt = if (_look isEqualTo []) then { "open ground / sky" } else {
        private _o = (_look select 0) select 2;
        private _d = round (_eye distance ((_look select 0) select 0));
        if (isNull _o) then { format ["terrain %1 m ahead", _d] } else {
            if (_o isKindOf "CAManBase") then { format ["%1 (%2) %3 m ahead", _o getVariable ["AIZ5_name", name _o], if (side group _o == civilian) then {"civilian"} else { if ((side group _o getFriend _ps) < 0.6) then {"ENEMY"} else {"friendly"} }, _d] }
            else { format ["%1 %2 m ahead", [_o] call AIZ5_fnc_dispName, _d] }
        }
    };
    private _heading = [(_ed select 0) atan2 (_ed select 1)] call AIZ12_fnc_compass;
    // enemies around: only crewed vehicles and living men; who sees whom
    private _en = [];
    {
        private _cr = if (_x isKindOf "CAManBase") then { [_x] } else { (crew _x) select { alive _x } };
        if (_cr isNotEqualTo []) then {
            private _s = side group (_cr select 0);
            if (_s != civilian && {_s != sideUnknown} && {(_s getFriend _ps) < 0.6}) then {
                private _e = _cr select 0;
                private _seesMe = ((_e knowsAbout _p) > 1.5) && {[_e, _p] call AIZ12_fnc_canSee};
                private _iSee = [_p, _x] call AIZ12_fnc_canSee;
                _en pushBack createHashMapFromArray [["dist", round (_p distance _x)], ["dir", [_p getDir _x] call AIZ12_fnc_compass],
                    ["rel", [_p, _x] call AIZ5_fnc_relDir], ["what", if (_x isKindOf "CAManBase") then {"man"} else { [_x] call AIZ5_fnc_dispName }],
                    ["known", (_p knowsAbout _x) > 1.5], ["seesHim", _seesMe], ["heSees", _iSee],
                    ["group", [group _e, "P"] call AIZ5_fnc_key], ["indoors", (_x isKindOf "CAManBase") && {[_x] call AIZ12_fnc_indoors}]];
            };
        };
    } forEach ((_p nearEntities [["CAManBase", "LandVehicle", "Air", "Ship"], 800]) select { alive _x && {!isPlayer _x} });
    private _idx = _en apply { [_x get "dist", _x] }; _idx sort true;
    _en = (_idx select [0, 10]) apply { _x select 1 };
    // vehicles around: empty = parked (never enemies)
    private _vehs = ((_p nearEntities [["LandVehicle", "Air", "Ship"], 80]) select { _x != _v && {alive _x} }) apply {
        private _crew = { alive _x } count (crew _x);
        createHashMapFromArray [["key", [_x, "V"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName], ["dist", round (_p distance _x)],
            ["status", if (_crew == 0) then {"empty, parked"} else { if ((side group ((crew _x) select 0) getFriend _ps) < 0.6) then {"ENEMY crew"} else {"crewed, friendly"} }],
            ["landed", if (_x isKindOf "Air") then { isTouchingGround _x } else { true }]]
    };
    // health and ammo
    private _pw = primaryWeapon _p;
    private _mags = if (_pw isEqualTo "") then { 0 } else {
        private _ok = getArray (configFile >> "CfgWeapons" >> _pw >> "magazines");
        { (_x select 0) in _ok } count (magazinesAmmo _p)
    };
    private _shot = _p getVariable ["AIZ12_lastShot", -100];
    private _activity = switch (true) do {
        case (time - _shot < 20): { "in a firefight (shooting)" };
        case (_v != _p && {_v isKindOf "Air"}): { if (isTouchingGround _v) then {"in an aircraft on the ground"} else {"flying"} };
        case (_v != _p): { if (speed _v > 5) then {"driving"} else {"in a stopped vehicle"} };
        case (speed _p > 12): { "running" };
        case (speed _p > 2): { "moving" };
        default { "standing still" };
    };
    private _j = (AIZ12_journal select { (_x select 0) >= time - 180 && {((_x select 1) find (name _p)) >= 0} }) apply { _x select 1 };
    if (count _j > 5) then { _j = _j select [(count _j) - 5, 5] };
    createHashMapFromArray [
        ["ok", true], ["player", name _p], ["pos", [_pos] call AIZ12_fnc_xy], ["where", _where],
        ["ground", [_pos] call AIZEUS_fnc_groundType], ["indoors", _indoors], ["building", _bld],
        ["vehicle", if (_v == _p) then {""} else { [_v] call AIZ5_fnc_dispName }], ["role", _role],
        ["stance", toLower (stance _p)], ["activity", _activity], ["facing", _heading], ["looksAt", _lookTxt],
        ["health", if (damage _p < 0.1) then {"unhurt"} else { if (damage _p < 0.5) then {"wounded"} else {"badly wounded"} }],
        ["ammo", if (_pw isEqualTo "") then {"no rifle"} else { if (_mags >= 4) then {"plenty"} else { if (_mags >= 2) then {"some"} else { if (_mags == 1) then {"low"} else {"out"} } } }],
        ["enemies", _en], ["enemiesSeeHim", { _x get "seesHim" } count _en], ["vehicles", _vehs select [0, 6]],
        ["recent", _j]
    ]
};

// all players at once (for the Director's picture)
AIZ12_fnc_sitreps = {
    createHashMapFromArray [["ok", true], ["players", (allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} }) apply { [name _x] call AIZ12_fnc_sitrep }]]
};

// ================================================================== MAP CATALOG
AIZ12_fnc_roadOk = {
    // a road segment that suits a checkpoint: a real road, not a junction, fairly straight. -> [ok, dir]
    params ["_rd"];
    private _info = getRoadInfo _rd;
    if !((_info select 0) in ["ROAD", "MAIN ROAD", "TRACK"]) exitWith { [false, 0] };
    if ((_info select 8)) exitWith { [false, 0] };           // a bridge
    private _con = roadsConnectedTo _rd;
    if (count _con != 2) exitWith { [false, 0] };
    private _d1 = _rd getDir (_con select 0);
    private _d2 = (_con select 1) getDir _rd;
    private _diff = abs (((_d1 - _d2) + 540) % 360 - 180);
    [_diff < 25, _d1]
};

// [[x,y], radius] -> {ok, helipads, airfields, roads, hills, open, buildings, tables}
AIZ12_fnc_scanArea = {
    params ["_c", ["_r", 1000]];
    _c = [_c select 0, _c select 1, 0];
    private _base = call AIZ5_fnc_base;
    private _hp = (nearestObjects [_c, ["HeliH"], _r]) apply {
        private _free = ((nearestObjects [_x, ["LandVehicle", "Air"], 8]) select { alive _x }) isEqualTo [];
        [[getPosATL _x] call AIZ12_fnc_xy, round (getDir _x), _free]
    };
    private _cfg = configFile >> "CfgWorlds" >> worldName;
    private _ils = [getArray (_cfg >> "ilsPosition")];
    { _ils pushBack getArray (_x >> "ilsPosition") } forEach ("true" configClasses (_cfg >> "SecondaryAirports"));
    _ils = (_ils select { count _x >= 2 && {(_x select 0) > 0} && {([_x select 0, _x select 1, 0] distance2D _c) < (_r + 2000)} }) apply { [round (_x select 0), round (_x select 1)] };
    private _roads = [];
    {
        ([_x] call AIZ12_fnc_roadOk) params ["_ok", "_d"];
        if (_ok) then { _roads pushBack [[getPosATL _x] call AIZ12_fnc_xy, round _d, ((getRoadInfo _x) select 0)] };
    } forEach (((_c nearRoads _r) call BIS_fnc_arrayShuffle) select [0, 300]);
    _roads = _roads select [0, 12];
    private _hills = (selectBestPlaces [_c, _r, "hills - houses - (2 * sea)", 60, 8]) apply {
        private _q = _x select 0;
        [[_q select 0, _q select 1], round (getTerrainHeightASL [_q select 0, _q select 1])]
    };
    private _open = [];
    for "_i" from 0 to 20 do {
        if (count _open >= 4) exitWith {};
        private _q = _c getPos [random _r, random 360];
        if (!(surfaceIsWater _q) && {(_q isFlatEmpty [12, -1, 0.2, 12, 0, false]) isNotEqualTo []}
            && {(nearestTerrainObjects [_q, ["TREE", "SMALL TREE", "BUSH", "ROCK", "HOUSE", "BUILDING", "WALL"], 14]) isEqualTo []}) then {
            _open pushBack [[_q] call AIZ12_fnc_xy];
        };
    };
    private _cats = createHashMap;
    private _milB = [];
    {
        private _cat = [_x] call AIZ9_fnc_bcat;
        _cats set [_cat, (_cats getOrDefault [_cat, 0]) + 1];
        if (_cat in ["military", "barracks", "tower"] && {count _milB < 4}) then { _milB pushBack [[_x, "B"] call AIZ5_fnc_key, _cat, [getPosATL _x] call AIZ12_fnc_xy] };
    } forEach ((nearestObjects [_c, ["House"], _r min 600]) select { count (_x buildingPos -1) >= 2 });
    private _tables = ((nearestObjects [_c, ["Land_CampingTable_F", "Land_CampingTable_small_F", "Land_TableDesk_F", "Land_WoodenTable_large_F",
        "Land_WoodenTable_small_F", "Land_Table_F", "Land_OfficeCabinet_01_F", "Land_TablePlastic_01_F"], _r min 600])
        select { [_x] call AIZ12_fnc_indoors }) apply { [[_x, "T"] call AIZ5_fnc_key, [getPosATL _x] call AIZ12_fnc_xy] };
    createHashMapFromArray [["ok", true], ["center", [_c] call AIZ12_fnc_xy], ["radius", _r], ["hq", _base],
        ["helipads", _hp select [0, 8]], ["airfields", _ils], ["roads", _roads], ["hills", _hills], ["open", _open],
        ["buildings", _cats], ["military", _milB], ["tables", _tables select [0, 6]]]
};

// ================================================================== PLACEMENT
// [kind, [x,y] target/near, minM, maxM, hqMinM, hostile] -> {ok, pos, dir, kind, report, ...}
AIZ12_fnc_hidden = {
    params ["_q"];
    ([_q] call AIZ3_fnc_visibleCount) == 0
};

AIZ12_fnc_report = {
    params ["_pos", "_tgt", "_what"];
    private _base = call AIZ5_fnc_base;
    private _pl = allPlayers select { alive _x };
    private _np = if (_pl isEqualTo []) then { -1 } else { round (selectMin (_pl apply { _x distance2D _pos })) };
    format ["%1 %2 m from HQ, %3 m from the nearest player, %4%5", _what, round (_pos distance2D [_base select 0, _base select 1, 0]), _np,
        if ([_pos] call AIZ12_fnc_hidden) then {"out of the players' sight"} else {"VISIBLE to a player"},
        if (_tgt isEqualTo []) then {""} else { format [", %1 m %2 of the target", round (_pos distance2D _tgt), [_tgt getDir _pos] call AIZ12_fnc_compass] }]
};

AIZ12_fnc_placeFor = {
    params ["_kind", "_near", ["_minM", 0], ["_maxM", 1500], ["_hqMin", 1200], ["_hostile", true]];
    _kind = toLower _kind;
    private _t = [_near select 0, _near select 1, 0];
    private _base = call AIZ5_fnc_base;
    private _b3 = [_base select 0, _base select 1, 0];
    private _okHQ = { params ["_q"]; !_hostile || {(_q distance2D _b3) >= _hqMin} };
    private _okFar = { params ["_q"]; private _d = _q distance2D _t; _d >= _minM && {_d <= _maxM} };
    private _best = []; private _bestS = -1e9; private _dir = 0; private _what = ""; private _extra = [];
    switch (_kind) do {
        case "aa";
        case "sniper";
        case "overwatch": {
            private _cands = (selectBestPlaces [_t, _maxM, "hills - houses - (2 * sea) - (0.5 * forest)", 50, 25]) apply { [(_x select 0) select 0, (_x select 0) select 1, 0] };
            {
                private _q = _x;
                if ([_q] call _okFar && {[_q] call _okHQ} && {!(surfaceIsWater _q)} && {!_hostile || {[_q] call AIZ12_fnc_hidden}}) then {
                    private _h = getTerrainHeightASL _q;
                    private _view = !(terrainIntersectASL [[_q select 0, _q select 1, _h + 2], [_t select 0, _t select 1, (getTerrainHeightASL _t) + (if (_kind == "aa") then {60} else {2})]]);
                    private _s = _h - (getTerrainHeightASL _t) + (if (_view) then {200} else {0}) - (abs ((_q distance2D _t) - ((_minM + _maxM) / 2)) / 10);
                    if (_s > _bestS) then { _bestS = _s; _best = _q; _extra = [["seesTarget", _view]] };
                };
            } forEach _cands;
            _what = if (_kind == "aa") then {"AA site on high ground,"} else {"position on high ground,"};
            if (_best isNotEqualTo []) then { _dir = _best getDir _t };
        };
        case "checkpoint";
        case "roadblock";
        case "ambush": {
            private _rs = (_t nearRoads _maxM) select { private _d = _x distance2D _t; _d >= _minM };
            _rs = (_rs call BIS_fnc_arrayShuffle) select [0, 250];
            {
                private _q = getPosATL _x;
                ([_x] call AIZ12_fnc_roadOk) params ["_ok", "_d"];
                if (_ok && {[_q] call _okHQ} && {!_hostile || {[_q] call AIZ12_fnc_hidden}}) then {
                    private _town = count (nearestObjects [_q, ["House"], 80]);
                    private _cover = count (nearestTerrainObjects [_q, ["TREE", "BUSH", "WALL", "HOUSE"], 40, false]);
                    private _s = (if (_kind == "ambush") then { _cover * 2 - _town * 3 } else { _town min 6 }) + (if (((getRoadInfo _x) select 0) == "MAIN ROAD") then {8} else {0}) - ((_q distance2D _t) / 200);
                    if (_s > _bestS) then { _bestS = _s; _best = _q; _dir = _d };
                };
            } forEach _rs;
            _what = format ["%1 on a straight %2,", _kind, "road segment"];
        };
        case "lz": {
            {
                if ([getPosATL _x] call _okFar && {((nearestObjects [_x, ["LandVehicle", "Air"], 9]) select { alive _x }) isEqualTo []}) exitWith {
                    _best = getPosATL _x; _dir = getDir _x; _what = "a real helipad,"; _extra = [["helipad", true]];
                };
            } forEach ((nearestObjects [_t, ["HeliH"], _maxM]) select { !((typeOf _x) in ["Land_HelipadEmpty_F"]) });
            if (_best isEqualTo []) then {
                for "_i" from 0 to 40 do {
                    private _q = _t getPos [_minM + random ((_maxM - _minM) max 1), random 360];
                    if (!(surfaceIsWater _q) && {(_q isFlatEmpty [14, -1, 0.15, 14, 0, false]) isNotEqualTo []}
                        && {(nearestTerrainObjects [_q, ["TREE", "SMALL TREE", "BUSH", "ROCK", "HOUSE", "BUILDING", "WALL", "HIDE"], 18]) isEqualTo []}
                        && {(nearestObjects [_q, ["AllVehicles", "Building", "Wall"], 18]) isEqualTo []}) exitWith {
                        _best = _q; _what = "open flat ground (no helipad near - a field helipad can be built),"; _extra = [["helipad", false]];
                    };
                };
            };
        };
        case "mortar": {
            for "_i" from 0 to 60 do {
                private _q = _t getPos [(_minM max 400) + random (((_maxM min 1200) - (_minM max 400)) max 50), random 360];
                if (!(surfaceIsWater _q) && {(_q isFlatEmpty [4, -1, 0.3, 4, 0, false]) isNotEqualTo []} && {[_q] call _okHQ}
                    && {[_q] call AIZ12_fnc_hidden}
                    && {terrainIntersectASL [[_q select 0, _q select 1, (getTerrainHeightASL _q) + 2], [_t select 0, _t select 1, (getTerrainHeightASL _t) + 2]]}) exitWith {
                    _best = _q; _dir = _q getDir _t; _what = "mortar pit behind cover (no line of sight to the target),";
                };
            };
        };
        case "camp": {
            {
                private _q = [(_x select 0) select 0, (_x select 0) select 1, 0];
                if ([_q] call _okFar && {[_q] call _okHQ} && {[_q] call AIZ12_fnc_hidden} && {(_q isFlatEmpty [5, -1, 0.3, 5, 0, false]) isNotEqualTo []}) exitWith {
                    _best = _q; _what = "hidden camp at a forest edge,";
                };
            } forEach (selectBestPlaces [_t, _maxM, "forest + trees - houses - (2 * sea)", 40, 20]);
        };
        case "intel": {
            // a table / desk indoors first (intel on it), else an upper-floor building position - never the street
            private _tb = (nearestObjects [_t, ["Land_CampingTable_F", "Land_CampingTable_small_F", "Land_TableDesk_F", "Land_WoodenTable_large_F",
                "Land_WoodenTable_small_F", "Land_Table_F", "Land_TablePlastic_01_F"], _maxM min 400]) select { [_x] call AIZ12_fnc_indoors };
            if (_tb isNotEqualTo []) then {
                _best = getPosATL (_tb select 0); _what = "on a table indoors,"; _extra = [["table", [_tb select 0, "T"] call AIZ5_fnc_key], ["inside", true]];
            } else {
                private _bs = (nearestObjects [_t, ["House"], _maxM min 400]) select { count (_x buildingPos -1) >= 3 && {damage _x < 0.9} };
                if (_bs isNotEqualTo []) then {
                    private _b = _bs select 0;
                    private _bp = (_b buildingPos -1) apply { [-(_x select 2), _x] }; _bp sort true;
                    _best = (_bp select 0) select 1;
                    _what = "inside a building (top floor),";
                    _extra = [["building", [_b, "B"] call AIZ5_fnc_key], ["inside", true], ["z", (_best select 2)]];
                };
            };
        };
        case "hostage": {
            private _bs = (nearestObjects [_t, ["House"], _maxM min 600]) select { count (_x buildingPos -1) >= 3 && {damage _x < 0.9} && {[getPosATL _x] call _okHQ} };
            _bs = _bs apply { [count (nearestObjects [_x, ["House"], 40]), _x] }; _bs sort true;          // the most isolated house first
            if (_bs isNotEqualTo []) then { private _b = (_bs select 0) select 1; _best = getPosATL _b; _what = "a quiet house,"; _extra = [["building", [_b, "B"] call AIZ5_fnc_key]] };
        };
    };
    if (_best isEqualTo []) exitWith { ["NO_FITTING_SPOT", [["kind", _kind], ["hint", "widen min/max, or another kind"]]] call AIZ12_fnc_fail };
    private _r = createHashMapFromArray ([["ok", true], ["kind", _kind], ["pos", [_best] call AIZ12_fnc_xy], ["dir", round _dir],
        ["report", [_best, _t, _what] call AIZ12_fnc_report]] + _extra);
    if (count _best > 2 && {(_best select 2) > 0.5}) then { _r set ["z", (round ((_best select 2) * 10)) / 10] };
    _r
};

diag_log "AIZ12: eyes loaded (journal, sitrep, catalog, placement)";
