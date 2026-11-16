/*
    AI ZEUS V021 - MOD DETECTION (server). New, additive, READ-ONLY file. D7.

    AIZG_PACKS once per mission start: which known mods are loaded (by their CfgPatches entry), so the agent can
    switch its mod packs on. Reads the configuration only.
*/
if (!isServer) exitWith {};

AIZ21_fnc_packs = {
    private _known = [["rhs", "rhs_main"], ["rhsusf", "rhsusf_main"], ["rhsgref", "rhsgref_main"], ["ace", "ace_main"],
                      ["tfar", "task_force_radio"], ["lambs", "lambs_danger"], ["cba", "cba_main"], ["zen", "zen_main"]];
    private _on = [];
    { if (isClass (configFile >> "CfgPatches" >> (_x select 1))) then { _on pushBack (_x select 0) } } forEach _known;
    ["AIZG_PACKS", "packs", createHashMapFromArray [["e", AIZP_epoch], ["t", time], ["mods", _on], ["world", worldName]]] call AIZ21_fnc_emit;
};

diag_log "AIZ5_DIAG V021 mod detection loaded";
