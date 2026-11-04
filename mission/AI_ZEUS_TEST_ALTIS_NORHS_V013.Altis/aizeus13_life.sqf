// AI ZEUS V013 - TOWN LIFE: a town looks lived in when the story says people live there.
// The agent decides per town (from the operation): level none | low | normal | busy, and a mood (calm | tense | fearful).
// Code builds it ONLY while players are near (spawn < 1100 m, removed > 1700 m and out of sight) so 20 towns cost nothing:
//   walkers going about their day, two men talking, a market with sellers behind their stalls and buyers, a man at a
//   cafe table, a beggar sitting by a wall, a mechanic under a car, a worker, police by their car, parked civilian cars
//   (locked or with an empty tank - a few can be taken), dogs / hens / goats. Sounds play at the RIGHT spots (market,
//   cafe, workshop, animals) from the mission's sounds folder or matching game files.
// People react: shooting nearby -> poses end, everyone runs for a house and gets down; calm returns after a while.
// Dead civilians are remembered: the town comes back emptier and fearful.
if (!isServer) exitWith {};
AIZ13_lifeLoaded = true;
AIZ13_towns = createHashMap;
AIZ13_lifeSeq = 0;
AIZ13_lifeIdx = createHashMapFromArray [["none", 0], ["low", 1], ["normal", 2], ["busy", 3]];
//                    [none, low, normal, busy]
AIZ13_lifeN = createHashMapFromArray [
    ["walkers", [0, 2, 4, 7]], ["talkers", [0, 1, 1, 2]], ["stalls", [0, 0, 2, 3]], ["cafe", [0, 0, 1, 1]], ["workers", [0, 1, 2, 3]],
    ["beggars", [0, 0, 1, 1]], ["police", [0, 0, 2, 2]], ["cars", [0, 2, 3, 5]], ["animals", [0, 2, 3, 5]]
];
AIZ13_fnc_pickCls = { private _list = if ((_this select 0) isEqualType []) then { _this select 0 } else { _this }; private _l = _list select { isClass (configFile >> "CfgVehicles" >> _x) }; if (_l isEqualTo []) then { "" } else { selectRandom _l } };
AIZ13_civCls = ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_3_F", "C_man_polo_4_F", "C_man_polo_5_F", "C_man_polo_6_F",
    "C_man_shorts_1_F", "C_man_shorts_2_F", "C_man_shorts_3_F", "C_man_shorts_4_F", "C_man_p_fugitive_F", "C_man_p_shorts_1_F",
    "C_Man_casual_1_F", "C_Man_casual_2_F", "C_Man_casual_3_F", "C_Man_casual_4_F", "C_Man_casual_5_F", "C_Man_casual_6_F",
    "C_man_hunter_1_F", "C_Man_smart_casual_1_F", "C_Man_smart_casual_2_F"];
AIZ13_workerCls = ["C_man_w_worker_F", "C_Man_ConstructionWorker_01_Black_F", "C_Man_ConstructionWorker_01_Blue_F", "C_Man_UtilityWorker_01_F", "C_man_1"];
AIZ13_beggarCls = ["C_man_p_beggar_F", "C_man_p_beggar_F_afro", "C_man_p_fugitive_F"];
AIZ13_carCls = ["C_Offroad_01_F", "C_Hatchback_01_F", "C_SUV_01_F", "C_Van_01_transport_F", "C_Van_01_box_F", "C_Truck_02_transport_F",
    "C_Offroad_02_unarmed_F", "C_Van_02_transport_F", "C_Quadbike_01_F", "C_Tractor_01_F"];
AIZ13_policeCar = ["B_GEN_Offroad_01_gen_F", "B_GEN_Van_02_vehicle_F"];
AIZ13_animalTown = ["Alsatian_Random_F", "Fin_random_F", "Hen_random_F", "Cock_random_F"];
AIZ13_animalEdge = ["Goat_random_F", "Sheep_random_F"];
AIZ13_goods = ["Land_Basket_F", "Land_FoodSack_01_full_brown_F", "Land_Can_V3_F", "Land_BottlePlastic_V1_F", "Land_TacticalBacon_F",
    "Land_RiceBox_F", "Land_CerealsBox_F", "Land_Orange_01_F"];

// ------------------------------------------------------------------ sounds at the right spots
// mission files first (sounds\<kind>.ogg - see sounds\README.txt), else game files whose path matches the keywords
AIZ13_sndKinds = createHashMapFromArray [
    ["market", [["sounds\market.ogg", "sounds\crowd.ogg"], ["crowd", "market", "murmur", "chatter_civ"], 1.2, 70]],
    ["cafe", [["sounds\cafe_radio.ogg", "sounds\radio_music.ogg"], ["radio_music", "music_radio", "radiomusic"], 0.8, 35]],
    ["workshop", [["sounds\hammer.ogg", "sounds\workshop.ogg"], ["hammer", "workshop", "saw_wood", "wrench"], 1, 60]],
    ["dog", [["sounds\dog.ogg"], ["dog_bark", "bark", "dog"], 1.3, 160]],
    ["hens", [["sounds\chickens.ogg"], ["chicken", "hen_", "cock_"], 1, 50]],
    ["goats", [["sounds\goats.ogg", "sounds\sheep.ogg"], ["goat", "sheep", "bleat"], 1, 90]],
    ["town", [["sounds\town.ogg"], [], 1, 90]]
];
AIZ13_sndFiles = createHashMap;
[] spawn {
    sleep 5;
    private _idx = [];
    {
        private _pre = toLower (_x select 0);
        if ((_pre find "sound") >= 0) then {
            { _idx append (addonFiles [_pre + "\", _x]) } forEach [".wss", ".ogg"];
        };
    } forEach allAddonsInfo;
    _idx = _idx select { private _l = toLower _x; (["weapon", "shot", "explo", "impact", "voice", "radioprotocol", "vehicle", "engine", "bullet", "hit_"] findIf { (_l find _x) >= 0 }) < 0 };
    private _found = [];
    {
        private _k = _x; _y params ["_mission", "_keys"];
        private _fs = _mission select { fileExists _x };
        if (_fs isEqualTo [] && {_keys isNotEqualTo []}) then {
            _fs = (_idx select { private _l = toLower _x; (_keys findIf { (_l find _x) >= 0 }) >= 0 }) select [0, 8];
        };
        AIZ13_sndFiles set [_k, _fs];
        _found pushBack format ["%1:%2", _k, count _fs];
    } forEach AIZ13_sndKinds;
    diag_log format ["AIZ5_DIAG V013 town sounds found (kind:files) %1 - add .ogg files to the mission's sounds folder for the rest", _found joinString " "];
};
// [kind, pos] -> played?
AIZ13_fnc_sndAt = {
    params ["_kind", "_pos"];
    private _fs = AIZ13_sndFiles getOrDefault [_kind, []];
    if (_fs isEqualTo []) exitWith { false };
    private _spec = AIZ13_sndKinds get _kind;
    [selectRandom _fs, AGLToASL [_pos select 0, _pos select 1, 1.5], _spec select 2, _spec select 3] remoteExec ["AIZ9_fnc_soundLocal", 0];
    true
};

// ------------------------------------------------------------------ helpers
AIZ13_fnc_lifeSpot = {
    // [center, radius, foot radius, avoid road] -> free ground (no house, wall, tree) or []
    params ["_c", "_r", ["_fr", 1.2], ["_noRoad", true]];
    private _res = [];
    for "_i" from 1 to 12 do {
        if (_res isEqualTo []) then {
            private _q = [_c select 0, _c select 1] getPos [random _r, random 360];
            private _s = [_q, _fr, 8, -1, true, false] call AIZ13_fnc_clearSpot;
            if (_s isNotEqualTo [] && {!_noRoad || {!isOnRoad (_s + [0])}} && {([_s] call AIZ3_fnc_visibleCount) == 0 || {([_s] call AIZ3_fnc_nearestPlayerDist) > 250}}) then { _res = _s };
        };
    };
    _res
};
AIZ13_fnc_lifeOutside = {
    // a spot right outside a house (by its door when it has one)
    params ["_b"];
    private _e = _b buildingExit 0;
    private _c = if (_e isEqualTo [0, 0, 0] || {(_e distance2D _b) > 30}) then { (getPosATL _b) getPos [((sizeOf typeOf _b) / 2) + 2, random 360] } else { _e };
    [_c, 0.8, 10, -1, false, false] call AIZ13_fnc_clearSpot
};
AIZ13_fnc_lifeMan = {
    // [town, class, pos, dir, role] -> unit (own civilian group, calm, not a combat unit, not counted as AI Zeus forces)
    params ["_t", "_cls", "_pos", ["_dir", 0], ["_role", "walker"]];
    if (_cls isEqualTo "") exitWith { objNull };
    private _g = createGroup [civilian, true];
    private _u = _g createUnit [_cls, [_pos select 0, _pos select 1, 0], [], 0, "CAN_COLLIDE"];
    if (isNull _u) exitWith { objNull };
    _u setPosATL [_pos select 0, _pos select 1, 0];
    _u setDir _dir;
    _g setBehaviour "CARELESS"; _g setSpeedMode "LIMITED"; _u forceWalk true;
    _u setVariable ["AIZ13_life", _t get "id"];
    _u setVariable ["AIZ13_role", _role];
    _u setVariable ["AIZ5_name", name _u];
    _u addEventHandler ["FiredNear", { params ["_u", "_f", "_d"]; if (_d < 90) then { [_u, getPosATL _f] call AIZ13_fnc_lifePanic } }];
    _u addEventHandler ["Killed", { params ["_u"];
        private _t = AIZ13_towns getOrDefault [_u getVariable ["AIZ13_life", ""], createHashMap];
        if (count _t > 0) then { _t set ["dead", (_t getOrDefault ["dead", 0]) + 1]; _t set ["mood", "fearful"] } }];
    (_t get "ents") pushBack _u;
    _u
};
AIZ13_fnc_lifeObj = {
    params ["_t", "_cls", "_pos", ["_dir", 0], ["_static", true]];
    if (_cls isEqualTo "" || {!isClass (configFile >> "CfgVehicles" >> _cls)}) exitWith { objNull };
    private _o = createVehicle [_cls, [_pos select 0, _pos select 1, 0], [], 0, "CAN_COLLIDE"];
    _o setDir _dir; _o setPosATL [_pos select 0, _pos select 1, 0]; _o setVectorUp (surfaceNormal _pos);
    if (_static) then { _o enableSimulationGlobal false };
    _o setVariable ["AIZ13_prop", true];
    (_t get "ents") pushBack _o;
    _o
};
AIZ13_fnc_lifeSound = { params ["_t", "_kind", "_pos"]; (_t get "snd") pushBack [_kind, [_pos select 0, _pos select 1]] };

// shooting close by: poses end, run into the nearest house (or away), get down; calm again after 1-3 minutes
AIZ13_fnc_lifePanic = {
    params ["_u", "_from"];
    if (!alive _u || {_u getVariable ["AIZ13_panic", false]} || {_u in AIZ12_puppets}) exitWith {};
    _u setVariable ["AIZ13_panic", true];
    [_u] call AIZ12_fnc_pFree;
    _u forceWalk false;
    (group _u) setSpeedMode "FULL";
    private _bs = (nearestObjects [_u, ["House"], 60]) select { count (_x buildingPos -1) >= 1 };
    private _to = if (_bs isNotEqualTo []) then { selectRandom ((_bs select 0) buildingPos -1) } else { (getPosATL _u) getPos [60, _from getDir _u] };
    _u doMove _to;
    [_u, _to] spawn {
        params ["_u", "_to"];
        private _t0 = time;
        waitUntil { sleep 1; !alive _u || {(_u distance _to) < 3} || {time - _t0 > 40} };
        if (!alive _u) exitWith {};
        _u setUnitPos "DOWN";
        sleep (60 + random 120);
        if (!alive _u) exitWith {};
        _u setUnitPos "AUTO"; _u forceWalk true; (group _u) setSpeedMode "LIMITED";
        _u setVariable ["AIZ13_panic", false];
        _u setVariable ["AIZ13_role", "walker"];
    };
};

// ------------------------------------------------------------------ building one town
AIZ13_fnc_lifeSpawn = {
    params ["_t"];
    private _c = _t get "pos"; private _r = _t get "r";
    private _mood = _t getOrDefault ["mood", "calm"];
    private _li = AIZ13_lifeIdx getOrDefault [_t get "level", 2];
    private _dead = _t getOrDefault ["dead", 0];
    if (_mood == "fearful") then { _li = (_li - 1) max 1 };
    private _o = _t get "opts";
    private _n = { params ["_k"]; ((AIZ13_lifeN get _k) select _li) };
    _t set ["ents", []]; _t set ["snd", []]; _t set ["walk", []];
    private _houses = (nearestObjects [_c, ["House"], _r]) select { count (_x buildingPos -1) >= 2 && {(_x distance2D _c) > 3} };
    private _roads = (_c nearRoads _r) select { (roadsConnectedTo _x) isNotEqualTo [] };
    if (_houses isEqualTo []) exitWith { _t set ["state", "active"]; 0 };
    private _house = { selectRandom _houses };
    // parked cars by the road: locked, or an empty tank; a few can be taken (their keys are in)
    if (_o getOrDefault ["cars", true]) then {
        for "_i" from 1 to (["cars"] call _n) do {
            if (_roads isNotEqualTo []) then {
                private _rd = selectRandom _roads;
                private _nx = roadsConnectedTo _rd;
                private _dir = if (_nx isEqualTo []) then { getDir _rd } else { _rd getDir (_nx select 0) };
                private _side = selectRandom [90, -90];
                private _q = (getPosATL _rd) getPos [4.8, _dir + _side];
                private _cls = [AIZ13_carCls] call AIZ13_fnc_pickCls;
                private _s = [_q, 2.6, 5, -1, false, false] call AIZ13_fnc_clearSpot;
                if (_s isNotEqualTo [] && {_cls isNotEqualTo ""} && {([_s] call AIZ3_fnc_visibleCount) == 0}) then {
                    private _v = [_t, _cls, _s, _dir + (random 8 - 4), false] call AIZ13_fnc_lifeObj;
                    if (!isNull _v) then {
                        _v setVariable ["AIZ13_prop", false];
                        _v setVariable ["AIZ13_life", _t get "id"];
                        private _mode = _o getOrDefault ["car_access", "mixed"];
                        if (_mode == "locked" || {_mode == "mixed" && {random 1 < 0.55}}) then { _v setVehicleLock "LOCKED" } else {
                            _v setFuel (if (_mode == "open" || {random 1 < 0.35}) then { 0.12 + random 0.2 } else { 0 });
                        };
                        _v setDamage (random 0.15);
                    };
                };
            };
        };
    };
    // police: two officers by their car near the main road (uniforms from the game's gendarmerie when installed)
    if ((_o getOrDefault ["police", true]) && {(["police"] call _n) > 0} && {_roads isNotEqualTo []}) then {
        private _rd = _roads select 0;
        { if ((_x distance2D _c) < (_rd distance2D _c)) then { _rd = _x } } forEach _roads;
        private _nx = roadsConnectedTo _rd;
        private _dir = if (_nx isEqualTo []) then { getDir _rd } else { _rd getDir (_nx select 0) };
        private _q = [(getPosATL _rd) getPos [5, _dir + 90], 2.6, 15, -1, false, false] call AIZ13_fnc_clearSpot;
        if (_q isNotEqualTo []) then {
            private _car = [AIZ13_policeCar] call AIZ13_fnc_pickCls;
            if (_car isNotEqualTo "") then { private _v = [_t, _car, _q, _dir, false] call AIZ13_fnc_lifeObj; if (!isNull _v) then { _v setVehicleLock "LOCKED"; _v setVariable ["AIZ13_prop", false] } };
            for "_i" from 1 to (["police"] call _n) do {
                private _pp = [_q getPos [3 + _i, _dir + 180 + _i * 40], 0.8, 8, -1, false, false] call AIZ13_fnc_clearSpot;
                if (_pp isNotEqualTo []) then {
                    private _u = [_t, "C_man_1", _pp, _dir + 90 * _i, "police"] call AIZ13_fnc_lifeMan;
                    if (!isNull _u) then {
                        if (isClass (configFile >> "CfgWeapons" >> "U_B_GEN_Soldier_F")) then {
                            removeAllItems _u; removeHeadgear _u; removeVest _u;
                            _u forceAddUniform (selectRandom ["U_B_GEN_Soldier_F", "U_B_GEN_Commander_F"]);
                            _u addVest "V_TacVest_gen_F"; _u addHeadgear (selectRandom ["H_MilCap_gen_F", "H_Beret_gen_F"]);
                        };
                        _u setVariable ["AIZ5_name", "police officer " + name _u];
                        [_u, if (_i == 1) then { "guard" } else { "civ_idle" }] spawn { params ["_u", "_s"]; sleep 1; [_u, _s] call AIZ12_fnc_poseUnit };
                    };
                };
            };
        };
    };
    // market: stalls in a row beside a road near the centre, a seller behind each, buyers in front
    if ((_o getOrDefault ["market", true]) && {(["stalls"] call _n) > 0} && {_mood == "calm"}) then {
        private _rs = _roads select { (_x distance2D _c) < (_r * 0.6) };
        if (_rs isNotEqualTo []) then {
            private _rd = selectRandom _rs;
            private _nx = roadsConnectedTo _rd;
            private _dir = if (_nx isEqualTo []) then { getDir _rd } else { _rd getDir (_nx select 0) };
            private _side = selectRandom [90, -90];
            private _ns = ["stalls"] call _n;
            private _m = [(getPosATL _rd) getPos [8, _dir + _side], 2 + _ns * 2.2, 25, -1, true, false] call AIZ13_fnc_clearSpot;
            if (_m isNotEqualTo []) then {
                private _face = (_m getDir _rd);
                for "_i" from 0 to (_ns - 1) do {
                    private _sp = _m getPos [(_i - (_ns - 1) / 2) * 4.2, _face + 90];
                    private _tbl = [_t, ["Land_WoodenTable_large_F", "Land_TablePlastic_01_F", "Land_WoodenTable_small_F"] call AIZ13_fnc_pickCls, _sp, _face + 90] call AIZ13_fnc_lifeObj;
                    if (!isNull _tbl) then {
                        for "_k" from 1 to 3 do {
                            private _gcls = [AIZ13_goods] call AIZ13_fnc_pickCls;
                            if (_gcls isNotEqualTo "") then {
                                private _g = createVehicle [_gcls, getPosATL _tbl, [], 0, "CAN_COLLIDE"];
                                [_g, _tbl, random 0.8 - 0.4, random 0.3 - 0.15] call AIZ9_fnc_onTop;
                                (_t get "ents") pushBack _g;
                            };
                        };
                        [_t, ["Land_Sacks_goods_F", "Land_CratesWooden_F", "Land_Sack_F", "Land_Basket_F"] call AIZ13_fnc_pickCls, _sp getPos [1.6, _face + 150], random 360] call AIZ13_fnc_lifeObj;
                        private _seller = [_t, [AIZ13_civCls] call AIZ13_fnc_pickCls, _sp getPos [1.1, _face + 180], _face, "seller"] call AIZ13_fnc_lifeMan;
                        if (!isNull _seller) then { [_seller] spawn { params ["_u"]; sleep 1; [_u, selectRandom ["civ_idle", "lean_table"]] call AIZ12_fnc_poseUnit } };
                        if (random 1 < 0.7) then {
                            private _buyer = [_t, [AIZ13_civCls] call AIZ13_fnc_pickCls, _sp getPos [1.4, _face], _face + 180, "buyer"] call AIZ13_fnc_lifeMan;
                            if (!isNull _buyer) then { [_buyer] spawn { params ["_u"]; sleep 1; [_u, "civ_idle"] call AIZ12_fnc_poseUnit } };
                        };
                    };
                };
                [_t, "market", _m] call AIZ13_fnc_lifeSound;
            };
        };
    };
    // a cafe table outside a house: two men sitting
    for "_i" from 1 to (["cafe"] call _n) do {
        private _q = [call _house] call AIZ13_fnc_lifeOutside;
        if (_q isNotEqualTo []) then {
            private _tb = [_t, ["Land_TablePlastic_01_F", "Land_WoodenTable_small_F", "Land_CampingTable_small_F"] call AIZ13_fnc_pickCls, _q, random 360] call AIZ13_fnc_lifeObj;
            {
                private _u = [_t, [AIZ13_civCls] call AIZ13_fnc_pickCls, _q getPos [1.1, _x], _x + 180, "cafe"] call AIZ13_fnc_lifeMan;
                if (!isNull _u) then { [_u] spawn { params ["_u"]; sleep 1; [_u, "civ_sit_chair"] call AIZ12_fnc_poseUnit } };
            } forEach [0, 180];
            if (!isNull _tb) then { [_t, "cafe", _q] call AIZ13_fnc_lifeSound };
        };
    };
    // beggar by a wall
    for "_i" from 1 to (["beggars"] call _n) do {
        private _q = [call _house] call AIZ13_fnc_lifeOutside;
        if (_q isNotEqualTo []) then {
            private _u = [_t, [AIZ13_beggarCls] call AIZ13_fnc_pickCls, _q, random 360, "beggar"] call AIZ13_fnc_lifeMan;
            if (!isNull _u) then { [_u] spawn { params ["_u"]; sleep 1; [_u, selectRandom ["sad", "civ_sit"]] call AIZ12_fnc_poseUnit } };
        };
    };
    // workers: a mechanic at a parked car, others at a woodpile / junk outside a house
    private _cars = (_t get "ents") select { _x isKindOf "Car" && {locked _x != 2} };
    for "_i" from 1 to (["workers"] call _n) do {
        if (_i == 1 && {_cars isNotEqualTo []}) then {
            private _v = selectRandom _cars;
            private _q = [(getPosATL _v) getPos [2.4, getDir _v + 90], 0.6, 4, -1, false, false] call AIZ13_fnc_clearSpot;
            if (_q isNotEqualTo []) then {
                private _u = [_t, [AIZ13_workerCls] call AIZ13_fnc_pickCls, _q, _q getDir _v, "mechanic"] call AIZ13_fnc_lifeMan;
                if (!isNull _u) then { [_u] spawn { params ["_u"]; sleep 1; [_u, "repair"] call AIZ12_fnc_poseUnit }; [_t, "workshop", _q] call AIZ13_fnc_lifeSound };
            };
        } else {
            private _q = [call _house] call AIZ13_fnc_lifeOutside;
            if (_q isNotEqualTo []) then {
                [_t, ["Land_WoodPile_F", "Land_JunkPile_F", "Land_Pallets_F", "Land_CinderBlocks_F"] call AIZ13_fnc_pickCls, _q getPos [1.3, random 360], random 360] call AIZ13_fnc_lifeObj;
                private _u = [_t, [AIZ13_workerCls] call AIZ13_fnc_pickCls, _q, random 360, "worker"] call AIZ13_fnc_lifeMan;
                if (!isNull _u) then { [_u] spawn { params ["_u"]; sleep 1; [_u, selectRandom ["kneel", "repair", "civ_idle"]] call AIZ12_fnc_poseUnit }; [_t, "workshop", _q] call AIZ13_fnc_lifeSound };
            };
        };
    };
    // two men talking outside a house
    for "_i" from 1 to (["talkers"] call _n) do {
        private _q = [call _house] call AIZ13_fnc_lifeOutside;
        if (_q isNotEqualTo []) then {
            private _d = random 360;
            {
                private _u = [_t, [AIZ13_civCls] call AIZ13_fnc_pickCls, _q getPos [0.8, _d + _x], _d + _x + 180, "talker"] call AIZ13_fnc_lifeMan;
                if (!isNull _u) then { [_u] spawn { params ["_u"]; sleep 1; [_u, "civ_idle"] call AIZ12_fnc_poseUnit } };
            } forEach [0, 180];
        };
    };
    // walkers: they go about their day between houses (the manager moves them)
    for "_i" from 1 to (((["walkers"] call _n) - (_dead min 3)) max 0) do {
        private _q = [call _house] call AIZ13_fnc_lifeOutside;
        if (_q isNotEqualTo []) then {
            private _u = [_t, [AIZ13_civCls] call AIZ13_fnc_pickCls, _q, random 360, "walker"] call AIZ13_fnc_lifeMan;
            if (!isNull _u) then { (_t get "walk") pushBack _u };
        };
    };
    // animals: dogs and hens in town, goats / sheep at the edge
    if (_o getOrDefault ["animals", true]) then {
        for "_i" from 1 to (["animals"] call _n) do {
            private _edge = _i > 2;
            private _cls = [if (_edge) then { AIZ13_animalEdge } else { AIZ13_animalTown }] call AIZ13_fnc_pickCls;
            private _q = if (_edge) then { [[_c select 0, _c select 1] getPos [_r + 40, random 360], 60, 1.5, true] call AIZ13_fnc_lifeSpot } else { [call _house] call AIZ13_fnc_lifeOutside };
            if (_cls isNotEqualTo "" && {_q isNotEqualTo []}) then {
                private _herd = if (_edge) then { 2 + floor random 3 } else { 1 };
                for "_k" from 1 to _herd do {
                    private _a = createAgent [_cls, _q getPos [random 4, random 360], [], 0, "NONE"];
                    _a setVariable ["AIZ13_life", _t get "id"];
                    (_t get "ents") pushBack _a;
                };
                [_t, if (_edge) then { "goats" } else { if ((toLower _cls) find "hen" >= 0 || {(toLower _cls) find "cock" >= 0}) then { "hens" } else { "dog" } }, _q] call AIZ13_fnc_lifeSound;
            };
        };
    };
    _t set ["state", "active"];
    _t set ["spawned", time];
    count ((_t get "ents") select { _x isKindOf "CAManBase" && {!(_x isKindOf "Animal")} })
};

AIZ13_fnc_lifeDespawn = {
    params ["_t", ["_force", false]];
    private _left = [];
    {
        if (!isNull _x) then {
            if (_force || {!alive _x} || {([getPosATL _x] call AIZ3_fnc_visibleCount) == 0}) then {
                if (_x isKindOf "CAManBase") then {
                    { if (_x getVariable ["AIZ12_used", false]) then { deleteVehicle _x } } forEach (nearestObjects [_x, ["Land_CampingChair_V1_F", "Land_ChairPlastic_F"], 2]);
                };
                if (vehicle _x == _x || {!(_x isKindOf "CAManBase")}) then { deleteVehicle _x } else { _left pushBack _x };
            } else { _left pushBack _x };
        };
    } forEach (_t getOrDefault ["ents", []]);
    _t set ["ents", _left];
    if (_left isEqualTo []) then { _t set ["state", "dormant"]; _t set ["walk", []] };
    count _left
};

// [id, [x,y], radius, level, opts [[key, value]...], mood] -> {ok, id, state, level}
AIZ13_fnc_life = {
    params ["_id", "_pos", ["_r", 250], ["_level", "normal"], ["_opts", []], ["_mood", "calm"]];
    _level = toLower _level;
    if !(_level in keys AIZ13_lifeIdx) exitWith { ["UNKNOWN_LEVEL", [["levels", keys AIZ13_lifeIdx]]] call AIZ13_fnc_fail };
    private _t = AIZ13_towns getOrDefault [_id, createHashMap];
    if (_level == "none") exitWith {
        if (count _t > 0) then { [_t, false] call AIZ13_fnc_lifeDespawn; _t set ["level", "none"] };
        createHashMapFromArray [["ok", true], ["id", _id], ["state", "removed"], ["level", "none"]]
    };
    private _was = _t getOrDefault ["state", ""];
    if (_was == "active" && {((_t get "level") != _level) || {(_t getOrDefault ["mood", "calm"]) != _mood}}) then { [_t, false] call AIZ13_fnc_lifeDespawn; _was = _t get "state" };
    _t set ["id", _id]; _t set ["pos", [_pos select 0, _pos select 1, 0]]; _t set ["r", (_r max 120) min 450];
    _t set ["level", _level]; _t set ["mood", _mood]; _t set ["opts", createHashMapFromArray _opts];
    if (_was isEqualTo "") then { _t set ["state", "dormant"]; _t set ["ents", []]; _t set ["snd", []]; _t set ["walk", []] };
    AIZ13_towns set [_id, _t];
    createHashMapFromArray [["ok", true], ["id", _id], ["state", _t get "state"], ["level", _level], ["mood", _mood]]
};

// [] -> [[id, level, mood, state, people alive, cars, dead civilians, nearest player m], ...]
AIZ13_fnc_lifeStatus = {
    private _out = [];
    {
        private _t = _y;
        private _es = _t getOrDefault ["ents", []];
        _out pushBack [_x, _t get "level", _t getOrDefault ["mood", "calm"], _t get "state",
            { alive _x && {_x isKindOf "CAManBase"} && {!(_x isKindOf "Animal")} } count _es, { _x isKindOf "Car" } count _es,
            _t getOrDefault ["dead", 0], round ([_t get "pos"] call AIZ3_fnc_nearestPlayerDist)];
    } forEach AIZ13_towns;
    _out
};

// ------------------------------------------------------------------ the manager
[] spawn {
    sleep 15;
    while { true } do {
        {
            private _t = _y;
            if ((_t get "level") != "none") then {
                private _d = [_t get "pos"] call AIZ3_fnc_nearestPlayerDist;
                private _st = _t get "state";
                if (_st == "dormant" && {_d < (1100 max ((_t get "r") + 600))}) then {
                    private _n = [_t] call AIZ13_fnc_lifeSpawn;
                    ["life", [["town", _x], ["stage", "spawned"], ["people", _n], ["level", _t get "level"], ["mood", _t getOrDefault ["mood", "calm"]]]] call AIZ12_fnc_ev;
                };
                if (_st == "active" && {_d > 1700}) then {
                    if (([_t] call AIZ13_fnc_lifeDespawn) == 0) then { ["life", [["town", _x], ["stage", "dormant"]]] call AIZ12_fnc_ev };
                };
                if (_st == "active" && {_d < 900}) then {
                    // walkers: a new errand every minute or so
                    {
                        if (alive _x && {!(_x getVariable ["AIZ13_panic", false])} && {!(_x in AIZ12_puppets)} && {(_x getVariable ["AIZ13_role", ""]) == "walker"}
                            && {time > (_x getVariable ["AIZ13_next", 0])}) then {
                            private _bs = (nearestObjects [_t get "pos", ["House"], _t get "r"]) select { count (_x buildingPos -1) >= 2 };
                            if (_bs isNotEqualTo []) then {
                                private _q = [selectRandom _bs] call AIZ13_fnc_lifeOutside;
                                if (_q isNotEqualTo []) then { _x doMove _q };
                            };
                            _x setVariable ["AIZ13_next", time + 45 + random 75];
                        };
                    } forEach (_t getOrDefault ["walk", []]);
                    // the right sound at the right spot, now and then, only when someone is close enough to hear it
                    private _snd = (_t getOrDefault ["snd", []]) select { ([_x select 1] call AIZ3_fnc_nearestPlayerDist) < 220 };
                    if (_snd isNotEqualTo [] && {time > (_t getOrDefault ["sndNext", 0])}) then {
                        private _s = selectRandom _snd;
                        [_s select 0, _s select 1] call AIZ13_fnc_sndAt;
                        _t set ["sndNext", time + 25 + random 50];
                    };
                };
            };
        } forEach AIZ13_towns;
        sleep 8;
    };
};

diag_log "AIZ13: town life loaded";
