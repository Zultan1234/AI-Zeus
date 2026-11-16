/*
    AI ZEUS V021 - TAG REPORT (server). New, additive, READ-ONLY file. D4 §2.3.

    AIZG_TAGS: every entity carrying an action tag (AIZ21_tag) with its kind, reference, alive flag and position.
    Emitted every 30 s by the loop in aizeus21_init.sqf and by the gate after each AIZG_END. Reads only.
*/
if (!isServer) exitWith {};

AIZ21_fnc_tags = {
    ["AIZG_TAGS", "tags", createHashMapFromArray [["t", time], ["items", [[]] call AIZ21_fnc_qTags]]] call AIZ21_fnc_emit;
};

diag_log "AIZ5_DIAG V021 tag report loaded";
