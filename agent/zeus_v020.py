#!/usr/bin/env python3
"""
AI ZEUS V015
============
V011 + the first V011 playtest (2 Nov 2026) + Mahdi's notes ("give Zeus much better eyes and direct control"):
  * EYES (zeus12/eyes.py, aizeus12_eyes.sqf): a true sitrep per player (place, building, vehicle seat, what he looks at,
    who sees whom, health/ammo, activity; EMPTY vehicles are parked, never enemies), a combat journal (kills with weapon /
    range / headshot / whether the victim saw it, players hit and from where, their shooting), map knowledge (helipads,
    checkpoint roads, ridges, open ground, tables) and placement judged by code (place_for). A TRUTH GATE checks what
    HQ / Zeus / the hint box say against those facts; gut-feeling hints only when a real unseen enemy is close.
  * DIRECT CONTROL: a puppet controller for civilians / hostages / prisoners (follow, lead, board, hands up, captive...
    clean transitions, movement confirmed before an NPC may promise it) and a COMMANDER that hands enemy groups PLAYS
    the mission runs (bound, flank, ambush, hunt, fall back, sniper relocate, clear building) from what they KNOW.
  * SETS: compositions WITH PEOPLE (posed guards, manned guns) where they belong - a checkpoint across a real road, an
    AA site on a ridge away from HQ, a field helipad when there is no real one. Decoration controls poses.
  * Structured operations (type + arc + content check), a twist deck, names set at spawn ("Yannis" is Yannis), one
    transport per pickup, helicopters that really land, intel on tables, every game starts with clean memory.
  * Fixes: building search (aizeus9 line 34), group keys for people (aizeus5_effects line 59), legacy importer spam.

AI ZEUS V010
============
V009b + the last playtest + the friend's v9.1 ideas:
  * delivery: stateless DLL in the game folder + game-folder link + inbox + mission files, gap skip/resend
  * chat from anywhere (relayed to the server), passengers hear you, vehicle chat -> crew
  * rescue flow: obvious hostages (task, blindfold, call-outs), escorts board and leave vehicles with you
  * consistent *actions* (zeus10/rules.py + actions.json), checked shortcut for simple requests (zeus10/shortcut.py)
  * tactics officer (LAMBS / vanilla) with fairness limits, decoration v2, 14 prebuilt skills (zeus10/tools10.py)

AI ZEUS V009
============
V008 + the V008 playtest notes (6/10: good enemy layout, weak locations / immersion):
  * buildings first: find_building, garrison_building (commander/barracks INSIDE real buildings), hostages in rooms,
    intel items on tables - bases are refused in open fields (code check)
  * ambience officer: the Director says WHAT ("occupied town, level 2"), a fast officer picks WHERE from a real
    survey (roads, buildings), code builds templates (checkpoint, burning tyres, command post, market...), sets
    animations, radio chatter; prayer call / church bells only on fitting maps at fitting times
  * space-bar moments: free hostages (they then follow you into vehicles), take intel (marker + event), hold actions
  * default skill library: pylons, time/weather, stamina, heal/revive/respawn, give Zeus, arsenal box, civilian
    get-in/follow, sounds/music - so the skill builder isn't asked for them
  * resource rules: an order that costs too much is replaced by the nearest cheap equivalent (and logged in the
    wishlist); create_skill stops after one failure per order; skill-name matcher fixed
  * signal-to-token: thinking only for new orders / escalations, quiet follow-ups skipped when nothing changed,
    follow-ups get 2 rounds

(V007 notes below still apply.)
V006 + the fixes from the first V006 playtest ("sometimes less is better"):
  * verifier: stage names / ids checked, code checks are the authority -> no more duplicate medic
  * no overloading: duplicate-request guard, consult grants only what was asked, friendly-force limit
  * nearby_help: a friendly soldier already next to the player heals / repairs / covers him first
  * any AI next to you hears direct chat (soldiers, pilots, crews, rarely enemies) and can act on it;
    people near you sometimes speak first (rare)
  * en-route encounters (checkpoints, broken-down cars, refugees, small patrols)
  * the players' map markers are visible to the AI ("marker:<text>")
  * quiet radio: short calls (word cap), minimum gap between unsolicited calls, silence in contact,
    one voice, callsign pinned

V006 notes:
  * console fix      - QuickEdit off + background printer: Comms no longer freezes until you alt-tab
  * task board       - every order/promise that takes time is a task with code-checked success criteria
  * verifier         - code measures tasks in the game (positions, landed, aboard, stages); HQ only
                       reports what it measured ("engineers 900 m out, stuck" - not "behind you")
  * task officers    - small ReAct loop per task: plan WHERE (LZ / staging finder) -> act -> verify -> fix
  * Comms <-> Director - HQ asks command (ask_director) and gets a real decision; command briefs HQ
  * pacing governor  - hard limits on running tasks, force actions per window and hints
  * mission designer - one creative call -> layered operation in phases, deployed by code
  * human HQ         - a named officer with personality, mood and memory; pilots talk for themselves
  * per-role temperature, feature switches in config.json, API key read from start_v007.bat only

(V5 notes below still apply.)

VOICES (who answers whom - decided by code, not by the model)
  direct channel  -> the civilian standing next to the player answers, in character
                     (nobody within earshot -> a hint says so)
  side/group/command/vehicle -> HQ on the real side radio (sideChat, no "[Side]" prefixes)
  global          -> Zeus, the game master (out of character, light humour)
  *asterisks*     -> an ACTION: Zeus adjudicates it against the real world (D&D style):
                     *attach crate to car*, *search for intel*, *punch the resident* ...
  top-right hints -> Zeus narration and occasional grounded "gut feeling" hints

DIRECTOR  (orders, operations with a clock, placing forces exactly, transport)
  locations are words: "Telos", "place:Telos", "player:mahdi", "HQ", "grid:162172", "objective:OBJ1"
  place_units (garrison/defend/patrol/wander, civilians with names), set_objective (clear/reach/manual),
  transport (helicopter/car pick-up -> drop-off -> return), skills (use/create), V2 actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import queue
import random
import re
import sys
import threading
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from zeus5 import dsl  # noqa: E402
from zeus5 import runtime as rt  # noqa: E402
from zeus5.library import open_library  # noqa: E402
from zeus5.runtime import (Assembler, Bridge, Memory, RptTail, WorldState, ZeusTrace,  # noqa: E402
                           cprint, jitter_minutes, load_config, parse_json_text)
from zeus5.seeds import seed_library  # noqa: E402
from zeus5.skillsmith import SkillSmith, catalog_text, fill_and_check_params, signature  # noqa: E402
from zeus6 import console as zconsole  # noqa: E402
from zeus6 import persona as zpersona  # noqa: E402
from zeus6.designer import DESIGNER_SYS, PhaseRunner, PlanError, validate_plan  # noqa: E402
from zeus6.governor import Governor  # noqa: E402
from zeus6.officer import TaskOfficers  # noqa: E402
from zeus6.taskboard import TaskBoard  # noqa: E402
from zeus6.verifier import Verifier, normalise  # noqa: E402
from zeus8 import voices as v8  # noqa: E402
from zeus17 import voice17  # noqa: E402
from zeus17.tools17 import Tools17  # noqa: E402
from zeus18 import tools18 as ztools18  # noqa: E402
from zeus18.bundles import director_bundle  # noqa: E402
from zeus18.comms import ClaimGuard, Outbox  # noqa: E402
from zeus18.controller import OperationController  # noqa: E402
from zeus18.premise import is_op_request  # noqa: E402
from zeus18.store import OpStore  # noqa: E402
from zeus18.tools18 import T18, Tools18  # noqa: E402
from zeus18.vision18 import Inspector  # noqa: E402
v8.ZEUS_TEXT_SYS = voice17.ZEUS_TEXT_SYS                 # V017: a fun, friendly Zeus (V016 playtest: rude, too serious)
from zeus8.comms import CommsContext  # noqa: E402
from zeus8.livesync import LiveSync  # noqa: E402
from zeus8.models import Router, load_keys  # noqa: E402
from zeus8.registry import Registry  # noqa: E402
from zeus9 import voices as v9  # noqa: E402
from zeus9.ambience import AmbienceOfficer  # noqa: E402,F401  (kept for older tests; V011 uses DecorationOfficer)
from zeus9.budget import OrderCost, Wishlist, fingerprint  # noqa: E402
from zeus9.tools9 import META9, OBSERVE9, T9, Tools9  # noqa: E402
from zeus10.desk import ActionDesk  # noqa: E402
from zeus10.tools10 import META10, T10, Tools10  # noqa: E402
from zeus10.tactics import TacticsOfficer  # noqa: E402
from zeus10.shortcut import Shortcut  # noqa: E402
from zeus11 import culture as zculture  # noqa: E402
from zeus11 import fuzzy as zfuzzy  # noqa: E402
from zeus11.decor import DecorationOfficer  # noqa: E402
from zeus11.mapdraw import MapDrawer  # noqa: E402
from zeus11.tools11 import META11, T11, Tools11, patch_schemas  # noqa: E402
from zeus12 import eyes as zeyes  # noqa: E402
from zeus12.commander import Commander  # noqa: E402
from zeus12.decor12 import DecorationOfficer12  # noqa: E402
from zeus12.memory12 import NEWEST_RULE, Memory12, TopicGuard  # noqa: E402
from zeus12.ops import DESIGNER_V12, PhaseRunner12, validate_plan12  # noqa: E402
from zeus12.tools12 import META12, OBSERVE12, T12, Tools12, patch_schemas12  # noqa: E402
from zeus12.twists import TwistDeck  # noqa: E402,F401
from zeus13 import tools13 as ztools13  # noqa: E402
from zeus13.commander13 import Commander13  # noqa: E402
from zeus13.decor13 import DecorationOfficer13  # noqa: E402
from zeus13.life import TownLife  # noqa: E402
from zeus13.ops13 import DESIGNER_V13, PhaseRunner13, validate_plan13  # noqa: E402
from zeus13.quick import Shortcut13  # noqa: E402
from zeus13.tools13 import T13, Tools13, patch_schemas13  # noqa: E402
from zeus13.truth13 import PromiseGuard, TruthGate13  # noqa: E402
from zeus13.twists13 import TwistDeck13  # noqa: E402,F401
from zeus14 import tools14 as ztools14  # noqa: E402
from zeus14.actions import ActionLog  # noqa: E402
from zeus14.claims import ClaimMaker  # noqa: E402
from zeus14.creative import OpsHistory  # noqa: E402
from zeus14.factions import Factions  # noqa: E402
from zeus14.library import CompositionLibrary  # noqa: E402
from zeus14.oprecord import OpRecord, PromiseGuard14  # noqa: E402
from zeus14.ops14 import PhaseRunner14  # noqa: E402
from zeus14.pacing import Pacing  # noqa: E402
from zeus14.sites import SiteDB  # noqa: E402
from zeus14.tools14 import T14, Tools14, patch_schemas14  # noqa: E402
from zeus14.twists14 import TwistDeck14  # noqa: E402
from zeus14.vision import Vision  # noqa: E402,F401
from zeus15 import tools15 as ztools15  # noqa: E402
from zeus15.ground import Ground  # noqa: E402
from zeus15.tools15 import T15, Tools15, patch_schemas15  # noqa: E402
from zeus15.vision15 import Vision15  # noqa: E402
from zeus16 import tools16 as ztools16  # noqa: E402
from zeus16.camera16 import Vision16  # noqa: E402
from zeus16.tools16 import Tools16, patch_schemas16  # noqa: E402

VERSION = "V020"

MEMORY_PATH = ROOT / "zeus_memory.json"
TASKS_PATH = ROOT / "zeus_tasks.json"
COMMS_PATH = ROOT / "comms_memory.json"
PROMISE_RE = re.compile(r"\b(on (?:its|their|the|our) way|inbound|en ?route|eta\b|dispatched|rolling|spinning up|wheels up|"
                        r"behind you|coming (?:to|for) (?:you|get)|sending (?:you )?(?:a|an|the|some)|will arrive|arriving|"
                        r"be there in|is coming|are coming|heading (?:to|your way))", re.I)
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def compass(bearing) -> str:
    return COMPASS[int(((float(bearing) % 360) + 22.5) // 45) % 8]
HELI = {"west": "B_Heli_Transport_01_F", "east": "O_Heli_Light_02_unarmed_F", "independent": "I_Heli_Transport_02_F"}
CAR = {"west": "B_MRAP_01_F", "east": "O_MRAP_02_F", "independent": "I_MRAP_03_F"}


def q(v) -> str:
    return dsl.sqf_str(str(v))


def trim_words(text: str, cap: int) -> str:
    """Cut to at most `cap` words, at the end of a sentence when one ends late enough."""
    w = str(text).split()
    if len(w) <= cap:
        return str(text)
    cut = " ".join(w[:cap])
    for mark in (". ", "! ", "? "):
        i = cut.rfind(mark)
        if i > len(cut) * 0.5:
            return cut[:i + 1]
    return cut.rstrip(",;:-") + "..."


def short(obj, n=160):
    s = obj if isinstance(obj, str) else json.dumps(obj, default=str)
    return s if len(s) <= n else s[:n - 3] + "..."


def cap_text(parts, tail="", max_chars=7000) -> str:
    """V008 context budget: keep the header and the newest/most important parts, trim the middle sections."""
    body = list(parts)
    total = sum(len(x) + 1 for x in body) + len(tail)
    i = len(body) - 1
    while total > max_chars and i > 1:
        if body[i].startswith(("MEMORY", "V2 AI GROUPS", "EVENTS:", "PLACES")) and len(body[i]) > 200:
            cut = min(len(body[i]) - 200, total - max_chars)
            body[i] = body[i][:len(body[i]) - cut] + " ..."
            total -= cut
        i -= 1
    out = "\n".join(body + ([tail] if tail else []))
    return out if len(out) <= max_chars * 1.3 else out[: int(max_chars * 1.3)] + "\n" + tail


def sch(props, req=None):
    return {"type": "object", "properties": props, "required": req or []}


LOC = {"type": "string", "description": "town name ('Telos'), 'player:<name>', 'players', 'HQ', 'grid:162172', 'objective:<id>', "
                                       "'site:S3', 'marker:<text of a player map marker>' or '[x,y]'"}
SIDE = {"type": "string", "enum": ["east", "west", "independent"]}

# ===================================================================== TOOLS
T = {
    # ---- observation (budgeted)
    "get_player_context": {"description": "What a player perceives: nearby enemies (with direction), civilians (npc keys), vehicles, objects, place.",
                           "input_schema": sch({"player": {"type": "string"}})},
    "find_vehicles": {"description": "Existing vehicles near a location (e.g. helicopters at HQ). Returns vehicle keys for transport.",
                      "input_schema": sch({"kind": {"type": "string", "enum": ["helicopter", "car", "plane", "boat", "any"]},
                                           "near": LOC, "radius": {"type": "number"}}, ["kind"])},
    "find_spots": {"description": "Engine-scored terrain near the players (ambush, overwatch, lz, hide...).",
                   "input_schema": sch({"purpose": {"type": "string", "enum": ["ambush", "overwatch", "sniper", "garrison", "urban", "lz", "flat", "vehicle", "retreat", "hide"]},
                                        "min_dist": {"type": "number"}, "max_dist": {"type": "number"}, "count": {"type": "integer"}}, ["purpose"])},
    # ---- world changes
    "place_units": {"description": "Place a group EXACTLY at a location. composition: fireteam(4) squad(8) sentries(2) at_team(3) civilians(count). "
                                   "posture: garrison (in buildings) | defend | patrol | hold | ambush | wander (civilians). "
                                   "Hostile units are never placed where a player can see them. Civilians get names + npc keys.",
                    "input_schema": sch({"side": {"type": "string", "enum": ["east", "west", "independent", "civilian"]},
                                         "composition": {"type": "string", "enum": ["fireteam", "squad", "sentries", "at_team", "civilians", "engineers", "medics"]},
                                         "description": {"type": "string", "description": "who they are and why they're here (registry)"},
                                         "location": LOC, "posture": {"type": "string", "enum": ["garrison", "defend", "patrol", "hold", "ambush", "wander"]},
                                         "radius": {"type": "number"}, "count": {"type": "integer"},
                                         "offset_m": {"type": "number"}, "offset_bearing": {"type": "number"},
                                         "reason": {"type": "string"}}, ["composition", "location", "reason"])},
    "set_objective": {"description": "Create/update an objective (map area + task). kind: clear (done when enemies that were there are gone - "
                                     "PLACE ENEMIES THERE), reach (done when a player arrives), manual (you set state). state: enemy|captured|lost.",
                      "input_schema": sch({"id": {"type": "string"}, "name": {"type": "string"}, "location": LOC,
                                           "radius": {"type": "number"}, "kind": {"type": "string", "enum": ["clear", "reach", "manual"]},
                                           "state": {"type": "string", "enum": ["enemy", "captured", "lost"]}}, ["id", "name", "location"])},
    "transport": {"description": "Move players with a vehicle: it drives/flies to pickup, waits for the passengers to board, goes to dropoff, "
                                 "waits for them to leave, returns. vehicle: 'spawn_helicopter' | 'spawn_car' | 'nearest_helicopter' (near HQ) | a vehicle key from find_vehicles.",
                  "input_schema": sch({"passengers": {"type": "array", "items": {"type": "string"}}, "pickup": LOC, "dropoff": LOC,
                                       "vehicle": {"type": "string"}, "side": SIDE, "reason": {"type": "string"}}, ["pickup", "dropoff", "vehicle", "reason"])},
    # ---- V006: planning WHERE, support that drives in, moving groups
    "find_site": {"description": "Find good ground near a location (scored by the engine): lz = open flat helicopter landing zone "
                                 "(no buildings/trees/enemies) | staging = road spot out of the players' sight for vehicles to start from | "
                                 "rally = meeting point | overwatch = high ground | drop = small clear spot. Returns site ids usable as 'site:S1'.",
                  "input_schema": sch({"purpose": {"type": "string", "enum": ["lz", "staging", "rally", "overwatch", "drop"]},
                                       "near": LOC, "min_m": {"type": "number"}, "max_m": {"type": "number"},
                                       "avoid_enemies_m": {"type": "number"}, "count": {"type": "integer"}}, ["purpose", "near"])},
    "send_support": {"description": "A support team DRIVES in from a staging road out of sight: engineers (repair truck; to=a vehicle key "
                                    "like 'V7' repairs it) | medic (treats players) | ammo (drops a crate) | infantry (fireteam reinforcement). "
                                    "Progress arrives as events; it is a real convoy, not a teleport.",
                     "input_schema": sch({"kind": {"type": "string", "enum": ["engineers", "medic", "ammo", "infantry"]},
                                          "to": {"type": "string", "description": "where they go: location word or a vehicle key 'V7'"},
                                          "side": SIDE, "staging": LOC, "reason": {"type": "string"}}, ["kind", "to", "reason"])},
    "move_group": {"description": "Order an existing group (key like P3): move to a location, hold, or follow a player.",
                   "input_schema": sch({"group": {"type": "string"}, "to": LOC, "mode": {"type": "string", "enum": ["move", "hold", "follow"]},
                                        "player": {"type": "string"}, "reason": {"type": "string"}}, ["group", "mode", "reason"])},
    "set_criteria": {"description": "TASK OFFICER: how code verifies your task is done. List of checks: "
                                    "{type: transport_stage, transport, stage, location?} (location = where it must drop them) | {type: support_stage, support, stage} | "
                                    "{type: vehicle_at, vehicle, location, radius} | {type: vehicle_landed, vehicle} | "
                                    "{type: players_aboard, vehicle, players?} | {type: group_at, group, location, radius} | "
                                    "{type: group_alive, group, min} | {type: group_cleared, group} (a CLEAR / kill task: the group is dead or gone) | "
                                    "{type: player_at, player, location, radius} | "
                                    "{type: objective_state, objective, state}.",
                     "input_schema": sch({"criteria": {"type": "array", "items": {"type": "object"}}}, ["criteria"])},
    "task_note": {"description": "TASK OFFICER: one line for HQ with details players need (LZ location, which road, what vehicle).",
                  "input_schema": sch({"note": {"type": "string"}}, ["note"])},
    "assign_task": {"description": "Give a job that takes time in the game to a TASK OFFICER (it plans where/how, acts, and code verifies it): "
                                   "transport (extraction/insertion) | support (engineers, medic, ammo) | reinforce | move (existing group) | "
                                   "deploy (place forces with care) | custom. Only after this may anyone tell players it is happening.",
                    "input_schema": sch({"kind": {"type": "string", "enum": ["transport", "support", "reinforce", "move", "deploy", "custom"]},
                                         "goal": {"type": "string", "description": "what must be true when done, concretely"},
                                         "players": {"type": "array", "items": {"type": "string"}}, "location": LOC,
                                         "deadline_min": {"type": "number"}, "details": {"type": "string"},
                                         "force_new": {"type": "boolean", "description": "only if a similar task exists and a SECOND one is really needed"}},
                                        ["kind", "goal"])},
    "cancel_task": {"description": "Cancel a task on the board (state why).",
                    "input_schema": sch({"task_id": {"type": "string"}, "reason": {"type": "string"}}, ["task_id", "reason"])},
    "design_operation": {"description": "Create a whole layered operation fast: one design call writes 2-4 phases (objectives, defenders, "
                                        "patrols, civilians with an informant, briefing, counter-attacks/QRF later) and code deploys them "
                                        "as their triggers fire. Also starts the operation clock.",
                         "input_schema": sch({"area": LOC, "minutes": {"type": "number"}, "brief": {"type": "string"},
                                              "difficulty": {"type": "string", "enum": ["easy", "normal", "hard"]}}, ["area", "brief"])},
    "tell_comms": {"description": "Brief HQ (the radio officer) with something it should know or pass on when players ask.",
                   "input_schema": sch({"note": {"type": "string"}}, ["note"])},
    "ask_director": {"description": "HQ asks COMMAND (the Director) - for any request (extraction, support, reinforcements, new task) or "
                                    "info you don't have. Returns command's real decision and any task created.",
                     "input_schema": sch({"question": {"type": "string"}}, ["question"])},
    "answer_comms": {"description": "COMMAND's answer to HQ's question (after assigning a task if you approve a request).",
                     "input_schema": sch({"answer": {"type": "string"},
                                          "decision": {"type": "string", "enum": ["approved", "denied", "pending", "info"]}}, ["answer", "decision"])},
    # ---- V008: general Zeus tools (one per KIND of job)
    "find_class": {"description": "Look up Arma class names by a name players use ('AH-6M', 'little bird', 'offroad', 'ammo box', "
                                  "'CSAT rifleman'). Mods included. Use before spawn_* when unsure.",
                   "input_schema": sch({"text": {"type": "string"}, "kind": {"type": "string", "enum": ["any", "vehicle", "air", "land", "boat", "static", "man", "object"]}},
                                       ["text"])},
    "spawn_vehicle": {"description": "Spawn ANY vehicle or object by name or class, EMPTY (crew none - players drive/fly it) or with AI crew. "
                                     "Placed on clear ground near the location. Describe it for the registry.",
                      "input_schema": sch({"what": {"type": "string", "description": "class name or a name like 'AH-6M' / 'offroad'"},
                                           "location": LOC, "crew": {"type": "string", "enum": ["none", "ai"]}, "side": SIDE,
                                           "direction": {"type": "number"}, "fuel": {"type": "number"}, "locked": {"type": "boolean"},
                                           "description": {"type": "string"}, "reason": {"type": "string"}}, ["what", "location"])},
    "spawn_units": {"description": "Spawn soldiers of ANY classes/names as one group (e.g. what='CSAT sniper' count 2, or a list of classes). "
                                   "Hostiles are never placed in the players' sight.",
                    "input_schema": sch({"what": {"type": "string", "description": "unit name/class, or comma-separated classes"},
                                         "count": {"type": "integer"}, "side": SIDE, "location": LOC,
                                         "posture": {"type": "string", "enum": ["garrison", "defend", "patrol", "hold", "ambush"]},
                                         "radius": {"type": "number"}, "description": {"type": "string"}, "reason": {"type": "string"}},
                                        ["what", "location"])},
    "set_properties": {"description": "General property editor for any vehicle / unit / group: target = key (V12, P3, N5), 'player:<name>', "
                                      "'vehicle_of:<name>' or 'nearest_vehicle:<name>'. Set only what's needed.",
                       "input_schema": sch({"target": {"type": "string"}, "fuel": {"type": "number"}, "refuel": {"type": "boolean"},
                                            "damage": {"type": "number"}, "repair": {"type": "boolean"}, "heal": {"type": "boolean"},
                                            "ammo": {"type": "number"}, "rearm": {"type": "boolean"}, "locked": {"type": "boolean"},
                                            "engine": {"type": "boolean"}, "captive": {"type": "boolean"}, "allowDamage": {"type": "boolean"},
                                            "skill": {"type": "number"}, "hidden": {"type": "boolean"},
                                            "behaviour": {"type": "string", "enum": ["CARELESS", "SAFE", "AWARE", "COMBAT", "STEALTH"]},
                                            "combatMode": {"type": "string", "enum": ["BLUE", "GREEN", "WHITE", "YELLOW", "RED"]},
                                            "speedMode": {"type": "string", "enum": ["LIMITED", "NORMAL", "FULL"]}, "reason": {"type": "string"}},
                                           ["target"])},
    "delete_object": {"description": "Remove a vehicle / unit / group (with its AI crew). Never players.",
                      "input_schema": sch({"target": {"type": "string"}, "reason": {"type": "string"}}, ["target", "reason"])},
    "teleport": {"description": "Move a player, unit, group or vehicle to a location (players: only on operator/admin order or a "
                                "fair game-master reason).",
                 "input_schema": sch({"target": {"type": "string"}, "to": LOC, "reason": {"type": "string"}}, ["target", "to", "reason"])},
    "smite": {"description": "Zeus punishment: warning (lightning bolt next to them) | wound | lightning (strike on them) | kill. "
                             "lightning/kill on a player ONLY under an operator/admin GOD MODE order.",
              "input_schema": sch({"target": {"type": "string"}, "mode": {"type": "string", "enum": ["warning", "wound", "lightning", "kill"]},
                                   "reason": {"type": "string"}}, ["target", "mode", "reason"])},
    "lookup": {"description": "Look a person / squad / vehicle up in the WORLD REGISTRY by name or key: who they are, state "
                              "(alive/dead), where (grid), what they know. Use it before believing or repeating a claim.",
               "input_schema": sch({"text": {"type": "string"}}, ["text"])},
    "describe": {"description": "Set or correct the registry description / purpose of something already placed (key).",
                 "input_schema": sch({"key": {"type": "string"}, "description": {"type": "string"}, "purpose": {"type": "string"}}, ["key", "description"])},
    "nearby_help": {"description": "The nearest FRIENDLY soldier already near the player walks over and helps: heal (patches him up) | "
                                   "repair (fixes the damaged vehicle next to him) | cover (his team comes and guards him). Use this BEFORE "
                                   "send_support. Answers NO_FRIENDLY_NEAR if nobody is within radius.",
                    "input_schema": sch({"player": {"type": "string"}, "need": {"type": "string", "enum": ["heal", "repair", "cover"]},
                                         "radius": {"type": "number"}, "reason": {"type": "string"}}, ["player", "need", "reason"])},
    "encounter": {"description": "A small encounter on a road ahead of the players, out of their sight: civilian_checkpoint | "
                                 "broken_vehicle | refugees | small_patrol. Civilians get what they know from 'knowledge' and can be "
                                 "talked to on direct chat. Use sparingly (max one every ~8 min).",
                  "input_schema": sch({"kind": {"type": "string", "enum": ["civilian_checkpoint", "broken_vehicle", "refugees", "small_patrol"]},
                                       "location": LOC, "knowledge": {"type": "string"}, "reason": {"type": "string"}}, ["kind", "location"])},
    "soldier_order": {"description": "The soldier the player is talking to does something on the spot: follow (the player) | hold | regroup.",
                      "input_schema": sch({"npc": {"type": "string"}, "order": {"type": "string", "enum": ["follow", "hold", "regroup"]},
                                           "player": {"type": "string"}}, ["npc", "order"])},
    "radio": {"description": "HQ speaks on the side radio net (real side channel). Short radio style, max ~30 words. "
                             "urgent=true only for things that cannot wait (TIME UP, casualty, immediate danger).",
              "input_schema": sch({"message": {"type": "string"}, "side": SIDE, "urgent": {"type": "boolean"},
                                   "callsign": {"type": "string", "enum": ["HQ", "Base", "PAPA_BEAR", "AirBase"]}}, ["message"])},
    "gm_say": {"description": "Zeus/game-master text. display: hint (top-right box: narration, outcomes, gut feelings) | global (Zeus in chat) | title (centre).",
               "input_schema": sch({"message": {"type": "string"}, "display": {"type": "string", "enum": ["hint", "global", "title"]},
                                    "player": {"type": "string", "description": "one player, or empty for everyone"}}, ["message"])},
    "npc_say": {"description": "A civilian (npc key, or nearest to the player) says something; only players within 30 m read it.",
                "input_schema": sch({"npc": {"type": "string"}, "message": {"type": "string"}, "player": {"type": "string"}}, ["message"])},
    "brief_npc": {"description": "Make someone a CHARACTER: name (their in-game name is changed to it), role, persona, what they know, "
                                 "secrets, relations. Players can then find and question them on direct chat.",
                  "input_schema": sch({"npc": {"type": "string"}, "name": {"type": "string"}, "role": {"type": "string"},
                                       "persona": {"type": "string"}, "knowledge": {"type": "string"}, "secrets": {"type": "string"},
                                       "relations": {"type": "string"}}, ["npc", "knowledge"])},
    "civ_react": {"description": "A civilian reacts physically: flee | cower | surrender | calm | approach | follow (the player).",
                  "input_schema": sch({"npc": {"type": "string"}, "reaction": {"type": "string", "enum": ["flee", "cower", "surrender", "calm", "approach", "follow"]},
                                       "player": {"type": "string"}}, ["reaction"])},
    "animate": {"description": "Make a player or npc perform: pushups | squats | surrender (e.g. a funny penalty).",
                "input_schema": sch({"target_kind": {"type": "string", "enum": ["player", "npc"]}, "target": {"type": "string"},
                                     "preset": {"type": "string", "enum": ["pushups", "squats", "surrender"]}, "reps": {"type": "integer"}},
                                    ["target_kind", "target", "preset"])},
    "attach_object": {"description": "Player attaches ANY nearby object or vehicle to a nearby vehicle (on top, on the back, under a "
                                     "helicopter), also upside_down or sideways. Code checks mass vs people/equipment and answers "
                                     "ATTACHED / NEED_PEOPLE / NEED_CRANE / IMPOSSIBLE / NO_OBJECT_NEARBY / NO_VEHICLE_NEARBY / WHICH_OBJECT.",
                      "input_schema": sch({"player": {"type": "string"}, "object": {"type": "string"}, "vehicle": {"type": "string"},
                                          "orient": {"type": "string", "enum": ["normal", "upside_down", "sideways"]},
                                          "where": {"type": "string", "enum": ["top", "back", "under"]}}, ["player"])},
    "reveal_intel": {"description": "Put an intel marker on the map (e.g. after players found documents).",
                     "input_schema": sch({"location": LOC, "label": {"type": "string"}}, ["location", "label"])},
    "zeus_action": {"description": "V2 actions that find their own ground: ambush | overwatch | flank | reinforce | artillery (needs location) | smoke | flare | cleanup.",
                    "input_schema": sch({"action": {"type": "string", "enum": ["ambush", "overwatch", "flank", "reinforce", "artillery", "smoke", "flare", "cleanup"]},
                                         "side": SIDE, "size": {"type": "integer"}, "range": {"type": "number"}, "location": LOC,
                                         "reason": {"type": "string"}}, ["action", "reason"])},
    "tactical_action": {"description": "Squad behaviour on an existing V2 AI group index: bound | suppress | smoke | watch | dynamic_ambush | coord.",
                        "input_schema": sch({"action": {"type": "string", "enum": ["bound", "suppress", "smoke", "watch", "dynamic_ambush", "coord"]},
                                             "group_idx": {"type": "integer"}, "location": LOC, "reason": {"type": "string"}}, ["action", "reason"])},
    "change_arsenal": {"description": "Change the loadout of AI-created people (not players).",
                       "input_schema": sch({"target": {"type": "string", "enum": ["last_spawned", "nearest_spawned", "all_spawned", "named"]},
                                            "target_name": {"type": "string"},
                                            "role": {"type": "string", "enum": ["unarmed", "rifleman", "medic", "leader", "mg", "at", "marksman", "grenadier", "engineer", "crew", "pilot"]},
                                            "side": SIDE, "reason": {"type": "string"}}, ["target", "role", "reason"])},
    "cleanup_unseen": {"description": "Delete AI that Zeus placed and no player can see (end of an operation).",
                       "input_schema": sch({"keep_within_m": {"type": "number"}})},
    "use_skill": {"description": "Run a LIBRARY SKILL (listed in the system prompt). Position params accept location words.",
                  "input_schema": sch({"skill": {"type": "string"}, "params": {"type": "object"}, "reason": {"type": "string"}}, ["skill", "params", "reason"])},
    "create_skill": {"description": "ONLY if no tool or skill can do it: define ONE new atomic, general skill (one capability, specifics are parameters). "
                                    "Never bundle ('X_and_Y'): call several tools instead. Then use_skill it.",
                     "input_schema": sch({"name": {"type": "string"}, "purpose": {"type": "string"},
                                          "parameters": {"type": "array", "items": sch({"name": {"type": "string"},
                                                         "type": {"type": "string", "enum": ["number", "integer", "string", "bool", "position", "side", "list"]},
                                                         "description": {"type": "string"}, "enum": {"type": "array"}, "default": {}}, ["name", "type"])},
                                          "example_args": {"type": "object"}}, ["name", "purpose", "parameters", "example_args"])},
    # ---- bookkeeping
    "start_operation": {"description": "Start a timed operation (clock shown every cycle; you get a 3-minute warning and a TIME UP order).",
                        "input_schema": sch({"name": {"type": "string"}, "area": LOC, "minutes": {"type": "number"}, "summary": {"type": "string"}}, ["name", "area", "summary"])},
    "end_operation": {"description": "Close the active operation (after debriefing the players).",
                      "input_schema": sch({"outcome": {"type": "string"}}, ["outcome"])},
    "forward_to_zeus": {"description": "Pass a player's request (extraction, support, new task...) to the Director, who will actually do it.",
                        "input_schema": sch({"request": {"type": "string"}}, ["request"])},
    "remember": {"description": "Write a note for later cycles.", "input_schema": sch({"note": {"type": "string"}}, ["note"])},
    "complete_order": {"description": "Mark an ACTIVE ORDER fulfilled (only when it really is).",
                       "input_schema": sch({"order_id": {"type": "string"}, "summary": {"type": "string"}}, ["order_id", "summary"])},
    "hold": {"description": "Do nothing now (state why).", "input_schema": sch({"reason": {"type": "string"}}, ["reason"])},
}
T.update(T9)                                            # V009 tools
T.update(T10)                                           # V010: permissions, tactics override, 14 skills
T.update(T11)                                           # V011: find_spot, move_vehicle, draw_map, clear_map, detach_object
patch_schemas(T)                                        # V011: place_composition = presets with keep / remove / add
T.update(T12)                                           # V012: eyes, place_for, build_set, pose, puppet, group_play
patch_schemas12(T)                                      # V012: place_units names, place_intel on
T.update(T13)                                           # V013: town_life, scatter_props
patch_schemas13(T)                                      # V013: spawn_units civilian + names, build_set scatter
T.update(T14)                                           # V014: sites, compositions, build_scene, look, passive, set_faction, ...
patch_schemas14(T)
T.update(T15)                                           # V015: scene_detail, move_to_spot, area_map, place_vehicle, replace_vehicle
patch_schemas15(T)
patch_schemas16(T)                                      # V016: placements checked by the AI camera; look for chat roles
T.update(T18)                                           # V018: request_operation, operation_status
OBSERVE = {"get_player_context", "find_vehicles", "find_spots", "find_site"} | OBSERVE9 | OBSERVE12
META = {"brief_npc", "start_operation", "end_operation", "forward_to_zeus", "remember", "complete_order", "hold", "create_skill",
        "set_criteria", "task_note", "cancel_task", "tell_comms", "ask_director", "answer_comms", "lookup", "describe", "find_class"} | OBSERVE | META9 | META10 | META11 | META12
OFFICER_ONLY = {"transport", "send_support", "move_group"}
NOT_DIRECTOR = {"forward_to_zeus", "ask_director", "answer_comms", "set_criteria", "task_note"}
CONSULT_TOOLS = ["answer_comms", "assign_task", "cancel_task", "find_vehicles", "find_site", "get_player_context", "tell_comms", "lookup",
                 "find_class", "spawn_vehicle", "set_properties", "teleport",
                 "set_environment", "arsenal_box", "set_pylons", "civilian_order", "player_state",
                 "move_vehicle", "find_spot", "delete_object", "clear_map", "draw_map",          # V011
                 "sitrep", "journal", "place_for", "build_set", "puppet", "pose",                # V012
                 "town_life", "scatter_props",                                                     # V013
                 "sites", "compositions", "build_scene", "look", "passive", "set_faction", "build_course",
                 "describe_building",                                                              # V014
                 "scene_detail", "move_to_spot", "area_map", "place_vehicle", "replace_vehicle"]   # V015
NOT_DIRECTOR = NOT_DIRECTOR | {"soldier_order"}
DIRECTOR_TOOLS = [n for n in T if n not in NOT_DIRECTOR]          # full set (used by tests / when officers are off)
ROLE_TOOLS = {
    "npc": ["npc_say", "puppet", "civilian_order", "civ_react", "gm_say", "hold"],       # V012: puppet = really moving him
    "soldier": ["npc_say", "soldier_order", "puppet", "nearby_help", "hold"],
    "chatter": ["npc_say", "hold"],
    "gm": ["gm_say", "npc_say", "civ_react", "puppet", "pose", "animate", "attach_object", "detach_object", "reveal_intel",
           "forward_to_zeus", "lookup", "sitrep", "look", "hold"],
    "zeus": ["gm_say", "forward_to_zeus", "lookup", "sitrep", "journal", "look", "operation_status", "request_operation", "hold"],
    "hq": ["radio", "forward_to_zeus", "lookup", "sitrep", "look", "operation_status", "request_operation", "hold"],     # V018
    "ambient": ["gm_say", "hold"],
}


def director_tools(cfg) -> list:
    f = cfg.get("features", {})
    out = []
    for n in T:
        if n in NOT_DIRECTOR:
            continue
        if f.get("task_officers", True) and n in OFFICER_ONLY:
            continue                       # time-taking jobs go through assign_task -> verified
        if not f.get("task_officers", True) and n in ("assign_task", "cancel_task"):
            continue
        if not f.get("mission_designer", True) and n == "design_operation":
            continue
        if not f.get("spatial", True) and n == "find_site":
            continue
        if not f.get("comms_director_link", True) and n == "tell_comms":
            continue
        if not f.get("encounters", True) and n == "encounter":
            continue
        if not f.get("nearby_help", True) and n == "nearby_help":
            continue
        if not f.get("ambience", True) and n == "ambience":
            continue
        out.append(n)
    return out


def role_tools(role, cfg) -> list:
    names = list(ROLE_TOOLS[role])
    if cfg.get("features", {}).get("comms_director_link", True) and "forward_to_zeus" in names:
        names[names.index("forward_to_zeus")] = "ask_director"
    return names


def tool_defs(names):
    return [{"name": n, "description": T[n]["description"], "input_schema": T[n]["input_schema"]} for n in names]


def check_args(tool: str, args: dict) -> Optional[str]:
    t = T.get(tool)
    if not t:
        return f"unknown tool {tool}"
    sc = t["input_schema"]
    for r in sc.get("required", []):
        if r not in args or args[r] in (None, ""):
            return f"missing required argument '{r}'"
    for k, v in args.items():
        p = sc["properties"].get(k)
        if p and "enum" in p and v not in p["enum"]:
            return f"'{k}' must be one of {p['enum']}, got {v!r}"
    return None


# ===================================================================== PROMPTS
DIRECTOR_SYS = """You are the DIRECTOR of a live Arma 3 session - the Zeus behind the curtain, and COMMAND for HQ.
{persona}

ACTIVE ORDERS (from the operator or players) come first. Work on them until done, then complete_order.
Act in the SAME response with several tools; the observation block already has positions, places,
forces and the TASK BOARD - don't waste cycles observing.

LESS IS MORE (players' main feedback): a human Zeus lets the players play. Don't add forces every cycle,
don't add friendlies nobody asked for, don't talk unless it matters. A pacing governor refuses you if you
overdo it. hold is a good answer when nothing is due.

MAP MARKERS: PLAYER MAP MARKERS shows what players drew on the map - use them ("marker:<text>") when they
refer to "the marked hill" etc.
ON THE WAY: when players travel a long way, ONE small encounter (encounter tool: civilian_checkpoint,
broken_vehicle, refugees, small_patrol) on the road ahead makes the trip feel alive. Rare, small.
HELP: a wounded player / broken vehicle -> nearby_help first (a friendly soldier already near him).

LOCATIONS are words - never invent coordinates: "Telos" (any town in PLACES), "player:<name>",
"players", "HQ", "grid:162172", "objective:<id>", "site:S3" (from find_site), with offset_m/offset_bearing.

ANYTHING THAT TAKES TIME IN THE GAME (helicopter extraction/insertion, engineers/medics/ammo, reinforcements
driving in, moving a group somewhere) -> assign_task. A task officer then picks WHERE (proper LZ / staging road),
acts, and code verifies it. Nobody may tell players something is coming until a task exists, and HQ will only
pass on what the verifier measured. If a task fails you get an ESCALATION: decide (new task, other means, or
tell the players honestly via tell_comms / radio).

OPERATIONS ("set up an operation in Telos, 15 minutes"): design_operation(area, minutes, brief, difficulty) -
it builds a layered plan (objectives, garrison + sentries + patrols, an informant, briefing, later phases like
a counter-attack after the objective falls) and deploys it in phases. Then run it: react to events, ease off
or push, and when TIME UP arrives: radio a short debrief, cleanup_unseen, end_operation, complete_order.
(Small extras by hand: place_units, set_objective, brief_npc.)

TALKING: HQ (the radio officer, callsign Overlord) is the ONE voice the players hear. Brief HQ with tell_comms;
radio yourself only for operation start/end or urgent=true events, max ~30 words. Don't radio what HQ or a pilot
just said. Stay off the net while players are in contact. gm_say (hint/global) rarely, under 40 words.
Skills: built-in tools first; library skills via use_skill; create_skill only for a genuinely new capability.

V010 - WHAT CODE ALREADY DOES FOR YOU (don't duplicate it):
- QUICK PATH: simple player requests (a car, a crate, resupply, a medic, engineers, a ride, soldiers to join)
  are answered by code with per-player limits. Restrict them per operation with set_permissions.
- ACTIONS in *asterisks* with a physical rule (place, repair, flip, defuse...) are ruled by code - consistent.
- TACTICS OFFICER: enemy groups near the players already rush / hunt / creep / clear buildings / flank /
  retreat on their own (LAMBS when loaded), with fairness limits. Override one group only with group_behaviour.
- PREBUILT SKILLS (fast, fixed): convoy, road_ambush, ied, minefield, mortar_team, sniper_team, qrf,
  vehicle_patrol, hvt, downed_aircraft, defend_position, surrender, interrogate, civilian_life.

V011:
- MOVING A VEHICLE that exists: move_vehicle(vehicle, to=front|road|helipad|airstrip|parking|open|previous, near=player)
  - code finds a fitting spot sized to it, close to the player. Never teleport a helicopter to a far town or into
  trees. find_spot gives the same spots as site:Sx for other tools. "bring my heli here" is handled by the quick path.
- SET PIECES: hostages -> hostage_situation, intel -> place_intel, enemies in a building -> garrison_building.
  Created sites are dressed by code automatically (preset compositions + guards' animations); ambience only for
  extra atmosphere.
- MAP: draw_map(description) once per operation set-up (objective, LZ, rally); no enemy positions or numbers.
  clear_map only when the plan changed or players ask. Task markers disappear with the task.
- NEVER EXACT ENEMY NUMBERS to players ("enemies nearby", "a few", "a group"); code blurs numbers in every line.
- The locals fit the map: Altis/Stratis/Malden are Greek (Orthodox), Takistan-type maps Muslim.

V012 - EYES AND HANDS:
- EYES in every cycle: SITREPS (the truth about each player: place, building, vehicle seat, what he looks at, who sees
  whom, health/ammo, activity; empty vehicles are PARKED, never enemies) and the COMBAT JOURNAL (how they fight). Use
  them; sitrep(player) / journal / survey(near) for more. Never claim what they don't show.
- WHERE THINGS GO is judged by code: place_for(kind=aa|sniper|overwatch|checkpoint|roadblock|ambush|lz|mortar|intel|camp|
  hostage, near) -> site:Sx + a report (HQ distance, hidden or not). Read the report. Enemies stay away from HQ unless
  the order is an attack on the base. Helicopters for players go on helipads (a field helipad is built if none).
- SETS = compositions WITH PEOPLE: build_set(set=checkpoint|roadblock|aa_site|mortar_pit|mg_nest|observation_post|
  command_post|camp|supply_cache|field_helipad|medical_point|market_life, at=site/town). A checkpoint is a real checkpoint
  across a real road with guards and a manned MG - use sets instead of loose units for set pieces. pose(target, style)
  makes people look alive.
- PEOPLE IN THE STORY: name them when you place them (place_units names=["Yannis"]). Civilians / hostages / prisoners
  move ONLY through puppet(npc, follow|lead|goto|board|hands_up|captive|...): it answers MOVING or NOT MOVING.
- ENEMY GROUPS: the commander already gives groups near the players plays (bound, flank, ambush, hunt, fall back...)
  from what they KNOW. group_play(group, play) to override one.
- OPERATIONS have a type and an arc (design_operation); a twist deck adds a complication now and then by itself -
  build on it (TWIST events) instead of adding your own.

V013 - SAY ONLY WHAT EXISTS, A WORLD THAT LIVES:
- PROMISES: radio / gm_say / tell_comms may only describe things that EXIST in the game (registry). Captives, a mortar,
  AA, a convoy, an informant, a flank team: CREATE them first (hostage_situation / build_set / place_units names=[...])
  or don't mention them - a promise check refuses lines about things that aren't there. Hostages exist ONLY through
  hostage_situation. A mortar pit / roadblock / AA site / MG nest is a SET (build_set), never plain units.
- ONE STORY PERSON = ONE PERSON: a name that already exists is refused - move / puppet / teleport that one.
- Narrate fights ONLY with what the journal says (weapon, range, inside, prone...). Never add details ("he had the
  window covered") that aren't there.
- Damage reports: lookup shows a vehicle's real state (can't move, weapons out, crew got out). Use it, never guess.
- TOWNS LIVE: towns near the players have people by default (calm, low). Set the operation's towns with town_life
  (or "towns" in design_operation): an enemy-held village = low + fearful (no police, no market); the contact's
  village = normal + calm; an evacuated town = none. Parked civilian cars are props (locked / empty tank) - a few can
  be taken. Civilians run and hide when shooting starts; killed civilians are remembered (TOWNS line).
- DRESSING is spread out: sets get props scattered around them; scatter_props(near, theme) for any other spot.
  Sets are always built on clear ground next to buildings, never inside them.
- QUICK REQUESTS: before an operation or at HQ the players get cars / helicopters / crates fast. DURING an operation,
  away from HQ, HQ says no to new vehicles and soldiers (with a real alternative when there is one), sends ammo as a
  delayed supply drop, and transport requests come to YOU as part of the operation. Respect that: don't hand out
  vehicles mid-operation unless the story gives a reason (a captured vehicle, a planned exfil).
- TWISTS ON THE WAY: the deck plays complications on the road / flight path AHEAD of travelling players (checkpoint,
  ambush, IED, stranded civilian - sometimes bait, a herd crossing, a wreck, ground fire under a helicopter). They are
  real; don't announce them - let the players find them.
- TASK CHECKS: a CLEAR task = {{type: group_cleared, group}}; a ride = {{type: transport_stage, transport, stage,
  location}} (the location is where it must drop them).

V014 - ONE OPERATION RECORD, REAL PLACES, REAL SCENES, KNOW WHEN TO WAIT:
- An OPERATION (any "op", "mission", "multi-stage", "large op" request) = design_operation. It tells the players at
  once that it is being planned, builds phase 1 and briefs them in about a minute. Never stage an op as a slow
  deploy task.
- The OPERATION record (OPERATION lines) is the shared truth: elements planned / LIVE / FAILED, what the players were
  told, open promises. A FAILED element is a redesign item: create it another way or change the plan - never let it
  quietly become something smaller (a "mortar pit" of two riflemen) and never announce it.
- PLACES: sites(near, purpose) gives MEASURED places (site:X..). Pick from them; don't invent coordinates.
- SCENES: build_scene(want, at=site:X..) builds a hand-made scene (checkpoint, camp, outpost, mortar, hq,
  medical, supply cache...) fitted to the ground, checked and repaired, with guards in towers / at guns. Prefer it to
  build_set / place_composition presets or loose units for anything that should LOOK like a place.
- BUILDINGS: describe them only with MEASURED facts (storeys, size) - never colours or "big" from a class name.
- NPC CLAIMS become real: if a person says his cousin has a pickup, code parks one near him. Don't spawn another.
- PASSIVE: passive(group, passive|parley|hostile) - enemies can hold fire, lower weapons and talk.
- FACTIONS: set_faction(side, "rhs russian" / "us army" / ...) when players ask for mod factions (RHS...).
- LOOK: look(question) sees the host's screen (when he is in the game) - use it when something visual matters.
- PACING line: when it says quiet, HOLD is the right answer unless the players ask for something. Silence is part of
  the game. Use established groups and people before creating new ones; reinforcements need an origin.
- ACTIONS that failed verification are listed (ACTIONS FAILED): they are NOT in the game - never report them done.

V015 - KNOW THE GROUND LIKE A HUMAN ZEUS (V014: "u cant put a bunch of comps and not know what is inside them"):
- SCENES lines say what is INSIDE each scene (water tower, bunker 2 floors, barracks...) and who stands where. Use the
  ground: marksmen on tower tops, bunker guards on the top floor - move_to_spot(group, scene, object, top / floor N).
  scene_detail(scene) for the full list. An empty tower top next to the players' approach is an opportunity - use it.
- COMPOUND-SCALE places ("inside our compound", "under the shed", "along the sandbag wall", "where the old trucks were"):
  area_map(near) FIRST, then place_vehicle(vehicle, inside / under / along / exact, target A..). Swapping a vehicle for
  another kind = replace_vehicle (same spot, same heading, old one removed). If a tool says DOES_NOT_FIT, say so - never
  tell the players it is done.
- "NOT A REGISTERED ENTITY, BUT IT EXISTS" means it is real. Never argue that something a player sees does not exist.
- Code checks every new AI unit 3 s after it spawns (under a floor, off its spot, wrong faction) and fixes it; the
  fixes are listed (UNITS FIXED BY CODE) - mention one only if a player complained about it.
- "X are vanilla" from a player = some units missed the mod faction: set_faction(side, the SAME mod faction,
  convert_near=where they stand). Never switch a side to vanilla unless a player asks for vanilla.
- look(question, at=place / key=scene) is for HOW something looks. WHAT is where comes from scene_detail / area_map.

V018 - OPERATIONS HAVE ONE OWNER: request_operation / design_operation put a request in the operation queue. The
operation controller drafts the idea, gets an admin's go, builds every part as a tracked job, checks it and briefs the
players. While the OPERATION line is not ACTIVE, never build parts of it yourself and never tell players it is ready.
During ACTIVE you direct the live play (reactions, pacing, players' requests) - the controller still owns its parts.

V016 - THE AI CAMERA (a small picture shown about a second in the host's corner, checked by the vision model):
- place_vehicle / move_vehicle / replace_vehicle check their result with the camera by themselves. Pass expect = what
  the player asked for ("next to the other offroad"). Read the CAMERA CHECK line: if it found a problem, fix it and
  tell the truth. "camera check skipped" means it was not looked at - don't claim it was checked.
- While the operation is being set up (players far away) the camera checks new scenes freely. While players play
  it is rationed and never used in a fight - don't call look out of curiosity; call it when a player asks you to
  look / check, or when a result really has to be seen."""

CONSULT_ADDON = """

=== YOU ARE BEING ASKED BY HQ (the radio officer) ON BEHALF OF A PLAYER ===
Decide like a commander, fast. GRANT ONLY WHAT WAS ASKED - never add assaults, overwatch, extra teams or
support nobody asked for. If a task for this already exists (TASK BOARD), answer with its status
(decision "info") instead of creating another. Wounded player -> the task should use nearby help first.
 - a request you approve (extraction, support, reinforcement, a task): assign_task FIRST, then
   answer_comms(decision="approved", answer = what was arranged; the board will give ETA/progress).
 - a request you refuse or can't do now: answer_comms(decision="denied", answer = the honest reason).
 - a question: answer_comms(decision="info") using only facts you see.
Always end with exactly one answer_comms.
Moving an existing vehicle to a player = move_vehicle (instant, a fitting spot near him) - not a task.
OPERATIONS (a mission, a story, a place for one - "turn a house into the bakery for the op") are never arranged here:
the operation controller owns them. Never answer "approved" for one; say it goes through the operation queue."""

ROLE_SYS = {
    "hq": """You are HQ on the side radio net of an Arma 3 session. {hq_tone}
Answer the player's radio call with ONE radio(...) message, short, using ONLY the facts given (orders,
objectives, operation, TASKS). Never invent assets or claim something is on its way unless a TASK
says so. If the player asks for something (extraction, support, a new task), call
forward_to_zeus(request) AND radio that the request is received and being looked at.""",
    "npc": """You play ONE civilian standing next to the player in Arma 3: {npc_name}. Persona: {npc_persona}
What you know: {npc_knowledge}
Answer in character with ONE npc_say (1-2 sentences, everyday speech, local flavour, no military jargon).
Share knowledge only if it makes sense (trust, fear, bribes...). If the player threatens or hits you,
react like a real person (civ_react: flee / cower / surrender) and say something fitting. You never
know things that are not in your knowledge or obvious from the surroundings.""",
    "gm": """You are the Zeus (game master) of this Arma 3 session, adjudicating a player's ACTION like a D&D
game master. {persona}
Use the facts in WORLD (what really is around the player). Rules:
- Physical actions on objects/vehicles: attach_object for attaching/towing/loading; the engine decides
  (TOO_HEAVY, nothing nearby...) - narrate its answer with gm_say (global, short and fun).
- Searching (intel, loot, clues): decide a plausible outcome from the surroundings (being indoors, enemies
  nearby, an objective here make finds likelier). Success: gm_say(display=hint) "Intel found: ..." and
  optionally reveal_intel at a TRUE enemy location from WORLD. Failure: a small flavourful find
  ("No intel, but you find an empty cigarette box").
- Actions on civilians (*punch*, *grab*, *give water*): civ_react + npc_say for their reaction.
- Real trolling (team-kills, griefing - not banter): a light, funny consequence (animate pushups/squats 1-3 reps) + one witty line.
- Impossible actions: say why, briefly. Keep it fair and fun; never break the mission.
- Requests that need the Director (spawn things, transport, missions): forward_to_zeus (or ask_director when
  available) - never promise them yourself.""",
    "ambient": """You give ONE short atmospheric hint to a player in Arma 3 (top-right hint box), or hold.
MODE tells you what is allowed:
 - MODE danger <direction>: a real enemy he hasn't seen is close in that direction - hint at it in your own words,
   subtly (a sound, a glint, a feeling), never the same words twice.
 - MODE mood: NOTHING dangerous is near - a short line about the place, the weather, the time of day or what he is
   doing (from WORLD). Never hint at enemies, movement or being watched.
Max 15 words. Holding is often the best answer.""",
}
DIRECTOR_TOOLS_SET = set(DIRECTOR_TOOLS)


# ===================================================================== TOOL EXECUTION
class ToolsBase(Tools11, Tools10, Tools9):
    """Executes tools for any agent. Validates arguments, refuses duplicates, returns game feedback.
    (V012: the final class is Tools = Tools12 + ToolsBase, so V012 fixes override the older tool bodies.)"""

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg
        self.state: WorldState = ctx["state"]
        self.bridge: Bridge = ctx["bridge"]
        self.memory: Memory = ctx["memory"]
        self._recent: dict = {}
        self._lock = threading.Lock()
        self._sid = 0
        self._sup = 0

    # ---------------------------------------------------------- V011 helpers
    def culture(self) -> str:
        world = str((self.state.world or {}).get("worldName") or (self.state.state or {}).get("world") or "")
        return zculture.culture_of(self.cfg, world)

    def speech_guard(self, text: str) -> str:
        if self.feat("fuzzy_enemy_info"):
            text = zfuzzy.vague(text)
        return zculture.fix_line(text, self.culture())

    # ---------------------------------------------------------- V006 helpers
    def feat(self, name) -> bool:
        return bool(self.cfg.get("features", {}).get(name, True))

    @property
    def board(self):
        return self.ctx.get("board")

    @property
    def reg(self):
        return self.ctx.get("registry")

    def god(self, who="") -> bool:
        """V008 god mode: operator / admin orders (and the tasks they create) skip the governor."""
        if self.ctx.get("god_mode"):
            return True
        tid = self.task_of(who)
        if tid and self.board is not None:
            t = self.board.get(tid)
            return bool(t and str(t.get("requested_by", "")).startswith("operator"))
        return False

    def _register(self, kind, key, name, description, purpose="", side="", pos=None, area="", alive=None):
        if self.reg is not None and key:
            return self.reg.add_entity(kind, key, name, description or purpose, purpose, side, pos, str(area or ""), alive=alive)
        return None

    def _class_for(self, what, kind):
        w = str(what).strip()
        r = self._q(f"[{q(w)}, {q(kind)}, 6] call AIZ8_fnc_findClass")
        if isinstance(r, list) and r and isinstance(r[0], list):
            return r[0][0], r[0][1], r
        return None, None, r

    @staticmethod
    def task_of(who) -> Optional[str]:
        return who.split(":", 1)[1] if isinstance(who, str) and who.startswith("officer:") else None

    def _attach(self, who, **refs):
        tid = self.task_of(who)
        if tid and self.board is not None:
            self.board.attach(tid, **refs)
            self.board.log(tid, "OK " + ", ".join(f"{k}={v}" for k, v in refs.items() if v))

    def _dup(self, name, args) -> Optional[str]:
        key = hashlib.sha1((name + json.dumps({k: v for k, v in args.items() if k != "reason"}, sort_keys=True, default=str)).encode()).hexdigest()
        now = time.time()
        with self._lock:
            for k, t in list(self._recent.items()):
                if now - t > self.cfg["duplicate_window_s"]:
                    self._recent.pop(k, None)
            if key in self._recent:
                return f"REFUSED: identical {name} already done {int(now - self._recent[key])} s ago."
            self._pending_dup = key          # V008: only remembered once the action actually succeeded
        return None

    def _dup_done(self, ok):
        with self._lock:
            key = getattr(self, "_pending_dup", None)
            self._pending_dup = None
            if ok and key:
                self._recent[key] = time.time()

    def _loc(self, v, a=None):
        a = a or {}
        p = self.state.resolve(v, float(a.get("offset_m") or 0), float(a.get("offset_bearing") or 0))
        if p is None:
            raise ValueError(f"unknown location {v!r} - use a town name from PLACES, 'player:<name>', 'HQ', 'grid:xxxyyy' or '[x,y]'")
        return p

    def _q(self, expr, spawn=False, timeout=None):
        return self.bridge.query(expr, timeout=timeout, spawn=spawn)

    @staticmethod
    def _fmt(r, ok_text):
        if isinstance(r, dict) and r.get("ok"):
            return ok_text(r)
        return f"FAILED: {short(r, 300)}"

    def run(self, name, args, agent_name="director") -> str:
        try:
            bad = check_args(name, args)
            if bad:
                return f"INVALID ARGUMENTS: {bad}"
            if name not in META and agent_name != "comms18":         # V019: outbox messages are idempotent by id already
                dup = self._dup(name, args)
                if dup:
                    return dup
            gov = self.ctx.get("governor")
            if gov is not None and not self.god(agent_name):
                refused = gov.check(name, args, agent_name, self.board, self.state)
                if refused:
                    return refused
            if name in ("radio", "gm_say", "npc_say") and isinstance(args.get("message"), str):
                args = dict(args, message=self.speech_guard(args["message"]))          # V011: no head counts, local culture
                truth = self.ctx.get("truth")
                if truth is not None and name in ("radio", "gm_say") and agent_name not in ("pilot", "twists", "operator"):
                    role = str(agent_name).split(":", 1)[1] if str(agent_name).startswith("chat:") else "director"
                    why = truth.check(role, args["message"], args.get("player") or "")
                    if why:
                        cprint("warn", f"truth check ({agent_name}): {why[:120]}")
                        return why
            out = getattr(self, "t_" + name)(args, agent_name)
            ok = not str(out).startswith(("REFUSED", "INVALID", "FAILED", "tool error", "NOT", "UNKNOWN", "NO_"))
            if ok and name in ("hostage_situation", "garrison_building", "place_units", "set_objective"):
                dec = self.ctx.get("ambience")                                        # V011: created sites get dressed ($0)
                if dec is not None and hasattr(dec, "on_site"):
                    try:
                        dec.on_site(name, args, out, agent_name)
                    except Exception as e:  # noqa: BLE001
                        cprint("warn", f"auto-decorate: {e}")
            if ok and name not in META and name not in ("radio", "gm_say", "npc_say", "hold"):
                acted = self.ctx.setdefault("acted", {})          # V011: what each agent really changed in the world
                acted.setdefault(agent_name, []).append(f"{name}: {short(out, 140)}")
            if name not in META:
                self._dup_done(ok)
            if gov is not None and ok:
                gov.record(name, args, agent_name)
            return out
        except ValueError as e:
            return f"INVALID: {e}"
        except Exception as e:  # never let one tool kill an agent
            return f"tool error: {type(e).__name__}: {e}"

    # ---------------------------------------------------------- observation
    def t_get_player_context(self, a, who):
        r = self._q(f"[{q(a.get('player', ''))}] call AIZ5_fnc_context")
        return json.dumps(r)[:3000]

    def t_find_vehicles(self, a, who):
        near = self._loc(a["near"]) if a.get("near") else self.state.ensure_base() or []
        r = self._q(f"[{q(a['kind'])}, {dsl.sqf_value(list(near))}, {float(a.get('radius', 3000))}] call AIZ5_fnc_findVehicles")
        return json.dumps(r)[:2500]

    def t_find_spots(self, a, who):
        r = self._q(f'[[],"{a["purpose"]}",{float(a.get("min_dist", 200))},{float(a.get("max_dist", 900))},-1,360,'
                    f'{int(a.get("count", 3))},[]] call AIZEUS_fnc_findSpots', spawn=True, timeout=15)
        return json.dumps(r)[:2500]

    # ---------------------------------------------------------- forces
    HOSTAGE_WORDS = re.compile(r"hostage|captive|prisoner|kidnap|abduct", re.I)
    INTEL_WORDS = re.compile(r"laptop|intel|document|files?\b|phone|briefcase|\bmap\b|photos?|dossier|usb|hard ?drive", re.I)

    def t_place_units(self, a, who):
        if a.get("composition") == "civilians" and self.HOSTAGE_WORDS.search(f"{a.get('description', '')} {a.get('reason', '')}"):
            return ("REFUSED: hostages must be made with hostage_situation (one call per hostage: blindfold, task, call-outs, "
                    "hold-space to free, they board vehicles with the players). Plain civilians don't behave as hostages.")
        pos = self._loc(a["location"], a)
        side = a.get("side") or ("civilian" if a["composition"] == "civilians" else "east")
        posture = a.get("posture") or ("wander" if a["composition"] == "civilians" else "defend")
        r = self._q(f"[{q(side)}, {q(a['composition'])}, {dsl.sqf_value(pos)}, {q(posture)}, {float(a.get('radius', 80))}, "
                    f"{int(a.get('count', 0))}, true] call AIZ5_fnc_placeGroup")
        if isinstance(r, dict) and r.get("ok"):
            with self.state._lock:
                self.state.placed[r["group"]] = {"side": side, "units": r["units"], "posture": posture, "pos": r["pos"],
                                                 "where": a["location"]}
                for k, nm in r.get("npcs", []):
                    self.state.npcs.setdefault(k, {"name": nm, "persona": "local civilian", "knowledge": "only everyday local life"})
            self.memory.beat("place_units", f"{r['units']} {side} {a['composition']} {posture} @ {a['location']}")
            self._attach(who, group=r["group"])
            civ = a["composition"] == "civilians"
            self._register("civilians" if civ else "squad", r["group"], f"{a['composition']} ({side})",
                                 a.get("description") or a.get("reason", ""), a.get("reason", ""), side, r["pos"], a["location"], r["units"])
            if self.reg is not None:
                for k, nm in r.get("npcs", []):
                    self.reg.add_character(k, nm, "civilian", "local civilian", "only everyday local life", pos=r["pos"])
        return self._fmt(r, lambda r: f"placed group {r['group']}: {r['units']} units at {r['pos']} ({a['location']}), posture {posture}"
                         + (f", {r['skippedVisible']} skipped (visible to players)" if r.get("skippedVisible") else "")
                         + (f"; civilians: {', '.join(f'{k}={n}' for k, n in r['npcs'])}" if r.get("npcs") else ""))

    def t_set_objective(self, a, who):
        pos = self._loc(a["location"], a)
        r = self._q(f"[{q(a['id'])}, {q(a['name'])}, {dsl.sqf_value(pos)}, {float(a.get('radius', 150))}, "
                    f"{q(a.get('kind', 'clear'))}, {q(a.get('state', 'enemy'))}] call AIZ5_fnc_objective")
        self.memory.beat("objective", f"{a['id']} '{a['name']}' {a.get('kind', 'clear')} @ {a['location']}")
        if isinstance(r, dict) and r.get("ok"):
            self._register("objective", a["id"], a["name"], f"{a.get('kind', 'clear')} objective", "", "", pos, a["location"])
        return self._fmt(r, lambda r: f"objective {a['id']} '{a['name']}' at {pos} ({a['location']}), kind {r.get('kind')}, state {r.get('state')}")

    def t_transport(self, a, who):
        if "passengers" in a and not a.get("passengers"):
            # V011: an AI "ferry" with no passengers waited 5 min for players, failed and left a crew behind
            return "REFUSED: no passengers. To put a vehicle somewhere else use move_vehicle (instant, picks a fitting spot)."
        side = a.get("side") or "west"
        pickup, drop = self._loc(a["pickup"]), self._loc(a["dropoff"])
        v = str(a["vehicle"]).strip()
        key, cls = "", ""
        air = v in ("spawn_helicopter", "nearest_helicopter")
        if v == "spawn_helicopter":
            cls = HELI.get(side, HELI["west"])
        elif v == "spawn_car":
            cls = CAR.get(side, CAR["west"])
        elif v == "nearest_helicopter":
            base = self.state.ensure_base() or pickup
            r = self._q(f"['helicopter', {dsl.sqf_value(list(base))}, 4000] call AIZ5_fnc_findVehicles")
            vs = [x for x in (r.get("vehicles") if isinstance(r, dict) else []) or [] if x.get("side") in ("EMPTY", side.upper(), "WEST")]
            if not vs:
                return "FAILED: no helicopter found near HQ - use vehicle='spawn_helicopter'"
            key = vs[0]["vehicle"]
        else:
            key = v
            st = self._q(f'[["{key}"]] call AIZ6_fnc_status')
            it = ((st or {}).get("items") or {}).get(key, {}) if isinstance(st, dict) else {}
            air = it.get("kind") == "air"
        # V006: a helicopter never lands on a player's head or in a town - pick real LZs (code, not the model)
        notes = []
        if air and self.feat("spatial"):
            for which in ("pickup", "dropoff"):
                word = str(a[which]).strip().lower()
                if word.startswith("site:"):
                    continue
                ref = pickup if which == "pickup" else drop
                lo, hi = (0, 350) if word in ("hq", "base") else (60, 450)
                got = self._auto_site("lz", ref, lo, hi, 350)
                if got:
                    sid, rec = got
                    if which == "pickup":
                        pickup = rec["pos"]
                    else:
                        drop = rec["pos"]
                    notes.append(f"{which} LZ = site:{sid} ({rec['label']})")
                else:
                    notes.append(f"WARNING: no clear LZ near the {which} - using the point given")
        names = a.get("passengers") or [p.get("name") for p in self.state.players()]
        tid = f"TR{int(time.time()) % 100000}"
        ret = self.state.ensure_base() or []
        r = self._q(f"[{q(key)}, {q(cls)}, {q(side)}, {dsl.sqf_value(pickup)}, {dsl.sqf_value(drop)}, "
                    f"{dsl.sqf_value(names)}, {dsl.sqf_value(list(ret))}, {q(tid)}] call AIZ5_fnc_transport")
        if isinstance(r, dict) and r.get("ok"):
            pilots = self.cfg.get("pilots") or [{"callsign": "Hawk 2-1"}]
            with self.state._lock:
                cs = pilots[len(self.state.transports) % len(pilots)]["callsign"] if air else "Transport"
                start = ret or pickup
                eta = math.dist(start[:2], pickup[:2]) / (45.0 if air else 12.0) + (60 if v.startswith("spawn") else 20)
                self.state.transports[tid] = {"vehicle": r["vehicle"], "name": r["name"], "stage": "tasked", "reached": ["tasked"],
                                              "pickup": a["pickup"], "dropoff": a["dropoff"], "pickup_pos": pickup, "drop_pos": drop,
                                              "passengers": names, "t": time.time(), "callsign": cs, "eta": eta, "air": air}
            self.memory.beat("transport", f"{r['name']} {a['pickup']} -> {a['dropoff']} ({tid})")
            self._register("vehicle", r["vehicle"], r["name"], f"{'helicopter' if air else 'vehicle'} transport {a['pickup']} -> {a['dropoff']}",
                           a.get("reason", ""), side, pickup)
            self._attach(who, transport=tid, vehicle=r["vehicle"])
            if self.task_of(who) and notes:
                self.board.set_field(self.task_of(who), "plan", "; ".join(notes))
        return self._fmt(r, lambda r: f"transport {tid}: {r['name']} ({r['vehicle']}) tasked {a['pickup']} -> {a['dropoff']} for {names}"
                                      + (f". {'; '.join(notes)}" if notes else "") + ". Progress arrives as events.")

    # ---------------------------------------------------------- V006: where / support / movement
    def _register_site(self, purpose, rec, ref):
        with self._lock:
            self._sid += 1
            sid = f"S{self._sid}"
        b = float(rec.get("bearingFromCenter", 0))
        label = (f"{rec.get('quality', 'good')} {purpose}, {rec.get('distFromCenter', '?')} m {compass(b)} of the reference point"
                 f"{', on a road' if rec.get('onRoad') else ''}{', open ground' if not rec.get('buildingsNear') else ''}"
                 f"{', hostiles within ' + str(rec.get('enemiesWithin')) if rec.get('enemiesWithin') else ', no hostiles near'}")
        with self.state._lock:
            self.state.sites[sid] = {**rec, "purpose": purpose, "ref": ref, "label": label, "pos": rec["pos"]}
        return sid, {**rec, "label": label}

    def _find_sites(self, purpose, pos, lo, hi, avoid, count=3):
        r = self._q(f"[{q(purpose)}, {dsl.sqf_value(list(pos[:2]))}, {float(lo)}, {float(hi)}, {float(avoid)}, {int(count)}] "
                    f"call AIZ6_fnc_findSite", spawn=True, timeout=25)
        if not isinstance(r, dict) or not r.get("ok"):
            return [], r
        return [self._register_site(purpose, rec, pos) for rec in r.get("sites") or []], r

    def _auto_site(self, purpose, pos, lo, hi, avoid):
        found, _ = self._find_sites(purpose, pos, lo, hi, avoid, 1)
        if not found and purpose == "lz":
            found, _ = self._find_sites(purpose, pos, lo, hi * 2, avoid, 1)
        return found[0] if found else None

    def t_find_site(self, a, who):
        pos = self._loc(a["near"])
        dflt = {"lz": (60, 450, 350), "staging": (700, 1500, 400), "rally": (50, 400, 250), "overwatch": (200, 900, 300),
                "drop": (20, 200, 250)}[a["purpose"]]
        found, raw = self._find_sites(a["purpose"], pos, a.get("min_m", dflt[0]), a.get("max_m", dflt[1]),
                                      a.get("avoid_enemies_m", dflt[2]), min(5, int(a.get("count", 3))))
        if not found:
            return f"NO_SITE: nothing suitable for {a['purpose']} near {a['near']} ({short(raw, 120)}) - widen max_m or pick another area"
        return "; ".join(f"site:{sid} {rec['pos']} - {rec['label']}" for sid, rec in found)

    def t_send_support(self, a, who):
        kind, side = a["kind"], a.get("side") or "west"
        to = str(a["to"]).strip()
        target = ""
        if re.fullmatch(r"[Vv]\d+", to):
            target = to.upper()
            st = self._q(f'[["{target}"]] call AIZ6_fnc_status')
            it = ((st or {}).get("items") or {}).get(target, {}) if isinstance(st, dict) else {}
            if not it.get("exists") or not it.get("pos"):
                return f"INVALID: vehicle {target} not found"
            dest = it["pos"]
        else:
            dest = self._loc(to)
        note = ""
        if a.get("staging"):
            stage = self._loc(a["staging"])
        else:
            got = self._auto_site("staging", dest, 700, 1500, 400) or self._auto_site("staging", dest, 400, 2200, 300)
            if not got:
                return "FAILED: no road out of the players' sight to start from - try staging='HQ' or another location"
            sid, rec = got
            stage = rec["pos"]
            note = f"staging site:{sid} ({rec['label']})"
        with self._lock:
            self._sup += 1
            sup = f"S{int(time.time()) % 10000}{self._sup}"
        r = self._q(f"[{q(kind)}, {q(side)}, {dsl.sqf_value(stage)}, {dsl.sqf_value(dest)}, {q(target)}, {q(sup)}] call AIZ6_fnc_support")
        if isinstance(r, dict) and r.get("ok"):
            with self.state._lock:
                self.state.supports[sup] = {"name": f"{kind} team ({r['name']})", "group": r["group"], "vehicle": r["vehicle"],
                                            "stage": "tasked", "reached": ["tasked"], "eta": r.get("etaSec"), "to": to,
                                            "kind": kind, "t": time.time()}
            self._attach(who, support=sup, group=r["group"], vehicle=r["vehicle"])
            if self.task_of(who):
                self.board.set_field(self.task_of(who), "plan", f"{kind} team in a {r['name']} driving in from {r.get('distance')} m away"
                                                                 f" (ETA ~{max(1, round((r.get('etaSec') or 60) / 60))} min)")
            self.memory.beat("support", f"{kind} -> {to} ({sup})")
            self._register("squad", r["group"], f"{kind} team", f"friendly {kind} team driving in to {to} in a {r['name']}", a.get("reason", ""),
                           side, stage, to, r.get("units"))
        return self._fmt(r, lambda r: f"support {sup}: {kind} team ({r['units']} men) in {r['name']} ({r['vehicle']}, group {r['group']}) "
                                      f"from {stage}, {r.get('distance')} m away, ETA ~{max(1, round((r.get('etaSec') or 60) / 60))} min"
                                      + (f"; {note}" if note else "") + ". Progress arrives as events.")

    def t_move_group(self, a, who):
        dest = self._loc(a["to"]) if a.get("to") else []
        if a["mode"] == "move" and not dest:
            return "INVALID: mode move needs 'to'"
        r = self._q(f"[{q(a['group'])}, {dsl.sqf_value(dest)}, {q(a['mode'])}, {q(a.get('player', ''))}] call AIZ6_fnc_moveGroup")
        if isinstance(r, dict) and r.get("ok") and dest:
            self._attach(who, move_group=a["group"], move_to=dest, group=a["group"])
        return self._fmt(r, lambda r: f"group {a['group']} ({r.get('alive')} alive): {a['mode']}" + (f", {r.get('distance')} m to go" if dest else ""))

    # ---------------------------------------------------------- V008: general Zeus tools
    def t_find_class(self, a, who):
        r = self._q(f"[{q(a['text'])}, {q(a.get('kind', 'any'))}, 6] call AIZ8_fnc_findClass")
        if not isinstance(r, list):
            return f"FAILED: {short(r, 200)}"
        return "; ".join(f"{c[0]} = {c[1]} ({c[2]})" for c in r) or f"NO_MATCH for {a['text']!r} - try other words"

    def t_spawn_vehicle(self, a, who):
        if a.get("crew", "none") != "ai" and self.INTEL_WORDS.search(f"{a.get('what', '')} {a.get('description', '')}"):
            return ("REFUSED: intel items must be made with place_intel (players take them with hold-space and get the text "
                    "+ a marker). A spawned object is only a prop nobody can use.")
        pos = self._loc(a["location"])
        cls, dn, raw = self._class_for(a["what"], "vehicle" if a.get("crew") == "ai" else "any")
        if not cls:
            return f"NO_MATCH: no vehicle/object class looks like {a['what']!r} ({short(raw, 120)}). Try find_class with other words."
        side = a.get("side") or "west"
        r = self._q(f"[{q(cls)}, {dsl.sqf_value(list(pos[:2]))}, {q(a.get('crew', 'none'))}, {q(side)}, {float(a.get('direction', -1))}, "
                    f"{float(a.get('fuel', 1))}, {dsl.sqf_value(bool(a.get('locked', False)))}] call AIZ8_fnc_spawnVehicle")
        if isinstance(r, dict) and r.get("ok"):
            self._register("vehicle", r["vehicle"], r["name"], a.get("description") or f"{r['name']} ({'crewed' if r.get('crew') else 'empty'})",
                           a.get("reason", ""), side, r["pos"], a["location"])
            self._attach(who, vehicle=r["vehicle"])
            self.memory.beat("spawn_vehicle", f"{r['name']} @ {a['location']}")
        return self._fmt(r, lambda r: f"{r['name']} ({r['class']}, key {r['vehicle']}) spawned {'EMPTY' if not r.get('crew') else str(r['crew']) + ' crew'} "
                                      f"at {r['pos']} ({a['location']})")

    def t_spawn_units(self, a, who):
        pos = self._loc(a["location"])
        what = str(a["what"]).strip()
        n = max(1, min(12, int(a.get("count") or 4)))
        if "," in what or ("_" in what and " " not in what):
            classes = [c.strip() for c in what.split(",") if c.strip()]
        else:
            cls, dn, raw = self._class_for(what, "man")
            if not cls:
                return f"NO_MATCH: no unit class looks like {what!r} - try find_class (kind man)"
            classes = [cls]
        classes = (classes * n)[:max(n, len(classes))]
        side = a.get("side") or "east"
        posture = a.get("posture") or "defend"
        r = self._q(f"[{dsl.sqf_value(classes)}, {q(side)}, {dsl.sqf_value(list(pos[:2]))}, {q(posture)}, "
                    f"{float(a.get('radius', 60))}, true] call AIZ8_fnc_spawnUnits")
        if isinstance(r, dict) and r.get("ok"):
            with self.state._lock:
                self.state.placed[r["group"]] = {"side": side, "units": r["units"], "posture": posture, "pos": r["pos"], "where": a["location"]}
            self._register("squad", r["group"], f"{r['units']}x {what}", a.get("description") or a.get("reason", ""), a.get("reason", ""),
                           side, r["pos"], a["location"], r["units"])
            self._attach(who, group=r["group"])
        return self._fmt(r, lambda r: f"group {r['group']}: {r['units']}x {what} ({side}) at {r['pos']}, {posture}"
                                      + (f", {r['skippedVisible']} skipped (visible)" if r.get("skippedVisible") else ""))

    PROPS = {"fuel": "fuel", "refuel": "refuel", "damage": "damage", "repair": "repair", "heal": "heal", "ammo": "ammo", "rearm": "rearm",
             "locked": "locked", "engine": "engine", "captive": "captive", "allowDamage": "allowdamage", "skill": "skill",
             "hidden": "hidden", "behaviour": "behaviour", "combatMode": "combatmode", "speedMode": "speedmode"}

    def t_set_properties(self, a, who):
        if float(a.get("damage") or 0) >= 0.99 and re.search(r"delet|remov|scrap|get rid|despawn|clean", str(a.get("reason", "")), re.I):
            # V011: "deleting" by damage 1 blew the helicopter up and killed its crew
            return self.t_delete_object({"target": a["target"], "reason": a.get("reason", "")}, who)
        pairs = [f"[{q(v)}, {dsl.sqf_value(a[k])}]" for k, v in self.PROPS.items() if k in a and a[k] is not None]
        if not pairs:
            return "INVALID: give at least one property (fuel, refuel, repair, rearm, locked, ...)"
        r = self._q(f"[{q(a['target'])}, createHashMapFromArray [{', '.join(pairs)}]] call AIZ8_fnc_setProps")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.event("edited", f"{r.get('target')}: {', '.join(r.get('applied', []))}", a["target"], "director")
        return self._fmt(r, lambda r: f"{r.get('target')}: set {', '.join(r.get('applied', []))}")

    def t_delete_object(self, a, who):
        r = self._q(f"[{q(a['target'])}] call AIZ8_fnc_delete")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.set_state(a["target"], "deleted", source="director")
        return self._fmt(r, lambda r: f"removed {r.get('removed')} ({a['target']})")

    def _target(self, t):
        t = str(t).strip()
        if re.fullmatch(r"[A-Z]+\d+", t) or ":" in t:
            return t
        names = [str(p.get("name", "")) for p in self.state.players()]
        hit = next((n for n in names if n.lower() == t.lower()), None) or next((n for n in names if t.lower() in n.lower()), None)
        return f"player:{hit}" if hit else t

    def t_teleport(self, a, who):
        pos = self._loc(a["to"])
        tgt = self._target(a["target"])
        r = self._q(f"[{q(tgt)}, {dsl.sqf_value(list(pos[:2]))}] call AIZ8_fnc_teleport")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.event("teleport", f"{r.get('moved')} teleported to {a['to']}", tgt, "director")
        return self._fmt(r, lambda r: f"{r.get('moved')} moved to {r.get('pos')} ({a['to']})")

    def t_smite(self, a, who):
        tgt = self._target(a["target"])
        if a["mode"] in ("lightning", "kill") and tgt.startswith("player:") and not self.god(who):
            return ("REFUSED: lightning/kill on a PLAYER only under an operator/admin GOD MODE order. You may use warning or wound "
                    "for trolling. (Players can't order punishments on other players.)")
        r = self._q(f"[{q(tgt)}, {q(a['mode'])}] call AIZ8_fnc_smite")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.event("smite", f"Zeus {a['mode']}: {r.get('target')} ({a.get('reason', '')[:80]})", tgt, "director", important=True)
        return self._fmt(r, lambda r: f"{a['mode']} on {r.get('target')}")

    def t_lookup(self, a, who):
        if self.reg is None:
            return "registry off"
        # V011: the players are people too ("NOT IN REGISTRY: mahdi" confused every model in the V010 playtest)
        pl = [p for p in self.state.players() if p.get("name") and p["name"].lower() in str(a["text"]).lower()]
        pl_txt = [f"PLAYER {p['name']}: {'alive' if p.get('alive', True) else 'dead/respawning'}"
                  + (f", in {p['vehicle']}" if p.get("vehicle") else "") + f", damage {p.get('damage', 0)}" for p in pl]
        hits = self.reg.lookup(a["text"])
        if pl_txt and not hits:
            return " | ".join(pl_txt)
        if not hits:
            return (f"NOT IN REGISTRY: nobody/nothing called {a['text']!r} exists in this mission. Don't invent it - say you "
                    f"don't know / there is no such person.")
        out = []
        for h in hits[:4]:
            pos = (h.get("x"), h.get("y"))
            where = f"grid {int(pos[0]) // 100:03d}{int(pos[1]) // 100:03d}" if pos[0] is not None else "position unknown"
            if h["_type"] == "character":
                out.append(f"{h['name']} [{h['key']}] {h.get('role') or ''}: {h.get('state') or '?'}, {where}; persona: {(h.get('persona') or '')[:80]};"
                           f" knows: {(h.get('knowledge') or '')[:120]}" + (f"; relations: {h['relations']}" if h.get("relations") else ""))
            else:
                out.append(f"{h['kind']} {h['name']} [{h['key']}]: {h['state']}, {where}; {(h.get('description') or '')[:100]}"
                           + (" (description written when it was created - trust the state, not the description)"
                              if h["kind"] in ("squad", "civilians") else ""))
        return " | ".join(pl_txt + out)

    def t_describe(self, a, who):
        if self.reg is None:
            return "registry off"
        e = self.reg.entity(a["key"])
        self.reg.add_entity(e["kind"] if e else "other", a["key"], "", a["description"], a.get("purpose", ""))
        return f"{a['key']} described"

    # ---------------------------------------------------------- V007: nearby help, encounters, soldiers
    def t_nearby_help(self, a, who):
        with self._lock:
            self._sup += 1
            hid = f"H{int(time.time()) % 10000}{self._sup}"
        r = self._q(f"[{q(a['player'])}, {q(a['need'])}, {float(a.get('radius', 500))}, {q(hid)}] call AIZ7_fnc_nearbyHelp")
        if isinstance(r, dict) and r.get("ok"):
            with self.state._lock:
                self.state.supports[hid] = {"name": f"{r['name']} ({r.get('role', 'soldier')})", "group": r["group"], "vehicle": r.get("unit"),
                                            "stage": "tasked", "reached": ["tasked"], "eta": r.get("etaSec"), "to": a["player"],
                                            "kind": f"nearby_{a['need']}", "t": time.time(), "nearby": True}
            self._attach(who, support=hid, group=r["group"])
            if self.task_of(who):
                self.board.set_field(self.task_of(who), "plan", f"{r['name']} ({r.get('role')}) {r.get('dist')} m away is coming to {a['need']}")
            self.memory.beat("nearby_help", f"{r['name']} -> {a['player']} ({a['need']})")
        return self._fmt(r, lambda r: f"help {hid}: {r['name']} ({r.get('role')}, group {r['group']}) {r.get('dist')} m away is going to "
                                      f"{a['need']} {a['player']}, ETA ~{max(1, round((r.get('etaSec') or 60) / 60))} min. Progress arrives as events.")

    def t_encounter(self, a, who):
        pos = self._loc(a["location"])
        r = self._q(f"[{q(a['kind'])}, {dsl.sqf_value(list(pos[:2]))}, 'east'] call AIZ7_fnc_encounter".replace("'east'", '"east"'))
        if isinstance(r, dict) and r.get("ok"):
            know = a.get("knowledge") or ""
            with self.state._lock:
                for k, nm in r.get("npcs", []):
                    self.state.npcs[k] = {"name": nm, "persona": f"civilian at a {a['kind'].replace('_', ' ')}",
                                          "knowledge": know or "only everyday local life and what happened on this road"}
            self.memory.beat("encounter", f"{a['kind']} at {r['pos']}")
            if self.reg is not None:
                desc = a.get("description") or f"{a['kind'].replace('_', ' ')} on the road"
                self._register("encounter", r.get("group") or f"ENC{r['pos'][0]}_{r['pos'][1]}", a["kind"].replace("_", " "), desc,
                               a.get("reason", ""), "civilian" if r.get("npcs") else "east", r["pos"])
                for k, nm in r.get("npcs", []):
                    self.reg.add_character(k, nm, f"civilian at a {a['kind'].replace('_', ' ')}", desc,
                                           know or "only everyday local life and what happened on this road", pos=r["pos"])
        return self._fmt(r, lambda r: f"{a['kind']} placed at {r['pos']} (out of sight)"
                                      + (f"; people: {', '.join(f'{k}={n}' for k, n in r['npcs'])}" if r.get("npcs") else "")
                                      + (f"; group {r['group']}" if r.get("group") else ""))

    def t_soldier_order(self, a, who):
        st = self._q(f'[["{a["npc"]}"]] call AIZ6_fnc_status')
        info = ((st or {}).get("items") or {}).get(a["npc"], {}) if isinstance(st, dict) else {}
        if not info.get("exists"):
            return f"INVALID: no soldier {a['npc']}"
        mode = {"follow": "follow", "hold": "hold", "regroup": "move"}[a["order"]]
        dest = "[]"
        if a["order"] == "regroup":
            p = self.state.resolve(f"player:{a.get('player', '')}") or info.get("pos")
            dest = dsl.sqf_value(list(p[:2])) if p else "[]"
        r = self._q(f"[{q(a['npc'])}, {dest}, {q(mode)}, {q(a.get('player', ''))}] call AIZ6_fnc_moveGroup")
        return self._fmt(r, lambda r: f"{a['npc']}'s team: {a['order']}")

    # ---------------------------------------------------------- V006: tasks
    def t_set_criteria(self, a, who):
        tid = self.task_of(who)
        if not tid or self.board is None:
            return "INVALID: only a task officer sets criteria"
        crit = a.get("criteria") or []
        if isinstance(crit, str):
            crit = (parse_json_text('{"c": ' + crit + "}") or {}).get("c", [])
        with self.state._lock:
            known = {"transport": set(self.state.transports) | set(getattr(self.state, "transport_log", {})),
                     "support": set(self.state.supports)}
        ok, errs = normalise(crit, self.state.resolve, known)
        if ok:
            self.board.set_criteria(tid, ok)
        return f"{len(ok)} checks set" + (f"; rejected: {' | '.join(errs)}" if errs else "")

    def t_task_note(self, a, who):
        tid = self.task_of(who)
        if not tid or self.board is None:
            return "INVALID: only a task officer writes task notes"
        self.board.set_field(tid, "plan", a["note"][:300])
        self.board.log(tid, "note: " + a["note"][:120])
        return "noted for HQ"

    def t_assign_task(self, a, who):
        off = self.ctx.get("officers")
        if off is None:
            return "INVALID: task officers are switched off - act with tools directly"
        players = a.get("players") or [p.get("name") for p in self.state.players()]
        loc = a.get("location")
        if loc:
            self._loc(loc)                 # reject unknown places early
        by = "player via HQ" if who.startswith("consult") else ("operator/director" if who == "director" else who)
        if self.feat("duplicate_guard") and not a.get("force_new"):
            g = (a["goal"] + " " + a.get("details", "")).lower()
            words = [w for w in ("medic", "heal", "engineer", "repair", "ammo", "extract", "pickup", "insert", "fireteam", "qrf",
                                 "reinforce", "squad", "helicopter", "heli", "transport") if w in g]
            dup = self.board.find_similar(a["kind"], players, words, float(self.cfg.get("duplicate_task_window_s", 300)))
            if dup:
                return (f"ALREADY: task {dup['id']} ({dup['kind']}: {dup['goal'][:90]}) is {dup['status']} - {dup['public']}. "
                        f"Do NOT create another; give its status instead.")
        t = off.assign(a["kind"], a["goal"], players, loc, a.get("deadline_min"), by, a.get("details", ""))
        return (f"task {t['id']} assigned ({a['kind']}): an officer is planning and doing it now; the TASK BOARD will show "
                f"verified progress. Only report what the board says.")

    def t_cancel_task(self, a, who):
        off = self.ctx.get("officers")
        return off.cancel(a["task_id"], a.get("reason", "")) if off else "no task officers"

    def t_design_operation(self, a, who):
        runner = self.ctx.get("phases")
        if runner is None:
            return "INVALID: mission designer switched off - set up the operation with place_units/set_objective"
        area_pos = self._loc(a["area"])
        pls = self.state.players()
        diff = a.get("difficulty") or "normal"
        budget = {"easy": 16, "normal": 28, "hard": 44}.get(diff, 28) + 6 * max(0, len(pls) - 1)
        near = self.state.places_near(area_pos, 8)
        payload = {"area": a["area"], "area_pos": area_pos, "minutes": a.get("minutes") or 20, "brief": a["brief"],
                   "difficulty": diff, "players": [{"name": p.get("name"), "pos": p.get("pos")} for p in pls],
                   "enemy_unit_budget": budget,
                   "nearby_places": [{"name": n, "type": ty, "distance_m": int(d), "bearing_from_area": int(b)} for d, n, ty, _, b in near],
                   "hq": self.state.base}
        t0 = time.time()
        try:
            plan, usage = self.ctx["client"].json_call("role:designer", DESIGNER_SYS + (v9.DESIGNER_V9 if self.feat("buildings") else "") + DESIGNER_V12 + DESIGNER_V13,
                                                       payload, self.cfg.get("designer_max_tokens", 3500),
                                                       temperature=self.cfg.get("temperatures", {}).get("designer"))
        except Exception as e:
            # V012: one retry with a hard size limit (V011: "reply truncated even at 16000 tokens")
            try:
                plan, usage = self.ctx["client"].json_call("role:designer", DESIGNER_SYS + DESIGNER_V12 + DESIGNER_V13 + "\nHARD LIMIT: 3 phases, 8 elements, "
                                                           "no descriptions longer than 10 words.", payload, 2500, temperature=0.6)
            except Exception as e2:
                return (f"FAILED: designer call failed ({e}; retry: {e2}) - set it up by hand: place_for + build_set + place_units + "
                        f"set_objective")
        self.ctx["trace"].record("designer", "design_operation", [], time.time() - t0, usage.get("input_tokens", 0),
                                 usage.get("output_tokens", 0), usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
        try:
            start = self.state.resolve("players") or self.state.base
            plan, warns = validate_plan13(plan, self.state.resolve, budget,
                                          route_from=start if self.feat("encounters") else None, route_to=area_pos)
        except PlanError as e:
            return f"FAILED: plan unusable ({e}) - set it up by hand"
        name = plan.get("name") or f"Operation {a['area']}"
        self.memory.start_operation(name, a["area"], float(a.get("minutes") or 0), plan.get("story") or a["brief"])
        self.memory.operation["area_pos"] = area_pos
        runner.load(plan)
        cprint("op", f"OPERATION {name} ({plan.get('type', 'raid')}): {len(plan['phases'])} phases, {plan['units']} enemy units planned")
        first = runner.due()
        results = []
        for ph in first:
            ph["deployed"] = True
            results += runner.deploy(ph)
        if plan.get("briefing"):
            self.run("radio", {"message": plan["briefing"][:380]}, "designer")
        return (f"operation '{name}' designed and phase 1 deployed ({len(results)} elements). Phases: "
                + " | ".join(f"{ph['name']} [{ph['trigger']}]" for ph in plan["phases"])
                + (f". Warnings: {'; '.join(warns[:4])}" if warns else "") + ". Later phases deploy automatically.")

    # ---------------------------------------------------------- V006: Comms <-> Director
    def t_tell_comms(self, a, who):
        cm = self.ctx.get("comms_memory")
        if cm is not None:
            cm.note(a["note"])
        return "HQ briefed"

    def t_ask_director(self, a, who):
        d = self.ctx.get("director")
        if d is None or not hasattr(d, "consult"):
            return self.t_forward_to_zeus({"request": a["question"]}, who)
        return d.consult(a["question"], who)

    def t_answer_comms(self, a, who):
        self.ctx.setdefault("consult_answers", {})[who] = {"answer": a["answer"], "decision": a.get("decision", "info")}
        return "answer delivered to HQ"

    def t_zeus_action(self, a, who):
        act, side = a["action"], a.get("side", "east")
        size = max(1, min(12, int(a.get("size", 4))))
        rng = float(a.get("range", 600))
        xy = self._loc(a["location"]) if a.get("location") else None
        sq = None
        if act in ("ambush", "overwatch", "flank"):
            sq = f'["{side}",{size},{rng},""] call AIZEUS_fnc_{act};'
        elif act == "reinforce":
            sq = f'["{side}",{size},true,""] call AIZEUS_fnc_reinforce;'
        elif act == "artillery":
            if not xy:
                return "INVALID: artillery needs a location"
            sq = f"[[{xy[0]},{xy[1]},0]] call AIZEUS_fnc_artillery;"
        elif act == "smoke":
            sq = f'[{dsl.sqf_value(xy + [0]) if xy else "(call AIZEUS_fnc_playersCenter)"},"green"] call AIZEUS_fnc_smoke;'
        elif act == "flare":
            sq = f'[{dsl.sqf_value(xy + [0]) if xy else "(call AIZEUS_fnc_playersCenter)"}] call AIZEUS_fnc_flare;'
        elif act == "cleanup":
            sq = "[1500] call AIZEUS_fnc_cleanup;"
        self.memory.beat(act, a.get("reason", "")[:120])
        return self._spawn_feedback(sq, act)

    def t_tactical_action(self, a, who):
        pos = dsl.sqf_value(self._loc(a["location"]) + [0]) if a.get("location") else "(call AIZEUS_fnc_playersCenter)"
        return self._spawn_feedback(f'["{a["action"]}",{pos},{int(a.get("group_idx", -1))}] call AIZEUS_fnc_tacticalAction;', a["action"])

    def t_change_arsenal(self, a, who):
        return self._spawn_feedback(f'[{q(a["target"])},{q(a["role"])},{q(a.get("target_name", ""))},{q(a.get("side", ""))},""] call AIZEUS_fnc_changeArsenal;',
                                    "arsenal")

    def _spawn_feedback(self, sqf, label):
        n = self.bridge.send(sqf, label, spawn=True)
        r = self.bridge.wait(n, self.cfg["spawn_wait"], until="done")
        lines = [ln for ln in r["lines"] if not ln.startswith(("AIZ5_", "AIZ3_"))]
        errs = [ln for ln in lines if ln.startswith(("Error", "File ")) or ln.startswith("AIZEUS_ERROR")]
        game = [ln.replace("AIZEUS_ACT ", "").replace("AIZEUS: ", "") for ln in lines if ln not in errs]
        if errs:
            return f"{label}: SCRIPT ERRORS: {' | '.join(errs[:3])}"
        if not r["end"]:
            return f"{label}: mission did not pick the command up (paused or not running?)"
        return f"{label} {'done' if r['done'] else 'running'}" + (f": {' | '.join(game[:4])}" if game else "")

    def t_cleanup_unseen(self, a, who):
        r = self._q(f"[{float(a.get('keep_within_m', 150))}] call AIZ5_fnc_cleanupUnseen")
        return self._fmt(r, lambda r: f"removed {r['removed']} unseen AI")

    # ---------------------------------------------------------- voices & effects
    def t_radio(self, a, who):
        # V006 honest comms: no "inbound / on the way / behind you" unless a real task backs it
        if self.feat("honest_comms") and self.board is not None and who not in ("designer", "pilot", "shortcut", "comms18") \
                and not who.startswith("officer:") and PROMISE_RE.search(a["message"]) and not self.board.promise_backed():
            return ("REFUSED: that message promises support/movement but NO task exists on the board. "
                    + ("ask_director first, or say you're checking." if who.startswith("chat") else "assign_task first."))
        quiet = self._radio_quiet(a, who)
        if quiet:
            return quiet
        r = self._q(f"[{q(a['message'])}, {q(a.get('side', ''))}, {q(a.get('callsign', 'HQ'))}] call AIZ5_fnc_radio")
        cprint("hq", f"{'HQ' if who != 'pilot' else 'RADIO'}: {a['message']}")
        if isinstance(r, dict) and r.get("ok") and who not in ("pilot",):
            with self._lock:
                self._last_radio = time.time()
                if who.startswith("chat:hq") and self.ctx.get("replying"):
                    self.ctx["replying"]["calls"] += 1
        self.memory.beat("radio", a["message"][:100])
        cm = self.ctx.get("comms_memory")
        if cm is not None and who != "pilot":
            cm.add(self.cfg.get("hq_persona", {}).get("callsign", "HQ"), a["message"])
        return self._fmt(r, lambda r: f"radio sent ({r.get('recipients')} on net)")

    def _radio_quiet(self, a, who) -> Optional[str]:
        """V007 quiet radio: word cap, no unsolicited chatter right after another call, silence in contact."""
        if not self.feat("quiet_radio") or who in ("pilot", "shortcut", "comms18"):     # V010: answers are never "chatter"; V018: outbox
            return None
        words = len(a["message"].split())
        cap = int(self.cfg.get("radio_max_words", 30)) * (2 if who == "designer" else 1)
        if words > cap:
            a["message"] = trim_words(a["message"], cap)      # V011: trimmed, not refused (a refusal costs a whole new call)
        if a.get("urgent") or who == "designer":
            return None
        rep = self.ctx.get("replying") or {}
        answering = who.startswith(("chat:hq", "chat:gm", "consult")) and rep and time.time() - rep.get("t", 0) < 90
        if answering:
            if rep.get("calls", 0) >= 2:
                return "REFUSED: you already made 2 calls for this message - that's enough."
            return None
        last = getattr(self, "_last_radio", 0)
        gap = float(self.cfg.get("radio_min_gap_s", 45))
        if time.time() - last < gap:
            return f"REFUSED: the net was used {int(time.time() - last)} s ago. Unsolicited calls need {int(gap)} s of quiet - hold."
        near = (self.state.state or {}).get("nearestHostile")
        if isinstance(near, (int, float)) and near < float(self.cfg.get("contact_quiet_m", 150)):
            return "REFUSED: players are in contact - stay off the net unless they call you (or urgent=true)."
        return None

    def t_gm_say(self, a, who):
        last = getattr(self, "_last_gm", (0, ""))
        if who != "comms18" and time.time() - last[0] < 60 and last[1][:40].lower() == a["message"][:40].lower():
            return "REFUSED: you just said that (same text within 60 s)."
        if who == "chat:zeus" and not a.get("display"):
            a = dict(a, display="global")
        if self.feat("quiet_radio") and who != "comms18" and len(a["message"].split()) > int(self.cfg.get("gm_max_words", 40)):
            a = dict(a, message=trim_words(a["message"], int(self.cfg.get("gm_max_words", 40))))    # V011: trimmed, not refused
        r = self._q(f"[{q(a['message'])}, {q(a.get('display', 'hint'))}, {q(a.get('player', ''))}] call AIZ5_fnc_gm")
        cprint("gm", f"Zeus[{a.get('display', 'hint')}]: {a['message']}")
        if isinstance(r, dict) and r.get("ok"):
            self._last_gm = (time.time(), a["message"])
        return self._fmt(r, lambda r: "shown")

    def t_npc_say(self, a, who):
        npc_key = a.get('npc') or (self.ctx.get("current_npc") or {}).get(a.get('player') or who, '')
        r = self._q(f"[{q(npc_key)}, {q(a['message'])}, {q(a.get('player', ''))}] call AIZ5_fnc_npcSay")
        cprint("npc", f"{(r or {}).get('name', a.get('npc', 'civilian')) if isinstance(r, dict) else 'civilian'}: {a['message']}")
        return self._fmt(r, lambda r: f"{r['name']} ({r['npc']}) said it; heard by {r['heardBy']} player(s)")

    def t_brief_npc(self, a, who):
        renamed = ""
        if a.get("name"):
            r = self._q(f"[{q(a['npc'])}, {q(a['name'])}] call AIZ8_fnc_rename")
            renamed = f", in-game name is now {a['name']}" if isinstance(r, dict) and r.get("ok") else f" (rename failed: {short(r, 80)})"
        with self.state._lock:
            n = self.state.npcs.setdefault(a["npc"], {"name": a["npc"], "persona": "local civilian", "knowledge": ""})
            n["knowledge"] = a["knowledge"]
            if a.get("persona"):
                n["persona"] = a["persona"]
            if a.get("name"):
                n["name"] = a["name"]
        if self.reg is not None:
            self.reg.add_character(a["npc"], a.get("name", ""), a.get("role", ""), a.get("persona", ""), a["knowledge"],
                                   a.get("secrets", ""), a.get("relations", ""))
        return f"{a['npc']} briefed{renamed}"

    def t_civ_react(self, a, who):
        r = self._q(f"[{q(a.get('npc', ''))}, {q(a['reaction'])}, {q(a.get('player', ''))}] call AIZ5_fnc_civReact")
        return self._fmt(r, lambda r: f"{r['npc']} reacts: {r['reaction']}")

    def t_animate(self, a, who):
        r = self._q(f"[{q(a['target_kind'])}, {q(a['target'])}, {q(a['preset'])}, {int(a.get('reps', 1))}] call AIZ5_fnc_animate")
        return self._fmt(r, lambda r: f"{a['target']} does {a['preset']}")

    def t_reveal_intel(self, a, who):
        pos = self._loc(a["location"])
        r = self._q(f"[{dsl.sqf_value(pos)}, {q(a['label'])}] call AIZ5_fnc_revealIntel")
        return self._fmt(r, lambda r: f"intel marker {r['marker']} at {pos}")

    # ---------------------------------------------------------- skills
    def t_use_skill(self, a, who):
        lib, smith = self.ctx["library"], self.ctx["smith"]
        rec = lib.get(str(a["skill"]).strip())
        if rec is None or rec["lifecycle"] == "deprecated":
            return f"UNKNOWN SKILL '{a['skill']}'. Library: {', '.join(s['skill_id'] for s in lib.all_latest())}"
        given = a.get("params") or {}
        if isinstance(given, str):
            given = parse_json_text(given) or {}
        try:
            args = fill_and_check_params(rec["contract"]["inputs"], given, self.state.resolve)
        except ValueError as e:
            return f"INVALID PARAMETERS for {signature(rec)}: {e}"
        aid = "A" + time.strftime("%H%M%S") + hashlib.sha1(os.urandom(8)).hexdigest()[:4].upper()
        res = self._run_skill(rec, args, aid)
        if res.get("status") == "failed" and self._repairable(res.get("error")) and rec["origin"] in ("create_skill", "repair") \
                and self.cfg["auto_repair_on_engine_failure"]:
            new = smith.repair(rec, [f"{'/'.join(map(str, res['error'][:2]))}: {res['error'][2] if len(res['error']) > 2 else ''}"]
                               + res.get("engine_errors", []), args, self.state.players())
            if new:
                rec = new
                res = self._run_skill(rec, args, aid)
        self.ctx["trace"].event(stage="use_skill", skill=rec["skill_id"], version=rec["version"], action=aid, args=args, result=res)
        self.memory.beat("skill", f"{rec['skill_id']} -> {res.get('status')}")
        if res.get("status") == "done":
            gs = ", ".join(f"{g['key']}({g.get('alive')}u)" for g in res.get("groups", []) if g.get("exists"))
            return f"{rec['skill_id']} done" + (f": groups {gs}" if gs else "")
        e = res.get("error") or []
        return f"{rec['skill_id']} {res.get('status')}: {'/'.join(map(str, e[:2]))} {e[2] if len(e) > 2 else ''}"[:400]

    @staticmethod
    def _repairable(err):
        if not err:
            return False
        return err[0] in ("RUNTIME", "SYNTAX", "POSTCONDITION") or (len(err) > 1 and err[1] in (
            "TARGET_IN_WATER", "SPAWN_IN_WATER", "BAD_POSITION", "MISSING_FIELD", "INDEX_OUT_OF_RANGE", "UNKNOWN_TEMPLATE"))

    def _run_skill(self, rec, args, aid):
        inputs = {i["name"]: i["type"] for i in rec["contract"]["inputs"]}
        cmd = dsl.action_command(aid, rec["skill_id"], rec["version"], dsl.translate(rec["implementation"], inputs), args)
        n = self.bridge.send(cmd, f"skill:{rec['skill_id']}", spawn=True)
        cprint("skill", f"use_skill {rec['skill_id']} v{rec['version']} as {aid}")
        end = self.bridge.wait_action(aid, self.cfg["skill_wait"])
        eng = [ln for ln in self.bridge.wait(n, 0.3, "done")["lines"] if ln.startswith(("Error", "File "))]
        if end is None:
            return {"status": "unknown", "error": ["TIMEOUT_UNKNOWN", "NO_REPORT", "no report yet - check later, do not repeat"], "engine_errors": eng}
        if end.get("event") == "reject":
            return {"status": "rejected", "error": ["PRECONDITION", end.get("code"), str(end)]}
        out = {"status": end.get("status"), "error": end.get("error") or [], "groups": end.get("groups", []), "engine_errors": eng}
        if out["status"] == "done" and eng:
            out["status"], out["error"] = "failed", ["RUNTIME", "ENGINE_ERROR", " | ".join(eng[:3])]
        if out["status"] == "done" and rec["lifecycle"] != "verified_arma":
            self.ctx["library"].set_lifecycle(rec["skill_id"], rec["version"], "verified_arma", {"kind": "engine_execution", "action_id": aid})
        self.ctx["library"].record_attempt(aid, rec["skill_id"], rec["version"], "arma", out["status"], out["status"] == "done", out["error"])
        return out

    def t_create_skill(self, a, who):
        oc, oid = self.ctx.get("order_cost"), self.ctx.get("current_order")
        limit = int(self.cfg.get("skill_fail_limit", 1))
        if oc is not None and oid and self.feat("cost_rules") and oc.skill_fails(oid) >= limit:
            return (f"REFUSED (resources): a skill for order {oid} already failed - don't try again. Use the nearest "
                    f"existing tool as a substitute, tell the player in one line what you did instead, complete_order.")
        r = self.ctx["smith"].create(a, self.state.players(), self.state.resolve)
        self.ctx["trace"].event(stage="create_skill", request=a, result={k: v for k, v in r.items() if k != "history"})
        if r.get("ok"):
            self.ctx["refresh_catalog"]()
            return f"CREATED {r['signature']}. Now call use_skill('{r['skill']}', params)."
        if r.get("reason") != "BUILTIN_EXISTS":
            if oc is not None and oid:
                oc.skill_failed(oid)
            wl = self.ctx.get("wishlist")
            if wl is not None:
                wl.add(f"{a.get('name')}: {a.get('purpose', '')}", f"{r.get('reason')}: {str(r.get('message'))[:200]}")
        return f"NOT CREATED ({r.get('reason')}): {r.get('message')}"

    # ---------------------------------------------------------- bookkeeping
    def t_start_operation(self, a, who):
        area = self._loc(a["area"])
        op = self.memory.start_operation(a["name"], a["area"], float(a.get("minutes") or 0), a["summary"])
        op["area_pos"] = area
        cprint("op", f"OPERATION {a['name']} started in {a['area']}" + (f" - {a.get('minutes')} min" if a.get("minutes") else ""))
        return f"operation {a['name']} started at {area}" + (f", ends in {a['minutes']} min" if a.get("minutes") else "")

    def t_end_operation(self, a, who):
        md = self.ctx.get("mapdraw")
        if md is not None:
            md.clear("op", "operation ended")                  # V011
        op = self.memory.end_operation(a["outcome"])
        if self.ctx.get("phases") is not None:
            self.ctx["phases"].clear()
        cprint("op", f"OPERATION ended: {a['outcome']}")
        return "operation closed" if op else "no active operation"

    def t_forward_to_zeus(self, a, who):
        oid = self.ctx["director"].push_directive(a["request"], who="player request")
        cprint("order", f"[{oid}] forwarded to director: {a['request']}")
        return f"forwarded as order {oid}; the Director will act on it"

    def t_remember(self, a, who):
        self.memory.note(a["note"])
        return "noted"

    def t_complete_order(self, a, who):
        return self.memory.complete_order(a["order_id"], a.get("summary", ""))

    def t_hold(self, a, who):
        return "holding"


class Tools(Tools18, Tools17, Tools16, Tools15, Tools14, Tools13, Tools12, ToolsBase):
    """V012: eyes, sets, poses, puppets, commander plays + fixes to the older tools (zeus12/tools12.py)."""


# ===================================================================== AGENT LOOP
def run_llm(ctx, cfg, agent, model, system, user, tool_names, budget, max_tokens, rounds=4, must_act=False, temperature=None):
    """Generic tool loop. Observation tools are budgeted; acting tools are budgeted; if must_act and the
    model did nothing, it gets one explicit nudge (V4 directive cycles often ended empty)."""
    client, tools, trace = ctx["client"], ctx["tools"], ctx["trace"]
    defs = tool_defs(tool_names)
    msgs = [{"role": "user", "content": user}]
    spent = observed = 0
    acted = nudged = False
    used, t0, tin, tout, tcache, used_model = [], time.time(), 0, 0, 0, model
    meta = {}
    last_text, spoke = "", False                     # V013: a chat reply written as text (no speech tool) is still delivered
    outs = []                                        # V017: (tool, result) - a chat role that ran out of rounds still answers
    for _ in range(rounds + 1):
        try:
            resp = client.create(model, max_tokens, system, msgs, defs, temperature=temperature)
        except Exception as e:
            cprint("warn", f"[{agent}] API: {e}")
            return {"text": "", "spoke": spoke, "used": used, "error": str(e), "outs": outs}
        content = resp.get("content", [])
        u = resp.get("usage", {})
        tin += u.get("input_tokens", 0)
        tout += u.get("output_tokens", 0)
        tcache += u.get("cache_read_input_tokens", 0) or 0
        used_model = u.get("model") or used_model
        meta = {"stop": resp.get("stop_reason"), "blocks": [b.get("type") for b in content]}
        msgs.append({"role": "assistant", "content": content or [{"type": "text", "text": "(no output)"}]})
        for b in content:
            if b.get("type") == "text" and b.get("text", "").strip():
                cprint("think", f"[{agent}] {b['text'].strip()[:240]}")
        uses = [b for b in content if b.get("type") == "tool_use"]
        last_text = " ".join(b.get("text", "").strip() for b in content if b.get("type") == "text" and b.get("text", "").strip())
        if not uses:
            if must_act and not acted and not nudged:
                nudged = True
                msgs.append({"role": "user", "content": "You have not used any acting tool. Act NOW with tools "
                                                        "(several in one response). Do not observe further."})
                continue
            break
        results = []
        for tu in uses:
            nm, inp = tu["name"], tu.get("input") or {}
            used.append(nm)
            if nm in OBSERVE:
                observed += 1
                if observed > cfg["observe_budget"]:
                    out = "REFUSED: observation budget used. Act with what you know (locations accept town names)."
                    results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": out})
                    continue
            elif nm not in META:
                if spent >= budget:
                    results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": "REFUSED: no more actions this time. Do NOT mention budgets, cycles or limits to anyone - say what was done, and hand the rest on as an order (it will be done next)."})
                    continue
                spent += 1
                acted = True
                if ctx.get("current_order") and agent == "director":
                    ctx["memory"].order_progress(ctx["current_order"], f"{nm}: {inp.get('reason') or inp.get('message') or inp.get('location') or ''}")
            cprint(agent if agent in ("director",) else ("director" if agent.startswith(("officer", "consult")) else "chat"),
                   f"{'' if agent in ('director',) else '[' + agent + '] '}tool: {nm} {short(inp)}")
            out = tools.run(nm, inp, agent)
            if nm in ("radio", "gm_say", "npc_say") and not str(out).startswith(("REFUSED", "INVALID", "FAILED", "tool error", "skipped")):
                spoke = True
            if nm not in OBSERVE:
                bad = out.startswith(("REFUSED", "INVALID", "FAILED", "NOT", "UNKNOWN", "tool error", "TOO_HEAVY", "NO_", "WHICH"))
                cprint("warn" if bad else "game", f"  -> {out[:300]}")
            results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": out[:5000]})
            outs.append((nm, str(out)[:700]))
        msgs.append({"role": "user", "content": results})
        if all(u["name"] in ("hold", "remember", "complete_order", "end_operation") for u in uses):
            break
    if must_act and not acted:
        cprint("warn", f"[{agent}] ended without acting (stop={meta.get('stop')}, blocks={meta.get('blocks')})")
    trace.record(agent, "cycle", used, time.time() - t0, tin, tout, used_model, meta, cached=tcache)
    return {"text": last_text, "spoke": spoke, "used": used, "outs": outs}


# ===================================================================== DIRECTOR
class DirectorAgent(threading.Thread):
    def __init__(self, ctx, cfg):
        super().__init__(daemon=True, name="director")
        self.ctx, self.cfg = ctx, cfg
        self.state: WorldState = ctx["state"]
        self.memory: Memory = ctx["memory"]
        self._q: queue.Queue = queue.Queue()
        self._cycle = 0
        self._stop = threading.Event()
        self.busy = threading.Lock()       # V006: a director cycle and an HQ consult never run at the same time
        self._consults = 0
        self.refresh_catalog()

    def stop(self):
        self._stop.set()

    def refresh_catalog(self):
        self._catalog = catalog_text(self.ctx["library"])

    def system(self):
        return (DIRECTOR_SYS.format(persona=self.cfg["persona"]) + v8.DIRECTOR_V8 + v9.DIRECTOR_V9
                + "\n\nLIBRARY SKILLS (use_skill):\n" + self._catalog)

    def temp(self, role="director"):
        return self.cfg.get("temperatures", {}).get(role)

    def consult(self, question, who="chat:hq") -> str:
        """HQ asks command. Runs one short Director decision and returns its answer (V006 Comms <-> Director)."""
        self._consults += 1
        name = f"consult:{self._consults}"
        ctl = self.ctx.get("controller")
        if ctl is not None:
            from zeus18.premise import STATUS_RX  # noqa: PLC0415
            r = self.ctx.get("replying") or {}
            who = r.get("who") or "player"
            last = ctl.recent_failed()
            if not ctl.current() and last and ctl.is_admin(who) and ctl.mentions(last, question) and not STATUS_RX.search(question):
                # V019: "use an existing house as the bakery" after the op failed -> retry it with that change (V018: the
                # consult 'approved' a bakery that was never built)
                ack = ctl.retry(last, question, who, "", "consult")
                return (f"COMMAND: the operation is being redone with that change, through the operation queue. The players were told: "
                        f"\"{ack}\". Promise nothing else.")
            if STATUS_RX.search(question) and re.search(r"\b(op|operation|mission|bakery|build)", question, re.I):
                return f"COMMAND STATUS (true, from the operation controller): {ctl.view('hq') or ctl.last_line()}"
        if ctl is not None and is_op_request(question):
            # V018: never squeeze an operation into a 3-action consult (V016: "approved", then 20 silent minutes)
            r = self.ctx.get("replying") or {}
            rid, ack = ctl.request(question, r.get("who") or "player", "", "consult")
            return (f"COMMAND: operation request {rid} recorded in the operation queue. The players were already told: \"{ack}\". "
                    f"Say nothing more about it unless asked; it reports back by itself.")
        got = self.busy.acquire(timeout=float(self.cfg.get("consult_timeout_s", 45)))
        if not got:
            oid = self.push_directive(f"(request via HQ) {question}", "player request")
            return f"COMMAND is busy right now; logged as order {oid}. Tell the player to stand by - nothing is arranged yet."
        board = self.ctx.get("board")
        before = {t["id"] for t in board.all()} if board is not None else set()
        try:
            cprint("director", f"HQ asks command: {question[:120]}")
            run_llm(self.ctx, self.cfg, name, "role:consult", self.system() + CONSULT_ADDON,
                    self.obs(internal=f"HQ ASKS (for a player): {question}"), CONSULT_TOOLS, 3,
                    self.cfg.get("consult_max_tokens", 2000), rounds=4, temperature=self.temp("consult"))
        finally:
            self.busy.release()
        ans = self.ctx.get("consult_answers", {}).pop(name, None)
        done = self.ctx.get("acted", {}).pop(name, [])
        new = [t for t in board.all() if t["id"] not in before] if board is not None else []
        tasks = "; ".join(f"task {t['id']} ({t['kind']}): {t['goal']}" for t in new)
        if not ans:
            if done:
                # V011: command DID act but ran out of turns before answering - V010 reported "arranged NOTHING",
                # so Zeus told the players command was useless and they asked again (the 18-minute helicopter)
                return ("COMMAND DID IT (no written answer): " + " | ".join(done[-4:]) +
                        (f" [{tasks}]" if tasks else "") + ". Tell the player what was done, in one short line.")
            return ("COMMAND gave no clear answer" + (f" but created {tasks}" if tasks else " and arranged NOTHING") +
                    ". Tell the player to stand by; do not promise anything.")
        return f"COMMAND {ans['decision'].upper()}: {ans['answer']}" + (f" [{tasks} - progress will be on the task board]" if tasks else "")

    def push_directive(self, text, who="operator"):
        ctl = self.ctx.get("controller")              # V018: approvals and op requests go to the operation controller
        if ctl is not None:
            r = ctl.handle_chat(who if who in ("operator",) or who in (self.cfg.get("admins") or []) else who, text, "console")
            if r:
                cprint("op", f"operation controller: {r[:200]}")
                return "OP"
        oid = self.memory.add_order(text, who)
        self._q.put(oid)
        return oid

    def push_internal(self, text):
        self._q.put(("internal", text))

    def obs(self, new_order=None, internal=None):
        s = self.state.snapshot()
        st, tens = s["state"], s.get("tension", {})
        parts = [f"=== DIRECTOR CYCLE {self._cycle} ==="]
        pls = st.get("players") or []
        center = None
        if pls:
            center = [sum(p["pos"][0] for p in pls) / len(pls), sum(p["pos"][1] for p in pls) / len(pls)]
        parts.append(f"PLAYERS: {st.get('playerCount', 0)} alive, {st.get('playersDown', 0)} down, hostiles alive {st.get('hostilesAlive', 0)} "
                     f"(nearest {st.get('nearestHostile', '?')} m), tension {tens.get('score', 0)}/100")
        for p in pls[:8]:
            parts.append(f"  {p.get('name')} @ {p.get('pos')} grid {p.get('grid')} dmg {p.get('damage', 0):.0%} {p.get('vehicle') or 'on foot'}")
        if center:
            near = self.state.places_near(center, 7)
            if near:
                parts.append("PLACES (town: distance/bearing from players): " + "; ".join(f"{n} {int(d)} m @{int(b)}" for d, n, _, _, b in near))
        base = self.state.base
        if base:
            parts.append(f"HQ (base) at {base}")
        op = self.memory.operation
        if op:
            el = int(time.time() - op["started"])
            clock = f"{el // 60}:{el % 60:02d}"
            left = f", {max(0, int(op['deadline'] - time.time())) // 60} min left" if op.get("deadline") else ""
            parts.append(f"OPERATION {op['name']} in {op['area']} - running {clock}{left}. Plan: {op['summary']}")
        objs = self.state.objectives()
        if objs:
            parts.append("OBJECTIVES: " + " | ".join(
                f"{o['id']} '{o['name']}' {o['state']} kind={o.get('kind', 'clear')} enemies inside {o.get('enemiesInside', '?')} "
                f"(max seen {o.get('maxEnemiesSeen', '?')})" + (" <- EMPTY: place enemies there or it can never be cleared"
                                                                if o.get('kind', 'clear') == 'clear' and o.get('maxEnemiesSeen', 0) == 0 and o['state'] == 'enemy' else "")
                for o in objs))
        with self.state._lock:
            placed = dict(self.state.placed)
            npcs = dict(self.state.npcs)
            trs = dict(self.state.transports)
        reg = self.ctx.get("registry")
        if reg is not None:
            parts.append("WORLD REGISTRY (truth - states set by the game):\n" + reg.view(center, self._mentions(), radius=4000, limit=14))
            parts.append("RECENT EVENTS:\n" + reg.recent_events(6))
        else:
            if placed:
                parts.append("PLACED BY YOU: " + " | ".join(f"{k} {v['units']}x{v['side']} {v['posture']} @{v['where']}" for k, v in list(placed.items())[-8:]))
            if npcs:
                parts.append("CIVILIANS (npc keys): " + ", ".join(f"{k}={v['name']}{' (briefed)' if v.get('knowledge') and 'everyday' not in v['knowledge'] else ''}"
                                                                for k, v in list(npcs.items())[-8:]))
        if trs:
            parts.append("ACTIVE TRANSPORT: " + " | ".join(f"{k} {v['name']} {v['pickup']}->{v['dropoff']} stage={v['stage']}" for k, v in trs.items()))
        board = self.ctx.get("board")
        if board is not None:
            parts.append(board.for_prompt("director"))
        if self.cfg.get("features", {}).get("markers", True):
            try:
                ms = self.state.refresh_markers()
            except Exception:
                ms = []
            if ms:
                parts.append("PLAYER MAP MARKERS: " + "; ".join(
                    f"'{m.get('text') or '(no text)'}' {m.get('type')} {m.get('color')} at {m.get('pos')}" for m in ms[:10]))
        if self.cfg.get("features", {}).get("encounters", True) and center:
            if not getattr(self, "_travel_ref", None):
                self._travel_ref = center
            moved = math.dist(center, self._travel_ref)
            if moved > 1500:
                parts.append(f"TRAVEL: players moved {moved / 1000:.1f} km since the last encounter check - a small encounter "
                             f"ahead of them could fit (encounter tool), only if it suits the moment.")
                self._travel_ref = center
        runner = self.ctx.get("phases")
        if runner is not None and runner.active():
            parts.append(runner.summary())
        grps = st.get("aiGroupList") or []
        if grps:
            parts.append("V2 AI GROUPS: " + " | ".join(f"[{i}]{g.get('units')}u {g.get('side')} @{g.get('pos')}" for i, g in enumerate(grps[:5])))
        evs = self.state.events[-6:]
        if evs:
            parts.append("EVENTS: " + " | ".join(e.get("text", "") for e in evs))
        eyes = self.ctx.get("eyes")                                       # V012: the truth about each player
        if eyes is not None:
            try:
                parts.append("EYES - SITREPS (true, live):\n" + eyes.text())
            except Exception:  # noqa: BLE001
                pass
        jr = self.ctx.get("journal")
        if jr is not None and jr.recent(300, 1):
            parts.append("COMBAT JOURNAL (last 5 min):\n" + jr.render(300, 6))
        hist = (getattr(self.ctx.get("commander"), "history", None) or [])[-3:] + (getattr(self.ctx.get("twists"), "history", None) or [])[-2:]
        if hist:
            parts.append("CODE DID (commander plays / twist deck): " + " | ".join(hist))
        life = self.ctx.get("life")
        if life is not None:
            try:
                tb = life.brief()
                if tb:
                    parts.append("TOWNS (town life, built only near players): " + tb)
            except Exception:  # noqa: BLE001
                pass
        for k_, fn_ in (("ground", lambda o: o.brief()),                                                  # V015
                        ("oprecord", lambda o: o.view("director")), ("pacing", lambda o: o.line()),       # V014
                        ("actions", lambda o: ("ACTIONS FAILED (not in the game): " + o.brief()) if o.brief() else ""),
                        ("vision", lambda o: ("LOOKED: " + " | ".join(list(o.findings)[-3:])) if o.findings else "")):
            o_ = self.ctx.get(k_)
            if o_ is not None:
                try:
                    t_ = fn_(o_)
                    if t_:
                        parts.append(t_)
                except Exception:  # noqa: BLE001
                    pass
        orders = self.memory.open_orders()
        oc = self.ctx.get("order_cost") if self.cfg.get("features", {}).get("cost_rules", True) else None
        over = []
        if orders:
            ol = []
            for o in orders:
                age = int((time.time() - o["ts"]) / 60)
                tl = f" [time limit {o['time_limit_min']:g} min]" if o.get("time_limit_min") else ""
                ob = oc is not None and oc.level(o["id"]) != "ok"
                if ob:
                    over.append(o["id"])
                ol.append(f"[{o['id']}] \"{o['text']}\" (from {o['from']}, {age} min ago){tl}{' <- NEW' if o['id'] == new_order else ''}"
                          + (" [OVER BUDGET]" if ob else "")
                          + (f" progress: {'; '.join((o.get('log') or [])[-4:])}" if o.get("log") else ""))
            parts.append("ACTIVE ORDERS:\n  " + "\n  ".join(ol))
        parts.append("MEMORY:\n" + self.memory.summary())
        tail = ""
        if internal:
            tail = f"=== {internal} ==="
        elif new_order:
            god = self.ctx.get("god_mode")
            tail = (f"=== GOD MODE ORDER {new_order} from the operator/admin: carry it out literally NOW, several tools in one response. ==="
                    if god else f"=== NEW ORDER {new_order}: act now, several tools in one response. ===")
        elif orders:
            tail = "Open orders: do the next step if due, or complete_order if fulfilled. hold if nothing is due."
        if over:
            tail += (f"\nOVER BUDGET: {', '.join(over)} used too many resources. Do the nearest cheap equivalent NOW with an "
                     f"existing tool (no create_skill), tell the player in one line, complete_order.")
        return cap_text(parts, tail, int(self.cfg.get("obs_max_chars", 7000)))

    # ------------------------------------------------------------ V009 signal-to-token
    def _fingerprint(self):
        """What a follow-up cycle could react to. Same as last time -> nothing to decide."""
        st = self.state.state or {}
        board = self.ctx.get("board")
        reg = self.ctx.get("registry")
        runner = self.ctx.get("phases")
        op = self.memory.operation or {}
        left = int(max(0, op.get("deadline", 0) - time.time()) // 180) if op.get("deadline") else None
        return fingerprint([(o["id"], len(o.get("log") or [])) for o in self.memory.open_orders()],
                           [(t["id"], t.get("status"), t.get("public")) for t in board.all()] if board is not None else [],
                           reg.counts().get("events") if reg is not None else 0,
                           [(o.get("id"), o.get("state")) for o in self.state.objectives()],
                           runner.summary() if runner is not None and runner.active() else "",
                           st.get("playerCount"), st.get("playersDown"), len(self.state.events), left, op.get("name"),
                           sum(1 for r in (self.ctx["journal"].recent(3600, 500) if self.ctx.get("journal") is not None else [])
                               if r.get("kind") in ("kill", "destroyed")))

    def _idle(self, now) -> bool:
        if not self.cfg.get("features", {}).get("skip_idle", True):
            return False
        fp = self._fingerprint()
        if fp == getattr(self, "_last_fp", None) and now - getattr(self, "_last_real", 0) < float(self.cfg.get("idle_recheck_s", 180)):
            self._skipped = getattr(self, "_skipped", 0) + 1
            if self._skipped % 5 == 1:
                cprint("hb", f"director: nothing changed - follow-up skipped ({self._skipped} so far)")
            return True
        self._last_real = now
        return False

    def _drop_expensive(self) -> bool:
        """An order past the hard budget is closed with an honest line instead of burning more calls."""
        oc = self.ctx.get("order_cost")
        if oc is None or not self.cfg.get("features", {}).get("cost_rules", True):
            return False
        for o in self.memory.open_orders():
            if oc.level(o["id"]) == "hard":
                why = f"too expensive (${oc.cost(o['id']):.3f} spent) - replaced/dropped"
                self.memory.complete_order(o["id"], f"DROPPED: {why}")
                wl = self.ctx.get("wishlist")
                if wl is not None:
                    wl.add(o["text"], why, o.get("from", ""))
                cm = self.ctx.get("comms_memory")
                if cm is not None:
                    cm.note(f"Order '{o['text'][:80]}' could not be done properly (too complex right now) - if asked, say so honestly.")
                cprint("warn", f"order {o['id']} dropped: {why} (added to wishlist.json)")
                return True
        return False

    def _mentions(self):
        """Names players mentioned recently (so the registry view includes them even if far away)."""
        cm = self.ctx.get("comms_memory")
        txt = cm.recent(8) if cm is not None else ""
        return [w for w in re.findall(r"[A-Z][a-z]{3,}", txt)][:12]

    def _operation_clock(self):
        op = self.memory.operation
        if not op or not op.get("deadline"):
            return None
        left = op["deadline"] - time.time()
        if left <= 0 and not op["time_up_sent"]:
            op["time_up_sent"] = True
            return (f"TIME UP for operation {op['name']}: wrap up NOW - radio a short debrief (what was achieved), "
                    f"set unfinished objectives to lost or leave them, cleanup_unseen, end_operation, complete_order")
        if left <= 180 and not op["warned"]:
            op["warned"] = True
            return f"OPERATION {op['name']}: about 3 minutes left - trigger the finale / final push now"
        if op["time_up_sent"] and left < -240:
            self.memory.end_operation("auto-closed after time up")
            if self.ctx.get("phases") is not None:
                self.ctx["phases"].clear()
            self.ctx["tools"].run("cleanup_unseen", {"keep_within_m": 150})
            cprint("op", "operation auto-closed (director did not close it)")
        return None

    def run(self):
        last = time.time()
        while not self._stop.is_set():
            time.sleep(1)
            runner = self.ctx.get("phases")
            if runner is not None and runner.active() and self.state.ready() and not getattr(runner, "controlled", False):
                try:
                    runner.tick()
                except Exception as e:
                    cprint("warn", f"plan phase: {e}")
            item = None
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                pass
            if not self.state.ready():
                if item:
                    self._q.put(item)
                    time.sleep(2)
                continue
            clock = self._operation_clock()
            if clock:
                if item is None:
                    item = ("internal", clock)
                else:
                    self._q.put(("internal", clock))
            now = time.time()
            follow = (bool(self.memory.open_orders()) or bool(self.memory.operation)) and now - last >= self.cfg["order_followup_s"]
            routine = self.cfg["autonomous"] and now - last >= self.cfg["director_cycle"]
            if not (item or follow or routine):
                continue
            last = now
            if not item and self._drop_expensive():
                continue
            if not item and self._idle(now):
                continue
            self._cycle += 1
            oid = item if isinstance(item, str) else None
            internal = item[1] if isinstance(item, tuple) else None
            orders = self.memory.open_orders()
            self.ctx["current_order"] = oid or (orders[0]["id"] if orders else None)
            # V009: what a cycle costs is charged to an order only while no operation is running (an operation order
            # stays open for its whole clock - running it is not "too expensive")
            running = bool(self.memory.operation) or (self.ctx.get("phases") is not None and self.ctx["phases"].active())
            self.ctx["cost_order"] = oid if oid else (self.ctx["current_order"] if not running else None)
            trig = "order" if oid else ("clock" if internal else ("followup" if follow else "routine"))
            cprint("director", f"cycle {self._cycle} [{trig}]" + (f" {internal[:80]}" if internal else ""))
            budget = self.cfg["directive_actions"] if (oid or internal) else self.cfg["director_actions"]
            order = next((o for o in self.memory.open_orders() if o["id"] == oid), None) if oid else None
            self.ctx["god_mode"] = bool(order and (order["from"] == "operator" or order["from"] in (self.cfg.get("admins") or [])))
            urgent = bool(oid or internal)
            think = urgent or not self.cfg.get("features", {}).get("thinking_on_demand", True)
            with self.busy:
                run_llm(self.ctx, self.cfg, "director", "role:director" if think else "role:director_fast", self.system(),
                        self.obs(oid, internal), director_bundle(self.cfg, director_tools(self.cfg), trig, self.ctx), budget,
                        self.cfg["director_max_tokens"],
                        rounds=6 if urgent else int(self.cfg.get("followup_rounds", 2)), must_act=urgent,
                        temperature=self.temp())
            self._last_fp = self._fingerprint()
            self._last_real = time.time()
            self.ctx["current_order"] = None
            self.ctx["cost_order"] = None
            self.ctx["god_mode"] = False


# ===================================================================== CHAT (router + roles)
ACTION_RE = re.compile(r"\*([^*]{2,200})\*")
RADIO_CHANNELS = {"side", "group", "command", "vehicle", "unknown"}


def route(channel: str, text: str, ctx_world: dict, hearing_m: float) -> tuple[str, Optional[dict]]:
    """Decide who answers. Returns (role, npc). role: npc | soldier | gm | hq | nobody.
    V007: on direct chat ANY person in earshot can answer - civilians, friendly soldiers, pilots and crews;
    enemies only when captive or very close.
    V010: inside a vehicle, the people in the SAME vehicle answer first (passengers were invisible before);
    outside it only people within 5 m hear you. Vehicle chat goes to the AI crew if there is one, else HQ."""
    actions = ACTION_RE.findall(text)
    w = ctx_world or {}
    in_veh = bool(w.get("inVehicle"))
    people = [dict(c) for c in w.get("civilians", []) or []] + \
             [dict(x) for x in w.get("soldiers", []) or [] if x.get("friendly") or x.get("captive") or x.get("dist", 999) <= 8]
    aboard = [p for p in people if p.get("inMyVehicle")]
    reach = 5 if in_veh else hearing_m
    near = sorted([p for p in people if p.get("inMyVehicle") or p.get("dist", 999) <= reach], key=lambda c: (not c.get("inMyVehicle"), c.get("dist", 999)))
    npc = near[0] if near else None
    if actions:
        return "gm", npc
    if channel == "direct":
        if not npc:
            return "nobody", None
        return ("soldier" if "side" in npc else "npc"), npc
    if channel == "vehicle" and aboard:
        npc = sorted(aboard, key=lambda c: c.get("dist", 999))[0]
        return ("soldier" if "side" in npc else "npc"), npc
    if channel == "global":
        return "gm", npc
    return "hq", None


class ChatAgent(threading.Thread):
    def __init__(self, ctx, cfg):
        super().__init__(daemon=True, name="chat")
        self.ctx, self.cfg = ctx, cfg
        self.state: WorldState = ctx["state"]
        self.memory: Memory = ctx["memory"]
        self._q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self.history: list = []

    def stop(self):
        self._stop.set()

    def push(self, who, text, channel):
        self._q.put((who, text, channel))

    def push_voice(self, kind, payload):
        """V006: radio traffic that is not an answer to a chat line (pilots, support teams, task news)."""
        self._q.put(("__voice__", kind, payload))

    def temp(self, role):
        return self.cfg.get("temperatures", {}).get(role)

    # ------------------------------------------------------------ V010 fast path (before any batching wait)
    def fast_path(self, who, text, channel) -> bool:
        """An *action* is ruled by code (same situation = same answer); a simple radio request is answered by the
        checked shortcut in about a second. True = answered. Each line is tried once; everything else continues
        exactly as in V009 (batching, HQ, Zeus, the game master)."""
        tried = self.__dict__.setdefault("_v10_tried", {})
        key = (who, text)
        now = time.time()
        if now - tried.get(key, 0) < 5:
            return False
        tried[key] = now
        if len(tried) > 200:
            for k in [k for k, t in tried.items() if now - t > 60]:
                tried.pop(k, None)
        acts = ACTION_RE.findall(text)
        desk, sc = self.ctx.get("desk"), self.ctx.get("shortcut")
        handled = False
        ctl = self.ctx.get("controller")
        if ctl is not None and not acts and channel != "direct":
            try:
                r = ctl.handle_chat(who, text, channel)        # V018: approvals, op requests, op status - code, $0
            except Exception as e:  # noqa: BLE001
                cprint("warn", f"operation controller: {e}")
                r = None
            if r:
                cprint("chat", f"[controller] {who}: {text[:60]} -> {r[:100]}")
                cm = self.ctx.get("comms_memory")
                if cm is not None:
                    cm.add(who, text)
                return True
        try:
            if len(acts) == 1 and desk is not None:
                handled = desk.handle(who, acts[0].strip())
            elif not acts and sc is not None and channel in RADIO_CHANNELS:
                handled = sc.handle(who, text)
            elif not acts and sc is not None and channel == "global":
                handled = sc.handle(who, text, channel="global")        # V011: players used global chat for requests
        except Exception as e:                    # never lose a chat line to a V010 bug: fall back to the old path
            cprint("warn", f"V010 desk/shortcut: {type(e).__name__}: {e}")
        if handled:
            cm = self.ctx.get("comms_memory")
            if cm is not None:
                cm.add(who, text)
        return handled

    # ------------------------------------------------------------ V008 batching
    def collect(self, first, window=None):
        """Wait a moment for more chat (several players / fast typers) - one reply covers them."""
        window = float(self.cfg.get("batch_window_s", 2.5) if window is None else window)
        batch, voices, end = [first], [], time.time() + window
        while time.time() < end:
            try:
                it = self._q.get(timeout=max(0.05, end - time.time()))
            except queue.Empty:
                break
            if it[0] != "__voice__":
                try:
                    if self.fast_path(*it):                    # V010: requests / actions never wait for a batch
                        continue
                except Exception as e:
                    cprint("warn", f"fast path: {type(e).__name__}: {e}")
            (voices if it[0] == "__voice__" else batch).append(it)
            if it[0] != "__voice__":
                end = min(end + 1.0, time.time() + window)        # keep collecting while people are typing
        return batch, voices

    def process_batch(self, batch):
        cm = self.ctx.get("comms_memory")
        groups = {"hq": [], "zeus": []}
        for who, text, ch in batch:
            if ACTION_RE.findall(text) or ch == "direct":
                self.handle(who, text, ch)
            elif ch == "global":
                groups["zeus"].append((who, text, ch))
            else:
                groups["hq"].append((who, text, ch))
        for role, msgs in groups.items():
            if msgs:
                self.handle_group(role, msgs)
        if cm is not None and hasattr(cm, "maybe_compress"):
            try:
                if cm.maybe_compress():
                    cprint("chat", f"comms context compressed ({cm.compressions}x)")
            except Exception as e:
                cprint("warn", f"comms compression: {e}")

    def handle_group(self, role, msgs):
        """HQ (radio) or Zeus (global, texting) answers one or several players at once."""
        cm = self.ctx.get("comms_memory")
        speakers = []
        for who, text, ch in msgs:
            if cm is not None:
                cm.add(f"{who} [{ch}]", text)
            if who not in speakers:
                speakers.append(who)
        wctx = self.context(speakers[0])
        tg = self.ctx.get("topics")
        if tg is not None:
            tg.reopen(" ".join(t for _, t, _ in msgs))
        world = json.dumps({k: wview(wctx, k, self.cfg) for k in ("place", "pos", "daytime", "enemies", "civilians", "soldiers", "vehicles", "inVehicle")}
                           | self.eyes_view(speakers[0]), default=str)
        reg = self.ctx.get("registry")
        names = re.findall(r"[A-Z][a-z]{3,}", " ".join(t for _, t, _ in msgs))
        regview = reg.view(wctx.get("pos"), names, radius=2500, limit=10) if reg is not None else ""
        if role == "hq":
            system = zpersona.hq_system(self.cfg, zpersona.mood(self.state.state, self.memory.operation)) + v8.HQ_GROUNDING
        else:
            system = v8.ZEUS_TEXT_SYS.format(persona=self.cfg["persona"])
        system += self.extra_rules(role) + NEWEST_RULE + (tg.rule() if tg is not None else "")
        if self.cfg.get("features", {}).get("fuzzy_enemy_info", True):
            regview = zfuzzy.vague(regview)
        jr = self.ctx.get("journal")
        if jr is not None and jr.recent(180, 1):
            regview += "\nCOMBAT JOURNAL (last 3 min, true):\n" + jr.render(180, 5)
        lines = "\n".join(f"{who} [{ch}]: \"{text}\"" for who, text, ch in msgs)
        cprint("chat", f"{role} <- {len(msgs)} msg(s) from {', '.join(speakers)}")
        user = (f"NEW MESSAGES:\n{lines}\nWORLD around {speakers[0]}: {world}\nWORLD REGISTRY:\n{regview}\n{self.facts()}\n"
                f"COMMS CONTEXT:\n{cm.render() if cm is not None else ''}\n"
                f"Players on the net: {', '.join(p.get('name', '') for p in self.state.players())}. Use player=\"<name>\" when a tool takes one.")
        self.ctx["replying"] = {"t": time.time(), "calls": 0 - max(0, len(speakers) - 1), "who": speakers[0]}
        res = run_llm(self.ctx, self.cfg, f"chat:{role}", f"role:{'hq' if role == 'hq' else 'gm'}", system, user, role_tools(role, self.cfg), 3,
                      self.cfg["chat_max_tokens"], rounds=3, temperature=self.temp("hq" if role == "hq" else "gm"))
        if not self.deliver_unsent("hq" if role == "hq" else "zeus", speakers[0], res):
            self.final_say("hq" if role == "hq" else "zeus", speakers[0], system, user, res)
        self.ctx["replying"] = None

    def final_say(self, role, who, system, user, res, npc=None):
        """V017: the chat model used its rounds on tools (look, sitrep, ask_director...) and never answered - the player
        saw nothing (V016 playtest, 22:26). One more short call with only the speech tool, given what it found."""
        if not isinstance(res, dict) or res.get("spoke") or res.get("error"):
            return False
        used = list(res.get("used") or [])
        if not used or "hold" in used or "forward_to_zeus" in used:
            return False
        speech = {"hq": "radio", "npc": "npc_say", "soldier": "npc_say"}.get(role, "gm_say")
        if speech == "npc_say" and not npc:
            return False
        found = "\n".join(f"- {n}: {o}" for n, o in (res.get("outs") or [])[-5:])
        u2 = (user + f"\n\nYOU ALREADY CHECKED / ASKED (tool results):\n{found}\n"
              f"Now answer {who} with ONE {speech} call, in your own voice, using these results. Nothing else.")
        model = {"soldier": "npc", "npc": "npc", "hq": "hq"}.get(role, "gm")
        r2 = run_llm(self.ctx, self.cfg, f"chat:{role}", f"role:{model}", system, u2, [speech], 1,
                     self.cfg["chat_max_tokens"], rounds=0, temperature=self.temp("npc" if role == "soldier" else model))
        ok = bool(r2.get("spoke")) or self.deliver_unsent(role, who, r2, npc)
        cprint("chat", f"[{role}] final answer round: {'delivered' if ok else 'nothing to say'}")
        return ok

    def deliver_unsent(self, role, who, res, npc=None):
        """V013: the model wrote its answer as plain text and never called a speech tool ("facing south" after a sitrep -
        the players never got it). A short, answer-like text is sent the way this role speaks."""
        text = unsent_reply(res)
        if not text:
            return False
        tools = self.ctx["tools"]
        if role == "hq":
            out = tools.run("radio", {"message": text[:380]}, "chat:hq")
        elif role in ("npc", "soldier") and npc:
            out = tools.run("npc_say", {"npc": npc["npc"], "message": text[:300], "player": who}, f"chat:{role}")
        elif role in ("zeus", "gm"):
            out = tools.run("gm_say", {"message": text[:300], "display": "global", "player": who}, f"chat:{role}")
        else:
            return False
        cprint("chat", f"[{role}] text-only reply delivered: {text[:120]} -> {str(out)[:60]}")
        return True

    def eyes_view(self, who) -> dict:
        """V012: what this player really sees / does (enemies only as he knows them)."""
        eyes = self.ctx.get("eyes")
        if eyes is None:
            return {}
        try:
            v = zeyes.player_view(eyes.get(who))
        except Exception:  # noqa: BLE001
            v = {}
        return {"situation": v} if v else {}

    def facts(self) -> str:
        orders = self.memory.open_orders()
        op = self.memory.operation
        with self.state._lock:
            trs = dict(self.state.transports)
        objs = self.state.objectives()
        lines = []
        if op:
            lines.append(f"OPERATION: {op['name']} in {op['area']} - {op['summary']}")
        if objs:
            lines.append("OBJECTIVES: " + "; ".join(f"{o['name']} ({o['state']}) at {o['pos']}" for o in objs))
        board = self.ctx.get("board")
        if board is not None:
            lines.append(board.for_prompt("comms"))
            plans = [f"[{t['id']}] {t['plan']}" for t in board.recent() if t.get("plan")]
            if plans:
                lines.append("TASK DETAILS FOR PLAYERS: " + " | ".join(plans[-4:]))
        else:
            lines.append("ACTIVE SUPPORT: " + ("; ".join(f"{v['name']} {v['pickup']}->{v['dropoff']}: {v['stage']}" for v in trs.values()) or "none"))
        if orders:
            lines.append("ORDERS BEING WORKED ON: " + "; ".join(o["text"][:80] for o in orders))
        cm = self.ctx.get("comms_memory")
        if cm is not None:
            lines.append("NOTES FROM COMMAND:\n" + cm.notes())
        ctl = self.ctx.get("controller")
        if ctl is not None:
            v18 = ctl.view("hq")
            if v18:
                lines.append(v18)
        out = "\n".join(lines)
        return zfuzzy.vague(out) if self.cfg.get("features", {}).get("fuzzy_enemy_info", True) else out

    def extra_rules(self, role) -> str:
        """V011: who the locals are on this map, and no head counts."""
        world = str((self.state.world or {}).get("worldName") or (self.state.state or {}).get("world") or "")
        out = ""
        if role in ("npc", "soldier", "gm", "chatter", "ambient", "zeus"):
            note = zculture.note(self.cfg, world)
            out += ("\n" + note) if note else ""
        if self.cfg.get("features", {}).get("fuzzy_enemy_info", True) and role in ("hq", "zeus", "gm", "npc", "soldier"):
            out += "\n" + zfuzzy.RULE
        return out

    def context(self, who):
        tools = self.ctx["tools"]
        wctx = None
        if self.cfg.get("features", {}).get("npc_any_ai", True):
            wctx = tools.bridge.query(f"[{q(who)}] call AIZ7_fnc_context")
        if not isinstance(wctx, dict) or not wctx.get("ok"):
            wctx = tools.bridge.query(f"[{q(who)}] call AIZ5_fnc_context")
        return wctx if isinstance(wctx, dict) and wctx.get("ok") else {}

    def handle(self, who, text, channel):
        tools = self.ctx["tools"]
        if self.fast_path(who, text, channel):
            return
        wctx = self.context(who)
        role, npc = route(channel, text, wctx, self.cfg["npc_hearing_m"])
        self.ctx["replying"] = {"t": time.time(), "calls": 0, "who": who} if role in ("hq", "gm") else None
        cprint("chat", f"{who} [{channel}] -> {role}{' (' + npc['name'] + ')' if npc else ''}: {text}")
        if role == "nobody":
            tools.run("gm_say", {"message": "Nobody close enough hears you.", "display": "hint", "player": who})
            return
        cm = self.ctx.get("comms_memory")
        if cm is not None:
            cm.add(who, text)
        hist = cm.recent(8) if cm is not None else "\n".join(self.history[-6:])
        # V011: the person being talked to is the default speaker for npc_say
        if npc:
            self.ctx.setdefault("current_npc", {})[who] = npc["npc"]
        enemy = role == "soldier" and npc and not npc.get("friendly")
        if enemy:
            # V011: an enemy soldier knows nothing of the players' radio / HQ facts (V010 leaked them)
            hist = ""
            if self.cfg.get("features", {}).get("surrender_talk", True) and SURRENDER_WORDS.search(text) and self.try_surrender(who, npc, wctx):
                return
        tg = self.ctx.get("topics")
        if tg is not None:
            tg.reopen(text)
        world = json.dumps({k: wview(wctx, k, self.cfg) for k in ("place", "pos", "heading", "indoors", "daytime", "enemies", "civilians", "soldiers",
                                                     "vehicles", "objects", "inVehicle")} | (self.eyes_view(who) if not enemy else {}), default=str)
        reg = self.ctx.get("registry")
        regknow = ""
        if npc and reg is not None:
            reg.mark_met(npc["npc"])
            hit = reg.lookup(npc["npc"])
            if hit and hit[0].get("_type") == "character":
                regknow = (f"\nYOUR REGISTRY ENTRY: {hit[0].get('name')} - {hit[0].get('role') or ''}; {hit[0].get('persona') or ''}; "
                           f"you know: {hit[0].get('knowledge') or 'nothing special'}"
                           + (f"; relations: {hit[0]['relations']}" if hit[0].get("relations") else "") + v8.NPC_GROUNDING)
            if hit:
                h = hit[0]
                npc = dict(npc, name=h.get("name") or npc.get("name"))
                with self.state._lock:
                    info0 = self.state.npcs.setdefault(npc["npc"], {"name": npc.get("name"), "persona": "", "knowledge": ""})
                    info0.update({k: v for k, v in (("persona", h.get("persona")), ("knowledge", h.get("knowledge"))) if v})
        if role == "soldier":
            rel = ("You are on the player's side" + (", in his squad." if npc.get("inPlayerGroup") else ".")) if npc.get("friendly") \
                else ("You are the player's ENEMY" + (" and his captive." if npc.get("captive") else "."))
            system = zpersona.SOLDIER_SYS.format(name=npc.get("name", "a soldier"), role=npc.get("role", "soldier"),
                                                 side=npc.get("side", "?"), relation=rel)
            tool_names = role_tools("soldier", self.cfg) if npc.get("friendly") else ["npc_say", "hold"]
            system += regknow
        elif role == "npc" or (role == "gm" and npc and channel == "direct"):
            info = self.state.npcs.get(npc["npc"], {}) if npc else {}
            system = ROLE_SYS["npc"].format(npc_name=f"{npc['name']} (npc key {npc['npc']})" if npc else "a civilian",
                                            npc_persona=info.get("persona", "ordinary local"),
                                            npc_knowledge=info.get("knowledge", "only everyday local life; you have seen what is around you"))
            system += v8.NPC_GROUNDING
            if role == "gm":
                system += "\n\nThe player's message contains an ACTION in *asterisks*; also act as game master:\n" + ROLE_SYS["gm"].format(persona=self.cfg["persona"])
            tool_names = sorted(set(ROLE_TOOLS["npc"]) | (set(role_tools("gm", self.cfg)) if role == "gm" else set()))
        elif role == "hq":
            system = zpersona.hq_system(self.cfg, zpersona.mood(self.state.state, self.memory.operation))
            tool_names = role_tools("hq", self.cfg)
        else:
            system = ROLE_SYS[role].format(persona=self.cfg["persona"], hq_tone=self.cfg["hq_tone"])
            tool_names = role_tools(role, self.cfg)
        system += self.extra_rules(role) + NEWEST_RULE + (tg.rule() if tg is not None else "")
        if role in ("npc", "soldier") or (role == "gm" and npc):
            system += ("\nMOVING: if you agree to go somewhere / follow / lead / get in, call puppet(npc, state=...) FIRST; only "
                       "say you are going when it answers MOVING.")
        user = (f"PLAYER {who} on {channel} chat: \"{text}\"\nWORLD around {who}: {world}\n{'' if enemy else self.facts()}\n"
                f"RECENT CHAT:\n{hist or '(none)'}\nAlways pass player=\"{who}\" where a tool takes a player"
                + (f"; the person you play is npc {npc['npc']}" + (f" (group {npc.get('group')})" if npc.get("group") else "") if npc else "") + ".")
        res = run_llm(self.ctx, self.cfg, f"chat:{role}", f"role:{ {'soldier': 'npc', 'npc': 'npc'}.get(role, role)}", system, user, tool_names, 3,
                      self.cfg["chat_max_tokens"], rounds=3 if role in ("hq", "gm") else 2,
                      temperature=self.temp("npc" if role == "soldier" else role))
        if not self.deliver_unsent(role, who, res, npc):
            self.final_say(role, who, system, user, res, npc)
        self.ctx["replying"] = None
        self.history.append(f"{who} [{channel}]: {text}")

    def try_surrender(self, who, npc, wctx) -> bool:
        """V011: a player tells an enemy to give up. CODE decides from the situation ($0, deterministic):
        the group surrenders when it is broken (<= half alive) or clearly outnumbered by players close by,
        and is in contact / at gun point. Otherwise the soldier answers in character (LLM) - no surrender."""
        b = self.ctx["tools"].bridge
        r = b.query(f"[{q(npc['npc'])}, {q(who)}] call AIZ11_fnc_surrenderCheck", timeout=5)
        if not isinstance(r, dict) or not r.get("ok"):
            return False
        ok = surrender_decision(r)
        cprint("chat", f"surrender check {npc['npc']}: {r.get('alive')}/{r.get('size')} alive, {r.get('players')} players near, "
                       f"contact {r.get('contact')} -> {'SURRENDER' if ok else 'refuses'}")
        if not ok:
            return False
        tools = self.ctx["tools"]
        tools.run("npc_say", {"npc": npc["npc"], "message": random.choice(["Okay, okay! Don't shoot!", "We give up!", "Don't shoot, we surrender!"]),
                              "player": who})
        res = b.query(f"[{q(r.get('group') or npc['npc'])}] call AIZ10_fnc_surrender", timeout=6)
        self.history.append(f"{who} [direct]: (made {npc.get('name', 'the enemy')}'s group surrender)")
        return isinstance(res, dict) and bool(res.get("ok"))

    def ambient(self):
        """V012: CODE decides what a hint may be: a danger hint only when a real enemy he hasn't seen is within 150 m (at
        most every 10 min); otherwise a mood line, or nothing near a fight. (V011: "something moves in the brush" x5, nothing there.)"""
        eyes = self.ctx.get("eyes")
        gap = float((self.cfg.get("eyes") or {}).get("danger_hint_gap_s", 600))
        for p in self.state.players()[:4]:
            name = p.get("name", "")
            sit = eyes.get(name) if eyes is not None else {}
            if not sit or sit.get("vehicle"):
                continue
            last = self.__dict__.setdefault("_danger_t", {}).get(name, 0)
            mode = zeyes.ambient_gate(sit, last, gap_s=gap)
            if mode == "none" or (mode == "mood" and random.random() < 0.5):
                continue
            if mode.startswith("danger"):
                self._danger_t[name] = time.time()
            world = json.dumps(zeyes.player_view(sit), default=str)
            run_llm(self.ctx, self.cfg, "chat:ambient", "role:ambient", ROLE_SYS["ambient"] + self.extra_rules("ambient"),
                    f"PLAYER {name}\nMODE {mode.replace(':', ' ')}\nWORLD: {world}\nUse player=\"{name}\".",
                    ROLE_TOOLS["ambient"], 1, 400, rounds=1, temperature=self.temp("ambient"))

    def chatter(self):
        """V007: rarely, someone standing next to a player says something on their own."""
        for p in self.state.players()[:4]:
            wctx = self.context(p.get("name", ""))
            if not wctx or wctx.get("inVehicle") or any((e[0] if isinstance(e, list) else 999) < 300 for e in wctx.get("enemies") or []):
                continue
            people = [c for c in (wctx.get("civilians") or []) + [x for x in wctx.get("soldiers") or [] if x.get("friendly")]
                      if c.get("dist", 99) <= 20]
            if not people:
                continue
            npc = random.choice(people)
            world = json.dumps({k: wview(wctx, k, self.cfg) for k in ("place", "daytime", "civilians", "soldiers")}, default=str)
            run_llm(self.ctx, self.cfg, "chat:chatter", "role:npc", zpersona.AMBIENT_NPC_SYS + self.extra_rules("chatter"),
                    f"PERSON: {npc.get('name')} ({npc.get('role', 'civilian')}, npc key {npc['npc']}) near PLAYER {p.get('name')}\n"
                    f"WORLD: {world}\n{self.facts()}\nUse npc=\"{npc['npc']}\", player=\"{p.get('name')}\".",
                    ROLE_TOOLS["chatter"], 1, 500, rounds=1, temperature=self.temp("npc"))
            return

    def voice(self, kind, payload):
        tools = self.ctx["tools"]
        if kind == "npc":
            tools.run("npc_say", {"npc": payload["npc"], "message": payload["text"], "player": payload.get("player", "")}, "pilot")
            return
        if kind == "line":
            tools.run("radio", {"message": payload["text"][:380], "callsign": payload.get("identity", "AirBase"),
                                **({"side": payload["side"]} if payload.get("side") else {})}, "pilot")
            return
        if kind == "task":
            t, event, detail = payload["task"], payload["event"], payload.get("detail", "")
            system = zpersona.hq_system(self.cfg, zpersona.mood(self.state.state, self.memory.operation)) + self.extra_rules("hq")
            what = {"done": "is DONE (verified in game)", "retry": "hit a problem and is being re-planned",
                    "escalated": "FAILED and could not be fixed"}.get(event, event)
            if event == "done" and t.get("kind") in ("deploy", "setup", "spawn", "place", "operation"):
                # V011: a set-up task being "done" means the situation EXISTS now - the players have done nothing yet
                # (V010: HQ said "Telos is clear, confirmed" before anyone had been there)
                what = ("is SET UP in the game and waiting for the players. Nothing has been cleared or finished by them yet - "
                        "do NOT say clear/complete; give only what they need to start (where to go)")
            user = (f"TASK UPDATE you should pass to {', '.join(t.get('players') or []) or 'the players'} on the radio NOW, in your own words "
                    f"(one radio call, honest, human): task {t['id']} '{t['goal']}' {what}. Measured: {detail or t.get('public')}.\n"
                    f"{self.facts()}\nRECENT CHAT:\n{self.ctx['comms_memory'].recent(6) if self.ctx.get('comms_memory') else ''}")
            self.ctx["replying"] = {"t": time.time(), "calls": 1, "who": "task"}      # one call allowed, even in quiet time
            run_llm(self.ctx, self.cfg, "chat:hq", "role:hq", system, user, ["radio", "hold"], 1,
                    self.cfg["chat_max_tokens"], rounds=1, temperature=self.temp("hq"))
            self.ctx["replying"] = None

    def run(self):
        next_ambient = time.time() + jitter_minutes(self.cfg["ambient_every_min"])
        next_chatter = time.time() + jitter_minutes(self.cfg.get("npc_chatter_every_min", [8, 15]))
        while not self._stop.is_set():
            try:
                item = self._q.get(timeout=1)
                if item[0] == "__voice__":
                    try:
                        self.voice(item[1], item[2])
                    except Exception as e:
                        cprint("warn", f"voice: {type(e).__name__}: {e}")
                    continue
                who, text, ch = item
                try:
                    if self.fast_path(who, text, ch):          # V010: answered by code, no batching wait
                        continue
                except Exception as e:
                    cprint("warn", f"fast path: {type(e).__name__}: {e}")
                if self.cfg.get("features", {}).get("comms_batching", True):
                    batch, voices = self.collect(item)
                    for v in voices:
                        try:
                            self.voice(v[1], v[2])
                        except Exception as e:
                            cprint("warn", f"voice: {type(e).__name__}: {e}")
                    try:
                        self.process_batch(batch)
                    except Exception as e:
                        cprint("warn", f"chat: {type(e).__name__}: {e}")
                    continue
            except queue.Empty:
                if self.cfg.get("features", {}).get("npc_initiative", True) and time.time() > next_chatter and self.state.ready():
                    next_chatter = time.time() + jitter_minutes(self.cfg.get("npc_chatter_every_min", [8, 15]))
                    try:
                        self.chatter()
                    except Exception as e:
                        cprint("warn", f"chatter: {e}")
                if self.cfg["ambient_hints"] and time.time() > next_ambient and self.state.ready() \
                        and (self.memory.operation or self.cfg["autonomous"]):
                    next_ambient = time.time() + jitter_minutes(self.cfg["ambient_every_min"])
                    try:
                        self.ambient()
                    except Exception as e:
                        cprint("warn", f"ambient: {e}")
                continue
            try:
                self.handle(who, text, ch)
            except Exception as e:
                cprint("warn", f"chat: {type(e).__name__}: {e}")


# ===================================================================== DISPATCH
CHUNKED = re.compile(r"^(AIZEUS_(?:WORLD|STATE|TERRAIN|ASSETS|TENSION))\s+(\d+)\s+(\d+)\s(.*)$")
AIZ_CHUNK = re.compile(r"^(AIZ5_(?:RES|EVT)|AIZ3_(?:ACT|SNAP|EVT))\s+(\S+)\s+(\d+)\s+(\d+)\s(.*)$")
MARK_RE = re.compile(r"^AIZ5_(BEGIN|END|DONE)\s+(\d+)")
HB_RE = re.compile(r"^AIZ5_(?:HB|READY)\s+(\d+)(?:\s+(dll|root|inbox|file|files|none))?")
BRIDGE_RE = re.compile(r"^AIZ5_BRIDGE\s+(dll|root|inbox|file|files)\s*(.*)$")
def joined_recently(world, name, window_s=90) -> bool:
    """True when the player was first seen less than window_s ago (or not seen yet at all)."""
    fs = getattr(world, "first_seen", None)
    if fs is None:
        fs = world.first_seen = {}
    now = time.time()
    for p in world.players():
        if p.get("name") and p["name"] not in fs:
            fs[p["name"]] = now
    t = fs.get(str(name))
    return t is None or now - t < window_s


REPLY_META = re.compile(r"^(i'?ll|i will|i am going|i'?m going|let me|let'?s|i need|i should|i must|we need|we should|the player|the players|"
                        r"they|he |she |checking|looking|now i|first|ok,? so|okay,? so|so the|based on|according to|the sitrep|the tool|"
                        r"i have|i've|i can see|calling|using|hmm|wait|thinking)\b", re.I)


def unsent_reply(res) -> str:
    """-> the text to deliver when a chat model answered in text without a speech tool, else ''."""
    if not isinstance(res, dict) or res.get("spoke") or not res.get("text"):
        return ""
    if any(u in ("hold", "forward_to_zeus", "answer_comms") for u in res.get("used") or []):   # V017: ask_director answers ARE delivered
        return ""
    t = re.sub(r"[*_`#>]+", "", str(res["text"])).strip().strip('"').strip()
    t = re.sub(r"^(radio|gm_say|npc_say|reply|answer|response)\s*[:\-]\s*", "", t, flags=re.I).strip().strip('"')
    if not t or len(t) > 400 or REPLY_META.match(t) or re.search(r"\b(tool|function|json|sitrep\(|registry)\b", t, re.I):
        return ""
    return t


def wview(wctx: dict, k: str, cfg: dict):
    """V011: what a chat agent sees of the world - enemies only as the player knows them, without numbers."""
    v = wctx.get(k)
    if k == "enemies" and cfg.get("features", {}).get("fuzzy_enemy_info", True):
        return zfuzzy.enemies_seen(v)
    return v


SURRENDER_WORDS = re.compile(r"\b(surrender|give up|hands up|drop (?:your|the) (?:weapon|gun|rifle)s?|put (?:your|the) (?:weapon|gun)s? down|"
                             r"lay down|get down on|stop resisting|on your knees|you're surrounded|you are surrounded)\b", re.I)


def surrender_decision(r: dict) -> bool:
    """Pure rule (tested): broken (<= 50% alive) or outnumbered (players near >= alive), AND in contact or at gun point."""
    alive, size, players = int(r.get("alive", 0)), max(1, int(r.get("size", 1))), int(r.get("players", 0))
    if alive <= 0 or r.get("surrendered"):
        return False
    pressed = bool(r.get("contact")) or float(r.get("closest", 999)) <= 25
    return pressed and (alive / size <= 0.5 or players >= alive)


_GAPS = {"t": 0.0, "more": [], "lock": threading.Lock()}


def gap_note(n, new_n, window=10.0):
    """V011: skipped batches come in bursts at start-up (V010 log: a screen full of them). The first one is shown,
    the rest of the burst becomes ONE summary line."""
    now = time.time()
    with _GAPS["lock"]:
        if now - _GAPS["t"] > window:
            _GAPS["t"], _GAPS["more"] = now, []
            first = True
        else:
            _GAPS["more"].append(n)
            first = False
            if len(_GAPS["more"]) == 1:
                tm = threading.Timer(window, _gap_summary)
                tm.daemon = True
                tm.start()
    if first:
        cprint("warn", f"the mission skipped batch {n} (never arrived while later ones did)" + (f" - resent as {new_n}" if new_n else ""))


def _gap_summary():
    with _GAPS["lock"]:
        more = list(_GAPS["more"])
        _GAPS["more"] = []
    if more:
        cprint("warn", f"... and {len(more)} more skipped batch(es) in the same burst ({', '.join(more[:6])}{'...' if len(more) > 6 else ''}) - all resent once")


GAP_RE = re.compile(r"^AIZ5_GAP\s+(\d+)")
CHANNEL_TXT = {"dll": "aizeus DLL (works while Arma has focus)", "root": "game-folder link (file patching, no DLL)",
               "inbox": "inbox file", "file": "mission files (may wait for alt-tab)", "files": "mission files (may wait for alt-tab)"}
CHAT_RE = re.compile(r"^AIZEUS_CHAT\s+(.*?)\|(.*?)(?:\|(-?\d+))?(?:\|(\d+))?(?:\|(\d+))?(?:\|(\d+))?$")
# V008: Arma's automatic radio protocol must never reach HQ ("Injured", "Contact - infantry - 100m - Left", "2 - Regroup")
CALLOUT_RE = re.compile(
    r"^\s*(\d+\s*-\s*\w[\w ]*"                                   # "2 - Regroup", "1 - Cease fire"
    r"|contact\s*[-,].*|injured\.?|i'?m hit\.?|man down\.?|reloading\.?|out of ammo\.?|ready( to fire)?\.?|covering\.?"
    r"|moving\.?|target down\.?|enemy (man|infantry|vehicle|armor|soldier).*|report (position|status)\.?|grid:? ?\d+.*"
    r"|.*\b\d+\s*m\s*-\s*(front|back|left|right|bearing \d+)\b.*|(engage|fire|cease fire|hold fire|fall back|regroup|stop|go)( .{0,20})?!?"
    r"|(roger|copy|affirmative|negative)\.?)\s*$", re.I)


def is_callout(text: str) -> bool:
    return bool(CALLOUT_RE.match(text or ""))
SCRIPT_ERR = re.compile(r"^(Error in expression|Error position|Error (?!:)|File .*line \d+)")
DIRECTIVE_PREFIX = re.compile(r"^\s*(?:@zeus|!zeus|zeus:)\s*", re.I)
CHANNELS = {"0": "global", "1": "side", "2": "command", "3": "group", "4": "vehicle", "5": "direct"}


def mission_check(info: str, bridge, chat) -> str:
    """V012: the mission tells its name. V011 played the RHS mission while config pointed at the no-RHS one - harmless
    with the DLL, but the file fallback would have written to the wrong folder. Switch to the running mission's folder."""
    name = info.split()[0] if info else ""
    cfg = chat.cfg if chat is not None else {}
    cur = Path(str(cfg.get("mission_dir") or ""))
    if not name or cur.name.lower().startswith(name.lower() + "."):
        cprint("system", f"mission running: {name} (matches config)")
        return "ok"
    alt = cur.parent / f"{name}.{cur.name.split('.')[-1] if '.' in cur.name else 'Altis'}"
    if alt.exists():
        if hasattr(bridge, "dir"):
            bridge.dir = alt / "aizeus5"
        cfg["mission_dir"] = str(alt)
        cprint("warn", f"mission running is {name} but config.json pointed at {cur.name} - using {alt.name} for this session "
                       f"(change \"mission_dir\" in config.json to make it permanent)")
        return "switched"
    cprint("warn", f"mission running is {name}, config.json points at {cur.name} (no folder {alt.name} next to it)")
    return "mismatch"


def dispatch(line, world: WorldState, bridge: Bridge, asm: Assembler, director, chat, last_chat: dict):
    m = CHUNKED.match(line)
    if m:
        data = asm.feed(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4))
        if data is not None:
            world.ingest(m.group(1), data)
        return
    m = AIZ_CHUNK.match(line)
    if m:
        tag, key = m.group(1), m.group(2)
        data = asm.feed((tag, key), int(m.group(3)), int(m.group(4)), m.group(5))
        if data is None:
            return
        if tag == "AIZ5_RES":
            bridge.on_reply(key, data)
        elif tag == "AIZ3_ACT":
            bridge.on_action(key, data)
        elif tag == "AIZ3_SNAP":
            with world._lock:
                world.skill_snap = data
        elif tag == "AIZ3_EVT" and data.get("type") == "objective_state":
            d = data.get("data", {})
            txt = f"objective {d.get('name')}: {d.get('from') or 'new'} -> {d.get('to')}"
            ctl18 = chat.ctx.get("controller") if chat is not None else None
            if ctl18 is not None:
                ctl18.on_event("objective_state", d)
            cprint("game", txt)
            world.push_event({"text": txt})
            if d.get("to") in ("captured", "lost") and director is not None and (director.memory.operation or director.memory.open_orders()):
                director.push_internal(f"EVENT: {txt} - react (next step of the operation / new objective / finale)")
        elif tag == "AIZ5_EVT":
            d = data.get("data", {})
            ctl18 = chat.ctx.get("controller") if chat is not None else None
            if ctl18 is not None:
                ctl18.on_event(data.get("type"), d)
            voices = chat is not None and hasattr(chat, "push_voice") and chat.cfg.get("features", {}).get("pilot_voice", True)
            if data.get("type") == "transport":
                stage = d.get("stage")
                with world._lock:
                    tr = world.transports.get(d.get("task"))
                    if tr and stage in ("touchdown", "hovering", "waiting"):   # V012: landing state only; V018: waiting = a note
                        tr["note"] = d.get("note", "")
                    elif tr:
                        tr["stage"], tr["note"] = stage, d.get("note", "")
                        tr["reached"] = (tr.get("reached") or []) + [stage]
                        if not hasattr(world, "transport_log"):
                            world.transport_log = {}
                        world.transport_log[d.get("task")] = tr
                        if stage in ("returned",):
                            world.transports.pop(d.get("task"), None)
                txt = f"transport {d.get('task')}: {stage} {d.get('note', '')}".strip()
                cprint("game", txt)
                world.push_event({"text": txt})
                if voices and tr and tr.get("air", True):
                    line = zpersona.pilot_line(stage, tr.get("callsign", "Hawk 2-1"), tr.get("eta"), d.get("note", ""))
                    if stage == "hovering" or (stage in ("at_pickup", "at_dropoff") and "NOT on the ground" in str(d.get("note", ""))):
                        # V012: never "skids on the ground" while it hovers
                        line = random.choice([f"{tr.get('callsign', 'Hawk 2-1')}: LZ is tight, coming around - setting down in a moment.",
                                              f"{tr.get('callsign', 'Hawk 2-1')}: on short final, give me a second to put her down."])
                    elif stage == "touchdown":
                        line = f"{tr.get('callsign', 'Hawk 2-1')}: skids on the ground now. Load up."
                    elif stage == "waiting":
                        line = None if tr.get("_waited") else f"{tr.get('callsign', 'Hawk 2-1')}: still on the LZ, {d.get('note', '')} - we'll wait."
                        tr["_waited"] = True
                    if line and stage == "at_pickup" and tr.get("pickup_far"):
                        line += " LZ is " + "; ".join(tr["pickup_far"])[:120] + "."
                    if line:
                        chat.push_voice("line", {"text": line, "identity": "AirBase"})
                tasked = chat is not None and chat.ctx.get("board") is not None and chat.ctx.get("officers") is not None
                if stage in ("failed",) and director is not None and not tasked:
                    director.push_internal(f"EVENT: {txt} - inform the players and fix it")
            elif data.get("type") == "killed" and d.get("player") and not d.get("by") and joined_recently(world, d.get("name")):
                # V014: the respawn when a player JOINS is not a death (V013: Zeus argued "the journal says u died" for 3 minutes)
                cprint("hb", f"{d.get('name')} joined (spawn on join, not a death)")
            elif data.get("type") == "killed":
                reg = chat.ctx.get("registry") if chat is not None else None
                if reg is not None and d.get("key"):
                    reg.set_state(d["key"], "dead" if d.get("kind") == "man" else "destroyed", pos=d.get("pos"), source="game")
                who_txt = f"{d.get('name')}{' (player)' if d.get('player') else ''}"
                txt = f"{'killed' if d.get('kind') == 'man' else 'destroyed'}: {who_txt}" + (f" by {d.get('by')}" if d.get("by") else "")
                if d.get("text"):                                   # V012: the journal line (weapon, range, headshot, aware)
                    txt = str(d["text"])
                    jr = chat.ctx.get("journal") if chat is not None else None
                    if jr is not None:
                        jr.add(txt, "kill" if d.get("kind") == "man" else "destroyed", d.get("by") or "")
                if reg is not None:
                    reg.event("killed", txt, d.get("key", ""), "game", important=bool(d.get("player") or (d.get("civilian") and d.get("byPlayer"))))
                world.push_event({"text": txt})
                cprint("game", txt)
                if d.get("player") and d.get("name"):                    # V011: watched for the respawn
                    with world._lock:
                        world.dead_players = dict(getattr(world, "dead_players", {}), **{str(d["name"]): time.time()})
                if director is not None and (d.get("player") or (d.get("civilian") and d.get("byPlayer"))):
                    director.push_internal(f"EVENT: {txt}" + (" - a player killed a civilian: consequences?" if d.get("civilian") else
                                                              " - a player died: react (HQ/Zeus line, medevac, or let it be)"))
            elif data.get("type") in ("mortar_warning", "wave_warning"):         # V010 skills: big moves are announced first
                cs = (chat.cfg.get("hq_persona") or {}).get("callsign", "HQ") if chat is not None else "HQ"
                if data["type"] == "mortar_warning":
                    line = f"All units, {cs}. Incoming mortar fire near you - spotting round. Move!"
                else:
                    line = (f"All units, {cs}. Enemy wave {d.get('wave')} forming to your "
                            f"{compass(d.get('bearing', 0)).replace('N', 'north').replace('S', 'south').replace('E', 'east').replace('W', 'west')}"
                            f" - thirty seconds.")
                if chat is not None and hasattr(chat, "push_voice"):
                    chat.push_voice("line", {"text": line, "identity": "HQ"})
                world.push_event({"text": line})
            elif data.get("type") in ("defend_result", "group_surrendered", "interrogated"):
                if data["type"] == "interrogated" and chat is not None:
                    chat.ctx["intel_known"] = time.time()          # V011: suspected enemy areas may now be drawn
                txt = {"defend_result": f"defend task {d.get('task')}: {'HELD' if d.get('held') else 'LOST'}",
                       "group_surrendered": f"group {d.get('group')} surrendered ({d.get('units')} captives)",
                       "interrogated": f"{d.get('by')} interrogated {d.get('unit')}: {str(d.get('text'))[:100]}"}[data["type"]]
                cprint("game", txt)
                world.push_event({"text": txt})
                reg = chat.ctx.get("registry") if chat is not None else None
                if reg is not None:
                    reg.event(data["type"], txt, str(d.get("group") or d.get("unit") or ""), "game", important=True)
                if director is not None and data["type"] == "defend_result":
                    director.push_internal(f"EVENT: {txt} - debrief line / next step, or hold")
            elif data.get("type") == "action_result":                       # V010: a ruled *action* finished in the game
                desk = chat.ctx.get("desk") if chat is not None else None
                line = desk.on_result(d) if desk is not None else None
                if line:
                    world.push_event({"text": f"{d.get('player')}: {d.get('kind')} -> {line}"})
            elif data.get("type") in ("hostage_freed", "intel_found", "action_done", "hostage_rescued", "hostage_died"):  # V009/V010
                if data.get("type") == "intel_found" and chat is not None:
                    chat.ctx["intel_known"] = time.time()          # V011
                reg = chat.ctx.get("registry") if chat is not None else None
                ty = data.get("type")
                if ty == "hostage_freed":
                    txt = f"hostage {d.get('name')} freed by {d.get('by')} - follows him and boards his vehicle automatically"
                    if reg is not None and d.get("key"):
                        reg.set_state(d["key"], "freed", pos=d.get("pos"), source="game")
                elif ty == "hostage_rescued":
                    txt = f"hostage {d.get('name')} RESCUED (brought to safety) - task succeeded"
                    if reg is not None and d.get("key"):
                        reg.set_state(d["key"], "rescued", pos=d.get("pos"), source="game")
                elif ty == "hostage_died":
                    txt = f"hostage {d.get('name')} DIED - rescue task failed"
                    if reg is not None and d.get("key"):
                        reg.set_state(d["key"], "dead", source="game")
                elif ty == "intel_found":
                    txt = f"intel '{d.get('title')}' taken by {d.get('by')}: {str(d.get('text'))[:120]}" + (" (map marker added)" if d.get("revealPos") else "")
                    if reg is not None and d.get("key"):
                        reg.set_state(d["key"], "taken", source="game")
                else:
                    txt = f"{d.get('by')} did '{d.get('title')}' ({d.get('kind')}) on {d.get('key')}"
                if reg is not None:
                    reg.event(ty, txt, d.get("key", ""), "game", important=True)
                world.push_event({"text": txt})
                cprint("game", txt)
                cm = chat.ctx.get("comms_memory") if chat is not None else None
                if cm is not None:
                    cm.note(txt)
                if director is not None:
                    director.push_internal(f"EVENT: {txt} - react briefly (HQ line / next step of the operation), or hold")
            elif data.get("type") in ("player_hit", "shots", "puppet", "play", "set_built"):          # V012 eyes / hands
                jr = chat.ctx.get("journal") if chat is not None else None
                ty = data.get("type")
                if ty in ("player_hit", "shots") and jr is not None:
                    jr.add(d.get("text") or "", ty, d.get("player") or "")
                if ty == "player_hit":
                    cprint("game", d.get("text") or "player hit")
                elif ty == "puppet" and d.get("stage") != "started":
                    txt = f"{d.get('name')} ({d.get('npc')}): {d.get('state')} -> {d.get('stage')}" + (f" ({d.get('note')})" if d.get("note") else "")
                    cprint("game", txt)
                    pup = chat.ctx.setdefault("puppets", {}) if chat is not None else {}
                    if d.get("npc") in pup and d.get("stage") in ("arrived", "boarded", "caught_up"):
                        pup[d["npc"]]["moving"] = True
                    if d.get("stage") in ("arrived", "waiting", "stuck"):
                        world.push_event({"text": txt})
                elif ty == "play":
                    txt = f"enemy group {d.get('group')}: {d.get('play')} -> {d.get('stage')}" + (f" ({d.get('note')})" if d.get("note") else "")
                    cprint("hb", txt)
                    if d.get("stage") in ("sprung", "fall_back", "cleared", "gave_up"):
                        world.push_event({"text": txt})
                        if jr is not None:
                            jr.add(txt, "play")
            elif data.get("type") == "unit_fixed":                                 # V015 the post-spawn check fixed a unit
                txt = f"{d.get('group')} {d.get('class')}: {d.get('notes')}"
                cprint("game", f"unit check: {txt}")
                gr = chat.ctx.get("ground") if chat is not None else None
                if gr is not None:
                    gr.fixed(txt)
            elif data.get("type") == "life":                                       # V013 town life spawned / removed
                if d.get("stage") == "spawned":
                    cprint("game", f"town life: {d.get('town', '')[2:]} is alive now ({d.get('people')} people, {d.get('level')}, {d.get('mood')})")
                else:
                    cprint("hb", f"town life: {d.get('town', '')[2:]} {d.get('stage')}")
            elif data.get("type") == "support":
                stage = d.get("stage")
                with world._lock:
                    sp = world.supports.get(d.get("task"))
                    if sp:
                        sp["stage"], sp["note"] = stage, d.get("note", "")
                        sp["reached"] = (sp.get("reached") or []) + [stage]
                txt = f"support {d.get('task')}: {stage} {d.get('note', '')}".strip()
                cprint("game", txt)
                world.push_event({"text": txt})
                if voices and sp and sp.get("nearby"):
                    if stage == "arrived" and sp.get("vehicle"):
                        chat.push_voice("npc", {"npc": sp["vehicle"], "player": sp.get("to", ""),
                                                "text": random.choice(["Hold still, I've got you.", "Let me take a look.", "On it. Stay down."])
                                                if "heal" in sp.get("kind", "") else random.choice(["Give me a minute with this.", "Right, let's see."])})
                elif voices and sp and stage in ("enroute", "stuck", "arrived", "done", "failed"):
                    line = zpersona.support_line(stage, sp.get("name", "Support team").split(" (")[0].capitalize(), sp.get("eta"), d.get("note", ""))
                    if line:
                        chat.push_voice("line", {"text": line, "identity": "Base"})
        return
    m = MARK_RE.match(line)
    if m:
        bridge.on_marker(m.group(1), int(m.group(2)))
        return
    if line.startswith("AIZ12_MISSION "):                 # V012: which mission is really running
        mission_check(line[14:].strip(), bridge, chat)
        parts_ = line[14:].strip().split()
        if getattr(chat, "ctx", None) is not None and len(parts_) >= 2:            # V014: the map decides the site cache and the scene style
            chat.ctx["world_name"] = parts_[-1]
            db = chat.ctx.get("sites")
            if db is not None and db.world.lower() != parts_[-1].lower():
                db.load(parts_[-1])
        return
    if line.startswith("AIZ5_DIAG "):
        cprint("system", "mission: " + line[10:][:200])
        return
    if line.startswith("AIZ_EXTLOG "):
        cprint("warn", "Arma about the extension: " + line[11:][:200])
        return
    m = BRIDGE_RE.match(line)
    if m:
        bridge.set_mode(m.group(1))
        cprint("system" if m.group(1) in ("dll", "root") else "warn", f"bridge: orders now arrive via the {CHANNEL_TXT.get(m.group(1), m.group(1))}"
               + (f" - {m.group(2)}" if m.group(2) else "")
               + ("" if m.group(1) in ("dll", "root") else " | fast channel not working: untick @AIZeus, BattlEye OFF, start the agent before Arma"))
        return
    m = GAP_RE.match(line)
    if m:
        new_n = bridge.resend(int(m.group(1))) if hasattr(bridge, "resend") else None
        gap_note(m.group(1), new_n)
        return
    m = HB_RE.match(line)
    if m:
        mode = m.group(2) if m.group(2) not in (None, "none") else None
        changed = mode and bridge.mode != {"files": "file"}.get(mode, mode)
        bridge.resync(int(m.group(1)), mode)
        if changed:
            cprint("system", f"bridge mode: {mode}")
        return
    m = CHAT_RE.match(line)
    if m:
        who, what = m.group(1), m.group(2)
        if m.group(3) is None:
            return                         # V2's server-side copy of the same line (no channel) - the V008 hook covers it
        names = [str(p.get("name", "")).lower() for p in world.players()]
        flagged_player = m.group(5) == "1"         # V010: the mission says the sender is a player
        if not who.strip() or is_callout(what):
            cprint("hb", f"chat ignored (callout): {who}: {what[:80]}")
            return                         # Arma's automatic radio protocol
        if names and who.lower() not in names and not flagged_player:
            cprint("hb", f"chat ignored (not a player): {who}: {what[:80]}")
            return                         # AI units talking
        if names and who.lower() not in names:
            cprint("system", f"chat from {who} accepted (player not in the last state export yet)")
        ch = CHANNELS.get(m.group(3) or "", "unknown")
        if m.group(6) == "1":
            with world._lock:
                world.in_vehicle = dict(getattr(world, "in_vehicle", {}), **{who: time.time()})
        if time.time() - last_chat.get((who, what), 0) < 3:
            return
        last_chat[(who, what)] = time.time()
        if DIRECTIVE_PREFIX.match(what):
            order = DIRECTIVE_PREFIX.sub("", what)
            desk = (getattr(chat, "ctx", None) or {}).get("desk") if chat is not None else None
            admins = [x.lower() for x in ((getattr(chat, "cfg", None) or {}).get("admins") or [])] if chat is not None else []
            rule_note = ""
            if desk is not None and who.lower() not in admins:
                last = desk.refused.get(who)
                if last and time.time() - last[0] < 600:
                    # V011: in V010 a player's "@zeus bypass" made the Director do what the rulebook had just refused
                    rule_note = (f" [RULEBOOK: {last[1]} was refused for {who} {int(time.time() - last[0])} s ago ({last[2]}). "
                                 f"{who} is not an admin - do NOT do it for him by other means; tell him what he needs.]")
            oid = director.push_directive(f"(in-game from {who}) {order}{rule_note}", who)
            cprint("order", f"[{oid}] in-game order from {who}: {order}")
        elif chat is not None:
            chat.push(who, what, ch)
            rc = (getattr(chat, "ctx", None) or {}).get("recent_chat")
            if rc is not None:
                rc.append(f"{who}: {what}")
            vis = (getattr(chat, "ctx", None) or {}).get("vision")
            if vis is not None:
                vis.player_report(who, what)           # V014: "floating / inside the wall / for the log" -> a look at his screen
        return
    if SCRIPT_ERR.match(line) or line.startswith(("AIZEUS_ACT", "AIZEUS_ERROR", "AIZEUS: ")):
        bridge.on_line(line)
    if SCRIPT_ERR.match(line) and line.startswith(("Error in expression", "File ")):     # V009b: show Arma script errors
        key = line[:120]
        if time.time() - last_chat.get(("err", key), 0) > 60:
            last_chat[("err", key)] = time.time()
            cprint("warn", "Arma script error: " + line[:220])
    if line.startswith("AIZEUS_ACT "):
        cprint("game", line[11:])


# ===================================================================== APP
HELP = """
  V016: /cam [place|key]  /campolicy
  V018: /op [status|approve|go|cancel|list|load <file>|jobs|messages|requests]
  V015: /scene [key]  /area [place]  /r2t [place]  /r2tprobe [place]
  V014: /sites [purpose]  /comps <words>  /record  /look [question]  /factions  /pacing  /actions
  plain text -> ORDER for the Director (kept until done; "15 minutes" becomes the operation clock)
  in game: '@zeus <order>' -> order.  direct chat -> nearby civilian.  side/group -> HQ.  global -> Zeus.
  *action* in any chat -> ruled by code from actions.json when it's physical (place, repair, flip, defuse...),
                          else Zeus adjudicates it.
  radio requests (a car, a crate, ammo, a medic, a ride...) -> the checked shortcut (per-player limits).
  /status /orders /op /tasks /plan /features /skills /wishlist /ambience /auto /trace /quit
  V012: /eyes (live sitreps) /journal (how the fight went) /plays (commander) /twists [off|low|normal|high]
  V013: /life [town level mood] (town life) /quick (quick requests during an operation)
"""


def build(cfg, client):
    world = WorldState()
    bridge = Bridge(cfg["mission_dir"], cfg["query_timeout"])
    world.query = lambda e: bridge.query(e, timeout=6)
    memory = Memory12(MEMORY_PATH, cfg["order_ttl_min"])        # V012: every game starts with clean notes
    trace = ZeusTrace(Path(cfg["trace_path"]))
    library = open_library(Path(cfg["db_path"]), Path(cfg["skills_dir"]))
    seed_library(library)

    def coder_json(system, payload, max_tokens):
        t0 = time.time()
        out, usage = client.json_call("role:coder", system, payload, max_tokens,
                                      temperature=cfg.get("temperatures", {}).get("skillsmith"))
        trace.record("skillsmith", "create_skill", [], time.time() - t0, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                     usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
        return out

    ctx = {"state": world, "bridge": bridge, "client": client, "memory": memory, "trace": trace, "library": library,
           "run_llm": run_llm, "consult_answers": {}, "anchors": {}}
    world.anchors = ctx["anchors"]                          # V009: building keys / road ids resolve as locations
    wire_v009(ctx, cfg)
    ctx["smith"] = SkillSmith(library, coder_json, cfg, log=cprint, trace=lambda r: trace.event(**r))
    wire_v006(ctx, cfg)
    ctx["tools"] = Tools(ctx, cfg)
    director = DirectorAgent(ctx, cfg)
    ctx["director"] = director
    ctx["refresh_catalog"] = director.refresh_catalog
    chat = ChatAgent(ctx, cfg)
    ctx["chat"] = chat
    wire_v010(ctx, cfg)
    wire_v012(ctx, cfg)
    wire_v013(ctx, cfg)
    wire_v014(ctx, cfg)
    wire_v015(ctx, cfg)
    wire_v016(ctx, cfg)
    wire_v018(ctx, cfg)
    if cfg["features"].get("mission_designer", True):
        ctx["phases"] = PhaseRunner14(ctx["tools"], world, memory, cprint, on_phase=lambda ph, res: _on_phase(ctx, ph, res),
                                      deck=ctx.get("twists"), life=ctx.get("life"), record=ctx.get("oprecord"))
        ctx["phases"].decorate = cfg["features"].get("auto_decorate", True) and cfg["features"].get("ambience", True)
        ctx["phases"].voice = lambda line: chat.push_voice("line", {"text": line, "identity": "HQ"})
    if cfg["features"].get("ambience", True):
        # V011 decoration v3: preset compositions (keep / remove / add) + code-only dressing of every created site
        ctx["ambience"] = DecorationOfficer13(ctx, cfg, cprint)      # V012: + people and poses; V013: + scattered props
    return ctx


def console_v014(ctx, cmd, text):
    """V014 console commands: /sites [purpose], /comps <words>, /record, /look [question], /factions, /pacing, /actions."""
    arg = text.split(None, 1)[1].strip() if len(text.split(None, 1)) > 1 else ""
    try:
        if cmd == "sites":
            db = ctx.get("sites")
            if db is None:
                return "sites off"
            rows = list(db.data.get("sites") or [])
            if not arg:
                return f"sites: {len(rows)} measured places on {db.world}, {len(db.data.get('areas') or [])} areas scanned"
            from zeus14.sites import PURPOSES, purpose_of
            kinds = PURPOSES.get(purpose_of(arg), PURPOSES["any"])[0]
            return "\n".join(db.describe(h) for h in [r for r in rows if r["kind"] in kinds][:8]) or "no sites for that yet"
        if cmd == "comps":
            lib = ctx.get("comps")
            hits = lib.search(arg or "checkpoint", n=8, world=str(ctx.get("world_name") or "altis")) if lib else []
            return "\n".join(lib.line(c) for c in hits) or "no compositions"
        if cmd == "record":
            rec = ctx.get("oprecord")
            return (rec.view("director") or "no operation running") if rec else "record off"
        if cmd == "look":
            vis = ctx.get("vision")
            if vis is None:
                return "vision off"
            try:
                return vis.look(arg or "Describe what you see; anything floating, clipping or broken?", purpose="operator")
            except TypeError:
                return vis.look(arg or "Describe what you see; anything floating, clipping or broken?")
        if cmd == "factions":
            fx = ctx.get("factions")
            return json.dumps(fx.available(), indent=1)[:3000] if fx else "factions off"
        if cmd == "pacing":
            pc = ctx.get("pacing")
            return pc.line() if pc else "pacing off"
        if cmd == "actions":
            al = ctx.get("actions")
            return (json.dumps(al.stats()) + "\n" + (al.brief() or "no failed actions")) if al else "actions off"
    except Exception as e:  # noqa: BLE001
        return f"/{cmd} failed: {e}"
    return ""


def wire_v015(ctx, cfg):
    """V015: ground awareness (scene contents, standing spots, area map), the AI camera / gated screenshots."""
    ztools15.LOG[0] = cprint
    ctx["ground"] = Ground(cprint)
    from collections import deque  # noqa: PLC0415
    ctx.setdefault("recent_chat", deque(maxlen=30))
    if ctx.get("vision") is not None:
        ctx["vision"] = Vision15(ctx, cfg, cprint, shots_dir=ROOT / "shots")
    return ctx


def wire_v018(ctx, cfg, db_path=None):
    """V018: the durable operation store, outbox, claim guard, camera inspector and the operation controller."""
    ztools18.LOG[0] = cprint
    store = OpStore(db_path or (ROOT / cfg.get("operations", {}).get("db", "ops_v018.db")))
    ctx["opstore"] = store
    ctx["outbox"] = Outbox(ctx, store, cprint)
    ctx["claimguard"] = ClaimGuard(ctx)
    ctx["inspector"] = Inspector(ctx, store, cprint)
    ctx["controller"] = OperationController(ctx, cfg, store, ctx["outbox"], cprint)
    try:
        if store.note_count("playbook") == 0:
            for pb in json.loads((ROOT / "zeus18" / "playbooks.json").read_text(encoding="utf-8")):
                store.add_note("playbook", pb["title"], pb["body"])
    except Exception as e:  # noqa: BLE001
        cprint("warn", f"playbooks: {e}")
    director = ctx.get("director")
    if director is not None and not getattr(director, "_v18", False):
        director._v18 = True
        base_obs = director.obs

        def obs18(new_order=None, internal=None):
            v = ctx["controller"].view("director")
            o = base_obs(new_order, internal)
            return (v + "\n" + o) if v else o
        director.obs = obs18
    deck = ctx.get("twists")
    if deck is not None and hasattr(deck, "_factor") and not getattr(deck, "_v18", False):
        deck._v18 = True
        base_factor = deck._factor

        def factor18():
            ok, _why = ctx["controller"].beats_allowed()
            return base_factor() if ok else 0.0
        deck._factor = factor18
    cur = store.current_op()
    if cur:
        cprint("op", f"V018: resuming operation {cur['id']} '{cur['name']}' in state {cur['state']} (from {store.path})")
    return ctx


def wire_v016(ctx, cfg):
    """V016: the AI camera by cropping a small framed picture out of a screenshot, with build / play rules."""
    ztools16.LOG[0] = cprint
    if ctx.get("vision") is not None and str(((cfg.get("vision") or {}).get("cam") or {}).get("mode", "auto")).lower() != "off":
        ctx["vision"] = Vision16(ctx, cfg, cprint, shots_dir=ROOT / "shots")
    return ctx


def console_v018(ctx, text):
    """V018 /op: status | approve | go | cancel | list | load <file> | jobs | messages | requests"""
    ctl, store = ctx.get("controller"), ctx.get("opstore")
    if ctl is None:
        return "operation controller off"
    parts = text.split()
    sub = parts[1].lower() if len(parts) > 1 else "status"
    cur = store.current_op()
    if sub == "status":
        return ctl.view("director") or "no operation"
    if sub in ("approve", "yes") and cur:
        return ctl.approve(cur["id"], "operator")
    if sub in ("go", "launch") and cur:
        return ctl.launch(cur["id"], "operator") if cur["state"] == "READY" else ctl.approve(cur["id"], "operator")
    if sub == "cancel" and cur:
        return ctl.cancel(cur["id"], "operator", "cancelled from the console")
    if sub == "list":
        from zeus18.premise import list_files  # noqa: PLC0415
        files = [p.stem for p in list_files(ROOT / ctl.c["files_dir"])]
        return "operation files: " + (", ".join(files) or "none") + f" | recent: " + "; ".join(f"{o['id']} {o['name']} {o['state']}" for o in store.ops(5))
    if sub == "load" and len(parts) > 2:
        from zeus18.premise import load_file  # noqa: PLC0415
        prem, approved, probs = load_file(ROOT / ctl.c["files_dir"] / (parts[2] if parts[2].endswith(".json") else parts[2] + ".json"))
        if probs:
            return "; ".join(probs)
        rid, ack = ctl.request(f"operation file {parts[2]}", "operator", "console", "file", premise=prem, approved=approved)
        return f"{rid}: {ack}"
    if sub == "jobs" and cur:
        return "\n".join(f"{j['element_id']} {j['tool']} {j['status']} try {j['attempt']} {j['result_keys']} {j['receipt'][:60]}" for j in store.jobs(cur["id"])) or "no jobs"
    if sub in ("messages", "msgs"):
        return "\n".join(f"{m['id']} [{m['state']}] {m['voice']}->{m['audience']}: {m['text'][:80]}" for m in store.messages()[-12:]) or "none"
    if sub == "requests":
        return "\n".join(f"{r['id']} {r['status']} {r['who']} via {r['source']}: {r['text'][:60]}" for r in store.open_requests()) or "no open requests"
    return "usage: /op [status|approve|go|cancel|list|load <file>|jobs|messages|requests]"


def console_v016(ctx, cmd, text):
    """V016 console: /cam [place or key] (one test picture), /campolicy"""
    arg = text.split(None, 1)[1].strip() if len(text.split(None, 1)) > 1 else ""
    v = ctx.get("vision")
    if v is None or not hasattr(v, "cam_shot"):
        return "AI camera off (config vision.cam.mode / vision.enabled)"
    if cmd == "campolicy":
        return v.policy.line()
    import threading  # noqa: PLC0415

    def _later():
        time.sleep(6)
        try:
            out = ctx["tools"].run("look", {"question": "Describe what you see in two sentences.", "at": arg or "HQ"}, "operator")
        except Exception as e:  # noqa: BLE001
            out = f"failed: {e}"
        cprint("system", f"/cam result: {out}")
        if getattr(v, "last_cam", ""):
            cprint("warn", f"/cam details: {v.last_cam}")
        cprint("system", f"/cam: pictures in {v.shots} (cam_N.jpg = the crop, cam_fail_N.jpg = the whole screen when the box was not found)")
    threading.Thread(target=_later, daemon=True).start()
    return "/cam: switch to Arma NOW - in 6 s a small framed picture shows bottom-right for about a second"


def console_v015(ctx, cmd, text):
    """V015 console: /scene <key>, /area [place], /r2t [place]"""
    arg = text.split(None, 1)[1].strip() if len(text.split(None, 1)) > 1 else ""
    tools = ctx.get("tools")
    try:
        if cmd == "scene":
            return tools.run("scene_detail", {"scene": arg or "C1"}, "operator") if arg else (ctx["ground"].brief() or "no scenes yet")
        if cmd == "area":
            return tools.run("area_map", {"near": arg or "HQ"}, "operator")
        if cmd == "r2tprobe":
            import threading  # noqa: PLC0415
            pos = list(tools._loc(arg or "HQ")[:2])
            shots = ROOT / "shots"
            shots.mkdir(exist_ok=True)
            f = str((shots / "probe").resolve())

            def _probe():
                time.sleep(8)
                r = tools._q(f"[{[round(pos[0]), round(pos[1])]}, {json.dumps(f)}] call AIZ15_fnc_r2tProbe", spawn=True, timeout=40)
                if not isinstance(r, dict):
                    cprint("warn", f"/r2tprobe: {r}")
                    return
                for row in r.get("results") or []:
                    cprint("system", f"/r2tprobe {row[0]}: {row[1]}")
                cprint("system", f"/r2tprobe: PiP {r.get('pip')}, Arma in front {r.get('focus')}, {r.get('fps')} fps, {r.get('ext')}")
                for line in str(r.get("log") or "").splitlines()[-24:]:
                    cprint("system", f"  dll: {line}")
                cprint("system", f"/r2tprobe: pictures in {shots} (probe_A..D.bmp)")
            threading.Thread(target=_probe, daemon=True).start()
            return ("/r2tprobe: switch to Arma NOW and keep it in front ~20 s. A thumbnail of the AI camera shows in the bottom-right "
                    "corner (HQ from above, then a different view) - tell me what it shows. Results print here.")
        if cmd == "r2t":
            v = ctx.get("vision")
            if v is None:
                return "vision off"
            import threading  # noqa: PLC0415
            pos = list(tools._loc(arg or "HQ")[:2])

            def _later():
                time.sleep(8)
                v.r2t_mode = "auto"           # a console test turns it on for this one try, even when config says off
                v.r2t_ok = None
                v.last_r2t = ""
                out = v.look("Describe what you see in two sentences.", None, pos)
                cprint("system", f"/r2t result: {out}")
                if v.last_r2t:
                    cprint("warn", f"/r2t details: {v.last_r2t}")
            threading.Thread(target=_later, daemon=True).start()
            return "/r2t: switch to Arma NOW (it slows down in the background) - the AI camera shot is taken in 8 s"
    except Exception as e:  # noqa: BLE001
        return f"/{cmd} failed: {e}"
    return ""


def wire_v014(ctx, cfg):
    """V014: composition library + placement, site database, operation record (+ promise check on it), NPC claims made
    real, action lifecycle, screenshot inspection, pacing, op history, factions, paced twists."""
    f = cfg["features"]
    ztools14.LOG[0] = cprint
    ztools14.PROMPTS.update({"designer": DESIGNER_SYS, "designer_buildings": v9.DESIGNER_V9, "designer_v12": DESIGNER_V12 + DESIGNER_V13})
    comp_cfg = cfg.get("compositions") or {}
    ctx["comps"] = CompositionLibrary(extra_dirs=[d for d in comp_cfg.get("dirs") or [] if d], log=cprint)
    cprint("system", f"compositions: {len(ctx['comps'])} hand-made scenes in the library")
    if f.get("sites", True):
        ctx["sites"] = SiteDB(ctx, cfg, ROOT / "sites", cprint)
        ctx["sites"].load(str(ctx.get("world_name") or cfg.get("world") or "Altis"))
    ctx["oprecord"] = OpRecord(ROOT / "op_record.json", cprint)
    if f.get("promise_guard", True):
        ctx["promises"] = PromiseGuard14(ctx, cfg)
    if f.get("claims", True):
        ctx["claims"] = ClaimMaker(ctx, cfg, cprint)
    if f.get("action_lifecycle", True):
        ctx["actions"] = ActionLog(ctx, cfg, cprint)
    ctx["pacing"] = Pacing(ctx, cfg)
    ctx["ops_history"] = OpsHistory(ROOT / "ops_history.json")
    ctx["factions"] = Factions(ctx, cprint)
    if f.get("vision", True) and (cfg.get("vision") or {}).get("enabled", True):
        ctx["vision"] = Vision(ctx, cfg, cprint)
    if ctx.get("twists") is not None:
        ctx["twists"] = TwistDeck14(ctx, cfg, cprint)
    return ctx


def wire_v013(ctx, cfg):
    """V013: truth gate fixes + promise check, cover-first commander, travel twists, town life, quick requests in ops."""
    f = cfg["features"]
    ztools13.LOG[0] = cprint
    if ctx.get("truth") is not None:
        ctx["truth"] = TruthGate13(ctx, cfg)
    if f.get("promise_guard", True):
        ctx["promises"] = PromiseGuard(ctx, cfg)
    if ctx.get("commander") is not None:
        ctx["commander"] = Commander13(ctx, cfg, cprint)
    if ctx.get("twists") is not None:
        ctx["twists"] = TwistDeck13(ctx, cfg, cprint)
    if f.get("town_life", True) and (cfg.get("life") or {}).get("enabled", True):
        ctx["life"] = TownLife(ctx, cfg, cprint)
    if ctx.get("shortcut") is not None:
        ctx["shortcut"] = Shortcut13(ctx, cfg, log=cprint)
    return ctx


def wire_v012(ctx, cfg):
    """V012: eyes (sitreps + journal + truth gate), topic guard, commander, twist deck (threads start in run_app)."""
    f = cfg["features"]
    ctx["journal"] = zeyes.Journal()
    ctx["topics"] = TopicGuard()
    ctx.setdefault("puppets", {})
    if f.get("eyes", True):
        ctx["eyes"] = zeyes.Eyes(ctx, cfg, cprint)
        if f.get("truth_gate", True):
            ctx["truth"] = zeyes.TruthGate(ctx, cfg)
    if f.get("commander", True):
        ctx["commander"] = Commander(ctx, cfg, cprint)
    if str((cfg.get("twists") or {}).get("level", "normal")).lower() != "off":
        ctx["twists"] = TwistDeck(ctx, cfg, cprint)
    return ctx


def wire_v010(ctx, cfg):
    """V010: action rulebook desk, checked shortcut, tactics officer (each behind its feature switch)."""
    f = cfg["features"]
    if f.get("action_rules", True):
        try:
            ctx["desk"] = ActionDesk(ctx, cfg, log=cprint)
        except Exception as e:                   # a broken actions.json must not stop the agent
            cprint("warn", f"action rulebook off: {e}")
    if f.get("shortcut", True):
        ctx["shortcut"] = Shortcut(ctx, cfg, log=cprint)
    ctx.setdefault("permissions", {})
    if f.get("map_draw", True):
        ctx["mapdraw"] = MapDrawer(ctx, cfg, log=cprint)       # V011: draw_map / clear_map
    return ctx


def wire_v009(ctx, cfg):
    """Order cost (every model call is charged to the order being worked on) + wishlist."""
    ctx["order_cost"] = OrderCost(cfg.get("order_cost_soft_usd", 0.02), cfg.get("order_cost_hard_usd", 0.045))
    ctx["wishlist"] = Wishlist(Path(cfg.get("wishlist_path") or (ROOT / "wishlist.json")))
    trace = ctx["trace"]
    orig = trace.record

    def record(agent, trigger, tools, latency, tok_in, tok_out, model, meta=None, cached=0):
        orig(agent, trigger, tools, latency, tok_in, tok_out, model, meta, cached=cached)
        pi, po, pc = rt.MODEL_PRICE.get(model, rt.MODEL_PRICE["deepseek-flash"])
        c = min(cached or 0, tok_in or 0)
        if str(agent) in ("director", "skillsmith"):
            ctx["order_cost"].add(ctx.get("cost_order"), (((tok_in or 0) - c) * pi + c * pc + (tok_out or 0) * po) / 1_000_000)
    trace.record = record
    return ctx


def wire_v006(ctx, cfg, tasks_path=TASKS_PATH, comms_path=COMMS_PATH):
    """Task board, officers, governor, comms memory - each behind its feature switch."""
    f = cfg["features"]
    if f.get("comms_context", True):
        client = ctx.get("client")
        compress = (lambda system, payload: client.json_call("role:compress", system, payload, 900)[0]) if client is not None else None
        ctx["comms_memory"] = CommsContext(comms_path, int(cfg.get("comms_ctx_max_tokens", 3000)), compress=compress, log=cprint)
    else:
        ctx["comms_memory"] = zpersona.CommsMemory(comms_path)
    if f.get("registry", True) and "registry" not in ctx:
        ctx["registry"] = Registry(Path(cfg["world_db"]) if cfg.get("world_db") else None, fresh=not cfg.get("keep_world", False), log=cprint)
    if f.get("governor", True):
        ctx["governor"] = Governor(cfg)
    if f.get("task_board", True):
        ctx["board"] = TaskBoard(tasks_path)
        if f.get("task_officers", True):
            ctx["officers"] = TaskOfficers(ctx, cfg, cprint)
    ctx["on_task_event"] = lambda t, ev, detail: _on_task_event(ctx, t, ev, detail)
    return ctx


def _on_phase(ctx, ph, results):
    ctx["memory"].beat("plan", f"phase '{ph['name']}' deployed ({len(results)} elements)")
    if ph["trigger"] != "start" and ctx.get("director") is not None:
        ctx["director"].push_internal(f"EVENT: mission plan phase '{ph['name']}' deployed ({ph['trigger']}): "
                                      + "; ".join(r[:60] for r in results[:5]) + " - tell_comms what HQ should know, otherwise hold")


def _on_task_event(ctx, t, event, detail):
    """Task done / retry / escalated -> HQ tells the players the truth; Director decides on escalations."""
    chat, director = ctx.get("chat"), ctx.get("director")
    md = ctx.get("mapdraw")
    if md is not None and event in ("done", "escalated", "cancelled"):
        try:
            md.clear(str(t["id"]).lower(), f"task {t['id']} {event}")      # V011: a task's markers go with it
        except Exception:  # noqa: BLE001
            pass
    refs = t.get("refs") or {}
    voiced = refs.get("transport") or refs.get("support")         # pilots / support teams speak for themselves
    asked = "player" in str(t.get("requested_by"))
    if chat is not None and (event == "escalated" or (event == "done" and not voiced and asked)):    # V007: fewer calls
        chat.push_voice("task", {"task": t, "event": event, "detail": detail})
    if director is not None:
        if event == "escalated":
            director.push_internal(f"ESCALATION: task {t['id']} '{t['goal']}' FAILED after {t['attempts']} attempts: {detail[:300]}. "
                                   f"Decide now: a new task with a different approach, another means, or cancel - and tell_comms what HQ "
                                   f"should tell the players.")
        elif event == "done" and director.memory.open_orders():
            director.push_internal(f"EVENT: task {t['id']} '{t['goal']}' VERIFIED DONE - complete_order if it fulfilled an order, else hold.")


def boost_process() -> str:
    """V008: Windows slows background processes while Arma has focus (Comms only answered when the console was
    in front). Above-normal priority + opt out of power throttling (EcoQoS) for this process."""
    if os.name != "nt":
        return "priority: not Windows"
    msgs = []
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        h = k32.GetCurrentProcess()
        msgs.append("priority above normal" if k32.SetPriorityClass(h, 0x00008000) else "priority unchanged")

        class PPTS(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]
        st = PPTS(1, 0x1 | 0x4, 0)        # EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION -> throttling OFF
        ok = k32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))   # 4 = ProcessPowerThrottling
        msgs.append("power throttling off" if ok else "power throttling unchanged")
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass
    except Exception as e:
        msgs.append(f"could not change priority ({e})")
    return ", ".join(msgs)


def bridge_report(bridge) -> str:
    """What the extension folder looks like - are commands piling up (nobody reading them)?"""
    d = getattr(bridge, "dll_dir", None)
    if d is None:
        return ""
    try:
        pend = [f for f in d.glob("c_*.sqf")]
        old = [f for f in pend if time.time() - f.stat().st_mtime > 6]
        return f"ext folder: {len(pend)} waiting" + (f" ({len(old)} older than 6 s - fast channel NOT being read)" if old else "")
    except OSError:
        return ""


def check_respawns(ctx, now=None) -> list:
    """V011: a player who was killed and is alive again is told to everyone who talks (V010: amsid respawned but HQ
    and Zeus called him dead for minutes)."""
    world = ctx["state"]
    now = now or time.time()
    dead = dict(getattr(world, "dead_players", {}) or {})
    back = []
    for p in world.players():
        n = str(p.get("name", ""))
        if n in dead and p.get("alive", True) and now - dead[n] > 8:
            back.append(n)
    if not back:
        return []
    with world._lock:
        for n in back:
            world.dead_players.pop(n, None)
    for n in back:
        txt = f"{n} is ALIVE again (respawned / revived) - forget any 'KIA' note about him"
        world.push_event({"text": txt})
        cm = ctx.get("comms_memory")
        if cm is not None:
            cm.note(txt)
        rt.cprint("game", txt)
    return back


def heartbeat(ctx, every=30):
    """One line every 30 s in the log file only: shows whether the agent kept running while Arma had focus."""
    bridge, trace = ctx["bridge"], ctx["trace"]
    while True:
        time.sleep(every)
        try:
            ts = trace.summary()
            age = int(time.time() - bridge.heartbeat_at) if bridge.heartbeat_at else -1
            reg = ctx.get("registry")
            rt.cprint("hb", f"alive | mission heartbeat {age} s ago | bridge {bridge.mode or '?'} | calls {ts['total_calls']} | "
                            f"${ts['total_cost_usd']:.3f}" + (f" | registry {reg.counts()}" if reg is not None else "")
                            + (" | " + bridge_report(bridge) if bridge_report(bridge) else ""))
            if age < 0 and time.time() - ctx.get("_t0", time.time()) > 40 and not ctx.get("_warned_hb"):
                ctx["_warned_hb"] = True
                rt.cprint("warn", "NO mission heartbeat yet: the mission's command importer is not running (chat can still "
                                  "arrive). Check the Arma .rpt for errors near 'AIZ5'. " + bridge_report(bridge))
        except Exception:
            pass
        try:
            check_respawns(ctx)
        except Exception:
            pass
        try:
            amb = ctx.get("ambience")
            if amb is not None and ctx["state"].ready():
                amb.tick()                                  # V009: prayer call / bells at fitting game times
                amb.cleanup()                               # V010: dressing far from everyone is removed
        except Exception as e:
            rt.cprint("warn", f"ambience tick: {e}")
        try:
            md = ctx.get("mapdraw")
            if md is not None and ctx["state"].ready():
                md.tick()                                   # V011: markers of things that moved away are removed
        except Exception as e:
            rt.cprint("warn", f"map tick: {e}")


INBOX_PATH = ROOT / "orders_inbox.txt"
PID_PATH = ROOT / "zeus.pid"


def inbox_reader(console, every=0.5):
    """V009 background mode: anything written to orders_inbox.txt (by zeus_console.bat, order.bat or stop_v012.bat)
    is handled exactly like a line typed in the console. Typing happens in ANOTHER window/process, so the agent
    itself never waits on a console."""
    try:
        INBOX_PATH.write_text("", encoding="utf-8")         # old, unsent orders from a previous run are dropped
    except OSError:
        pass
    while True:
        time.sleep(every)
        try:
            if not INBOX_PATH.exists() or INBOX_PATH.stat().st_size == 0:
                continue
            tmp = INBOX_PATH.with_suffix(".reading")
            os.replace(INBOX_PATH, tmp)                      # atomic hand-over: new lines go to a fresh file
            text = tmp.read_text(encoding="utf-8", errors="replace")
            tmp.unlink()
            for ln in text.splitlines():
                ln = ln.strip().strip('"')
                if ln:
                    console.put(ln)
        except OSError:
            pass


def _pid_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return code.value == 259                             # STILL_ACTIVE
    except Exception:
        return False


def write_pid() -> str:
    """Writes zeus.pid; warns if another agent is already running (two agents = double replies)."""
    note = ""
    try:
        old = int(PID_PATH.read_text().strip())
        if old != os.getpid() and _pid_alive(old):
            note = (f"ANOTHER AI Zeus seems to be running (pid {old}) - stop it (stop_v012.bat) or players get double replies")
    except (OSError, ValueError):
        pass
    try:
        PID_PATH.write_text(str(os.getpid()))
    except OSError:
        pass
    return note


def run_app(cfg):
    status = zconsole.install(rt, cfg.get("log_dir"))
    keys = load_keys(ROOT, cfg.get("start_bat", "start_v012.bat"), rt._SECRETS)
    router = Router(cfg, keys, rt._SECRETS, cprint)
    if not keys.get("DEEPSEEK_API_KEY") and not keys.get("OPENROUTER_API_KEY"):
        print("No API key: put it in start_v012.bat  (set \"DEEPSEEK_API_KEY=...\")")
        sys.exit(1)
    cprint("system", "keys: " + ", ".join(k for k in keys if k.endswith("_KEY")) + " (from start_v012.bat / environment)")
    for ln in router.describe():
        cprint("system", f"model {ln}")
    cprint("system", status)
    cprint("system", boost_process())
    ctx = build(cfg, router)
    ctx["_t0"] = time.time()
    try:
        from zeus10 import delivery
        for ln in delivery.setup(cfg, ctx["bridge"]):
            cprint("system", "delivery: " + ln)
    except Exception as e:                       # never fatal: the file channels still work
        cprint("warn", f"delivery setup: {e}")
    lines: queue.Queue = queue.Queue()
    RptTail(cfg["rpt_dir"], lines).start()
    director, chat, bridge, world = ctx["director"], ctx["chat"], ctx["bridge"], ctx["state"]
    director.start()
    chat.start()
    if ctx.get("registry") is not None:
        ctx["livesync"] = LiveSync(ctx["registry"], lambda e: bridge.query(e, timeout=8), float(cfg.get("livesync_every_s", 10)), cprint)
        ctx["livesync"].start()
    threading.Thread(target=heartbeat, args=(ctx,), daemon=True).start()
    if ctx.get("controller") is not None:                                   # V018: operations + message outbox
        ctx["controller"].start()
        ctx["outbox"].start()
    for k in ("eyes", "commander", "twists", "life", "vision", "sites"):     # V012: eyes, commander plays, twist deck; V013: town life; V014: vision
        if ctx.get(k) is not None:
            ctx[k].start()
    if cfg["features"].get("tactics", True) and ctx.get("commander") is None:
        ctx["tactics"] = TacticsOfficer(ctx, cfg, cprint)          # V010: smarter enemy groups ($0, code decides)
        ctx["tactics"].start()
    if ctx.get("board") is not None and cfg["features"].get("verifier", True):
        off = ctx.get("officers")
        ver = Verifier(ctx["board"], world, lambda e: bridge.query(e, timeout=8), cfg,
                       on_done=off.done if off else (lambda t, c: ctx["board"].set_status(t["id"], "done", public="complete (verified)")),
                       on_problem=off.problem if off else (lambda t, r, c: ctx["board"].set_status(t["id"], "failed", public=f"FAILED: {r}")))
        ver.start()
        ctx["verifier"] = ver
    console: queue.Queue = queue.Queue()
    if sys.stdin is not None and not cfg.get("background"):
        threading.Thread(target=lambda: [console.put(ln.strip()) for ln in sys.stdin], daemon=True).start()
    threading.Thread(target=inbox_reader, args=(console,), daemon=True).start()     # V009: orders from zeus_console.bat
    pid_note = write_pid()
    if pid_note:
        cprint("warn", pid_note)
    asm, last_chat = Assembler(), {}
    connected = False
    on = [k for k, v in cfg["features"].items() if v]
    cprint("system", f"AI Zeus {VERSION} | mission {cfg['mission_dir']} | skills {len(ctx['library'].all_latest())} | /help")
    cprint("system", f"features on: {', '.join(on)}")
    try:
        while True:
            try:
                while True:
                    dispatch(lines.get_nowait(), world, bridge, asm, director, chat, last_chat)
            except queue.Empty:
                pass
            if not connected and bridge.alive():
                connected = True
                cprint("system", "mission connected (fast bridge alive)")
                threading.Thread(target=lambda: (world.ensure_places(), world.ensure_base()), daemon=True).start()
            try:
                while True:
                    text = console.get_nowait()
                    if not text:
                        continue
                    if not text.startswith("/"):
                        oid = director.push_directive(text)
                        cprint("order", f"[{oid}] -> director: {text}")
                        continue
                    cmd = text[1:].split()[0].lower()
                    if cmd in ("help", "?"):
                        print(HELP)
                    elif cmd == "status":
                        ts = ctx["trace"].summary()
                        cprint("system", f"bridge {'alive' if bridge.alive() else 'DOWN'} ({bridge.mode or 'mode unknown'}) | players {world.state.get('playerCount', '?')} | "
                                         f"cost ${ts['total_cost_usd']:.4f} ({ts['total_calls']} calls, {ts['elapsed_min']} min)")
                    elif cmd == "orders":
                        for o in ctx["memory"].open_orders():
                            cprint("order", f"[{o['id']}] {o['text']} | {'; '.join(o.get('log') or []) or '-'}")
                    elif cmd == "op":
                        cprint("op", console_v018(ctx, text))
                    elif cmd == "tasks":
                        b = ctx.get("board")
                        cprint("order", b.for_prompt("director") if b else "task board off")
                    elif cmd == "plan":
                        r = ctx.get("phases")
                        cprint("op", r.summary() if r and r.active() else "no mission plan")
                    elif cmd == "features":
                        cprint("system", json.dumps(cfg["features"]))
                    elif cmd == "skills":
                        print(catalog_text(ctx["library"]))
                    elif cmd == "auto":
                        cfg["autonomous"] = not cfg["autonomous"]
                        cprint("system", f"autonomous {'ON' if cfg['autonomous'] else 'OFF'}")
                    elif cmd == "wishlist":
                        wl = ctx.get("wishlist")
                        cprint("system", "things the AI could not do (wishlist.json):\n" + (wl.text() if wl else "off"))
                    elif cmd == "ambience":
                        amb = ctx.get("ambience")
                        cprint("system", json.dumps({"placed": amb.placed, "scheduled": amb.scheduled}, default=str) if amb else "off")
                    elif cmd == "eyes":
                        cprint("system", "SITREPS:\n" + (ctx["eyes"].text() if ctx.get("eyes") else "eyes off"))
                    elif cmd == "journal":
                        cprint("system", "COMBAT JOURNAL:\n" + ctx["journal"].render(900, 20))
                    elif cmd == "plays":
                        cmdr = ctx.get("commander")
                        cprint("system", "\n".join(cmdr.history[-12:]) if cmdr and cmdr.history else "no plays yet")
                    elif cmd == "twists":
                        tw = ctx.get("twists")
                        parts_ = text.split()
                        if tw and len(parts_) > 1 and parts_[1].lower() in ("off", "low", "normal", "high"):
                            tw.level = parts_[1].lower()
                            cprint("system", f"twists: {tw.level}")
                        else:
                            cprint("system", (f"twists {tw.level}: " + (" | ".join(tw.history[-8:]) or "none yet")) if tw else "twists off")
                    elif cmd == "life":                                                       # V013
                        lf = ctx.get("life")
                        parts_ = text.split()
                        if lf and len(parts_) >= 3:
                            cprint("system", lf.set(parts_[1], parts_[2], parts_[3] if len(parts_) > 3 else "calm", by="operator"))
                        else:
                            cprint("system", ("TOWNS: " + (lf.brief() or "none registered yet") + "\n/life <town> <none|low|normal|busy> "
                                              "[calm|tense|fearful]") if lf else "town life off")
                    elif cmd == "quick":                                                      # V013
                        sc = ctx.get("shortcut")
                        cprint("system", (f"quick requests: in-op rules {getattr(sc, 'q', {}).get('in_op')}, used this op "
                                          f"{getattr(sc, 'op_count', {})}") if sc else "quick path off")
                    elif cmd in ("cam", "campolicy"):                                                    # V016
                        cprint("system", console_v016(ctx, cmd, text))
                    elif cmd in ("scene", "area", "r2t", "r2tprobe"):                                    # V015
                        cprint("system", console_v015(ctx, cmd, text))
                    elif cmd in ("sites", "comps", "record", "look", "factions", "pacing", "actions"):   # V014
                        cprint("system", console_v014(ctx, cmd, text))
                    elif cmd == "trace":
                        cprint("system", json.dumps(ctx["trace"].summary(), indent=2))
                    elif cmd in ("quit", "exit"):
                        raise KeyboardInterrupt
            except queue.Empty:
                pass
            time.sleep(0.05)
    except KeyboardInterrupt:
        ts = ctx["trace"].summary()
        cprint("system", f"stopped. cost ${ts['total_cost_usd']:.4f}")
        try:
            PID_PATH.unlink()
        except OSError:
            pass
        if rt.PRINTER is not None:
            rt.PRINTER.drain()


def main():
    ap = argparse.ArgumentParser(description="AI Zeus V012")
    ap.add_argument("--check-config", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--background", action="store_true", help="no console window: orders via zeus_console.bat / in-game @zeus")
    a = ap.parse_args()
    cfg = load_config()
    if a.auto:
        cfg["autonomous"] = True
    if a.background:
        cfg["background"] = True
    if a.check_config:
        keys = load_keys(ROOT, cfg.get("start_bat", "start_v012.bat"))
        key, src = (keys.get("DEEPSEEK_API_KEY"), "start_v012.bat / environment") if keys else (None, "")
        for ln in Router(cfg, keys).describe():
            print("model", ln)
        print(json.dumps({k: cfg[k] for k in ("mission_dir", "rpt_dir", "features", "temperatures")}, indent=2))
        print("mission folder exists:", Path(cfg["mission_dir"]).exists(), "| API key:", "found via " + src if key else "NOT FOUND")
        return
    run_app(cfg)


if __name__ == "__main__":
    try:
        main()
    except Exception:                       # background mode has no window: keep the reason in logs/crash.log
        import traceback
        (ROOT / "logs").mkdir(exist_ok=True)
        with open(ROOT / "logs" / "crash.log", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
        raise
