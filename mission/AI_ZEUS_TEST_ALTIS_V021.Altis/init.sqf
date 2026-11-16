// V012: the old V2/V3 file importers stay off (the agent uses the DLL / V5 channels). true = old behaviour.
AIZ12_legacyImport = false;
// V020P (Curator prototype): the dig-in loop reads AIZ13_digIn with a default of true and nothing else assigns it,
// so it is switched off here, before the loop can start. aizeus20p_init.sqf sets it again and reports every switch.
AIZ13_digIn = false;
[] execVM "aizeus_init.sqf";
[] execVM "aizeus3_init.sqf";
[] execVM "aizeus4_init.sqf";
[] execVM "aizeus5_init.sqf";
[] execVM "aizeus6_init.sqf";
[] execVM "aizeus7_init.sqf";
[] execVM "aizeus8_init.sqf";
[] execVM "aizeus9_init.sqf";
[] execVM "aizeus10_init.sqf";
[] execVM "aizeus11_init.sqf";
[] execVM "aizeus12_init.sqf";

[] execVM "aizeus13_init.sqf";
[] execVM "aizeus14_init.sqf";
[] execVM "aizeus15_init.sqf";
[] execVM "aizeus16_init.sqf";
[] execVM "aizeus18_init.sqf";
[] execVM "aizeus20p_init.sqf";
// V021: the gate, queries and reports (aizeus21_*.sqf); loaded last
[] execVM "aizeus21_init.sqf";
