/*
    AI Zeus V029 ACE compatibility (server). Everything here is OFF unless ACE is loaded (ace_main):
      * medical (ace_medical): a heal is a full ACE heal (wounds, blood, pain, unconsciousness), not setDamage 0;
        a player going unconscious is reported as DOWN, never as dead;
      * captives (ace_captives): a hostage is zip-tied - players release him with the ACE interaction (the hold action
        still works too); a group that surrenders puts its hands up the ACE way; any enemy zip-tied by a player is
        reported as captured;
      * interaction (ace_interact_menu): every AI Zeus hold action (free, take intel, talk...) is also an ACE action;
      * explosives (ace_explosives): AI Zeus IEDs are real mines, so ACE defuses them; a defused IED is reported.
*/
AIZ29_ace = isClass (configFile >> "CfgPatches" >> "ace_main");
AIZ29_aceParts = createHashMapFromArray [
    ["medical", isClass (configFile >> "CfgPatches" >> "ace_medical")],
    ["captives", isClass (configFile >> "CfgPatches" >> "ace_captives")],
    ["interact", isClass (configFile >> "CfgPatches" >> "ace_interact_menu")],
    ["explosives", isClass (configFile >> "CfgPatches" >> "ace_explosives")],
    ["arsenal", isClass (configFile >> "CfgPatches" >> "ace_arsenal")]];

// [unit] -> heals him: a full ACE heal with ACE medical, else setDamage 0. Used by every AI Zeus heal (V029 mission).
AIZ29_fnc_heal = {
    params ["_u"];
    if (isNull _u) exitWith { false };
    if (AIZ29_ace && {AIZ29_aceParts get "medical"} && {!isNil "CBA_fnc_targetEvent"}) then {
        ["ace_medical_treatment_fullHealLocal", [_u], _u] call CBA_fnc_targetEvent;
    } else {
        [_u, 0] remoteExec ["setDamage", _u];
    };
    true
};


// [[x,y] HQ, all items] -> {ok, pos, class}: ONE ACE Arsenal box at HQ (on a free spot, marked "Arsenal" on the map).
// all items = everything the loaded mods have (RHS etc.). Players open it with the ACE interaction on the box.
AIZ29_fnc_arsenal = {
    params ["_pos", ["_full", true]];
    if (!AIZ29_ace || {!(AIZ29_aceParts getOrDefault ["arsenal", false])}) exitWith { createHashMapFromArray [["ok", false], ["error", "NO_ACE_ARSENAL"]] };
    if (!isNil "AIZ29_arsenal" && {!isNull AIZ29_arsenal}) exitWith {
        createHashMapFromArray [["ok", true], ["pos", [getPosATL AIZ29_arsenal] call AIZ9_fnc_xy], ["class", typeOf AIZ29_arsenal], ["again", true]]
    };
    private _c = [_pos select 0, _pos select 1, 0];
    private _p = [_c, 3, 40, 2, 0, 0.3, 0, [], [_c, _c]] call BIS_fnc_findSafePos;
    private _cls = (["B_supplyCrate_F", "Box_NATO_Equip_F", "Box_NATO_Ammo_F"] select { isClass (configFile >> "CfgVehicles" >> _x) }) param [0, "Box_NATO_Ammo_F"];
    private _b = createVehicle [_cls, [_p select 0, _p select 1, 0], [], 0, "NONE"];
    clearItemCargoGlobal _b; clearWeaponCargoGlobal _b; clearMagazineCargoGlobal _b; clearBackpackCargoGlobal _b;
    _b allowDamage false;
    [_b, _full] call ace_arsenal_fnc_initBox;
    { _x addCuratorEditableObjects [[_b], true] } forEach allCurators;
    private _m = createMarker ["aiz29_arsenal", getPosATL _b];
    _m setMarkerType "mil_box"; _m setMarkerColor "ColorBlue"; _m setMarkerText "Arsenal";
    AIZ29_arsenal = _b;
    createHashMapFromArray [["ok", true], ["pos", [getPosATL _b] call AIZ9_fnc_xy], ["class", _cls]]
};

if (!AIZ29_ace) exitWith {
    diag_log "AIZ29: ACE not loaded - the ACE layer stays off";
};

["ace_status", createHashMapFromArray [["ace", true], ["parts", AIZ29_aceParts]]] call AIZ5_fnc_event;

// ------------------------------------------------------------------ MEDICAL: unconscious is not dead
if (AIZ29_aceParts get "medical") then {
    ["ace_unconscious", {
        params ["_unit", "_state"];
        if (!isServer) exitWith {};
        if !(isPlayer _unit || {_unit getVariable ["AIZ9_hostage", false]} || {_unit getVariable ["AIZ5_npc", false]}) exitWith {};
        private _last = _unit getVariable ["AIZ29_unc", false];
        if (_last isEqualTo _state) exitWith {};
        _unit setVariable ["AIZ29_unc", _state];
        ["unconscious", createHashMapFromArray [["name", _unit getVariable ["AIZ5_name", name _unit]], ["player", isPlayer _unit],
            ["key", if (isPlayer _unit) then {""} else {[_unit, "N"] call AIZ5_fnc_key}], ["down", _state],
            ["pos", [getPosATL _unit] call AIZ9_fnc_xy]]] call AIZ5_fnc_event;
    }] call CBA_fnc_addEventHandler;
};

// ------------------------------------------------------------------ CAPTIVES
if (AIZ29_aceParts get "captives") then {
    // the hostage is zip-tied (players release him with ACE or the hold action)
    if (isNil "AIZ29_hostageOrig") then {
        AIZ29_hostageOrig = AIZ9_fnc_hostage;
        AIZ9_fnc_hostage = {
            private _r = _this call AIZ29_hostageOrig;
            if (_r isEqualType createHashMap && {_r getOrDefault ["ok", false]}) then {
                private _h = [_r get "hostage"] call AIZ11_fnc_objOf;
                if (!isNull _h) then {
                    [_h, true] call ace_captives_fnc_setHandcuffed;
                    _r set ["description", (_r getOrDefault ["description", ""]) + " (zip-tied: release him with the ACE interaction or hold space)"];
                };
            };
            _r
        };
    };
    // freed by the hold action -> the zip ties come off too
    if (isNil "AIZ29_doneOrig") then {
        AIZ29_doneOrig = AIZ9_fnc_actionDone;
        AIZ9_fnc_actionDone = {
            params ["_o", "_caller"];
            private _kind = _o getVariable ["AIZ9_holdKind", "use"];
            _this call AIZ29_doneOrig;
            if (_kind == "free" && {_o getVariable ["ace_captives_isHandcuffed", false]}) then { [_o, false] call ace_captives_fnc_setHandcuffed };
        };
    };
    // a group that surrenders: hands up the ACE way, so players can zip-tie them
    if (isNil "AIZ29_surrOrig" && {!isNil "AIZ10_fnc_surrender"}) then {
        AIZ29_surrOrig = AIZ10_fnc_surrender;
        AIZ10_fnc_surrender = {
            private _r = _this call AIZ29_surrOrig;
            if (_r isEqualType createHashMap && {_r getOrDefault ["ok", false]}) then {
                { private _u = [_x] call AIZ11_fnc_objOf; if (!isNull _u) then { [_u, true] call ace_captives_fnc_setSurrendered } } forEach (_r getOrDefault ["units", []]);
            };
            _r
        };
    };
    // released hostage -> freed; a zip-tied enemy -> captured
    ["ace_captiveStatusChanged", {
        params ["_unit", "_state", ["_reason", ""]];
        if (_reason != "SetHandcuffed") exitWith {};
        private _near = (allPlayers select { alive _x && {(_x distance _unit) < 5} }) apply { [_x distance _unit, _x] };
        _near sort true;
        private _by = if (_near isEqualTo []) then { objNull } else { (_near select 0) select 1 };
        if (_unit getVariable ["AIZ9_hostage", false]) then {
            if (!_state && {!(_unit getVariable ["AIZ9_done", false])}) then { [_unit, _by] remoteExecCall ["AIZ9_fnc_actionDone", 2] };
        } else {
            if (_state && {side group _unit != civilian} && {!isPlayer _unit}) then {
                ["captured", createHashMapFromArray [["key", [_unit, "N"] call AIZ5_fnc_key], ["name", _unit getVariable ["AIZ5_name", name _unit]],
                    ["by", if (isNull _by) then {""} else {name _by}], ["how", "zip-tied (ACE)"], ["pos", [getPosATL _unit] call AIZ9_fnc_xy]]] call AIZ5_fnc_event;
            };
        };
    }] call CBA_fnc_addEventHandler;
};

// ------------------------------------------------------------------ INTERACTION: every hold action is also an ACE action
if (AIZ29_aceParts get "interact") then {
    if (isNil "AIZ29_holdOrig") then {
        AIZ29_holdOrig = AIZ9_fnc_addHold;
        AIZ9_fnc_addHold = {
            params ["_o", "_title"];
            _this call AIZ29_holdOrig;
            [[_o, _title], {
                params ["_o", "_title"];
                if (!hasInterface || {isNull _o}) exitWith {};
                private _a = [format ["aiz29_%1", netId _o], _title, "",
                    { params ["_target", "_player"]; [_target, _player] remoteExecCall ["AIZ9_fnc_actionDone", 2] },
                    { params ["_target", "_player"]; alive _target && {!(_target getVariable ["AIZ9_done", false])} }] call ace_interact_menu_fnc_createAction;
                [_o, 0, if (_o isKindOf "CAManBase") then { ["ACE_MainActions"] } else { [] }, _a] call ace_interact_menu_fnc_addActionToObject;
            }] remoteExec ["spawn", 0, _o];
        };
    };
};

// ------------------------------------------------------------------ EXPLOSIVES: a defused IED is reported
if (AIZ29_aceParts get "explosives") then {
    ["ace_explosives_defuse", {
        params ["_explosive", ["_unit", objNull]];
        if (!isServer) exitWith {};
        ["ied_defused", createHashMapFromArray [["by", if (isNull _unit) then {""} else {name _unit}],
            ["pos", [getPosATL _explosive] call AIZ9_fnc_xy], ["class", typeOf _explosive]]] call AIZ5_fnc_event;
    }] call CBA_fnc_addEventHandler;
};

diag_log format ["AIZ29: ACE layer on %1", AIZ29_aceParts];
