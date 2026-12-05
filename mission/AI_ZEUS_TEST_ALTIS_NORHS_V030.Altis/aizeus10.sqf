/*
    AI ZEUS V010 - mission additions (server). Loaded after V9.
      AIZ10_fnc_chatIn        : chat lines relayed from every client, logged ONCE on the server (vehicle/direct chat fix)
      AIZ10_fnc_escort        : a freed hostage / rescued civilian follows a player and gets in and out of vehicles with him
      AIZ10_fnc_hostageMark   : makes a hostage obvious (blindfold, task + marker, calls for help, hint up close)
      AIZ10_fnc_actionCheck   : facts for the action rulebook (who is near, their traits and gear, equipment, mass, fire)
      AIZ10_fnc_groupTask     : LAMBS group behaviours (rush, hunt, creep, garrison, cqb, camp, patrol, assault, retreat,
                                artillery, reset) with vanilla fallbacks when LAMBS is not loaded
      AIZ10_fnc_groupsBrief   : every enemy group's situation, for the tactics officer
      AIZ10 skills            : convoy, road_ambush, ied, minefield, mortar_team, sniper_team, qrf, vehicle_patrol, hvt,
                                downed_aircraft, defend_position, surrender, interrogate, civilian_life
    Every function returns a hashmap with "ok" and, on failure, a "code".
*/
if (!isServer) exitWith {};
if (!isNil "AIZ10_loaded") exitWith {};
AIZ10_loaded = true;
AIZ10_seq = 0;
AIZ10_lambs = isClass (configFile >> "CfgPatches" >> "lambs_wp");
AIZ10_lambsDanger = isClass (configFile >> "CfgPatches" >> "lambs_danger");
diag_log format ["AIZ10: LAMBS waypoints %1, LAMBS danger %2", AIZ10_lambs, AIZ10_lambsDanger];

AIZ10_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };
AIZ10_fnc_xy = { params ["_p"]; [round (_p select 0), round (_p select 1)] };
AIZ10_fnc_p3 = { params ["_p"]; [_p select 0, _p select 1, 0] };
AIZ10_fnc_owned = {
    params ["_o"];
    _o setVariable ["AIZ5_owned", true];
    { _x addCuratorEditableObjects [[_o], true] } forEach allCurators;
    _o
};

// ================================================================== chat relay
if (isNil "AIZ10_chatSeen") then { AIZ10_chatSeen = createHashMap };
AIZ10_fnc_chatIn = {
    params ["_who", "_text", ["_channel", -1], ["_st", 0], ["_isPl", 0], ["_inVeh", 0]];
    private _k = format ["%1|%2", _who, _text];
    if (diag_tickTime - (AIZ10_chatSeen getOrDefault [_k, -99]) < 2) exitWith {};
    AIZ10_chatSeen set [_k, diag_tickTime];
    if (count AIZ10_chatSeen > 300) then { AIZ10_chatSeen = createHashMap };
    diag_log format ["AIZEUS_CHAT %1|%2|%3|%4|%5|%6", _who, _text, _channel, _st, _isPl, _inVeh];
};

// ================================================================== escort (boarding fix)
// empty seats a passenger may take, best first: cargo, then personal turrets (FFV), then other turrets. Never the driver.
AIZ10_fnc_freeSeats = {
    params ["_v"];
    private _all = (fullCrew [_v, "", true]) select { isNull (_x select 0) };
    private _cargo = _all select { (toLower (_x select 1)) == "cargo" };
    private _ffv = _all select { (toLower (_x select 1)) == "turret" && {_x select 4} };
    private _tur = _all select { (toLower (_x select 1)) in ["turret", "gunner", "commander"] && {!(_x select 4)} };
    _cargo + _ffv + _tur
};

// put _u into the first free seat of _v right now
AIZ10_fnc_seatNow = {
    params ["_u", "_v"];
    private _seats = [_v] call AIZ10_fnc_freeSeats;
    if (_seats isEqualTo []) exitWith { false };
    private _s = _seats select 0;
    switch (toLower (_s select 1)) do {
        case "cargo": { [_u, [_v, _s select 2]] remoteExec ["moveInCargo", _u] };
        case "gunner": { [_u, _v] remoteExec ["moveInGunner", _u] };
        case "commander": { [_u, _v] remoteExec ["moveInCommander", _u] };
        default { [_u, [_v, _s select 3]] remoteExec ["moveInTurret", _u] };
    };
    true
};

// [unit, player] - follow the player; board his vehicle when he gets in (walk if close, seat after 15 s), leave it with him
AIZ10_fnc_escort = {
    params ["_u", "_pl"];
    if (isNull _u || {isNull _pl} || {!alive _u}) exitWith { ["NO_UNIT_OR_PLAYER"] call AIZ10_fnc_fail };
    _u setVariable ["AIZ9_follow", false];
    _u setVariable ["AIZ10_escort", _pl, true];
    if (animationState _u find "acts_aidlpsitmstpssur" >= 0) then { [_u, ""] remoteExec ["switchMove", 0, _u] };
    // V011: the unit may be local to a player (a freed hostage joins his group) - local-argument commands go
    // through remoteExec. allowGetIn takes an ARRAY of units (V010 called it on one unit and every boarding crashed).
    { [_u, _x] remoteExec ["enableAI", _u] } forEach ["MOVE", "PATH", "ANIM"];
    [[_u], true] remoteExec ["allowGetIn", _u];
    [_u, "UP"] remoteExec ["setUnitPos", _u];
    [_u, _pl] spawn {
        params ["_u", "_pl"];
        private _waitT = -1;
        private _fullSaid = false;
        while { alive _u && {alive _pl} && {(_u getVariable ["AIZ10_escort", objNull]) isEqualTo _pl} } do {
            private _pv = vehicle _pl;
            private _uv = vehicle _u;
            if (_pv != _pl) then {
                if (_uv != _pv) then {
                    if (_uv != _u) then { [_u] remoteExec ["unassignVehicle", _u]; [_u] remoteExec ["moveOut", _u] };
                    if (([_pv] call AIZ10_fnc_freeSeats) isEqualTo []) then {
                        if (!_fullSaid) then {
                            _fullSaid = true;
                            [format ["%1 can't get in - %2 is full.", _u getVariable ["AIZ5_name", name _u], [_pv] call AIZ5_fnc_dispName]] remoteExec ["hint", _pl];
                        };
                    } else {
                        _fullSaid = false;
                        private _d = _u distance _pv;
                        if (_waitT < 0) then {
                            _waitT = time;
                            [_u, _pv] remoteExec ["assignAsCargo", _u];
                            [[_u], true] remoteExec ["orderGetIn", _u];
                            if (_d > 25) then { [_u, getPosATL _pv] remoteExec ["doMove", _u] };
                        };
                        // boarding takes too long (AI pathing, turret seats, a different group): seat them if close
                        if (time - _waitT > 15) then {
                            if (_d < 12) then { [_u, _pv] call AIZ10_fnc_seatNow } else { [_u, getPosATL _pv] remoteExec ["doMove", _u] };
                            _waitT = -1;
                        };
                    };
                } else { _waitT = -1 };
            } else {
                _waitT = -1;
                if (_uv != _u) then {
                    if (speed _uv < 3) then { [_u] remoteExec ["unassignVehicle", _u]; [[_u], false] remoteExec ["orderGetIn", _u]; [_u] remoteExec ["moveOut", _u] };
                } else {
                    if (_u distance _pl > 6) then {
                        if (group _u == group _pl) then { [_u, _pl] remoteExec ["doFollow", _u] } else { [_u, getPosATL _pl] remoteExec ["doMove", _u] };
                    };
                };
            };
            sleep 2;
        };
    };
    createHashMapFromArray [["ok", true], ["npc", [_u, "N"] call AIZ5_fnc_key], ["name", _u getVariable ["AIZ5_name", name _u]], ["player", name _pl]]
};

// ================================================================== clear hostage
AIZ10_hostageLines = ["Help! In here!", "Please... is someone there? Help me!", "Over here! Don't leave me!", "Help! They're keeping me in here!"];
AIZ10_hostageLook = createHashMapFromArray [
    ["civilian", "a civilian man in a polo shirt"], ["woman", "a civilian woman"], ["journalist", "a journalist in a press vest"],
    ["pilot", "a pilot in a flight suit"], ["soldier", "a NATO soldier, unarmed"], ["aid_worker", "an aid worker in an IDAP vest"]
];

// [hostage, building, kind] -> {ok, task, description}
AIZ10_fnc_hostageMark = {
    params ["_h", "_b", ["_kind", "civilian"]];
    if (isNull _h) exitWith { ["NO_HOSTAGE"] call AIZ10_fnc_fail };
    private _name = _h getVariable ["AIZ5_name", name _h];
    // look: blindfolded, no hat - nobody else in town looks like this
    private _bf = ["G_Blindfold_01_black_F", "G_Blindfold_01_white_F"] select { isClass (configFile >> "CfgGlasses" >> _x) };
    removeHeadgear _h;
    if (_bf isNotEqualTo []) then { removeGoggles _h; _h addGoggles (_bf select 0) };
    // no other civilians in the same building (they were confused with the hostage)
    if (!isNull _b) then {
        {
            if (_x != _h && {!isPlayer _x} && {(side group _x) == civilian} && {(_x distance _b) < ((sizeOf typeOf _b) / 2 + 2)}) then {
                deleteVehicle _x;
            };
        } forEach (allUnits select { (_x distance _b) < 40 });
    };
    private _look = AIZ10_hostageLook getOrDefault [toLower _kind, "a civilian"];
    private _where = if (isNull _b) then { "a building" } else { format ["a %1", [_b] call AIZ9_fnc_bcat] };
    private _desc = format ["%1 - %2, blindfolded, held in %3. Free them (hold SPACE next to them) and bring them to safety.", _name, _look, _where];
    AIZ10_seq = AIZ10_seq + 1;
    private _tid = format ["aiz10_hostage_%1", AIZ10_seq];
    private _pos = if (isNull _b) then { getPosATL _h } else { getPosATL _b };
    [call AIZ3_fnc_playerSide, _tid, [_desc, format ["Rescue %1", _name], ""], [_pos select 0, _pos select 1, 0], "CREATED", 1, true, "help", true]
        call BIS_fnc_taskCreate;
    _h setVariable ["AIZ10_task", _tid];
    _h setVariable ["AIZ10_desc", _desc];
    _h setVariable ["AIZ10_buildingPos", _pos];
    [_h] spawn {
        params ["_h"];
        private _nextCall = 0;
        private _hinted = [];
        private _tid = _h getVariable ["AIZ10_task", ""];
        private _name = _h getVariable ["AIZ5_name", name _h];
        private _bp = _h getVariable ["AIZ10_buildingPos", getPosATL _h];
        while { alive _h && {!(_h getVariable ["AIZ10_rescued", false])} } do {
            if !(_h getVariable ["AIZ9_done", false]) then {
                private _near = allPlayers select { alive _x && {(_x distance _h) < 25} };
                if (_near isNotEqualTo [] && {time > _nextCall}) then {
                    _nextCall = time + 25;
                    { [format ["%1 (hostage): %2", _name, selectRandom AIZ10_hostageLines]] remoteExec ["systemChat", _x] } forEach (allPlayers select { (_x distance _h) < 35 });
                    [_h] spawn { params ["_h"]; _h setRandomLip true; sleep 2; _h setRandomLip false };
                };
                {
                    if (!(_x in _hinted) && {(_x distance _h) < 5}) then {
                        _hinted pushBack _x;
                        [format ["This is %1, the hostage. Hold SPACE next to them to free them.", _name]] remoteExec ["hint", _x];
                    };
                } forEach allPlayers;
            } else {
                // freed: rescued once they are far from the building, or back at base
                private _base = call AIZ5_fnc_base;
                if ((_h distance2D _bp) > 800 || {(_h distance2D [_base select 0, _base select 1, 0]) < 150}) then {
                    _h setVariable ["AIZ10_rescued", true, true];
                    if (_tid isNotEqualTo "") then { [_tid, "SUCCEEDED"] call BIS_fnc_taskSetState };
                    ["hostage_rescued", createHashMapFromArray [["key", [_h, "N"] call AIZ5_fnc_key], ["name", _name],
                        ["pos", [getPosATL _h] call AIZ10_fnc_xy]]] call AIZ5_fnc_event;
                };
            };
            sleep 2;
        };
        if (!alive _h && {_tid isNotEqualTo ""}) then {
            [_tid, "FAILED"] call BIS_fnc_taskSetState;
            ["hostage_died", createHashMapFromArray [["key", [_h, "N"] call AIZ5_fnc_key], ["name", _name]]] call AIZ5_fnc_event;
        };
    };
    createHashMapFromArray [["ok", true], ["task", _tid], ["description", _desc]]
};

// called by AIZ9_fnc_actionDone when a player frees a hostage
AIZ10_fnc_onFreed = {
    params ["_h", "_caller"];
    private _tid = _h getVariable ["AIZ10_task", ""];
    if (_tid isNotEqualTo "") then {
        [_tid, [format ["%1 is free. Bring them to safety (back to base, or at least 800 m away).", _h getVariable ["AIZ5_name", name _h]],
            format ["Extract %1", _h getVariable ["AIZ5_name", name _h]], ""]] call BIS_fnc_taskSetDescription;
        [_tid, "ASSIGNED"] call BIS_fnc_taskSetState;
    };
    removeGoggles _h;
    if (!isNull _caller) then { [_h, _caller] call AIZ10_fnc_escort };
};

diag_log "AIZ10: rescue functions loaded";

// ================================================================== action facts (for the action rulebook)
// enemies that know about the player within 300 m = under fire (no engine command needed)
AIZ10_fnc_underFire = {
    params ["_p"];
    private _ps = side group _p;
    ({ alive _x && {((side group _x) getFriend _ps) < 0.6} && {(side group _x) != civilian} && {(_x knowsAbout _p) > 1.5} }
        count (_p nearEntities [["CAManBase", "LandVehicle"], 300])) > 0
};

AIZ10_fnc_vehKind = {
    params ["_v"];
    switch (true) do {
        case (_v isKindOf "Helicopter"): { "helicopter" };
        case (_v isKindOf "Plane"): { "plane" };
        case (_v isKindOf "Ship"): { "boat" };
        case (_v isKindOf "Tank"): { "tank" };
        case (_v isKindOf "Truck_F" || {_v isKindOf "Truck"}): { "truck" };
        case (_v isKindOf "StaticWeapon"): { "static" };
        default { "car" };
    };
};

// [playerName, radius] -> {ok, player, inVehicle, underFire, players[], vehicles[], objects[]}
AIZ10_fnc_actionCheck = {
    params ["_name", ["_r", 15]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ10_fnc_fail };
    private _items = { params ["_u"]; (items _u) + (assignedItems _u) + (magazines _u) + [backpack _u] };
    private _pls = (allPlayers select { alive _x && {(_x distance _p) <= 10} }) apply {
        private _it = [_x] call _items;
        createHashMapFromArray [
            ["name", name _x], ["dist", round (_x distance _p)], ["self", _x == _p],
            ["Engineer", _x getUnitTrait "Engineer"], ["Medic", _x getUnitTrait "Medic"],
            ["ExplosiveSpecialist", _x getUnitTrait "ExplosiveSpecialist"], ["UAVHacker", _x getUnitTrait "UAVHacker"],
            ["ToolKit", "ToolKit" in _it], ["Medikit", "Medikit" in _it], ["FirstAidKit", "FirstAidKit" in _it],
            ["MineDetector", "MineDetector" in _it],
            ["explosives", { (toLower _x) find "charge" >= 0 || {(toLower _x) find "satchel" >= 0} } count (magazines _x)],
            ["damage", (round ((damage _x) * 100)) / 100]]
    };
    private _vs = ((_p nearEntities [["LandVehicle", "Air", "Ship", "StaticWeapon"], 40 max _r]) select { alive _x }) apply {
        createHashMapFromArray [
            ["key", [_x, "V"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName], ["kind", [_x] call AIZ10_fnc_vehKind],
            ["dist", round (_x distance _p)], ["mass", round (getMass _x)], ["damage", (round ((damage _x) * 100)) / 100],
            ["fuel", (round ((fuel _x) * 100)) / 100], ["upright", (round (((vectorUp _x) select 2) * 100)) / 100],
            ["canMove", canMove _x], ["crew", { alive _x } count (crew _x)], ["mine", _x == vehicle _p],
            ["repair", (getRepairCargo _x) > 0], ["fuelSource", (getFuelCargo _x) > 0], ["ammoSource", (getAmmoCargo _x) > 0],
            ["inWater", surfaceIsWater (getPosATL _x)]]
    };
    private _objs = ((nearestObjects [_p, ["ThingX", "ReammoBox_F", "Land_Suitcase_F", "Land_Sack_F", "StaticWeapon"], _r]) select { !(_x isKindOf "CAManBase") }) apply {
        createHashMapFromArray [["key", [_x, "T"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName], ["dist", round (_x distance _p)],
            ["mass", round (getMass _x)], ["kind", if (_x isKindOf "ReammoBox_F") then {"crate"} else {"object"}],
            ["ammoSource", (getAmmoCargo _x) > 0], ["fuelSource", (getFuelCargo _x) > 0 || {(toLower typeOf _x) find "fuel" >= 0}]]
    };
    {
        _objs pushBack createHashMapFromArray [["key", [_x, "T"] call AIZ5_fnc_key], ["name", getText (configFile >> "CfgAmmo" >> typeOf _x >> "displayName")],
            ["dist", round (_x distance _p)], ["mass", 0], ["kind", "mine"]];
    } forEach (allMines select { (_x distance _p) <= _r });
    {
        _objs pushBack createHashMapFromArray [["key", [_x, "T"] call AIZ5_fnc_key], ["name", [_x] call AIZ5_fnc_dispName],
            ["dist", round (_x distance _p)], ["mass", 0], ["kind", "terminal"]];
    } forEach ((nearestObjects [_p, ["Land_DataTerminal_01_F", "Land_Laptop_unfolded_F", "Land_Laptop_device_F", "Land_Laptop_F"], _r]));
    private _hurt = ((_p nearEntities ["CAManBase", 6]) select { alive _x && {damage _x > 0.1} }) apply {
        createHashMapFromArray [["key", [_x, "N"] call AIZ5_fnc_key], ["name", _x getVariable ["AIZ5_name", name _x]],
            ["dist", round (_x distance _p)], ["damage", (round ((damage _x) * 100)) / 100], ["player", isPlayer _x]]
    };
    createHashMapFromArray [["ok", true], ["player", name _p], ["side", str (side group _p)], ["inVehicle", vehicle _p != _p],
        ["underFire", [_p] call AIZ10_fnc_underFire], ["players", _pls], ["vehicles", _vs select [0, 8]], ["objects", _objs select [0, 10]],
        ["wounded", _hurt select [0, 4]], ["pos", [getPosATL _p] call AIZ10_fnc_xy], ["dir", round (getDir _p)]]
};

// the effect of an action, once the rules allowed it and the time has passed
// [kind, playerName, targetKey, extra] -> {ok, text}
AIZ10_fnc_actionDo = {
    params ["_kind", "_name", ["_tk", ""], ["_extra", []]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ10_fnc_fail };
    private _t = if (_tk isEqualTo "") then { objNull } else { [_tk] call AIZ5_fnc_obj };
    if (_t isEqualType grpNull) then { _t = leader _t };
    private _res = "";
    switch (toLower _kind) do {
        case "place": {
            _extra params [["_cls", ""], ["_dirOff", 0]];
            if (!isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { _res = "NO_CLASS" };
            private _pos = _p getPos [2.5, getDir _p];
            private _o = createVehicle [_cls, _pos, [], 0, "CAN_COLLIDE"];
            _o setDir ((getDir _p) + _dirOff);
            _o setPosATL [_pos select 0, _pos select 1, 0];
            [_o] call AIZ10_fnc_owned;
            _res = format ["placed %1 (%2)", [_o] call AIZ5_fnc_dispName, [_o, "V"] call AIZ5_fnc_key];
        };
        case "repair": { if (isNull _t) exitWith { _res = "NO_TARGET" }; _t setDamage 0; _res = "repaired" };
        case "refuel": { if (isNull _t) exitWith { _res = "NO_TARGET" }; [_t, 1] remoteExec ["setFuel", _t]; _res = "refuelled" };
        case "rearm": { if (isNull _t) exitWith { _res = "NO_TARGET" }; [_t, 1] remoteExec ["setVehicleAmmo", _t]; _res = "rearmed" };
        case "flip": {
            if (isNull _t) exitWith { _res = "NO_TARGET" };
            private _pa = getPosATL _t;
            _t setVectorUp (surfaceNormal _pa);
            _t setPosATL [_pa select 0, _pa select 1, 0.4];
            _res = "flipped";
        };
        case "push": {
            if (isNull _t) exitWith { _res = "NO_TARGET" };
            private _d = _p getDir _t;
            [_t, [sin _d * 3, cos _d * 3, 0.5]] remoteExec ["setVelocity", _t];
            _res = "pushed";
        };
        case "heal": {
            if (isNull _t) then { _t = _p };
            _extra params [["_to", 0]];
            if (_to <= 0 && {!isNil "AIZ29_fnc_heal"}) then { [_t] call AIZ29_fnc_heal } else { [_t, _to] remoteExec ["setDamage", _t] };
            _res = if (_to <= 0) then { "fully treated" } else { "patched up" };
        };
        case "plant": {
            if (isNull _t) exitWith { _res = "NO_TARGET" };
            { ["Charge set - 10 seconds! Get clear!"] remoteExec ["hint", _x] } forEach (allPlayers select { (_x distance _t) < 60 });
            [_t] spawn {
                params ["_t"];
                sleep 10;
                private _c = createVehicle ["DemoCharge_Remote_Ammo_Scripted", getPosATL _t, [], 0, "CAN_COLLIDE"];
                _c setDamage 1;
                if (!isNull _t && {!(_t isKindOf "CAManBase")}) then { _t setDamage 1 };
            };
            _res = "charge set (10 s)";
        };
        case "defuse": {
            if (isNull _t) exitWith { _res = "NO_TARGET" };
            _extra params [["_ok", true]];
            if (_ok) then { deleteVehicle _t; _res = "defused" } else { _t setDamage 1; _res = "it went off" };
        };
        case "fortify": {
            private _cls = (["Land_BagFence_Round_F", "Land_BagFence_Long_F"] select { isClass (configFile >> "CfgVehicles" >> _x) }) param [0, ""];
            if (_cls isEqualTo "") exitWith { _res = "NO_CLASS" };
            private _pos = _p getPos [2, getDir _p];
            private _o = createVehicle [_cls, _pos, [], 0, "CAN_COLLIDE"];
            _o setDir (getDir _p);
            [_o] call AIZ10_fnc_owned;
            _res = "sandbag position built";
        };
        case "hack": { if (isNull _t) exitWith { _res = "NO_TARGET" }; _res = "data downloaded" };
        default { _res = "" };
    };
    if (_res in ["NO_TARGET", "NO_CLASS", ""]) exitWith { [if (_res isEqualTo "") then {"UNKNOWN_KIND"} else {_res}] call AIZ10_fnc_fail };
    createHashMapFromArray [["ok", true], ["text", _res]]
};

// [id, playerName, seconds, kind, targetKey, extra, chance] - "stay close for N s"; aborts if the player moves away or
// goes down; the risky roll happens at the end. Result as event "action_result".
AIZ10_fnc_timedAction = {
    params ["_id", "_name", ["_sec", 5], "_kind", ["_tk", ""], ["_extra", []], ["_chance", -1]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ10_fnc_fail };
    [_id, _p, _sec, _kind, _tk, _extra, _chance] spawn {
        params ["_id", "_p", "_sec", "_kind", "_tk", "_extra", "_chance"];
        private _start = getPosATL _p;
        private _t0 = time;
        private _abort = "";
        while { time - _t0 < _sec } do {
            if (!alive _p || {lifeState _p == "INCAPACITATED"}) exitWith { _abort = "you went down" };
            if ((_p distance2D _start) > 5) exitWith { _abort = "you moved away" };
            private _left = ceil (_sec - (time - _t0));
            if (_left > 0 && {_left % 5 == 0 || _left <= 3}) then { [format ["Working... %1 s", _left]] remoteExec ["hintSilent", _p] };
            sleep 1;
        };
        private _ok = true;
        private _txt = "";
        if (_abort isEqualTo "") then {
            if (_chance >= 0) then { _ok = (random 1) < _chance };
            if (_kind == "defuse") then { _extra = [_ok] };
            if (_ok || {_kind == "defuse"}) then {
                private _r = [_kind, name _p, _tk, _extra] call AIZ10_fnc_actionDo;
                _txt = _r getOrDefault ["text", _r getOrDefault ["code", "?"]];
                if !(_r getOrDefault ["ok", false]) then { _ok = false };
            };
        };
        [""] remoteExec ["hintSilent", _p];
        ["action_result", createHashMapFromArray [["id", _id], ["player", name _p], ["kind", _kind], ["ok", _ok && {_abort isEqualTo ""}],
            ["abort", _abort], ["text", _txt], ["rolled", _chance >= 0]]] call AIZ5_fnc_event;
    };
    createHashMapFromArray [["ok", true], ["id", _id]]
};

// ================================================================== request helpers (checked shortcut)
// [vehicleKeys[], playerName] -> [[key, alive, dist], ...]
AIZ10_fnc_vehStatus = {
    params ["_keys", ["_name", ""]];
    private _p = [_name] call AIZ5_fnc_player;
    _keys apply {
        private _v = [_x] call AIZ5_fnc_obj;
        [_x, !isNull _v && {alive _v}, if (isNull _v || {isNull _p}) then { -1 } else { round (_v distance _p) }]
    }
};

// [playerName, role, count] friendly soldiers of the player's side join his group, right behind him
AIZ10_roleClasses = createHashMapFromArray [
    ["west", createHashMapFromArray [["rifleman", "B_Soldier_F"], ["medic", "B_medic_F"], ["engineer", "B_engineer_F"], ["at", "B_soldier_LAT_F"],
        ["mg", "B_soldier_AR_F"], ["marksman", "B_soldier_M_F"], ["sniper", "B_sniper_F"]]],
    ["east", createHashMapFromArray [["rifleman", "O_Soldier_F"], ["medic", "O_medic_F"], ["engineer", "O_engineer_F"], ["at", "O_Soldier_LAT_F"],
        ["mg", "O_Soldier_AR_F"], ["marksman", "O_soldier_M_F"], ["sniper", "O_sniper_F"]]],
    ["guer", createHashMapFromArray [["rifleman", "I_soldier_F"], ["medic", "I_medic_F"], ["engineer", "I_engineer_F"], ["at", "I_Soldier_LAT_F"],
        ["mg", "I_Soldier_AR_F"], ["marksman", "I_Soldier_M_F"], ["sniper", "I_Sniper_F"]]]
];
AIZ10_fnc_giveUnits = {
    params ["_name", ["_role", "rifleman"], ["_n", 1]];
    private _p = [_name] call AIZ5_fnc_player;
    if (isNull _p) exitWith { ["PLAYER_NOT_FOUND"] call AIZ10_fnc_fail };
    private _sk = toLower str (side group _p);
    private _tbl = AIZ10_roleClasses getOrDefault [_sk, AIZ10_roleClasses get "west"];
    private _cls = _tbl getOrDefault [toLower _role, _tbl get "rifleman"];
    if (!isClass (configFile >> "CfgVehicles" >> _cls)) exitWith { ["NO_CLASS"] call AIZ10_fnc_fail };
    private _made = [];
    for "_i" from 1 to ((_n max 1) min 4) do {
        private _pos = _p getPos [6 + _i, (getDir _p) + 180];
        private _u = (group _p) createUnit [_cls, _pos, [], 2, "NONE"];
        [_u] joinSilent (group _p);
        [_u] call AIZ10_fnc_owned;
        _made pushBack ([_u, "N"] call AIZ5_fnc_key);
    };
    createHashMapFromArray [["ok", true], ["units", _made], ["class", _cls]]
};

diag_log "AIZ10: action and request functions loaded";

// ================================================================== tactics (LAMBS behaviours, vanilla fallback)
AIZ10_fnc_grp = {
    params ["_k"];
    private _g = [_k] call AIZ8_fnc_target;
    if (_g isEqualType objNull) then { _g = if (isNull _g) then { grpNull } else { group _g } };
    _g
};

AIZ10_fnc_clearWps = {
    params ["_g"];
    for "_i" from (count waypoints _g - 1) to 0 step -1 do { deleteWaypoint [_g, _i] };
};

AIZ10_fnc_vanillaWp = {
    params ["_g", "_pos", ["_type", "MOVE"], ["_beh", "AWARE"], ["_speed", "NORMAL"], ["_combat", "YELLOW"], ["_form", "WEDGE"]];
    [_g] call AIZ10_fnc_clearWps;
    _g setBehaviour _beh;
    _g setSpeedMode _speed;
    _g setCombatMode _combat;
    _g setFormation _form;
    private _wp = _g addWaypoint [[_pos select 0, _pos select 1, 0], 10];
    _wp setWaypointType _type;
    _wp setWaypointCompletionRadius 30;
    _g setCurrentWaypoint _wp;
};

// [groupKey, task, [x,y], radius] task: rush hunt creep garrison cqb camp patrol assault retreat artillery reset
AIZ10_fnc_groupTask = {
    params ["_k", ["_task", "hunt"], ["_pos", []], ["_r", 300]];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ10_fnc_fail };
    if (({ alive _x } count units _g) == 0) exitWith { ["GROUP_DEAD"] call AIZ10_fnc_fail };
    if (({ isPlayer _x } count units _g) > 0) exitWith { ["PLAYER_GROUP"] call AIZ10_fnc_fail };
    private _lead = leader _g;
    if (_pos isEqualTo []) then { _pos = getPosATL _lead };
    private _p3 = [_pos select 0, _pos select 1, 0];
    _task = toLower _task;
    private _via = if (AIZ10_lambs) then { "lambs" } else { "vanilla" };
    // the previous behaviour stops first (units with PATH disabled by a garrison get it back for moving tasks)
    if (AIZ10_lambs) then { [_g, true, true] call lambs_wp_fnc_taskReset } else { [_g] call AIZ10_fnc_clearWps };
    if !(_task in ["garrison", "camp", "reset", "artillery"]) then { { _x enableAI "PATH"; _x doFollow (leader _g) } forEach units _g };
    switch (_task) do {
        case "rush": { if (AIZ10_lambs) then { [_g, _r, 15, [], [], true] spawn lambs_wp_fnc_taskRush } else {
            [_g, _p3, "SAD", "AWARE", "FULL", "RED", "WEDGE"] call AIZ10_fnc_vanillaWp } };
        case "hunt": { if (AIZ10_lambs) then { [_g, _r, 20, [], [], true, false, 1] spawn lambs_wp_fnc_taskHunt } else {
            [_g, _p3, "SAD", "AWARE", "LIMITED", "RED", "STAG COLUMN"] call AIZ10_fnc_vanillaWp } };
        case "creep": { if (AIZ10_lambs) then { [_g, _r, 20, [], [], true] spawn lambs_wp_fnc_taskCreep } else {
            [_g, _p3, "SAD", "STEALTH", "LIMITED", "GREEN", "LINE"] call AIZ10_fnc_vanillaWp } };
        case "garrison": { if (AIZ10_lambs) then { [_g, _p3, _r min 80, [], false, true, -2, false] spawn lambs_wp_fnc_taskGarrison } else {
            [_g, _p3] call BIS_fnc_taskDefend } };
        case "cqb": { if (AIZ10_lambs) then { [_g, _p3, _r min 80, 21, [], false] spawn lambs_wp_fnc_taskCQB } else {
            [_g, _p3, "SAD", "COMBAT", "NORMAL", "RED", "FILE"] call AIZ10_fnc_vanillaWp } };
        case "camp": { if (AIZ10_lambs) then { [_g, _p3, _r min 80, [], false, true] spawn lambs_wp_fnc_taskCamp } else {
            [_g, _p3] call BIS_fnc_taskDefend } };
        case "patrol": { if (AIZ10_lambs) then { [_g, _p3, _r, 4, [], true, false, false] spawn lambs_wp_fnc_taskPatrol } else {
            [_g, _p3, _r] call BIS_fnc_taskPatrol } };
        case "assault": { if (AIZ10_lambs) then { [_g, _p3, false, 15, 3, false] spawn lambs_wp_fnc_taskAssault } else {
            [_g, _p3, "MOVE", "AWARE", "NORMAL", "RED", "WEDGE"] call AIZ10_fnc_vanillaWp;
            private _wp2 = _g addWaypoint [_p3, 20]; _wp2 setWaypointType "SAD" } };
        case "retreat": { if (AIZ10_lambs) then { [_g, _p3, true, 20, 3, false] spawn lambs_wp_fnc_taskAssault } else {
            [_g, _p3, "MOVE", "AWARE", "FULL", "GREEN", "COLUMN"] call AIZ10_fnc_vanillaWp } };
        case "artillery": { if (AIZ10_lambs) then { [side _g, _p3, _lead, 4, 80] spawn lambs_wp_fnc_taskArtillery } else {
            private _v = vehicle _lead;
            if (_v != _lead && {(getArtilleryAmmo [_v]) isNotEqualTo []}) then { _v doArtilleryFire [_p3, (getArtilleryAmmo [_v]) select 0, 4] } else { _via = "none" } } };
        case "reset": {};
        default { _via = "unknown" };
    };
    if (_via in ["none", "unknown"]) exitWith { [if (_via == "none") then {"NO_ARTILLERY"} else {"UNKNOWN_TASK"}] call AIZ10_fnc_fail };
    _g setVariable ["AIZ10_task", _task];
    _g setVariable ["AIZ10_taskT", time];
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["task", _task], ["via", _via]]
};

// every hostile AI group near the players + what the players are doing -> for the tactics officer ($0, code decides)
AIZ10_fnc_groupsBrief = {
    params [["_range", 2500]];
    private _ps = call AIZ3_fnc_playerSide;
    private _pls = allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} };
    if (_pls isEqualTo []) exitWith { createHashMapFromArray [["ok", true], ["players", []], ["groups", []]] };
    private _plInfo = _pls apply {
        private _eye = eyePos _x;
        private _roof = (lineIntersectsSurfaces [_eye, _eye vectorAdd [0, 0, 12], _x, vehicle _x]) isNotEqualTo [];
        private _b = nearestBuilding _x;
        createHashMapFromArray [["name", name _x], ["pos", [getPosATL _x] call AIZ10_fnc_xy], ["indoors", _roof && {!isNull _b} && {(_x distance _b) < 15}],
            ["building", if (_roof && {!isNull _b}) then { [getPosATL _b] call AIZ10_fnc_xy } else { [] }],
            ["speed", round (speed (vehicle _x))], ["stance", stance _x], ["inVehicle", vehicle _x != _x],
            ["damage", (round ((damage _x) * 100)) / 100], ["down", lifeState _x == "INCAPACITATED"]]
    };
    private _out = [];
    {
        private _g = _x;
        private _alive = (units _g) select { alive _x };
        if (_alive isNotEqualTo [] && {!((side _g) in [civilian, sideLogic])} && {((side _g) getFriend _ps) < 0.6}
            && {({ isPlayer _x } count units _g) == 0}) then {
            private _l = leader _g;
            private _near = [_pls, [_l], { _input0 distance _x }, "ASCEND"] call BIS_fnc_sortBy;
            private _np = _near select 0;
            private _d = _l distance _np;
            if (_d < _range) then {
                private _size = _g getVariable ["AIZ10_size", -1];
                if (_size < 0) then { _size = count units _g; _g setVariable ["AIZ10_size", _size] };
                private _v = vehicle _l;
                _out pushBack createHashMapFromArray [
                    ["key", [_g, "P"] call AIZ5_fnc_key], ["pos", [getPosATL _l] call AIZ10_fnc_xy], ["alive", count _alive], ["size", _size],
                    ["dist", round _d], ["nearest", name _np], ["contact", (_alive findIf { (_x knowsAbout _np) > 1.5 }) >= 0],
                    ["combat", behaviour _l == "COMBAT"], ["vehicle", if (_v != _l) then { [_v] call AIZ10_fnc_vehKind } else { "" }],
                    ["static", ((_alive select { !(_x checkAIFeature "PATH") }) isNotEqualTo [])],
                    ["task", _g getVariable ["AIZ10_task", ""]], ["taskAge", round (time - (_g getVariable ["AIZ10_taskT", -999]))],
                    ["hold", (_g getVariable ["AIZ10_holdUntil", -1]) > time],
                    ["damage", (round (((_alive apply { damage _x }) call BIS_fnc_arithmeticMean) * 100)) / 100]];
            };
        };
    } forEach allGroups;
    createHashMapFromArray [["ok", true], ["lambs", AIZ10_lambs], ["players", _plInfo], ["groups", _out select [0, 30]]]
};

// [groupKey, seconds] - the tactics officer leaves this group alone (Director / operator orders)
AIZ10_fnc_holdGroup = {
    params ["_k", ["_s", 300]];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ10_fnc_fail };
    _g setVariable ["AIZ10_holdUntil", time + _s];
    createHashMapFromArray [["ok", true]]
};

diag_log "AIZ10: tactics functions loaded";

// ================================================================== decoration v2: more templates for the ambience officer
// same format as AIZ9_templates: [class, [right, forward, z], dirOffset, mode]; classes that don't exist are skipped
{ AIZ9_templates set [_x select 0, _x select 1] } forEach [
    ["mortar_pit", [
        ["%MORTAR", [0, 0, 0], 0, "sim"], ["Land_BagFence_Round_F", [0, 2.2, 0], 180, "static"], ["Land_BagFence_Round_F", [-2.2, 0, 0], 90, "static"],
        ["Land_BagFence_Round_F", [2.2, 0, 0], 270, "static"], ["%BOX", [-1.5, -2, 0], 0, "sim"], ["Land_Ammobox_rounds_F", [1.2, -1.8, 0], 30, "static"]]],
    ["aa_site", [
        ["%AA", [0, 0, 0], 0, "sim"], ["%NET", [0, 0, 0], 0, "static"], ["Land_BagFence_Long_F", [0, 3, 0], 0, "static"],
        ["Land_BagFence_Long_F", [3, 0, 0], 90, "static"], ["%BOX", [-2.5, -1.5, 0], 0, "sim"]]],
    ["field_hospital", [
        ["Land_MedicalTent_01_NATO_generic_open_F", [0, 5, 0], 0, "static"], ["Land_TentA_F", [-6, 4, 0], 10, "static"],
        ["Land_Stretcher_01_F", [-1.5, 1, 0], 0, "static"], ["Land_Stretcher_01_F", [1.5, 1, 0], 0, "static"],
        ["Land_IntravenStand_01_1bag_F", [2.4, 1.2, 0], 0, "static"], ["Land_CampingTable_F", [-3.5, 0, 0], 90, "static"],
        ["Land_FirstAidKit_01_closed_F", [0, 0, 0], 0, "top"], ["Land_PaperBox_closed_F", [4, 2, 0], 0, "static"], ["Land_WaterBarrel_F", [5, 4, 0], 0, "static"]]],
    ["refugee_camp", [
        ["Land_TentA_F", [0, 4, 0], 0, "static"], ["Land_TentA_F", [4, 5, 0], 15, "static"], ["Land_TentA_F", [-4, 5, 0], 345, "static"],
        ["Land_Campfire_F", [0, 0, 0], 0, "lit"], ["Land_Sleeping_bag_F", [2, -1.5, 0], 80, "static"], ["Land_Sleeping_bag_F", [-2, -1, 0], 280, "static"],
        ["Land_Sacks_heap_F", [6, 1, 0], 0, "static"], ["Land_WaterBarrel_F", [-6, 2, 0], 0, "static"], ["Land_GarbageBags_F", [5, -3, 0], 0, "static"]]],
    ["wreck_site", [
        ["Land_Wreck_BMP2_F", [0, 0, 0], 30, "static"], ["Land_Wreck_Truck_dropside_F", [7, 4, 0], 200, "static"],
        ["test_EmptyObjectForFireBig", [0, 0, 0.5], 0, "fire"], ["Land_Tyre_F", [3, -3, 0], 0, "static"]]],
    ["comms_tower", [
        ["Land_TTowerSmall_1_F", [0, 0, 0], 0, "static"], ["Land_Portable_generator_F", [2.5, 1, 0], 0, "static"],
        ["Land_CampingTable_small_F", [-2, 1.5, 0], 0, "static"], ["Land_SatellitePhone_F", [0, 0, 0], 0, "top"],
        ["Land_BagFence_Round_F", [0, -4, 0], 0, "static"]]],
    ["fuel_depot", [
        ["CargoNet_01_barrels_F", [0, 0, 0], 0, "static"], ["Land_MetalBarrel_F", [2, 0, 0], 0, "static"], ["Land_MetalBarrel_F", [2.7, 0.6, 0], 0, "static"],
        ["Land_CanisterFuel_F", [-1.8, 0.8, 0], 0, "static"], ["Land_CanisterFuel_F", [-2.2, 0.4, 0], 40, "static"],
        ["Land_Sign_WarningUnexplodedAmmo_F", [0, -4, 0], 180, "static"]]],
    ["vehicle_park", [
        ["%NET", [0, 0, 0], 0, "static"], ["Land_ToolTrolley_01_F", [3, 2, 0], 20, "static"], ["Land_EngineCrane_01_F", [-3, 2, 0], 0, "static"],
        ["Land_Tyres_F", [4, -2, 0], 0, "static"], ["Land_WheelChock_01_F", [0, -3, 0], 0, "static"], ["Land_CanisterFuel_F", [-4, -2, 0], 0, "static"]]],
    ["roadblock_burning", [
        ["Land_CncBarrierMedium_F", [-2.2, 0, 0], 0, "static"], ["Land_CncBarrierMedium_F", [2.2, 0, 0], 0, "static"],
        ["Land_Tyres_F", [0, -3, 0], 0, "static"], ["test_EmptyObjectForFireBig", [0, -3, 0.3], 0, "fire"], ["Land_Wreck_Car2_F", [5, 3, 0], 70, "static"]]],
    ["sniper_nest", [
        ["Land_BagFence_Round_F", [0, 1, 0], 180, "static"], ["Land_BagFence_Short_F", [-1.4, 0, 0], 90, "static"],
        ["Land_Ammobox_rounds_F", [0.6, -0.6, 0], 0, "static"], ["Land_Binocular_F", [-0.4, -0.5, 0], 0, "static"]]],
    ["ied_lane", [
        ["Land_Wreck_Car_F", [-4, 6, 0], 120, "static"], ["Land_GarbagePallet_F", [3.5, -2, 0], 0, "static"],
        ["Land_GarbageBags_F", [3.8, 2, 0], 0, "static"], ["Land_Sign_WarningUnexplodedAmmo_F", [0, -10, 0], 0, "static"]]],
    ["observation_post", [
        ["Land_BagFence_Round_F", [0, 1.6, 0], 180, "static"], ["Land_CampingTable_small_F", [0, 0, 0], 0, "static"],
        ["Land_Map_F", [0, 0, 0], 0, "top"], ["Land_CampingChair_V1_F", [0.8, -0.6, 0], 200, "static"], ["%NET", [0, 0.5, 0], 0, "static"]]]
];
AIZ9_needsSupport append ["field_hospital", "comms_tower", "fuel_depot", "vehicle_park"];

// [compositionKey] -> removes the whole composition (main object + its parts)
AIZ10_fnc_deleteComposition = {
    params ["_k"];
    private _o = [_k] call AIZ5_fnc_obj;
    if (isNull _o) exitWith { ["NOT_FOUND"] call AIZ10_fnc_fail };
    private _parts = _o getVariable ["AIZ9_objs", []];
    private _n = 1 + count _parts;
    { deleteVehicle _x } forEach _parts;
    deleteVehicle _o;
    createHashMapFromArray [["ok", true], ["removed", _n]]
};

diag_log "AIZ10: decoration templates loaded";

// ================================================================== V010 skills (fixed functions: fast, same way every time)
AIZ10_fnc_budget = { params ["_n"]; ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + _n) <= 90 };
AIZ10_fnc_hidden = { params ["_p"]; ([_p] call AIZ3_fnc_visibleCount) == 0 };

// a road spot near _p that no player can see (or [] )
AIZ10_fnc_hiddenRoad = {
    params ["_p", ["_r", 400]];
    private _rs = ((_p nearRoads _r) apply { [_x distance2D _p, _x] });
    _rs sort true;
    private _out = [];
    { if (_out isEqualTo []) then { private _q = getPosATL (_x select 1); if ([_q] call AIZ10_fnc_hidden) then { _out = _q } } } forEach (_rs select [0, 60]);
    _out
};

AIZ10_fnc_truckClass = {
    params ["_side"];
    private _c = switch (_side) do { case west: {"B_Truck_01_transport_F"}; case independent: {"I_Truck_02_transport_F"}; default {"O_Truck_03_transport_F"} };
    if (!isClass (configFile >> "CfgVehicles" >> _c)) then { _c = "C_Van_01_transport_F" };
    _c
};

// crewed vehicle; crew joins _grp (or a new group). -> vehicle
AIZ10_fnc_crewedVehicle = {
    params ["_cls", "_pos", "_dir", "_side", ["_grp", grpNull]];
    private _v = createVehicle [_cls, _pos, [], 0, "NONE"];
    _v setDir _dir;
    createVehicleCrew _v;
    private _crew = crew _v;
    if (isNull _grp) then { _grp = createGroup [_side, true] };
    _crew joinSilent _grp;
    { [_x] call AIZ10_fnc_owned; _x setSkill AIZ3_skill } forEach _crew;
    [_v] call AIZ10_fnc_owned;
    [_v, _grp]
};

// 1. convoy: [[fromX,fromY], [toX,toY], side, vehicles 2-4, escort] -> {ok, group, vehicles}
AIZ10_fnc_convoy = {
    params ["_from", "_to", ["_sideName", "east"], ["_n", 3], ["_escort", true]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    _n = (_n max 2) min 4;
    if !([_n * 3] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _start = [[_from select 0, _from select 1, 0], 500] call AIZ10_fnc_hiddenRoad;
    if (_start isEqualTo []) exitWith { ["NO_HIDDEN_ROAD_AT_START"] call AIZ10_fnc_fail };
    private _dir = _start getDir [_to select 0, _to select 1, 0];
    private _grp = createGroup [_side, true];
    private _vs = [];
    for "_i" from 0 to (_n - 1) do {
        private _cls = if (_escort && {_i == 0 || {_i == _n - 1}}) then { [_side, "mrap"] call AIZEUS_fnc_vehClass } else { [_side] call AIZ10_fnc_truckClass };
        private _p = _start getPos [_i * 18, _dir + 180];
        private _e = _p findEmptyPosition [0, 25, _cls];
        if (_e isNotEqualTo []) then { _p = _e };
        _vs pushBack (([_cls, _p, _dir, _side, _grp] call AIZ10_fnc_crewedVehicle) select 0);
    };
    _grp setFormation "COLUMN"; _grp setBehaviour "SAFE"; _grp setSpeedMode "LIMITED"; _grp setCombatMode "YELLOW";
    private _wp = _grp addWaypoint [[_to select 0, _to select 1, 0], 20];
    _wp setWaypointType "MOVE";
    createHashMapFromArray [["ok", true], ["group", [_grp, "P"] call AIZ5_fnc_key], ["vehicles", _vs apply { [_x, "V"] call AIZ5_fnc_key }],
        ["start", [_start] call AIZ10_fnc_xy], ["eta_s", round ((_start distance2D [_to select 0, _to select 1]) / 8)]]
};

// 2. road ambush: [[x,y], side, size] -> roadblock + a team on the flank of a real road
AIZ10_fnc_roadAmbush = {
    params ["_pos", ["_sideName", "east"], ["_size", 6]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    if !([_size] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _road = [[_pos select 0, _pos select 1, 0], 400] call AIZ10_fnc_hiddenRoad;
    if (_road isEqualTo []) exitWith { ["NO_HIDDEN_ROAD"] call AIZ10_fnc_fail };
    private _rObj = roadAt _road;
    private _rdir = if (isNull _rObj) then { random 360 } else { private _c = roadsConnectedTo _rObj; if (_c isEqualTo []) then { random 360 } else { _rObj getDir (_c select 0) } };
    private _comp = ["barricade", ["pos", [_road select 0, _road select 1], _rdir + 90], _sideName, true] call AIZ9_fnc_composition;
    private _side2 = selectRandom [90, -90];
    private _amb = _road getPos [45, _rdir + _side2];
    private _r = [[_side] call AIZEUS_fnc_infClasses select [0, (_size max 3) min 8], _sideName, [_amb select 0, _amb select 1], "ambush", 25, true] call AIZ8_fnc_spawnUnits;
    if !(_r getOrDefault ["ok", false]) exitWith { _r };
    createHashMapFromArray [["ok", true], ["group", _r get "group"], ["units", _r get "units"], ["roadblock", _comp getOrDefault ["key", ""]],
        ["road", [_road] call AIZ10_fnc_xy]]
};

// 3. ied: [[x,y], side, marked] -> a roadside IED (defusable: rulebook + vanilla) with junk next to it
AIZ10_fnc_ied = {
    params ["_pos", ["_sideName", "east"], ["_marked", false]];
    private _road = [[_pos select 0, _pos select 1, 0], 300] call AIZ10_fnc_hiddenRoad;
    if (_road isEqualTo []) then { _road = [_pos select 0, _pos select 1, 0] };
    private _p = _road getPos [3, random 360];
    private _cls = (["IEDLandSmall_F", "IEDUrbanSmall_F", "APERSMine"] select { isClass (configFile >> "CfgAmmo" >> (_x + "_Ammo")) || {isClass (configFile >> "CfgVehicles" >> _x)} }) param [0, "APERSMine"];
    private _m = createMine [_cls, _p, [], 0];
    ([_sideName] call AIZ5_fnc_sideOf) revealMine _m;
    private _junk = createVehicle [selectRandom ["Land_GarbageBags_F", "Land_GarbagePallet_F", "Land_Tyre_F"], _p getPos [1.2, random 360], [], 0, "CAN_COLLIDE"];
    [_junk] call AIZ10_fnc_owned;
    if (_marked) then {
        private _s = createVehicle ["Land_Sign_WarningUnexplodedAmmo_F", _p getPos [12, random 360], [], 0, "CAN_COLLIDE"];
        [_s] call AIZ10_fnc_owned;
    };
    createHashMapFromArray [["ok", true], ["mine", [_m, "T"] call AIZ5_fnc_key], ["pos", [_p] call AIZ10_fnc_xy], ["class", _cls]]
};

// 4. minefield: [[x,y], radius, count, type ap|at, marked] -> {ok, count, marker}
AIZ10_fnc_minefield = {
    params ["_pos", ["_r", 40], ["_n", 12], ["_type", "ap"], ["_marked", true]];
    _n = (_n max 3) min 30;
    private _cls = if (toLower _type == "at") then { "ATMine" } else { "APERSMine" };
    private _c = [_pos select 0, _pos select 1, 0];
    if ((allPlayers findIf { (_x distance2D _c) < (_r + 25) }) >= 0) exitWith { ["PLAYERS_TOO_CLOSE"] call AIZ10_fnc_fail };
    for "_i" from 1 to _n do { createMine [_cls, _c getPos [random _r, random 360], [], 0] };
    private _mk = "";
    if (_marked) then {
        AIZ10_seq = AIZ10_seq + 1;
        _mk = format ["aiz10_mines_%1", AIZ10_seq];
        createMarker [_mk, _c]; _mk setMarkerShape "ELLIPSE"; _mk setMarkerSize [_r, _r]; _mk setMarkerColor "ColorRed"; _mk setMarkerBrush "FDiagonal";
        for "_a" from 0 to 270 step 90 do {
            private _s = createVehicle ["Land_Sign_Mines_F", _c getPos [_r + 4, _a], [], 0, "CAN_COLLIDE"];
            _s setDir (_a + 180);
            [_s] call AIZ10_fnc_owned;
        };
    };
    createHashMapFromArray [["ok", true], ["count", _n], ["marker", _mk], ["pos", [_c] call AIZ10_fnc_xy]]
};

// 5. mortar team: [[x,y], side, missions] -> mortar + crew out of sight; fires a spotting round, warns, then a short barrage
AIZ10_fnc_mortarTeam = {
    params ["_pos", ["_sideName", "east"], ["_missions", 3]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    if !([2] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _p = [_pos select 0, _pos select 1, 0];
    private _e = _p findEmptyPosition [0, 60, "O_Mortar_01_F"];
    if (_e isNotEqualTo []) then { _p = _e };
    if !([_p] call AIZ10_fnc_hidden) exitWith { ["VISIBLE_TO_PLAYERS"] call AIZ10_fnc_fail };
    private _cls = [_side, "mortar"] call AIZEUS_fnc_staticClass;
    private _res = [_cls, _p, random 360, _side] call AIZ10_fnc_crewedVehicle;
    _res params ["_m", "_g"];
    private _spot = (units _g) select 0;
    private _sp = (_g createUnit [([_side] call AIZEUS_fnc_infClasses) select 0, _p getPos [4, random 360], [], 0, "NONE"]);
    [_sp] call AIZ10_fnc_owned;
    [_m, _g, _missions] spawn {
        params ["_m", "_g", "_missions"];
        private _done = 0;
        while { _done < _missions && {alive _m} && {({ alive _x } count units _g) > 0} } do {
            sleep 60;
            private _ps = side _g;
            private _tgts = allPlayers select { alive _x && {(_ps knowsAbout _x) > 1.5} && {(_x distance2D _m) > 300} && {(_x distance2D _m) < 3500} };
            if (_tgts isNotEqualTo []) then {
                private _t = getPosATL (selectRandom _tgts);
                private _ammo = getArtilleryAmmo [_m];
                if (_ammo isNotEqualTo []) then {
                    private _first = _t getPos [70 + random 40, random 360];
                    _m doArtilleryFire [_first, _ammo select 0, 1];
                    ["mortar_warning", createHashMapFromArray [["pos", [_t] call AIZ10_fnc_xy], ["group", [_g, "P"] call AIZ5_fnc_key]]] call AIZ5_fnc_event;
                    sleep 25;
                    if (alive _m && {(gunner _m) isNotEqualTo objNull}) then { _m doArtilleryFire [_t getPos [40 + random 30, random 360], _ammo select 0, 3] };
                    _done = _done + 1;
                    sleep 120;
                };
            };
        };
    };
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["mortar", [_m, "V"] call AIZ5_fnc_key], ["pos", [_p] call AIZ10_fnc_xy]]
};

// 6. sniper team: [[x,y], side] -> sniper + spotter on the highest spot of a tall building; they move after firing
AIZ10_fnc_highSpot = {
    params ["_c", ["_r", 300], ["_not", []]];
    private _best = []; private _bz = -1;
    {
        { if ((_x select 2) > _bz && {!(_x in _not)}) then { _bz = _x select 2; _best = _x } } forEach (_x buildingPos -1);
    } forEach (nearestObjects [_c, ["House", "Building"], _r]);
    _best
};
AIZ10_fnc_sniperTeam = {
    params ["_pos", ["_sideName", "east"]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    if !([2] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _c = [_pos select 0, _pos select 1, 0];
    private _hs = [_c, 350] call AIZ10_fnc_highSpot;
    if (_hs isEqualTo [] || {(_hs select 2) < 4}) exitWith { ["NO_TALL_BUILDING"] call AIZ10_fnc_fail };
    if !([_hs] call AIZ10_fnc_hidden) exitWith { ["VISIBLE_TO_PLAYERS"] call AIZ10_fnc_fail };
    private _clsS = switch (_side) do { case west: {"B_sniper_F"}; case independent: {"I_Sniper_F"}; default {"O_sniper_F"} };
    private _clsP = switch (_side) do { case west: {"B_spotter_F"}; case independent: {"I_Spotter_F"}; default {"O_spotter_F"} };
    private _g = createGroup [_side, true];
    private _s = _g createUnit [_clsS, _hs, [], 0, "CAN_COLLIDE"]; _s setPosATL _hs;
    private _o = _g createUnit [_clsP, _hs, [], 0, "CAN_COLLIDE"]; _o setPosATL (_hs vectorAdd [0.8, 0, 0]);
    { [_x] call AIZ10_fnc_owned; _x setSkill (AIZ3_skill + 0.15); _x setUnitPos "MIDDLE"; doStop _x } forEach [_s, _o];
    _g setBehaviour "STEALTH"; _g setCombatMode "RED";
    _s setVariable ["AIZ10_shots", 0];
    _s addEventHandler ["Fired", { params ["_u"]; _u setVariable ["AIZ10_shots", (_u getVariable ["AIZ10_shots", 0]) + 1] }];
    [_s, _o, _c] spawn {
        params ["_s", "_o", "_c"];
        private _used = [getPosATL _s];
        while { alive _s } do {
            sleep 20;
            if ((_s getVariable ["AIZ10_shots", 0]) >= 3) then {
                _s setVariable ["AIZ10_shots", 0];
                private _n = [getPosATL _s, 250, _used] call AIZ10_fnc_highSpot;
                if (_n isNotEqualTo []) then {
                    _used pushBack _n;
                    { _x enableAI "PATH"; _x doMove _n } forEach ([_s, _o] select { alive _x });
                };
            };
        };
    };
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["pos", [_hs] call AIZ10_fnc_xy], ["height", round (_hs select 2)]]
};

// 7. qrf: [[fromX,fromY], [toX,toY], side, size] -> truck + infantry leave from out of sight, drive in, dismount, push
AIZ10_fnc_qrf = {
    params ["_from", "_to", ["_sideName", "east"], ["_size", 6]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    _size = (_size max 3) min 8;
    if !([_size + 2] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _start = [[_from select 0, _from select 1, 0], 600] call AIZ10_fnc_hiddenRoad;
    if (_start isEqualTo []) exitWith { ["NO_HIDDEN_ROAD_AT_START"] call AIZ10_fnc_fail };
    private _t3 = [_to select 0, _to select 1, 0];
    private _res = [[_side] call AIZ10_fnc_truckClass, _start, _start getDir _t3, _side] call AIZ10_fnc_crewedVehicle;
    _res params ["_v", "_vg"];
    private _ig = createGroup [_side, true];
    {
        private _u = _ig createUnit [_x, _start, [], 5, "NONE"];
        [_u] call AIZ10_fnc_owned; _u setSkill AIZ3_skill; _u moveInCargo _v;
    } forEach (([_side] call AIZEUS_fnc_infClasses) select [0, _size]);
    private _drop = _t3 getPos [350, _t3 getDir _start];
    private _w = _vg addWaypoint [_drop, 20]; _w setWaypointType "TR UNLOAD"; _vg setBehaviour "AWARE"; _vg setSpeedMode "FULL";
    private _w2 = _ig addWaypoint [_drop, 20]; _w2 setWaypointType "GETOUT";
    [_ig, _t3] spawn {
        params ["_ig", "_t3"];
        waitUntil { sleep 3; ({ alive _x } count units _ig) == 0 || {({ vehicle _x != _x } count (units _ig)) == 0} };
        if (({ alive _x } count units _ig) > 0) then { [[_ig, "P"] call AIZ5_fnc_key, "rush", [_t3 select 0, _t3 select 1], 700] call AIZ10_fnc_groupTask };
    };
    createHashMapFromArray [["ok", true], ["group", [_ig, "P"] call AIZ5_fnc_key], ["vehicle", [_v, "V"] call AIZ5_fnc_key],
        ["start", [_start] call AIZ10_fnc_xy], ["eta_s", round ((_start distance2D _drop) / 11)]]
};

// 8. vehicle patrol: [[x,y], radius, side] -> armed vehicle loops between real towns on the roads
AIZ10_fnc_vehiclePatrol = {
    params ["_pos", ["_r", 2500], ["_sideName", "east"]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    if !([3] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _c = [_pos select 0, _pos select 1, 0];
    private _locs = (nearestLocations [_c, ["NameCity", "NameVillage", "NameCityCapital", "NameLocal"], _r]) select [0, 4];
    if (count _locs < 2) exitWith { ["NOT_ENOUGH_TOWNS"] call AIZ10_fnc_fail };
    private _start = [locationPosition (_locs select 0), 600] call AIZ10_fnc_hiddenRoad;
    if (_start isEqualTo []) exitWith { ["NO_HIDDEN_ROAD"] call AIZ10_fnc_fail };
    private _res = [[_side, "mrap"] call AIZEUS_fnc_vehClass, _start, random 360, _side] call AIZ10_fnc_crewedVehicle;
    _res params ["_v", "_g"];
    _g setBehaviour "SAFE"; _g setSpeedMode "LIMITED";
    {
        private _rp = [locationPosition _x, 300] call AIZ10_fnc_hiddenRoad;
        if (_rp isEqualTo []) then { _rp = locationPosition _x };
        private _w = _g addWaypoint [_rp, 30]; _w setWaypointType "MOVE";
    } forEach _locs;
    private _wc = _g addWaypoint [_start, 30]; _wc setWaypointType "CYCLE";
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["vehicle", [_v, "V"] call AIZ5_fnc_key], ["route", _locs apply { text _x }]]
};

// 9. hvt: [[x,y], side, name] -> an officer with bodyguards moving between buildings on a schedule
AIZ10_fnc_hvt = {
    params ["_pos", ["_sideName", "east"], ["_name", ""], ["_guards", 3]];
    private _side = [_sideName] call AIZ5_fnc_sideOf;
    if !([_guards + 1] call AIZ10_fnc_budget) exitWith { ["UNIT_BUDGET"] call AIZ10_fnc_fail };
    private _c = [_pos select 0, _pos select 1, 0];
    private _blds = (nearestObjects [_c, ["House", "Building"], 300]) select { count (_x buildingPos -1) >= 3 };
    if (count _blds < 2) exitWith { ["NOT_ENOUGH_BUILDINGS"] call AIZ10_fnc_fail };
    private _b = selectRandom _blds;
    private _bp = selectRandom (_b buildingPos -1);
    if !([_bp] call AIZ10_fnc_hidden) exitWith { ["VISIBLE_TO_PLAYERS"] call AIZ10_fnc_fail };
    private _clsO = switch (_side) do { case west: {"B_officer_F"}; case independent: {"I_officer_F"}; default {"O_officer_F"} };
    private _g = createGroup [_side, true];
    private _o = _g createUnit [_clsO, _bp, [], 0, "CAN_COLLIDE"]; _o setPosATL _bp;
    if (_name isEqualTo "") then { _name = selectRandom ["Colonel Farrukh", "Major Arash", "Commander Saeed", "Colonel Petrenko"] };
    _o setVariable ["AIZ5_name", _name, true];
    _o setVariable ["AIZ10_hvt", true];
    [_o] call AIZ10_fnc_owned;
    { private _u = _g createUnit [_x, _bp, [], 3, "NONE"]; [_u] call AIZ10_fnc_owned; _u setSkill (AIZ3_skill + 0.1) } forEach ((([_side] call AIZEUS_fnc_infClasses) select [0, (_guards max 1) min 5]));
    _g setBehaviour "SAFE";
    [_g, _blds] spawn {
        params ["_g", "_blds"];
        while { ({ alive _x } count units _g) > 0 } do {
            sleep (240 + random 120);
            if (behaviour (leader _g) != "COMBAT") then {
                private _nb = selectRandom _blds;
                private _np = selectRandom (_nb buildingPos -1);
                { _x doMove _np } forEach (units _g);
            };
        };
    };
    createHashMapFromArray [["ok", true], ["group", [_g, "P"] call AIZ5_fnc_key], ["hvt", [_o, "N"] call AIZ5_fnc_key], ["name", _name],
        ["pos", [_bp] call AIZ10_fnc_xy], ["buildings", count _blds]]
};

// 10. downed aircraft: [[x,y], enemySide, survivors] -> crash site, smoke, survivors to rescue, enemies converging
AIZ10_fnc_downedAircraft = {
    params ["_pos", ["_enemy", "east"], ["_n", 2]];
    private _c = [_pos select 0, _pos select 1, 0];
    private _e = _c findEmptyPosition [0, 80, "B_Heli_Transport_01_F"];
    if (_e isNotEqualTo []) then { _c = _e };
    private _wcls = (["Land_Wreck_Heli_Attack_01_F", "Land_UWreck_Heli_Attack_02_F", "Land_Wreck_Heli_Attack_02_F"] select { isClass (configFile >> "CfgVehicles" >> _x) }) param [0, "Land_Wreck_Offroad_F"];
    private _w = createVehicle [_wcls, _c, [], 0, "CAN_COLLIDE"]; [_w] call AIZ10_fnc_owned;
    private _f = createVehicle ["test_EmptyObjectForFireBig", _c, [], 0, "CAN_COLLIDE"]; [_f] call AIZ10_fnc_owned;
    private _ps = call AIZ3_fnc_playerSide;
    private _pcls = switch (_ps) do { case east: {"O_helipilot_F"}; case independent: {"I_helipilot_F"}; default {"B_Helipilot_F"} };
    private _keys = [];
    for "_i" from 1 to ((_n max 1) min 3) do {
        private _g = createGroup [_ps, true];
        private _s = _g createUnit [_pcls, _c getPos [8 + random 6, random 360], [], 0, "NONE"];
        _s setDamage 0.45; _s setCaptive true; removeAllWeapons _s;
        _s disableAI "MOVE"; _s disableAI "ANIM"; _s disableAI "PATH";
        [_s, "Acts_AidlPsitMstpSsurWnonDnon_loop"] remoteExec ["switchMove", 0, _s];
        _s setVariable ["AIZ5_name", selectRandom ["Lt. Hale", "WO Brennan", "Lt. Kovacs", "Capt. Moreau"], true];
        _s setVariable ["AIZ5_npc", true]; _s setVariable ["AIZ9_hostage", true];
        AIZ5_npcs pushBack _s;
        [_s] call AIZ10_fnc_owned;
        [_s, format ["Help %1 up", _s getVariable "AIZ5_name"], "free", 4] call AIZ9_fnc_addHold;
        _keys pushBack ([_s, "N"] call AIZ5_fnc_key);
    };
    private _sp = [_c, 700] call AIZ10_fnc_hiddenRoad;
    private _grp = "";
    if (_sp isNotEqualTo [] && {[6] call AIZ10_fnc_budget}) then {
        private _r = [([[_enemy] call AIZ5_fnc_sideOf] call AIZEUS_fnc_infClasses) select [0, 5], _enemy, [_sp select 0, _sp select 1], "hold", 20, true] call AIZ8_fnc_spawnUnits;
        if (_r getOrDefault ["ok", false]) then {
            _grp = _r get "group";
            private _g = [_grp] call AIZ10_fnc_grp;
            private _wp = _g addWaypoint [_c, 40]; _wp setWaypointType "SAD"; _g setSpeedMode "NORMAL";
        };
    };
    AIZ10_seq = AIZ10_seq + 1;
    private _tid = format ["aiz10_crash_%1", AIZ10_seq];
    [_ps, _tid, [format ["A helicopter went down. %1 survivor(s) at the crash site - get there before the enemy does.", count _keys], "Crash site", ""],
        _c, "CREATED", 1, true, "heli", true] call BIS_fnc_taskCreate;
    createHashMapFromArray [["ok", true], ["wreck", [_w, "V"] call AIZ5_fnc_key], ["survivors", _keys], ["enemy_group", _grp],
        ["task", _tid], ["pos", [_c] call AIZ10_fnc_xy]]
};

// 11. defend position: [[x,y], minutes, side, waves] -> hold a place; up to 2 attack directions, each wave announced first
AIZ10_fnc_defendPosition = {
    params ["_pos", ["_min", 10], ["_sideName", "east"], ["_waves", 3]];
    private _c = [_pos select 0, _pos select 1, 0];
    private _ps = call AIZ3_fnc_playerSide;
    AIZ10_seq = AIZ10_seq + 1;
    private _tid = format ["aiz10_defend_%1", AIZ10_seq];
    [_ps, _tid, [format ["Hold this position for %1 minutes. Attacks will come - HQ will warn you.", _min], "Hold the position", ""],
        _c, "ASSIGNED", 1, true, "defend", true] call BIS_fnc_taskCreate;
    private _mk = format ["aiz10_hold_%1", AIZ10_seq];
    createMarker [_mk, _c]; _mk setMarkerShape "ELLIPSE"; _mk setMarkerSize [150, 150]; _mk setMarkerColor "ColorBlue"; _mk setMarkerBrush "Border";
    private _dirs = [random 360];
    _dirs pushBack (((_dirs select 0) + 60 + random 60) % 360);
    [_c, _min, _sideName, (_waves max 1) min 5, _dirs, _tid, _mk] spawn {
        params ["_c", "_min", "_sideName", "_waves", "_dirs", "_tid", "_mk"];
        private _side = [_sideName] call AIZ5_fnc_sideOf;
        private _t0 = time;
        private _gap = (_min * 60) / (_waves + 1);
        for "_w" from 1 to _waves do {
            sleep ((_gap - 30) max 10);
            private _d = _dirs select ((_w - 1) % 2);
            ["wave_warning", createHashMapFromArray [["wave", _w], ["bearing", round _d], ["task", _tid]]] call AIZ5_fnc_event;
            sleep 30;
            private _sp = _c getPos [600, _d];
            private _e = [_sp, 300] call AIZ10_fnc_hiddenRoad;
            if (_e isNotEqualTo []) then { _sp = _e };
            if ([6] call AIZ10_fnc_budget) then {
                private _r = [([_side] call AIZEUS_fnc_infClasses) select [0, 4 + (_w min 3)], _sideName, [_sp select 0, _sp select 1], "hold", 25, true] call AIZ8_fnc_spawnUnits;
                if (_r getOrDefault ["ok", false]) then { [_r get "group", "assault", [_c select 0, _c select 1], 150] call AIZ10_fnc_groupTask };
            };
        };
        waitUntil { sleep 5; time - _t0 > _min * 60 };
        private _held = (allPlayers findIf { alive _x && {(_x distance2D _c) < 200} }) >= 0;
        [_tid, if (_held) then {"SUCCEEDED"} else {"FAILED"}] call BIS_fnc_taskSetState;
        deleteMarker _mk;
        ["defend_result", createHashMapFromArray [["task", _tid], ["held", _held]]] call AIZ5_fnc_event;
    };
    createHashMapFromArray [["ok", true], ["task", _tid], ["waves", _waves], ["directions", _dirs apply { round _x }], ["pos", [_c] call AIZ10_fnc_xy]]
};

// 12. surrender: [groupKey] -> a broken group gives up: hands up, captive, weapons dropped
AIZ10_fnc_surrender = {
    params ["_k"];
    private _g = [_k] call AIZ10_fnc_grp;
    if (isNull _g) exitWith { ["GROUP_NOT_FOUND"] call AIZ10_fnc_fail };
    private _us = (units _g) select { alive _x && {!isPlayer _x} };
    {
        private _u = _x;
        if (vehicle _u != _u) then { moveOut _u };
        private _wh = createVehicle ["GroundWeaponHolder", getPosATL _u, [], 0, "CAN_COLLIDE"];
        { _wh addWeaponCargoGlobal [_x, 1] } forEach (weapons _u);
        removeAllWeapons _u;
        _u setCaptive true;
        _u disableAI "MOVE"; _u disableAI "TARGET"; _u disableAI "AUTOTARGET";
        [_u, "AmovPercMstpSsurWnonDnon"] remoteExec ["switchMove", 0, _u];
        _u setVariable ["AIZ10_surrendered", true, true];
    } forEach _us;
    ["group_surrendered", createHashMapFromArray [["group", _k], ["units", count _us]]] call AIZ5_fnc_event;
    createHashMapFromArray [["ok", true], ["units", _us apply { [_x, "N"] call AIZ5_fnc_key }]]
};

// 13. interrogate: [unitKey] -> a hold action on a captive; when done he tells the TRUTH (nearest enemy group, marked)
AIZ10_fnc_interrogate = {
    params ["_k"];
    private _u = [_k] call AIZ8_fnc_target;
    if (_u isEqualType grpNull) then { _u = leader _u };
    if (isNull _u || {!alive _u}) exitWith { ["NOT_FOUND"] call AIZ10_fnc_fail };
    if (!captive _u) exitWith { ["NOT_CAPTIVE"] call AIZ10_fnc_fail };
    [_u, format ["Interrogate %1", _u getVariable ["AIZ5_name", name _u]], "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_talk_ca.paa",
        "\a3\ui_f\data\IGUI\Cfg\holdactions\holdAction_talk_ca.paa",
        "alive _target && {!(_target getVariable ['AIZ10_talked', false])} && {_this distance _target < 3}",
        "alive _target && {_caller distance _target < 3}", {}, {},
        { params ["_target", "_caller"]; [_target, _caller] remoteExec ["AIZ10_fnc_interrogateDone", 2] }, {}, [], 8, 10, true, false]
        remoteExec ["BIS_fnc_holdActionAdd", 0, _u];
    createHashMapFromArray [["ok", true], ["unit", _k]]
};
AIZ10_fnc_interrogateDone = {
    params ["_u", "_caller"];
    if (_u getVariable ["AIZ10_talked", false]) exitWith {};
    _u setVariable ["AIZ10_talked", true, true];
    private _ps = side group _caller;
    private _foes = allGroups select { (({ alive _x } count units _x) > 0) && {((side _x) getFriend _ps) < 0.6} && {(side _x) != civilian}
        && {_x != group _u} && {!((leader _x) getVariable ["AIZ10_surrendered", false])} };
    _foes = [_foes, [_u], { (leader _x) distance2D _input0 }, "ASCEND"] call BIS_fnc_sortBy;
    private _txt = "He shakes his head. He really doesn't know anything.";
    if (_foes isNotEqualTo []) then {
        private _g = _foes select 0;
        private _p = getPosATL (leader _g);
        AIZ10_seq = AIZ10_seq + 1;
        private _mk = format ["aiz10_intel_%1", AIZ10_seq];
        createMarker [_mk, _p getPos [random 60, random 360]]; _mk setMarkerType "hd_unknown"; _mk setMarkerColor "ColorRed";
        _mk setMarkerText format ["%1 men (interrogation)", { alive _x } count units _g];
        _txt = format ["He talks: about %1 of his people are %2 m %3 of here. Marked on your map.", { alive _x } count units _g,
            round ((leader _g) distance2D _u), ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"] select (round ((_u getDir (leader _g)) / 45) % 8)];
    };
    [_txt] remoteExec ["hint", _caller];
    ["interrogated", createHashMapFromArray [["unit", [_u, "N"] call AIZ5_fnc_key], ["by", name _caller], ["text", _txt]]] call AIZ5_fnc_event;
};

// 14. civilian life: [[x,y], radius, people, cars] -> civilians walk and drive around a town and flee from gunfire
AIZ10_fnc_civilianLife = {
    params ["_pos", ["_r", 150], ["_n", 6], ["_cars", 1]];
    _n = (_n max 2) min 10; _cars = (_cars max 0) min 3;
    if ((count AIZ5_npcs) + _n + _cars > 30) exitWith { ["CIVILIAN_BUDGET"] call AIZ10_fnc_fail };
    private _c = [_pos select 0, _pos select 1, 0];
    private _cls = ["C_man_1", "C_man_polo_1_F", "C_man_polo_2_F", "C_man_polo_4_F", "C_Man_casual_1_F", "C_Woman_01_F"] select { isClass (configFile >> "CfgVehicles" >> _x) };
    private _made = [];
    for "_i" from 1 to _n do {
        private _g = createGroup [civilian, true];
        private _p = _c getPos [random _r, random 360];
        private _u = _g createUnit [selectRandom _cls, _p, [], 5, "NONE"];
        _u setVariable ["AIZ5_name", selectRandom AIZ5_civNames, true];
        _u setVariable ["AIZ5_npc", true];
        _u allowFleeing 1;
        AIZ5_npcs pushBack _u;
        [_u] call AIZ10_fnc_owned;
        if (AIZ10_lambs) then { [_g, _c, _r, 4, [], true, false, false] spawn lambs_wp_fnc_taskPatrol } else { [_g, _c, _r] call BIS_fnc_taskPatrol };
        _g setBehaviour "CARELESS"; _g setSpeedMode "LIMITED";
        _made pushBack ([_u, "N"] call AIZ5_fnc_key);
    };
    for "_i" from 1 to _cars do {
        private _rp = [_c, _r + 100] call AIZ10_fnc_hiddenRoad;
        if (_rp isNotEqualTo []) then {
            private _vc = (["C_Offroad_01_F", "C_Hatchback_01_F", "C_SUV_01_F", "C_Van_01_transport_F"] select { isClass (configFile >> "CfgVehicles" >> _x) });
            private _res = [selectRandom _vc, _rp, random 360, civilian] call AIZ10_fnc_crewedVehicle;
            _res params ["_v", "_g"];
            { AIZ5_npcs pushBack _x; _x setVariable ["AIZ5_name", selectRandom AIZ5_civNames, true] } forEach units _g;
            [_g, _c, _r + 300] call BIS_fnc_taskPatrol;
            _g setBehaviour "CARELESS"; _g setSpeedMode "LIMITED";
        };
    };
    createHashMapFromArray [["ok", true], ["civilians", _made], ["cars", _cars], ["pos", [_c] call AIZ10_fnc_xy]]
};

diag_log "AIZ10: skills loaded";
