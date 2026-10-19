/*
    AI ZEUS V4 - general chat primitive (server)
    [channel, text, speaker, side, target, display] call AIZ4_fnc_chat
      channel : "global" | "side" | "group" | "direct"
      text    : message (1..400 chars)
      speaker : name shown before the text (default "HQ")
      side    : for channel "side": west|east|independent|civilian (default: the players' side)
      target  : for "group"/"direct": player name (case-insensitive, partial match allowed)
      display : "chat" (systemChat line) | "hint" | "title" (centre-screen text)
    Returns a hashmap: ok, recipients (number of players reached) or code + players list.
    Delivery uses remoteExec of systemChat/hint/titleText (V2 found systemChat reliable;
    sideChat with null units produced errors there).
*/
if (!isServer) exitWith {};

AIZ4_fnc_findPlayer = {
    params ["_name"];
    private _n = toLower _name;
    private _pl = allPlayers select { !(_x isKindOf "HeadlessClient_F") };
    private _i = _pl findIf { toLower (name _x) isEqualTo _n };
    if (_i < 0) then { _i = _pl findIf { ((toLower (name _x)) find _n) >= 0 } };
    if (_i < 0) exitWith { objNull };
    _pl select _i
};

AIZ4_fnc_chat = {
    params [["_channel", "global"], ["_text", ""], ["_speaker", "HQ"], ["_sideName", ""], ["_target", ""], ["_display", "chat"]];
    _channel = toLower _channel; _display = toLower _display;
    if (_text isEqualTo "" || {count _text > 400}) exitWith {
        createHashMapFromArray [["ok", false], ["code", "BAD_TEXT"], ["message", "text must be 1..400 characters"]]
    };
    private _names = (allPlayers select { !(_x isKindOf "HeadlessClient_F") }) apply { name _x };
    private _to = 0;
    private _prefix = "";
    private _count = count _names;
    switch (_channel) do {
        case "global": { _to = 0; _prefix = "" };
        case "side": {
            private _s = switch (toLower _sideName) do {
                case "west"; case "blufor": { west };
                case "east"; case "opfor": { east };
                case "independent"; case "guer"; case "indfor": { independent };
                case "civilian": { civilian };
                default { call AIZ3_fnc_playerSide };
            };
            _to = _s; _prefix = "[Side] ";
            _count = { side group _x == _s } count allPlayers;
        };
        case "group": {
            private _p = [_target] call AIZ4_fnc_findPlayer;
            if (isNull _p) exitWith { _to = -1 };
            _to = group _p; _prefix = "[Group] ";
            _count = { isPlayer _x } count (units group _p);
        };
        case "direct": {
            private _p = [_target] call AIZ4_fnc_findPlayer;
            if (isNull _p) exitWith { _to = -1 };
            _to = _p; _prefix = "[Direct] "; _count = 1;
        };
        default { _to = -2 };
    };
    if (_to isEqualTo -1) exitWith {
        createHashMapFromArray [["ok", false], ["code", "PLAYER_NOT_FOUND"], ["target", _target], ["players", _names]]
    };
    if (_to isEqualTo -2) exitWith {
        createHashMapFromArray [["ok", false], ["code", "BAD_CHANNEL"], ["allowed", ["global", "side", "group", "direct"]]]
    };
    private _line = format ["%1%2: %3", _prefix, _speaker, _text];
    switch (_display) do {
        case "hint":  { [_line] remoteExec ["hint", _to] };
        case "title": { [[_line, "PLAIN DOWN", 1.5]] remoteExec ["titleText", _to] };
        default       { [_line] remoteExec ["systemChat", _to] };
    };
    diag_log format ["AIZEUS: %1 (%2/%3): %4", _speaker, _channel, _display, _text];
    createHashMapFromArray [["ok", true], ["channel", _channel], ["recipients", _count]]
};

diag_log "AIZ4: chat loaded";
