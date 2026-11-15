"""Mind (handoff 4 and 5.3): two model calls that RETURN DATA and nothing else.

  Interpret  (fast slot, thinking off, 4 s): who a chat line is for and what it is.
  Deliberate (reasoning slot, thinking on, 25 s including queries): HOLD or up to two intents, prepared moves,
             an optional stand-down declaration. It may ask up to 5 read-only queries in up to 2 rounds.

The Mind keeps no memory between calls and has no tool that writes: the queries are answered by Python from state
(curator.brief.Queries). Any answer that is late, broken or outside the schema becomes HOLD `mind_unavailable`.
"""
from __future__ import annotations

import json
import time

from curator.mind_client import ModelError

VERBS = ("move_group", "rest_group", "release_intel", "speak", "spawn_vehicle")
TRIGGERS = ("quiet_for", "players_within", "players_heading_toward", "phase_is", "players_left")
ADDRESSEES = ("hq", "zeus", "teammates", "nobody")
RADIO = ("side", "command", "group")          # HQ answers only on radio channels; Zeus only in global (handoff 5.4)

DELIBERATE_SYS = """You are the Zeus (game master) of an Arma 3 co-op session. You watch the players like an attentive, \
experienced human Zeus and decide, at each check-in, whether to do something or to leave them alone.

How a good Zeus behaves:
- Less is more. Most check-ins end in HOLD. Act only when a small, believable change would make the session better.
- Never disturb players who are fighting, recovering after a fight, or having fun on their own. Stand down instead.
- Declare a stand-down ONLY when the players are busy enjoying something of their own (stunts, racing, joking \
around). A player who is simply standing still or quiet is NOT a reason to stand down: just HOLD.
- Base your read on facts in the brief: what the players do, where they are ("where", "players_at_base"), what \
they said (recent_player_chat) and what happened (recent_events). Say WHY players do something only when they \
said so or it is the only reasonable explanation; otherwise describe what they do and leave the reason open \
("stopped in Telos, reason unclear"). Example: a player is "waiting for transport" only if he asked for it or said \
so; a player standing in a town may as well be waiting for an enemy counter-attack. A guess may be stated as a guess.
- A long quiet drive with nothing happening is the classic moment for a small move: re-task an existing enemy group \
so the players meet it, or let HQ pass on one true piece of intel.
- Be fair. Enemies act on what they could plausibly know. Do not send groups straight at players they have never \
detected, do not stack several groups on the players, keep the reserve (E4) for real reasons.
- Prefer existing units. You cannot create anything in this build.

Ladder of moves (rung): 1 = change your own plan silently (e.g. a prepared move); 2 = re-task existing enemy units; \
3 = change what HQ knows (release_intel); 6 = new content (not available).

Verbs you may propose (at most two per decision):
- move_group: {"verb": "move_group", "group": "E2", "to": "players" | a group handle | a place name, \
"offset": {"m": 300, "dir": "N".."NW" | "toward_players" | "away_from_players"} (optional), \
"posture": {"behaviour": "careless|safe|aware|combat|stealth", "combat": "hold_fire|return_fire|fire_at_will", \
"speed": "limited|normal|full"} (optional), "purpose": "...", "rung": 2, \
"expect": {"observable": "what the players should notice", "within_s": 300}}
- rest_group: {"verb": "rest_group", "group": "E2", "purpose": "...", "rung": 2, "expect": {...}} (back to its post)
- release_intel: {"verb": "release_intel", "fact": "a TRUE fact about an enemy group, in words", \
"source": one of intel_sources_allowed in the brief, "purpose": "...", "rung": 3, "expect": {...}}. \
If the list is empty, HQ passes no intel. Fit the source to the operation_style.
- spawn_vehicle: ONLY when the brief has "answering_request" (a player asked Zeus for a vehicle away from base): \
{"verb": "spawn_vehicle", "near": "a place name", "kind": "quad|car|truck|motorbike", "purpose": "...", "rung": 6}. \
It appears out of the players' sight; pair it with a speak line that points them there (e.g. "search the town").
- speak: {"verb": "speak", "voice": "zeus", "purpose": "...", "rung": 1} (an out-of-character line; wording is \
written later)

Positions are always in words: places by name, groups by handle. Never invent coordinates.

When the brief has "answering_request", a player asked Zeus (out of character) for a vehicle away from base. \
Decide like a fair human Zeus: it is not black or white. A player who just wants a quicker ride usually gets a short \
no (speak with "reply": true; do not offer alternatives he did not ask about, such as "there is one at base"). A \
real need (their transport was destroyed, see recent_events; a long walk with nothing happening) may get help: a \
spawn_vehicle in a nearby place plus a speak line pointing them there. Answer with ACT.

You may first ask read-only questions (they change nothing):
{"queries": [{"q": "groups", "near": "players|place|handle", "within_m": 1500},
             {"q": "around", "of": "players|place|handle", "radius_m": 1000},
             {"q": "travel_time", "group": "E2", "to": "players|place|handle"},
             {"q": "visible", "place": "place|handle"},
             {"q": "check", "intent": {... a draft intent ...}}]}
At most 5 queries in total and at most 2 rounds; then you must answer. "check" tells you whether the safety rules \
would allow an intent right now.

Your final answer:
{"final": {"read": "one line: what is happening and what the players probably feel",
  "decision": "HOLD" or "ACT",
  "hold": {"reason": "...", "waiting_for": "...", "next_look_s": 120},      (for HOLD)
  "intents": [ ... up to two intents ... ],                                   (for ACT)
  "prepared": [{"intent": {...}, "trigger": {"type": "quiet_for", "s": 240} | {"type": "players_within", \
"place": "Kalithea", "m": 600} | {"type": "players_left", "place": "...", "m": 500} | {"type": "phase_is", \
"phase": "movement"} | {"type": "players_heading_toward", "place": "..."}, "expiry_s": 600}],   (optional, at most 2)
  "standdown": {"declare": true, "for_s": 120, "why": "..."}                  (optional)
}}
Reply with ONE JSON object inside a ```json code block."""

INTERPRET_SYS = """You read one chat line from an Arma 3 co-op session and say who it is for and what it is. \
Players talk to HQ (callsign Overlord) on the radio, to Zeus (the game master) in global chat, and to each other.
Return: {"addressee": "hq|zeus|teammates|nobody", "act": "question|request|report|remark|joke|order|other", \
"topic": "enemy_presence|request_status|task|other", "about": "place or direction in words, or empty", \
"request_kind": "vehicle|support|other|none", "mood": "one or two words", "confidence": 0.0-1.0}
Reply with ONE JSON object inside a ```json code block."""


class Unavailable(Exception):
    pass


def _intent_ok(it) -> str:
    if not isinstance(it, dict):
        return "intent is not an object"
    if it.get("verb") not in VERBS:
        return f"unknown verb {it.get('verb')!r}"
    if it["verb"] in ("move_group", "rest_group") and not it.get("group"):
        return "move/rest without a group"
    if it["verb"] == "move_group" and not it.get("to"):
        return "move_group without a destination"
    if it["verb"] == "release_intel" and not it.get("fact"):
        return "release_intel without a fact"
    try:
        int(it.get("rung") or 1)
    except (TypeError, ValueError):
        return "rung is not a number"
    return ""


def validate_final(obj) -> dict:
    """The model's final answer, checked against the schema. Raises Unavailable."""
    if not isinstance(obj, dict) or not isinstance(obj.get("final"), dict):
        raise Unavailable("no final object")
    f = obj["final"]
    dec = str(f.get("decision") or "").upper()
    if dec not in ("HOLD", "ACT"):
        raise Unavailable(f"decision {f.get('decision')!r}")
    intents = f.get("intents") or []
    prepared = f.get("prepared") or []
    if not isinstance(intents, list) or not isinstance(prepared, list):
        raise Unavailable("intents/prepared are not lists")
    if dec == "ACT" and not intents:
        raise Unavailable("ACT without intents")
    if len(intents) > 2 or len(prepared) > 2:
        raise Unavailable("more than two intents or prepared moves")
    for it in intents:
        why = _intent_ok(it)
        if why:
            raise Unavailable(why)
    for p in prepared:
        if not isinstance(p, dict) or _intent_ok(p.get("intent")) or \
                (p.get("trigger") or {}).get("type") not in TRIGGERS:
            raise Unavailable(f"bad prepared move {str(p)[:80]}")
    hold = f.get("hold") if isinstance(f.get("hold"), dict) else {}
    sd = f.get("standdown") if isinstance(f.get("standdown"), dict) else None
    return {"read": str(f.get("read") or "")[:300], "decision": dec, "hold": hold, "intents": intents,
            "prepared": prepared, "standdown": sd if sd and sd.get("declare") else None}


def clamp_addressee(interp: dict, channel: str) -> tuple[str, str]:
    """-> (addressee after the channel rules, note). HQ only on radio channels, Zeus only in global."""
    a = str(interp.get("addressee") or "nobody").lower()
    if a not in ADDRESSEES:
        return "nobody", f"unknown addressee {a!r}"
    if a == "hq" and channel not in RADIO:
        return "nobody", f"HQ only answers on radio channels, this was {channel}"
    if a == "zeus" and channel != "global":
        return "nobody", f"Zeus only answers in global chat, this was {channel}"
    return a, ""


class Mind:
    def __init__(self, cfg: dict, client, journal=None, clock=time.time):
        self.cfg, self.m = cfg, cfg["mind"]
        self.client, self.journal, self.clock = client, journal, clock

    def _log(self, kind, **data):
        if self.journal is not None:
            self.journal.write(kind, **data)

    # ------------------------------------------------------------------ Deliberate
    def deliberate(self, decision_id: str, brief: dict, queries) -> dict:
        """-> {"decided_by": "mind", "final": {...}, "calls": [...]} or {"decided_by": "policy", "reason": ...}.
        `queries` answers one query dict (curator.brief.Queries.answer)."""
        m = self.m
        t0 = self.clock()
        deadline = t0 + float(m["deliberate_deadline_s"])
        messages = [{"role": "user", "content": json.dumps({"brief": brief, "rounds_left": m["max_rounds"],
                                                            "queries_left": m["max_queries"]}, default=str)}]
        rounds, used, calls, asked = 0, 0, [], []
        try:
            while True:
                left = deadline - self.clock()
                if left <= 0.5:
                    raise Unavailable(f"no time left after {rounds} query round(s)")
                r = self.client.json_call(DELIBERATE_SYS, messages, m["max_tokens_deliberate"], left, m["reason_thinking"])
                calls.append({"latency_s": r["latency_s"], "cost_usd": r["cost_usd"], "usage": r["usage"],
                              "finish": r.get("finish")})
                self._log("model_call", call="deliberate", decision=decision_id, round=rounds,
                          latency_s=r["latency_s"], cost_usd=r["cost_usd"], usage=r["usage"],
                          reply=r["text"], brief=brief if rounds == 0 else None)
                obj = r["obj"]
                if obj is None:
                    raise Unavailable("reply was not JSON")
                qs = obj.get("queries")
                if qs and "final" not in obj:
                    if rounds >= m["max_rounds"] or used >= m["max_queries"]:
                        raise Unavailable("asked queries with no rounds left")
                    if not isinstance(qs, list):
                        raise Unavailable("queries is not a list")
                    take = qs[: m["max_queries"] - used]
                    results = [queries(q if isinstance(q, dict) else {}) for q in take]
                    used += len(take)
                    rounds += 1
                    asked += [{"q": q, "a": a} for q, a in zip(take, results)]
                    self._log("queries", decision=decision_id, round=rounds, asked=take, results=results,
                              dropped=len(qs) - len(take))
                    messages += [{"role": "assistant", "content": r["text"]},
                                 {"role": "user", "content": json.dumps(
                                     {"query_results": results, "rounds_left": m["max_rounds"] - rounds,
                                      "queries_left": m["max_queries"] - used,
                                      "note": "answer now with {\"final\": ...}" if rounds >= m["max_rounds"]
                                      or used >= m["max_queries"] else ""}, default=str)}]
                    continue
                final = validate_final(obj)
                return {"decided_by": "mind", "final": final, "calls": calls, "queries": asked,
                        "latency_s": round(self.clock() - t0, 2), "cost_usd": round(sum(c["cost_usd"] for c in calls), 6)}
        except (Unavailable, ModelError) as e:
            self._log("model_unavailable", call="deliberate", decision=decision_id, error=str(e)[:300])
            return {"decided_by": "policy", "reason": f"mind_unavailable: {str(e)[:160]}", "calls": calls,
                    "queries": asked, "latency_s": round(self.clock() - t0, 2),
                    "cost_usd": round(sum(c["cost_usd"] for c in calls), 6)}

    # ------------------------------------------------------------------ Interpret
    def interpret(self, line: dict, last_lines: list) -> dict:
        """-> {"addressee", "act", "topic", "about", "request_kind", "mood", "confidence", "note"} or an error."""
        m = self.m
        payload = {"line": line.get("text"), "channel": line.get("channel"), "speaker": line.get("who"),
                   "speaker_last_lines": last_lines[-3:]}
        try:
            r = self.client.json_call(INTERPRET_SYS, [{"role": "user", "content": json.dumps(payload)}],
                                      m["max_tokens_interpret"], float(m["interpret_deadline_s"]), m["fast_thinking"])
        except ModelError as e:
            self._log("model_unavailable", call="interpret", error=str(e)[:300], line=line.get("text"))
            return {"error": str(e)[:160]}
        obj = r["obj"] or {}
        self._log("model_call", call="interpret", latency_s=r["latency_s"], cost_usd=r["cost_usd"], usage=r["usage"],
                  line=payload, reply=r["text"])
        try:
            conf = float(obj.get("confidence") or 0)
        except (TypeError, ValueError):
            conf = 0.0
        addressee, note = clamp_addressee(obj, str(line.get("channel")))
        return {"addressee": addressee, "model_addressee": obj.get("addressee"), "act": obj.get("act"),
                "topic": obj.get("topic"), "about": obj.get("about"), "request_kind": obj.get("request_kind"),
                "mood": obj.get("mood"), "confidence": conf, "note": note,
                "latency_s": r["latency_s"], "cost_usd": r["cost_usd"]}
