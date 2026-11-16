"""The model calls (moved from V020P curator/mind.py, unchanged in behaviour). They RETURN DATA and nothing else.

  Interpret  (fast slot, thinking off, 4 s): who a chat line is for and what it is.
  Deliberate (reasoning slot, thinking on, 25 s including queries): HOLD or up to two intents, prepared moves,
             an optional stand-down declaration. It may ask up to 5 read-only queries in up to 2 rounds.

The Mind keeps no memory between calls and has no tool that writes: the queries are answered by Python from state
(gm.mind.queries.Queries). Any answer that is late, broken or outside the schema becomes HOLD `mind_unavailable`.
The prompts are the files in gm/mind/prompts/ (stable prefixes, byte-identical to V020P's text).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from gm.mind.client import ModelError
from gm.mind.validate import (ADDRESSEES, RADIO, TRIGGERS, VERBS, Unavailable, _intent_ok,  # noqa: F401
                              clamp_addressee, validate_final)

PROMPTS = Path(__file__).resolve().parent / "prompts"


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


DELIBERATE_SYS = _prompt("deliberate")
INTERPRET_SYS = _prompt("interpret")
WORD_SYS = _prompt("word")
RECALL_SYS = _prompt("recall")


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
        `queries` answers one query dict (gm.mind.queries.Queries.answer)."""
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


    # ------------------------------------------------------------------ Word (V021 WP5/WP7, D6 §5: Zeus's own wording)
    def word(self, ctx: dict) -> dict:
        """One out-of-character Zeus line written by the fast model from what is true now. -> {"text"} or {"error"}.
        The line is post-checked by gm.speak.postcheck before it is sent; nothing here sends anything."""
        m = self.m
        try:
            r = self.client.json_call(WORD_SYS, [{"role": "user", "content": json.dumps(ctx, default=str)}],
                                      int(m.get("max_tokens_word", 200)), float(m.get("word_deadline_s", 6)), m["fast_thinking"])
        except ModelError as e:
            self._log("model_unavailable", call="word", error=str(e)[:300])
            return {"error": str(e)[:160]}
        obj = r["obj"] or {}
        self._log("model_call", call="word", latency_s=r["latency_s"], cost_usd=r["cost_usd"], usage=r["usage"],
                  line=ctx.get("player_line"), reply=r["text"])
        text = str(obj.get("text") or "").strip()
        if not text:
            return {"error": "no text", "latency_s": r["latency_s"], "cost_usd": r["cost_usd"]}
        return {"text": text[:300], "latency_s": r["latency_s"], "cost_usd": r["cost_usd"]}


    # ------------------------------------------------------------------ Recall (player memory summary)
    def recall(self, inp: dict) -> dict:
        """Update one player's running summary from new lines. -> {"summary", "facts", "upto"} or {"error"}."""
        m = self.m
        try:
            r = self.client.json_call(RECALL_SYS, [{"role": "user", "content": json.dumps(inp, default=str)}],
                                      400, float(m.get("recall_deadline_s", 15)), m["fast_thinking"])
        except ModelError as e:
            self._log("model_unavailable", call="recall", error=str(e)[:300])
            return {"error": str(e)[:160]}
        obj = r["obj"] or {}
        self._log("model_call", call="recall", latency_s=r["latency_s"], cost_usd=r["cost_usd"], usage=r["usage"],
                  line=inp.get("player"), reply=r["text"])
        facts = [str(f)[:120] for f in (obj.get("facts") or []) if isinstance(f, str)][:8]
        return {"summary": str(obj.get("summary") or "")[:900], "facts": facts, "upto": inp.get("upto"),
                "player": inp.get("player"), "latency_s": r["latency_s"], "cost_usd": r["cost_usd"]}
