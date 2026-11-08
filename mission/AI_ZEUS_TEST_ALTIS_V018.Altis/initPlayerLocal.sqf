if (!hasInterface) exitWith {};

// AI ZEUS V010 chat hook.
// V009b bug: every client wrote chat into ITS OWN log, but the agent only reads the host's log - so direct and
// vehicle chat from other players (which the host never receives) was lost. Now the line the local player typed
// is sent to the server, which logs it once (AIZ10_fnc_chatIn de-duplicates).
// The agent still decides what is real player talk (known players + a filter for Arma's automatic callouts).
AIZEUS_chatEH = addMissionEventHandler ["HandleChatMessage", {
    params [
        "_channel",
        "_owner",
        "_from",
        "_text",
        "_person",
        "_name",
        "_strID",
        "_forced",
        "_isPlayerMessage",
        ["_sentenceType", 0],
        ["_chatMessageType", 0],
        ["_params", []]
    ];

    if (_text isNotEqualTo "" && {_name isNotEqualTo "HQ"}) then {
        private _mine = (!isNull _person && {_person == player || {_person == vehicle player}}) || {_name isEqualTo (name player)};
        private _who = if (_mine) then { name player } else {
            if (!isNull _person && {_person isKindOf "CAManBase"}) then { name _person } else { if (_name isNotEqualTo "") then { _name } else { _from } }
        };
        private _isPl = [0, 1] select (_mine || {!isNull _person && {isPlayer _person}});
        private _inVeh = [0, 1] select (_mine && {vehicle player != player});
        private _args = [_who, _text, _channel, _sentenceType, _isPl, _inVeh];
        if (isServer) then {
            _args call AIZ10_fnc_chatIn;                       // host: everything it receives, plus its own lines
        } else {
            if (_mine) then { _args remoteExec ["AIZ10_fnc_chatIn", 2] };   // other players: only what they typed
        };
    };

    false
}];

// the server-side logger (also defined in aizeus10.sqf; defined here too so the host never misses early lines)
if (isServer && {isNil "AIZ10_fnc_chatIn"}) then {
    AIZ10_chatSeen = createHashMap;
    AIZ10_fnc_chatIn = {
        params ["_who", "_text", ["_channel", -1], ["_st", 0], ["_isPl", 0], ["_inVeh", 0]];
        private _k = format ["%1|%2", _who, _text];
        if (diag_tickTime - (AIZ10_chatSeen getOrDefault [_k, -99]) < 2) exitWith {};
        AIZ10_chatSeen set [_k, diag_tickTime];
        diag_log format ["AIZEUS_CHAT %1|%2|%3|%4|%5|%6", _who, _text, _channel, _st, _isPl, _inVeh];
    };
};

diag_log "AIZEUS: player chat handler loaded (V010 - relayed to the server)";
