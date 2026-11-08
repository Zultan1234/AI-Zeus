// AI ZEUS V016 - the AI camera as a small framed picture that the agent crops out of a screenshot.
// The V015 R2T read-back (RVExtensionGGetR2TTexture) never worked, but the camera itself always rendered: the host saw
// HQ from above in the corner thumbnail. So the agent now does what a human would: it shows that picture for about a
// second in a small framed box (bottom-right), takes a screenshot of the Arma window and cuts the box out. The frame
// colour changes on every shot so a stale box is never mistaken for the new one. The host's own view never moves.
//
//   [target, view, size, from, px, hold, colour] call AIZ16_fnc_camShow  -> {ok, token, rect, colour, ...}
//   call AIZ16_fnc_camHide
//   [key] call AIZ16_fnc_keyInfo                                       -> {ok, pos (ASL), r, name, cls, veh}

AIZ16_cam = objNull;
AIZ16_camToken = 0;
AIZ16_camDisp = displayNull;
AIZ16_camColors = [[1, 0, 1, 1], [0, 1, 1, 1]];          // magenta, cyan (the agent looks for exactly these)

AIZ16_fnc_fail = { params ["_code", ["_extra", []]]; createHashMapFromArray ([["ok", false], ["code", _code]] + _extra) };

// the display that is in front: Zeus, the map, or the normal game view
AIZ16_fnc_topDisplay = {
    private _z = findDisplay 312;
    if (!isNull _z) exitWith { [_z, "zeus"] };
    if (visibleMap) exitWith { [findDisplay 12, "map"] };
    [findDisplay 46, "game"]
};

// [key] -> where the thing is and how big (radius in m), for framing the camera
AIZ16_fnc_keyInfo = {
    params ["_k"];
    private _o = [_k] call AIZ5_fnc_obj;
    if (_o isEqualType grpNull) then { _o = if (isNull _o) then { objNull } else { leader _o } };
    if (isNull _o) exitWith { ["NOT_FOUND"] call AIZ16_fnc_fail };
    private _bb = boundingBoxReal _o;
    private _r = (_bb select 2) max 1.5;
    createHashMapFromArray [["ok", true], ["pos", getPosASL _o], ["r", round (_r * 10) / 10],
        ["name", getText (configOf _o >> "displayName")], ["cls", typeOf _o],
        ["veh", (_o isKindOf "LandVehicle") || {_o isKindOf "Air"} || {_o isKindOf "Ship"}], ["dir", round (getDir _o)]]
};

AIZ16_fnc_camHide = {
    AIZ16_camToken = AIZ16_camToken + 1;
    { private _c = uiNamespace getVariable [_x, controlNull]; if (!isNull _c) then { ctrlDelete _c }; uiNamespace setVariable [_x, controlNull] } forEach ["AIZ16_camFrame", "AIZ16_camPic"];
    if (!isNull AIZ16_cam) then {
        AIZ16_cam cameraEffect ["terminate", "back", "aiz16cam"];
        camDestroy AIZ16_cam;
        AIZ16_cam = objNull;
    };
    true
};

// target [x,y] or [x,y,zASL]; view top | over | close | approach | low; size = radius of the thing (m);
// from = [x,y] the side to look from ([] = from the host); px = picture size in screen pixels; hold = auto-hide (s)
AIZ16_fnc_camShow = {
    params ["_t", ["_view", "over"], ["_size", 4], ["_from", []], ["_px", 280], ["_hold", 4], ["_colour", 0]];
    if (!hasInterface) exitWith { ["NO_INTERFACE"] call AIZ16_fnc_fail };
    if (!isPipEnabled) exitWith { ["PIP_OFF: picture-in-picture is off in Options > Video"] call AIZ16_fnc_fail };
    if (!isGameFocused) exitWith { ["NOT_FOCUSED: Arma is not the window in front"] call AIZ16_fnc_fail };
    if (!isNull (findDisplay 49)) exitWith { ["MENU: the pause menu is open"] call AIZ16_fnc_fail };
    private _tz = if (count _t > 2) then { _t select 2 } else { (getTerrainHeightASL [_t select 0, _t select 1]) + 1 };
    private _tp = [_t select 0, _t select 1, _tz];
    if (_from isEqualTo []) then { _from = getPosASL player };
    if ((_tp distance2D _from) < 3) then { _from = _tp vectorAdd [0, -20, 0] };
    private _b = _tp getDir [_from select 0, _from select 1, 0];
    private _r = (_size max 2) min 80;
    private _dh = switch (_view) do {
        case "top": { [2 + _r * 0.5, 8 + _r * 3.2] };
        case "close": { [4 + _r * 1.6, 2 + _r * 0.8] };
        case "approach": { [25 + _r * 4, 6 + _r] };
        case "low": { [10 + _r * 2, 1.8] };
        default { [6 + _r * 2.2, 8 + _r * 2.4] };
    };
    private _xy = _tp getPos [_dh select 0, _b];
    private _cz = ((getTerrainHeightASL _xy) max (_tz - 1)) + (_dh select 1);
    private _cp = [_xy select 0, _xy select 1, _cz];
    if (isNull AIZ16_cam) then {
        AIZ16_cam = "camera" camCreate (ASLToAGL _cp);
        AIZ16_cam cameraEffect ["internal", "back", "aiz16cam"];
        "aiz16cam" setPiPEffect [0];
        AIZ16_cam camSetFov 0.55;                       // V017: narrower (0.75 made scenes tiny in a 280 px picture)
    };
    AIZ16_cam camSetPos (ASLToAGL _cp);
    AIZ16_cam camSetTarget (ASLToAGL _tp);
    AIZ16_cam camCommit 0;

    // the framed picture, bottom-right, on whatever display is in front
    (call AIZ16_fnc_topDisplay) params ["_d", "_dname"];
    if (isNull _d) exitWith { call AIZ16_fnc_camHide; ["NO_DISPLAY"] call AIZ16_fnc_fail };
    if (_d isNotEqualTo AIZ16_camDisp) then {
        { private _c = uiNamespace getVariable [_x, controlNull]; if (!isNull _c) then { ctrlDelete _c }; uiNamespace setVariable [_x, controlNull] } forEach ["AIZ16_camFrame", "AIZ16_camPic"];
        AIZ16_camDisp = _d;
    };
    private _fr = uiNamespace getVariable ["AIZ16_camFrame", controlNull];
    private _pic = uiNamespace getVariable ["AIZ16_camPic", controlNull];
    if (isNull _fr) then { _fr = _d ctrlCreate ["RscText", -1]; uiNamespace setVariable ["AIZ16_camFrame", _fr] };
    if (isNull _pic) then {
        _pic = _d ctrlCreate ["RscPicture", -1];
        _pic ctrlSetText "#(argb,512,512,1)r2t(aiz16cam,1.0)";
        uiNamespace setVariable ["AIZ16_camPic", _pic];
    };
    private _bw = 4 * pixelW;
    private _bh = 4 * pixelH;
    private _w = _px * pixelW;
    private _h = _px * pixelH;
    private _x0 = safeZoneX + safeZoneW - _w - _bw - 24 * pixelW;
    private _y0 = safeZoneY + safeZoneH - _h - _bh - 24 * pixelH;
    _fr ctrlSetBackgroundColor (AIZ16_camColors select (_colour mod 2));
    _fr ctrlSetText "";
    _fr ctrlSetPosition [_x0 - _bw, _y0 - _bh, _w + 2 * _bw, _h + 2 * _bh];
    _pic ctrlSetPosition [_x0, _y0, _w, _h];
    { _x ctrlShow true; _x ctrlSetFade 0; _x ctrlCommit 0 } forEach [_fr, _pic];

    // let the camera draw a few frames at its new place
    uiSleep 0.4;
    AIZ16_camToken = AIZ16_camToken + 1;
    private _tok = AIZ16_camToken;
    [_tok, _hold] spawn { params ["_tk", "_h"]; uiSleep _h; if (AIZ16_camToken == _tk) then { call AIZ16_fnc_camHide } };
    createHashMapFromArray [["ok", true], ["token", _tok], ["colour", _colour mod 2], ["display", _dname],
        ["rect", [(_x0 - safeZoneXAbs) / safeZoneWAbs, (_y0 - safeZoneY) / safeZoneH, _w / safeZoneWAbs, _h / safeZoneH]],
        ["res", getResolution], ["camZ", round (_cz - _tz)], ["dist", round (_dh select 0)], ["bearing", round _b],
        ["view", _view], ["focus", isGameFocused]]
};

diag_log "AIZ5_DIAG V016 camera panel ready";
