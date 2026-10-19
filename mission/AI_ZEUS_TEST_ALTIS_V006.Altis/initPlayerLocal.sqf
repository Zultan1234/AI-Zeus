if (!hasInterface) exitWith {};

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

    // Only accept messages associated with an actual player.
    if (
        !isNull _person &&
        {_name isNotEqualTo ""} &&
        {_name isNotEqualTo "HQ"} &&
        {_text isNotEqualTo ""}
    ) then {
        diag_log format ["AIZEUS_CHAT %1|%2|%3", _name, _text, _channel];
    };

    false
}];

diag_log "AIZEUS: player chat handler loaded";