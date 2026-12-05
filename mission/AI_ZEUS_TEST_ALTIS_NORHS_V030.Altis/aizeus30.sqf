/*
    AI Zeus V030 helpers (server): bigger operations for groups (the unit limits of the old action layer are raised),
    and the getaway / QRF helpers stay in V029/V010. Loaded last.
*/
AIZ3_maxUnitsTotal = 90;           // V003 actions: live units they may own (was 40 - too few for a 4-player operation with a QRF)
AIZ3_maxUnitsPerAction = 16;
AIZ10_fnc_budget = { params ["_n"]; ((call AIZ3_fnc_ownedUnitsAlive) + (count AIZ5_npcs) + _n) <= 110 };   // was 90

// ACE: Zeus's own arsenal boxes (arsenal_box tool) were vanilla only ("not interactable with ACE" in the V029 test).
// With ACE Arsenal loaded, a full box is ALSO an ACE Arsenal (ACE interaction on the box); the vanilla action stays.
if (isClass (configFile >> "CfgPatches" >> "ace_arsenal") && {isNil "AIZ30_boxOrig"}) then {
    AIZ30_boxOrig = AIZ9_fnc_arsenalBox;
    AIZ9_fnc_arsenalBox = {
        params ["_pos", ["_kind", "full"], ["_side", "west"]];
        private _r = _this call AIZ30_boxOrig;
        if (_r isEqualType createHashMap && {_r getOrDefault ["ok", false]} && {(toLower _kind) == "full"}) then {
            private _b = [_r get "vehicle"] call AIZ11_fnc_objOf;
            if (!isNull _b) then { [_b, true] call ace_arsenal_fnc_initBox; _r set ["ace", true] };
        };
        _r
    };
};
diag_log "AIZ30: unit limits raised for group operations (90 live units)";
