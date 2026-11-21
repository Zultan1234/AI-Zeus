/*
    AI Zeus V026 helpers (loaded last, after aizeus25.sqf). From the V025 playtest (2026-11-20):
      AIZ11_fnc_mapDraw (new)  : icons are turned and sized too - "the arrows all pointed north"
      AIZ26_fnc_bedY           : where a pickup/truck bed really is (rays along the carrier) - "the gun was not in the bed"
      AIZ26_fnc_seat           : measures the gap under an attached object and closes it - "it was floating a bit"
      spawn guard              : every new vehicle is damage-proof for its first 8 s - "it exploded" (swapped trucks
                                 spawned into each other); attached objects never take damage
      AIZ26_fnc_skill          : AI aim is human now - "the AI is too accurate" (every 20 s, every AI)
      AIZ26_fnc_paint          : paint a vehicle a colour if it has that paint, and say what it really looks like
      AIZ26_fnc_ambient        : distant firefights / explosions and flybys for immersion (driven by the agent)
      AIZ26_fnc_talkAction     : "Talk to <name>" on a person the players must meet (the meet task needs a real talk)
*/

// ------------------------------------------------------------------ MAP: icons with direction and size
AIZ11_fnc_mapDraw = {
    params ["_list"];
    private _n = 0;
    {
        _x params ["_nm", ["_shape", "ICON"], ["_type", "mil_dot"], ["_color", "ColorBlack"], "_pos", ["_size", [1, 1]], ["_text", ""],
            ["_alpha", 1], ["_brush", "Solid"], ["_dir", 0]];
        if ((_nm find "aiz11_") == 0) then {
            deleteMarker _nm;
            private _m = createMarker [_nm, [_pos select 0, _pos select 1]];
            _m setMarkerShape _shape;
            if (_shape == "ICON") then { _m setMarkerType _type } else { _m setMarkerBrush _brush };
            _m setMarkerSize _size;
            _m setMarkerDir _dir;
            _m setMarkerColor _color;
            _m setMarkerText _text;
            _m setMarkerAlpha _alpha;
            _n = _n + 1;
        };
    } forEach _list;
    createHashMapFromArray [["ok", true], ["drawn", _n]]
};

// ------------------------------------------------------------------ ATTACH: the real bed, and no gap under the object
// [carrier object, object length] -> [y centre of the bed floor, floor z] in the carrier's model space, or [] if no bed found.
// Rays straight down along the carrier's centre line, back to front: the bed is the low flat run at the back.
AIZ26_fnc_bedY = {
    params ["_v", ["_len", 1]];
    private _bb = boundingBoxReal _v;
    private _y0 = ((_bb select 0) select 1) + 0.15; private _y1 = ((_bb select 1) select 1) * 0.3;
    private _top = ((_bb select 1) select 2) + 1; private _bot = ((_bb select 0) select 2) - 0.5;
    private _hits = [];
    for "_y" from _y0 to _y1 step 0.2 do {
        private _h = (lineIntersectsSurfaces [_v modelToWorldWorld [0, _y, _top], _v modelToWorldWorld [0, _y, _bot], objNull, objNull, true, 4, "GEOM", "FIRE"])
            select { (_x select 2) == _v || {(_x select 3) == _v} };
        if (_h isNotEqualTo []) then { _hits pushBack [_y, (_v worldToModel (ASLToAGL ((_h select 0) select 0))) select 2] };
    };
    if ((count _hits) < 3) exitWith { [] };
    // the bed floor: the lowest surface level that runs at least 0.8 m, starting from the back
    private _zs = _hits apply { _x select 1 };
    private _zMax = selectMax _zs;
    private _run = []; private _best = [];
    {
        _x params ["_y", "_z"];
        if (_z < _zMax - 0.35 && {_run isEqualTo [] || {abs (_z - ((_run select 0) select 1)) < 0.2}}) then { _run pushBack _x } else {
            if ((count _run) > (count _best)) then { _best = +_run };
            _run = if (_z < _zMax - 0.35) then { [_x] } else { [] };
        };
    } forEach _hits;
    if ((count _run) > (count _best)) then { _best = +_run };
    if ((count _best) < 4) exitWith { [] };
    private _ys = _best apply { _x select 0 };
    private _yc = ((selectMin _ys) + (selectMax _ys)) / 2;
    private _zc = selectMin (_best apply { _x select 1 });
    [_yc, _zc, (selectMax _ys) - (selectMin _ys)]
};

// [object key] -> {ok, gap (m, before), fixed}: rays down through the attached object; the lowest point of the object
// vs the carrier's surface under it. A gap over 3 cm (or sinking over 5 cm) is closed by moving the object.
AIZ26_fnc_seat = {
    params ["_ok"];
    private _o = [_ok] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { ["NO_OBJECT"] call AIZ24_fnc_fail };
    private _v = attachedTo _o;
    if (isNull _v) exitWith { ["NOT_ATTACHED"] call AIZ24_fnc_fail };
    private _bb = boundingBoxReal _o;
    private _mn = _bb select 0; private _mx = _bb select 1;
    private _gaps = [];
    {
        private _px = (_mn select 0) + ((_mx select 0) - (_mn select 0)) * (_x select 0);
        private _py = (_mn select 1) + ((_mx select 1) - (_mn select 1)) * (_x select 1);
        private _a = _o modelToWorldWorld [_px, _py, (_mx select 2) + 0.5];
        private _b = _o modelToWorldWorld [_px, _py, (_mn select 2) - 2];
        private _h = lineIntersectsSurfaces [_a, _b, objNull, objNull, true, 12, "GEOM", "FIRE"];
        private _onO = _h select { (_x select 2) == _o || {(_x select 3) == _o} };
        private _onV = _h select { (_x select 2) == _v || {(_x select 3) == _v} };
        if ((_onO isNotEqualTo []) && {_onV isNotEqualTo []}) then {
            private _low = selectMin (_onO apply { ((_x select 0) select 2) });
            private _below = (_onV apply { ((_x select 0) select 2) }) select { _x <= _low + 0.3 };
            if (_below isNotEqualTo []) then { _gaps pushBack (_low - (selectMax _below)) };
        };
    } forEach [[0.5, 0.5], [0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]];
    if (_gaps isEqualTo []) exitWith { createHashMapFromArray [["ok", true], ["gap", -1], ["fixed", false], ["note", "could not measure"]] };
    private _gap = selectMin _gaps;                       // the lowest foot decides
    private _fixed = false;
    if (_gap > 0.03 || {_gap < -0.05}) then {
        (_o getVariable ["AIZ24_att", [[0, 0, 0], 0, "normal"]]) params ["_off", "_r0", "_orient"];
        [_o, _v, [_off select 0, _off select 1, (_off select 2) - _gap + 0.01], _r0, _orient] call AIZ24_fnc_place;
        _fixed = true;
    };
    createHashMapFromArray [["ok", true], ["gap", (round (_gap * 100)) / 100], ["fixed", _fixed]]
};

// ------------------------------------------------------------------ SPAWN GUARD (no exploding new vehicles)
if (isNil "AIZ26_guardOn") then {
    AIZ26_guardOn = true;
    addMissionEventHandler ["EntityCreated", {
        params ["_e"];
        if (_e isKindOf "LandVehicle" || {_e isKindOf "Air"} || {_e isKindOf "Ship"}) then {
            _e allowDamage false;
            [_e] spawn { params ["_e"]; sleep 8; if (!isNull _e && {isNull attachedTo _e}) then { _e allowDamage true } };
        };
    }];
};
// ------------------------------------------------------------------ AI SKILL (human aim)
// [accuracy, shake, spot distance] - applied to every AI soldier that is not a player, each 20 s, once per unit
if (isNil "AIZ26_skill") then { AIZ26_skill = [0.18, 0.22, 0.65] };
AIZ26_fnc_skill = {
    params [["_v", AIZ26_skill]];
    AIZ26_skill = _v;
    private _n = 0;
    {
        if (!isPlayer _x && {alive _x} && {(_x getVariable ["AIZ26_sk", []]) isNotEqualTo AIZ26_skill}) then {
            _x setSkill ["aimingAccuracy", AIZ26_skill select 0];
            _x setSkill ["aimingShake", AIZ26_skill select 1];
            _x setSkill ["spotDistance", AIZ26_skill select 2];
            _x setSkill ["aimingSpeed", 0.35];
            _x setVariable ["AIZ26_sk", AIZ26_skill];
            _n = _n + 1;
        };
    } forEach allUnits;
    createHashMapFromArray [["ok", true], ["set", _n], ["skill", AIZ26_skill]]
};
if (isNil "AIZ26_skillLoop") then {
    AIZ26_skillLoop = true;
    [] spawn { while { true } do { sleep 20; [] call AIZ26_fnc_skill } };
};

// ------------------------------------------------------------------ PAINT
// [vehicle key, colour word] -> {ok, painted, looks: [available looks]}
AIZ26_fnc_paint = {
    params ["_k", ["_word", ""]];
    private _v = [_k] call AIZ11_fnc_objOf;
    if (isNull _v) exitWith { ["NO_VEHICLE"] call AIZ24_fnc_fail };
    private _src = "true" configClasses (configFile >> "CfgVehicles" >> typeOf _v >> "TextureSources");
    private _looks = _src apply { [configName _x, getText (_x >> "displayName")] };
    private _w = toLower _word;
    private _hit = _looks select { (toLower (_x select 0) find _w) >= 0 || {(toLower (_x select 1) find _w) >= 0} };
    if (_w != "" && {_hit isNotEqualTo []}) exitWith {
        [_v, [(_hit select 0) select 0, 1]] call BIS_fnc_initVehicle;
        createHashMapFromArray [["ok", true], ["painted", (_hit select 0) select 1], ["looks", _looks apply { _x select 1 }]]
    };
    createHashMapFromArray [["ok", true], ["painted", ""], ["looks", _looks apply { _x select 1 }]]
};

// ------------------------------------------------------------------ AMBIENCE: distant fights, flybys
// [[x,y] centre (the players), "fight"|"boom"|"flyby", flyby class ("" = the side's own), side name, [x,y] to keep away from]
//   -> {ok, what, pos}. An aircraft side with no air of its own gets nothing ("NO_AIR") unless a class is given.
// Sounds of a fight 1.2-2.5 km away, never towards the current objective; a flyby crosses the players' area at 150 m.
AIZ26_fnc_ambient = {
    params ["_c", ["_what", "fight"], ["_cls", ""], ["_sideName", "west"], ["_avoid", []]];
    private _p = [_c select 0, _c select 1, 0];
    private _dirAvoid = if (_avoid isEqualTo []) then { -1 } else { _p getDir [_avoid select 0, _avoid select 1, 0] };
    private _dir = random 360;
    if (_dirAvoid >= 0) then { _dir = _dirAvoid + 90 + random 180 };
    private _far = _p getPos [1200 + random 1300, _dir];
    if (_what == "flyby") exitWith {
        if (_cls == "") then {                            // the side's own aircraft (its faction), else the vanilla one
            private _vk = missionNamespace getVariable [format ["AIZ14_vehicles_%1", toLower _sideName], createHashMap];
            private _l = (_vk getOrDefault ["heli_attack", []]) + (_vk getOrDefault ["plane", []]) + (_vk getOrDefault ["heli", []]);
            _cls = if (_l isNotEqualTo []) then { selectRandom _l } else { "" };
        };
        if (_cls == "") exitWith { ["NO_AIR"] call AIZ24_fnc_fail };
        if !(isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { ["NO_CLASS"] call AIZ24_fnc_fail };
        private _a = _p getPos [3500, _dir]; private _b = _p getPos [3500, _dir + 180];
        [[_a select 0, _a select 1, 150], [_b select 0, _b select 1, 150], 150, "FULL", _cls, [_sideName] call AIZ5_fnc_sideOf] call BIS_fnc_ambientFlyby;
        createHashMapFromArray [["ok", true], ["what", "flyby"], ["cls", _cls], ["from", round _dir]]
    };
    if (surfaceIsWater _far) then { _far = _p getPos [1500, _dir + 180] };
    if (_what == "boom") exitWith {
        [_far] spawn {
            params ["_f"];
            for "_i" from 1 to (2 + floor random 3) do {
                private _q = _f getPos [random 120, random 360];
                private _b = "Sh_82mm_AMOS" createVehicle [_q select 0, _q select 1, 30]; _b setVelocity [0, 0, -80];
                sleep (2 + random 5);
            };
        };
        createHashMapFromArray [["ok", true], ["what", "boom"], ["pos", [round (_far select 0), round (_far select 1)]]]
    };
    // a firefight: a sound source for 40-80 s if the game has one, else bursts of tracer rounds high in the air far away
    private _src = objNull;
    { if (isNull _src && {isClass (configFile >> "CfgVehicles" >> _x)}) then { _src = createSoundSource [_x, _far, [], 0] } } forEach ["Sound_BattlefieldFirefight", "Sound_BattlefieldExplosions"];
    if (!isNull _src) then {
        [_src] spawn { params ["_s"]; sleep (40 + random 40); deleteVehicle _s };
    } else {
        [_far] spawn {
            params ["_f"];
            for "_i" from 1 to 12 do {
                private _q = _f getPos [random 80, random 360];
                private _r = "B_762x51_Tracer_Red" createVehicle [_q select 0, _q select 1, 2];
                _r setVelocity [(random 200) - 100, (random 200) - 100, 120];
                sleep (0.3 + random 2.5);
            };
        };
    };
    createHashMapFromArray [["ok", true], ["what", "fight"], ["pos", [round (_far select 0), round (_far select 1)]], ["sound", !isNull _src]]
};

// ------------------------------------------------------------------ MEET: a real talk
// [person key, title] -> {ok}: hold action "Talk to <name>" (3 s, within 4 m); done -> event action_done (kind talk)
AIZ26_fnc_talkAction = {
    params ["_k", ["_title", "Talk"]];
    private _u = [_k] call AIZ11_fnc_objOf;
    if (isNull _u) exitWith { ["NO_PERSON"] call AIZ24_fnc_fail };
    if (_u getVariable ["AIZ26_talk", false]) exitWith { createHashMapFromArray [["ok", true], ["already", true]] };
    _u setVariable ["AIZ26_talk", true, true];
    _u setVariable ["AIZ26_talkKey", _k, true];
    [_u, [_title, {
        params ["_t", "_caller"];
        if (_t getVariable ["AIZ26_talked", false]) exitWith {};
        _t setVariable ["AIZ26_talked", true, true];
        ["action_done", createHashMapFromArray [["key", _t getVariable ["AIZ26_talkKey", ""]], ["kind", "talk"], ["title", "talk"],
            ["name", name _t], ["by", name _caller]]] remoteExecCall ["AIZ5_fnc_event", 2];
    }, nil, 6, true, true, "", "alive _target && {_this distance _target < 4}", 4]] remoteExec ["addAction", 0, _u];
    _u disableAI "PATH";                                // he waits for them where the task says
    createHashMapFromArray [["ok", true]]
};

true
