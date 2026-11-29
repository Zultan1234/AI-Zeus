/*
    AI Zeus V028 helpers (server): the general's briefing page, time of day, stealth awareness, undercover,
    and who can hear an NPC (for the TeamSpeak voice: only players within 10 m hear an NPC).
*/
if (isNil "AIZ28_spotMul") then { AIZ28_spotMul = 1 };
if (isNil "AIZ28_stealth") then { AIZ28_stealth = false };
if (isNil "AIZ28_ucOn") then { AIZ28_ucOn = true };

// ------------------------------------------------------------------ BRIEFING PAGE (map screen, every player, late joiners too)
// [title, structured text (already escaped, <br/> for new lines)] -> {ok}
AIZ28_fnc_diary = {
    params ["_title", "_text"];
    [[_title, _text], {
        params ["_title", "_text"];
        if (!hasInterface) exitWith {};
        waitUntil { sleep 0.5; !isNull player };
        if !(player diarySubjectExists "aiz28") then { player createDiarySubject ["aiz28", "Operation"] };
        player createDiaryRecord ["aiz28", [_title, _text]];
    }] remoteExec ["spawn", 0, "AIZ28_brief"];
    createHashMapFromArray [["ok", true]]
};

// ------------------------------------------------------------------ TIME OF DAY
// [now|dawn|morning|noon|dusk|night] -> {ok, clock, dark}
AIZ28_fnc_setTime = {
    params [["_when", "now"]];
    private _ss = date call BIS_fnc_sunriseSunsetTime;
    private _rise = if ((_ss select 0) > 0) then { _ss select 0 } else { 6 };
    private _set = if ((_ss select 1) > 0) then { _ss select 1 } else { 19 };
    private _h = switch (_when) do {
        case "dawn": { _rise - 0.35 };
        case "morning": { _rise + 2.5 };
        case "noon": { 12.5 };
        case "dusk": { _set + 0.2 };
        case "night": { 1.5 };
        default { -1 };
    };
    if (_h >= 0) then {
        private _skip = (_h - daytime + 24) % 24;
        if (_skip > 0.05) then { skipTime _skip };
    };
    private _d = date;
    createHashMapFromArray [["ok", true], ["clock", format ["%1:%2", _d select 3, [_d select 4, 2] call BIS_fnc_numberText]],
        ["dark", sunOrMoon < 0.5]]
};

// ------------------------------------------------------------------ AWARENESS: night and stealth spot less
if (isNil "AIZ28_skillOrig") then {
    AIZ28_skillOrig = AIZ26_fnc_skill;
    AIZ26_fnc_skill = {
        params [["_v", if (isNil "AIZ28_skillBase") then { AIZ26_skill } else { AIZ28_skillBase }]];
        AIZ28_skillBase = +_v;
        private _w = +_v;
        _w set [2, ((_v select 2) * AIZ28_spotMul) max 0.15];
        [_w] call AIZ28_skillOrig
    };
};

AIZ28_fnc_awareness = {
    params ["_mul"];
    AIZ28_spotMul = _mul;
    { _x setVariable ["AIZ26_sk", nil] } forEach allUnits;
    [] call AIZ26_fnc_skill
};

// [stealth, undercover allowed] -> {ok, stealth, undercover}
AIZ28_fnc_approach = {
    params [["_stealth", false], ["_uc", true]];
    AIZ28_stealth = _stealth;
    AIZ28_ucOn = _uc;
    if (_stealth) then { { _x setVariable ["AIZ28_st", nil] } forEach allGroups };
    createHashMapFromArray [["ok", true], ["stealth", AIZ28_stealth], ["undercover", AIZ28_ucOn]]
};

// ------------------------------------------------------------------ UNDERCOVER
AIZ28_fnc_isCivUniform = {
    params ["_u"];
    private _cls = getText (configFile >> "CfgWeapons" >> uniform _u >> "ItemInfo" >> "uniformClass");
    _cls isNotEqualTo "" && {getNumber (configFile >> "CfgVehicles" >> _cls >> "side") == 3}
};

AIZ28_fnc_ucTick = {
    {
        private _p = _x;
        if (alive _p && {!(_p isKindOf "HeadlessClient_F")}) then {
            if (_p getVariable ["AIZ28_shot", false]) then {
                _p setVariable ["AIZ28_shot", false, true];
                _p setVariable ["AIZ28_firedAt", time];
            };
            private _v = vehicle _p;
            private _civVeh = _v != _p && {getNumber (configFile >> "CfgVehicles" >> typeOf _v >> "side") == 3};
            private _civUni = [_p] call AIZ28_fnc_isCivUniform;
            private _civFoot = _v == _p && {_civUni} && {primaryWeapon _p == ""} && {secondaryWeapon _p == ""} && {currentWeapon _p == ""};
            private _ok = AIZ28_ucOn && {_civVeh || _civFoot}
                && {time - (_p getVariable ["AIZ28_firedAt", -999]) > 90}
                && {time - (_p getVariable ["AIZ28_blownAt", -999]) > 180};
            // a close look: an enemy right next to a stopped car (a checkpoint) or a man on foot may see through it
            if (_ok) then {
                private _near = (_v nearEntities ["CAManBase", 8]) select { alive _x && {side group _x == east} && {!isPlayer _x} };
                if (_near isNotEqualTo [] && {speed _v < 4}) then {
                    private _chance = if (_civUni) then { 0.04 } else { 0.25 };
                    if (random 1 < _chance) then {
                        _p setVariable ["AIZ28_blownAt", time];
                        _ok = false;
                        ["They've made you - your cover is blown!"] remoteExec ["hint", _p];
                        { _x reveal [_p, 4] } forEach _near;
                    };
                };
            };
            if !(_ok isEqualTo (_p getVariable ["AIZ28_uc", false])) then {
                _p setVariable ["AIZ28_uc", _ok, true];
                _p setCaptive _ok;
                private _msg = if (_ok) then { "Undercover: the enemy takes you for a civilian. Don't fire, don't show a weapon." }
                    else { "Cover gone: the enemy sees a soldier again." };
                [_msg] remoteExec ["hintSilent", _p];
            };
        };
    } forEach allPlayers;
};

// clients tell the server when their player fires (Fired handlers are local to the shooter)
[[], {
    if (!hasInterface) exitWith {};
    while { true } do {
        sleep 3;
        if (!isNull player && {!(player getVariable ["AIZ28_eh", false])}) then {
            player setVariable ["AIZ28_eh", true];
            player addEventHandler ["FiredMan", { (_this select 0) setVariable ["AIZ28_shot", true, true] }];
        };
    };
}] remoteExec ["spawn", 0, "AIZ28_firedEH"];

// ------------------------------------------------------------------ WHO HEARS AN NPC
// [npc key, radius] -> [player names]
AIZ28_fnc_hearers = {
    params ["_k", ["_r", 10]];
    private _o = [_k] call AIZ11_fnc_objOf;
    if (isNull _o) exitWith { [] };
    (allPlayers select { alive _x && {!(_x isKindOf "HeadlessClient_F")} && {_x distance _o <= _r} }) apply { name _x }
};

// ------------------------------------------------------------------ LOOP
if (isNil "AIZ28_loop") then {
    AIZ28_loop = true;
    [] spawn {
        private _lastAw = 0;
        while { true } do {
            sleep 2;
            call AIZ28_fnc_ucTick;
            if (time - _lastAw > 20) then {
                _lastAw = time;
                private _m = (if (AIZ28_stealth) then { 0.6 } else { 1 }) * (if (sunOrMoon < 0.5) then { 0.6 } else { 1 });
                if (abs (_m - AIZ28_spotMul) > 0.01) then { [_m] call AIZ28_fnc_awareness };
                if (AIZ28_stealth) then {
                    {
                        if (side _x == east && {!(_x getVariable ["AIZ28_st", false])} && {behaviour leader _x != "COMBAT"}) then {
                            _x setBehaviour "SAFE";
                            _x setVariable ["AIZ28_st", true];
                        };
                    } forEach allGroups;
                };
            };
        };
    };
};

diag_log "AIZ28: briefing page, time of day, stealth, undercover, NPC hearers loaded";
