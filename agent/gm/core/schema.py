"""A small JSON Schema validator (no third-party package is installed on the owner's PC).

Supports the subset the V021 documents use: type (incl. lists of types and "integer"), enum, const, required,
properties, additionalProperties (bool or schema), items, minItems, maxItems, minLength, maxLength, minimum,
maximum, oneOf, anyOf, $ref to "#/$defs/<name>", format (accepted, not checked). Anything else in a schema is an
error, so a schema can never silently ask for a check this module does not make.
"""
from __future__ import annotations

import json
from pathlib import Path

KNOWN = {"type", "enum", "const", "required", "properties", "additionalProperties", "items", "minItems", "maxItems",
         "minLength", "maxLength", "minimum", "maximum", "oneOf", "anyOf", "$ref", "$defs", "format", "description",
         "title", "$schema", "$comment"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


class SchemaError(ValueError):
    """The schema itself uses something this validator does not support."""


def _is(value, t: str) -> bool:
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, TYPES[t])


def errors(value, schema: dict, path: str = "$", root: dict | None = None) -> list:
    """All problems of `value` against `schema`, as 'path: problem' strings. Empty list = valid."""
    root = schema if root is None else root
    if not isinstance(schema, dict):
        raise SchemaError(f"{path}: schema is not an object")
    unknown = set(schema) - KNOWN
    if unknown:
        raise SchemaError(f"{path}: unsupported schema keywords {sorted(unknown)}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise SchemaError(f"{path}: only #/$defs/ references are supported, not {ref}")
        return errors(value, root["$defs"][ref[8:]], path, root)
    out = []
    if "oneOf" in schema:
        ok = [s for s in schema["oneOf"] if not errors(value, s, path, root)]
        if len(ok) != 1:
            out.append(f"{path}: matches {len(ok)} of the oneOf alternatives (exactly one required)")
    if "anyOf" in schema and not any(not errors(value, s, path, root) for s in schema["anyOf"]):
        out.append(f"{path}: matches none of the anyOf alternatives")
    if "type" in schema:
        ts = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        for t in ts:
            if t not in TYPES and t not in ("integer", "number"):
                raise SchemaError(f"{path}: unknown type {t}")
        if not any(_is(value, t) for t in ts):
            return out + [f"{path}: expected {'/'.join(ts)}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        out.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            out.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append(f"{path}: longer than {schema['maxLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{path}: above {schema['maximum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            out.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, v in enumerate(value):
                out += errors(v, schema["items"], f"{path}[{i}]", root)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                out.append(f"{path}: missing '{k}'")
        extra = schema.get("additionalProperties", True)
        for k, v in value.items():
            if k in props:
                out += errors(v, props[k], f"{path}.{k}", root)
            elif extra is False:
                out.append(f"{path}: unknown key '{k}'")
            elif isinstance(extra, dict):
                out += errors(v, extra, f"{path}.{k}", root)
    return out


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
