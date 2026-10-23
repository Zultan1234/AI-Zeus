if (!hasInterface) exitWith {};

// AI ZEUS V008 chat hook. Logs every chat line with diagnostics; the AGENT decides what is real player
// talk (known player names + a filter for Arma's automatic callouts like "Injured", "Contact - ...").
// (V008 first build dropped lines here on sentenceType/isPlayer - in game that blocked typed chat too.)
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
        private _who = if (_name isNotEqualTo "") then { _name } else { if (!isNull _person) then { name _person } else { _from } };
        diag_log format ["AIZEUS_CHAT %1|%2|%3|%4|%5", _who, _text, _channel, _sentenceType, [0, 1] select (!isNull _person && {isPlayer _person})];
    };

    false
}];

diag_log "AIZEUS: player chat handler loaded (V008b)";
