"""Message schemas for every stage + a tiny JSON-schema-style validator (stdlib only).

The same schema dicts are (a) given to the model as tool input_schema so it
returns structured JSON and (b) used to validate what came back.
See docs/schemas.md for prose documentation.
"""
from __future__ import annotations

from .primitives import CAPABILITIES, CONSTRAINT_TYPES, POSTCONDITION_TYPES

_CONSTRAINT = {
    "type": "object", "required": ["type"],
    "properties": {
        "type": {"type": "string", "description": "one of: " + ", ".join(CONSTRAINT_TYPES)},
        "value": {"description": "number/string depending on type"},
        "min": {"type": "number"}, "max": {"type": "number"}, "tolerance": {"type": "number"},
        "note": {"type": "string"},
    },
}
_POSTCOND = {
    "type": "object", "required": ["type"],
    "properties": {
        "type": {"type": "string", "description": "one of: " + ", ".join(POSTCONDITION_TYPES)},
        "min": {"type": "number"}, "max": {"type": "number"}, "value": {},
        "min_per_group": {"type": "number"}, "target": {}, "radius": {"type": "number"},
        "within_s": {"type": "number"}, "observable_via": {"type": "string"},
    },
}

PLANNER_SCHEMA = {
    "type": "object",
    "required": ["decision", "rationale"],
    "properties": {
        "decision": {"type": "string", "enum": ["act", "wait", "adjust", "cancel"]},
        "rationale": {"type": "string", "description": "brief, cite observed facts"},
        "observed_facts_used": {"type": "array", "items": {"type": "string"}},
        "inferences": {"type": "array", "items": {"type": "object", "required": ["claim", "confidence"],
                       "properties": {"claim": {"type": "string"}, "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                                      "evidence": {"type": "string"}}}},
        "intent": {
            "type": "object",
            "required": ["summary", "intent_type", "desired_outcomes", "constraints"],
            "properties": {
                "summary": {"type": "string"},
                "intent_type": {"type": "string", "description": "e.g. reinforcement, counterattack, patrol, ambush, support, message"},
                "trigger": {"type": "string", "description": "event seq / instruction that motivates this"},
                "target": {"type": "object", "properties": {
                    "objective_id": {"type": "string"}, "position": {"type": "array", "items": {"type": "number"}},
                    "approach_bearing": {"type": "number"}}},
                "desired_outcomes": {"type": "array", "items": {"type": "string"}},
                "constraints": {"type": "array", "items": _CONSTRAINT},
                "resource_limits": {"type": "object", "properties": {
                    "max_units": {"type": "integer"}, "max_vehicles": {"type": "integer"}}},
                "priority": {"type": "string", "enum": ["low", "normal", "high"]},
                "timing": {"type": "object", "properties": {
                    "delay_s": {"type": "number"}, "expires_s": {"type": "number"}}},
                "wait_conditions": {"type": "array", "items": {"type": "string"}},
                "cancel_conditions": {"type": "array", "items": {"type": "string"}},
            },
        },
        "target_action_id": {"type": "string", "description": "for adjust/cancel"},
        "adjustment": {"type": "string", "enum": ["withdraw", "cleanup", "replace"]},
        "requirement_change_decision": {"type": "string", "enum": ["accept", "reject"],
                                        "description": "only when reviewing a matcher's proposed requirement change"},
    },
}

SKILL_SPEC_SCHEMA = {
    "type": "object",
    "required": ["name", "purpose", "inputs", "required_capabilities", "preconditions", "constraints",
                 "postconditions", "observation_window_s", "failure_conditions", "bindings"],
    "properties": {
        "name": {"type": "string", "description": "snake_case proposed skill name"},
        "purpose": {"type": "string"},
        "inputs": {"type": "array", "items": {"type": "object", "required": ["name", "type"], "properties": {
            "name": {"type": "string"}, "type": {"type": "string", "enum": ["number", "integer", "string", "bool", "position", "side", "list"]},
            "description": {"type": "string"}, "enum": {"type": "array"}, "required": {"type": "boolean"}}}},
        "required_capabilities": {"type": "array", "items": {"type": "string", "enum": list(CAPABILITIES)}},
        "preconditions": {"type": "array", "items": {"type": "string"}},
        "constraints": {"type": "array", "items": _CONSTRAINT},
        "postconditions": {"type": "array", "items": _POSTCOND},
        "observation_window_s": {"type": "number"},
        "failure_conditions": {"type": "array", "items": {"type": "string"}},
        "bindings": {"type": "object", "description": "concrete input values for THIS intent (name -> value)"},
    },
}

MATCH_SCHEMA = {
    "type": "object",
    "required": ["decision", "explanation"],
    "properties": {
        "decision": {"type": "string", "enum": ["REUSE", "COMPOSE", "ADAPT", "CREATE"]},
        "selected": {"type": "array", "items": {"type": "object", "required": ["skill_id", "version"], "properties": {
            "skill_id": {"type": "string"}, "version": {"type": "integer"},
            "parameter_mapping": {"type": "object", "description": "skill input name -> value or {\"from_spec\": spec input name}"},
            "order": {"type": "integer"}}}},
        "explanation": {"type": "string"},
        "missing_capabilities": {"type": "array", "items": {"type": "string"}},
        "adaptation": {"type": "string", "description": "for ADAPT: what must change"},
        "uncertainty": {"type": "array", "items": {"type": "string"}},
        "requirement_changes": {"type": "array", "items": {"type": "string"},
                                "description": "explicit proposals to change the spec; never applied silently"},
    },
}

CODER_SCHEMA = {
    "type": "object",
    "required": ["implementation", "contract"],
    "properties": {
        "implementation": {"type": "object", "required": ["dsl_version", "steps"], "properties": {
            "dsl_version": {"type": "string"}, "steps": {"type": "array"}}},
        "contract": {"type": "object", "required": ["inputs", "capabilities", "enforced_constraints", "postconditions"],
                     "properties": {
                         "inputs": {"type": "array"}, "capabilities": {"type": "array", "items": {"type": "string"}},
                         "enforced_constraints": {"type": "array", "items": {"type": "object", "required": ["type", "how"],
                                                  "properties": {"type": {"type": "string"},
                                                                 "how": {"type": "string", "description": "'input:<name>' or 'fixed:<value>' or 'always'"}}}},
                         "postconditions": {"type": "array", "items": _POSTCOND},
                         "outputs": {"type": "array", "items": {"type": "string"}},
                     }},
        "verification": {"type": "array", "items": {"type": "object", "required": ["check"]}},
        "notes": {"type": "string"},
    },
}

EVALUATION_SCHEMA = {
    "type": "object", "required": ["verdict", "summary"],
    "properties": {"verdict": {"type": "string", "enum": ["effective", "partial", "ineffective", "inappropriate", "unknown"]},
                   "summary": {"type": "string"}, "recommendation": {"type": "string", "enum": ["keep", "adjust", "withdraw", "replace", "none"]}},
}


# ---------------------------------------------------------------- validator
_PY = {"string": str, "number": (int, float), "integer": int, "boolean": bool, "object": dict, "array": list}


def validate(obj, schema, path="$") -> list[str]:
    errs: list[str] = []
    t = schema.get("type")
    if t:
        py = _PY[t]
        ok = isinstance(obj, py) and not (t in ("number", "integer") and isinstance(obj, bool))
        if t == "integer" and isinstance(obj, float) and obj.is_integer():
            ok = True
        if not ok:
            return [f"{path}: expected {t}, got {type(obj).__name__}"]
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: {obj!r} not in {schema['enum']}")
    if isinstance(obj, dict):
        for r in schema.get("required", []):
            if r not in obj:
                errs.append(f"{path}: missing required '{r}'")
        for k, sub in schema.get("properties", {}).items():
            if k in obj and obj[k] is not None:
                errs.extend(validate(obj[k], sub, f"{path}.{k}"))
    if isinstance(obj, list) and "items" in schema:
        for i, x in enumerate(obj):
            errs.extend(validate(x, schema["items"], f"{path}[{i}]"))
    return errs
