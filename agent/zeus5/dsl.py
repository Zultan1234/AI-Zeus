"""Restricted skill language (Skill DSL) -> validated -> translated to SQF.

WHY A DSL INSTEAD OF FILTERED SQF
  A text filter over arbitrary SQF cannot be made safe (SQF can build code
  from strings, call any command, loop forever...). Generated skills are
  therefore NOT SQF. They are JSON programs in a small language whose only
  effects are calls to the documented primitives. Our own translator turns
  a validated program into SQF, so the emitted SQF can only contain:
    * calls to whitelisted AIZ3_* functions,
    * arithmetic / comparison / boolean operators on local values,
    * `if`, bounded `for` and bounded `forEach` (max 6 iterations),
    * private local variables.
  There is no way to express sleep, while, compile, call on strings,
  remoteExec, setDamage, deleteVehicle, file access, etc.

CAPABILITIES
  let / call / if / repeat(bounded) / for_each(bounded) / append / assert / output
  expressions: numbers, 'strings', true/false, [lists], input.x, var, var.field,
  + - * / %, == != < <= > >=, and/or/not, whitelisted pure functions.

LIMITATIONS
  * no unbounded loops, no waiting/timers (observation is done by the agent)
  * no new engine behaviour: anything the primitives cannot do needs a new
    hand-written, reviewed primitive (the matcher reports MISSING_CAPABILITY)
  * runtime values (e.g. found positions) are only checked at execution time
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .primitives import EXPR_FUNCTIONS, PRIMITIVES, template_cost

DSL_VERSION = "1"
MAX_REPEAT = 6
MAX_DEPTH = 3
MAX_STATEMENTS = 60
MAX_CALL_SITES = 16
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
STEP_RE = re.compile(r"^[a-z][a-z0-9_]{0,24}$")
INPUT_TYPES = {"number", "integer", "string", "bool", "position", "side", "list"}


class DSLError(Exception):
    pass


@dataclass
class Issue:
    category: str          # SYNTAX | INVALID_ARGUMENT | MISSING_CAPABILITY | POLICY
    path: str
    message: str

    def as_dict(self):
        return {"category": self.category, "path": self.path, "message": self.message}


# =====================================================================
# EXPRESSIONS
# =====================================================================
_TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)
  | (?P<num>\d+(?:\.\d+)?)
  | (?P<str>'(?:[^']|'')*')
  | (?P<op>==|!=|<=|>=|[-+*/%<>()\[\],.])
  | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
""", re.X)


def tokenize(src: str) -> list[tuple[str, str]]:
    if not isinstance(src, str):
        raise DSLError(f"expression must be a string, got {type(src).__name__}")
    if len(src) > 400:
        raise DSLError("expression too long (max 400 chars)")
    pos, out = 0, []
    while pos < len(src):
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise DSLError(f"unexpected character {src[pos]!r} at {pos} in {src!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        out.append((kind, m.group(kind)))
    out.append(("end", ""))
    return out


class _Parser:
    BIN = {"or": 1, "and": 2, "==": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4,
           "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}

    def __init__(self, src):
        self.t = tokenize(src)
        self.i = 0
        self.src = src

    def peek(self):
        return self.t[self.i]

    def next(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def expect(self, val):
        k, v = self.next()
        if v != val:
            raise DSLError(f"expected {val!r} got {v!r} in {self.src!r}")

    def parse(self):
        node = self.expr(0)
        if self.peek()[0] != "end":
            raise DSLError(f"unexpected {self.peek()[1]!r} in {self.src!r}")
        return node

    def _binop(self):
        k, v = self.peek()
        if k == "op" and v in self.BIN:
            return v
        if k == "id" and v in ("and", "or"):
            return v
        return None

    def expr(self, min_prec):
        left = self.unary()
        while True:
            op = self._binop()
            if op is None or self.BIN[op] < min_prec:
                break
            self.next()
            right = self.expr(self.BIN[op] + 1)
            left = ("bin", op, left, right)
        return left

    def unary(self):
        k, v = self.peek()
        if k == "id" and v == "not":
            self.next()
            return ("un", "not", self.expr(3))
        if k == "op" and v == "-":
            self.next()
            return ("un", "-", self.unary())
        return self.postfix(self.atom())

    def postfix(self, node):
        while self.peek() == ("op", "."):
            self.next()
            k, name = self.next()
            if k != "id":
                raise DSLError(f"field name expected after '.' in {self.src!r}")
            if node[0] == "var" and node[1] == "input":
                node = ("input", name)
            else:
                node = ("field", node, name)
        return node

    def atom(self):
        k, v = self.next()
        if k == "num":
            return ("num", float(v) if "." in v else int(v))
        if k == "str":
            return ("str", v[1:-1].replace("''", "'"))
        if k == "op" and v == "(":
            e = self.expr(0)
            self.expect(")")
            return e
        if k == "op" and v == "[":
            items = []
            if self.peek() != ("op", "]"):
                items.append(self.expr(0))
                while self.peek() == ("op", ","):
                    self.next()
                    items.append(self.expr(0))
            self.expect("]")
            return ("list", items)
        if k == "id":
            if v in ("true", "false"):
                return ("bool", v == "true")
            if self.peek() == ("op", "("):
                self.next()
                args = []
                if self.peek() != ("op", ")"):
                    args.append(self.expr(0))
                    while self.peek() == ("op", ","):
                        self.next()
                        args.append(self.expr(0))
                self.expect(")")
                return ("call", v, args)
            return ("var", v)
        raise DSLError(f"unexpected token {v!r} in {self.src!r}")


def parse_expr(src) -> tuple:
    if isinstance(src, bool):
        return ("bool", src)
    if isinstance(src, (int, float)):
        return ("num", src)
    return _Parser(src).parse()


# ---------------------------------------------------------------- types
def _compatible(expected: str, actual: str) -> bool:
    if actual == "any" or expected == "any":
        return True
    if expected == actual:
        return True
    if expected == "string" and actual in ("group_ref", "side"):
        return True
    if expected in ("group_ref", "side") and actual == "string":
        return True
    if expected == "list" and actual == "position":
        return True
    if expected == "position" and actual == "list":
        return True
    if expected == "number" and actual == "integer":
        return True
    return False


class TypeEnv:
    def __init__(self, inputs: dict[str, str]):
        self.inputs = {k: ("number" if v == "integer" else v) for k, v in inputs.items()}
        self.scopes: list[dict[str, str]] = [{}]

    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def define(self, name, t):
        self.scopes[-1][name] = t

    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None


def infer(node, env: TypeEnv) -> str:
    kind = node[0]
    if kind == "num":
        return "number"
    if kind == "str":
        return "string"
    if kind == "bool":
        return "bool"
    if kind == "list":
        ts = [infer(x, env) for x in node[1]]
        if len(ts) in (2, 3) and all(_compatible("number", t) for t in ts):
            return "position"
        return "list"
    if kind == "input":
        if node[1] not in env.inputs:
            raise DSLError(f"unknown input '{node[1]}'")
        return env.inputs[node[1]]
    if kind == "var":
        t = env.lookup(node[1])
        if t is None:
            raise DSLError(f"variable '{node[1]}' used before definition (or out of scope)")
        return t
    if kind == "field":
        base = infer(node[1], env)
        if base.startswith("rec:"):
            outs = PRIMITIVES[base[4:]]["outputs"]
            if node[2] not in outs:
                raise DSLError(f"{base[4:]} result has no field '{node[2]}' (fields: {', '.join(outs)})")
            return outs[node[2]]
        if base == "any":
            return "any"
        raise DSLError(f"field access '.{node[2]}' on non-record value of type {base}")
    if kind == "call":
        fn = node[1]
        if fn not in EXPR_FUNCTIONS:
            raise DSLError(f"function '{fn}' is not allowed (allowed: {', '.join(EXPR_FUNCTIONS)})")
        argt, ret, _ = EXPR_FUNCTIONS[fn]
        if len(node[2]) != len(argt):
            raise DSLError(f"{fn} expects {len(argt)} arguments, got {len(node[2])}")
        for i, (a, want) in enumerate(zip(node[2], argt)):
            got = infer(a, env)
            if not _compatible(want, got):
                raise DSLError(f"{fn} argument {i + 1} must be {want}, got {got}")
        return ret
    if kind == "un":
        t = infer(node[2], env)
        if node[1] == "not":
            if not _compatible("bool", t):
                raise DSLError("'not' needs a bool")
            return "bool"
        if not _compatible("number", t):
            raise DSLError("unary '-' needs a number")
        return "number"
    if kind == "bin":
        op, lt, rt = node[1], infer(node[2], env), infer(node[3], env)
        if op in ("and", "or"):
            if not (_compatible("bool", lt) and _compatible("bool", rt)):
                raise DSLError(f"'{op}' needs bool operands")
            return "bool"
        if op in ("==", "!="):
            return "bool"
        if op in ("<", "<=", ">", ">="):
            if not (_compatible("number", lt) and _compatible("number", rt)):
                raise DSLError(f"'{op}' needs numbers")
            return "bool"
        if op == "+" and lt in ("string", "group_ref") and rt in ("string", "group_ref"):
            return "string"
        if op == "+" and lt in ("list", "position") and rt in ("list", "position"):
            return "list"
        if not (_compatible("number", lt) and _compatible("number", rt)):
            raise DSLError(f"'{op}' needs numbers (got {lt}, {rt})")
        return "number"
    raise DSLError(f"bad node {kind}")


# =====================================================================
# PROGRAM VALIDATION
# =====================================================================
@dataclass
class ValidationResult:
    ok: bool
    issues: list[Issue] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def as_dict(self):
        return {"ok": self.ok, "issues": [i.as_dict() for i in self.issues], "stats": self.stats}


def _literal_value(node):
    if node[0] in ("num", "str", "bool"):
        return node[1]
    return None


def validate_program(impl: dict, inputs: dict[str, str], *, max_units: int = 16,
                     max_vehicles: int = 2, input_enums: dict[str, list] | None = None) -> ValidationResult:
    """Structural + type + policy validation of a DSL implementation."""
    issues: list[Issue] = []
    stats = {"statements": 0, "call_sites": 0, "max_unit_cost": 0, "max_vehicles": 0,
             "primitives": set(), "capabilities": set()}
    input_enums = input_enums or {}
    if not isinstance(impl, dict):
        return ValidationResult(False, [Issue("SYNTAX", "$", "implementation must be a JSON object")])
    if str(impl.get("dsl_version", "")) != DSL_VERSION:
        issues.append(Issue("SYNTAX", "$.dsl_version", f"must be '{DSL_VERSION}'"))
    for k, t in inputs.items():
        if t not in INPUT_TYPES:
            issues.append(Issue("INVALID_ARGUMENT", f"$.inputs.{k}", f"input type '{t}' not allowed ({sorted(INPUT_TYPES)})"))
        if not NAME_RE.match(k):
            issues.append(Issue("SYNTAX", f"$.inputs.{k}", "bad input name"))
    steps = impl.get("steps")
    if not isinstance(steps, list) or not steps:
        issues.append(Issue("SYNTAX", "$.steps", "steps must be a non-empty list"))
        return ValidationResult(False, issues, stats)
    env = TypeEnv(inputs)
    step_ids: set[str] = set()

    def expr_type(src, path, want=None):
        try:
            node = parse_expr(src)
            t = infer(node, env)
        except DSLError as e:
            issues.append(Issue("SYNTAX" if "unexpected" in str(e) or "expected" in str(e) else "INVALID_ARGUMENT", path, str(e)))
            return None, None
        if want and not _compatible(want, t):
            issues.append(Issue("INVALID_ARGUMENT", path, f"expected {want}, got {t}"))
        return node, t

    def walk(block, path, depth, mult):
        if depth > MAX_DEPTH:
            issues.append(Issue("POLICY", path, f"nesting deeper than {MAX_DEPTH}"))
            return
        if not isinstance(block, list):
            issues.append(Issue("SYNTAX", path, "block must be a list"))
            return
        for i, st in enumerate(block):
            p = f"{path}[{i}]"
            stats["statements"] += 1
            if not isinstance(st, dict) or "op" not in st:
                issues.append(Issue("SYNTAX", p, "statement must be an object with 'op'"))
                continue
            op = st["op"]
            if op == "let":
                name = st.get("var", "")
                if not NAME_RE.match(str(name)) or name == "input":
                    issues.append(Issue("SYNTAX", p, f"bad variable name {name!r}"))
                    continue
                _, t = expr_type(st.get("expr"), p + ".expr")
                env.define(name, t or "any")
            elif op == "call":
                sid = str(st.get("id", ""))
                if not STEP_RE.match(sid):
                    issues.append(Issue("SYNTAX", p + ".id", f"bad step id {sid!r}"))
                elif sid in step_ids:
                    issues.append(Issue("SYNTAX", p + ".id", f"duplicate step id {sid!r}"))
                step_ids.add(sid)
                prim = st.get("primitive")
                if prim not in PRIMITIVES:
                    issues.append(Issue("MISSING_CAPABILITY", p + ".primitive",
                                        f"unknown primitive {prim!r} (allowed: {', '.join(PRIMITIVES)})"))
                    continue
                c = PRIMITIVES[prim]
                stats["call_sites"] += 1
                stats["primitives"].add(prim)
                stats["capabilities"].update(c["capabilities"])
                args = st.get("args", {})
                if not isinstance(args, dict):
                    issues.append(Issue("SYNTAX", p + ".args", "args must be an object"))
                    args = {}
                names = {a["name"] for a in c["args"]}
                for k in args:
                    if k not in names:
                        issues.append(Issue("INVALID_ARGUMENT", f"{p}.args.{k}", f"{prim} has no argument '{k}' (has: {', '.join(sorted(names))})"))
                tmpl_values = None
                for a in c["args"]:
                    ap = f"{p}.args.{a['name']}"
                    if a["name"] not in args:
                        if a["required"]:
                            issues.append(Issue("INVALID_ARGUMENT", ap, f"required argument missing for {prim}"))
                        continue
                    node, t = expr_type(args[a["name"]], ap, a["type"])
                    if node is None:
                        continue
                    lit = _literal_value(node)
                    if "enum" in a:
                        if lit is not None and lit not in a["enum"]:
                            issues.append(Issue("INVALID_ARGUMENT", ap, f"{lit!r} not in {a['enum']}"))
                        if node[0] == "input" and node[1] in input_enums:
                            bad = [v for v in input_enums[node[1]] if v not in a["enum"]]
                            if bad:
                                issues.append(Issue("INVALID_ARGUMENT", ap, f"input enum values {bad} not accepted by {prim}.{a['name']}"))
                    if isinstance(lit, (int, float)) and not isinstance(lit, bool):
                        if "min" in a and lit < a["min"] or "max" in a and lit > a["max"]:
                            issues.append(Issue("INVALID_ARGUMENT", ap, f"{lit} outside {a.get('min')}..{a.get('max')}"))
                    if a["name"] == "template":
                        if lit is not None:
                            tmpl_values = [lit]
                        elif node[0] == "input" and node[1] in input_enums:
                            tmpl_values = input_enums[node[1]]
                if c["unit_cost"] == "template":
                    cost = max(template_cost(v) for v in (tmpl_values or [None]))
                    stats["max_unit_cost"] += cost * mult
                    if prim == "spawn_vehicle":
                        stats["max_vehicles"] += mult
                out = st.get("out")
                if out is not None:
                    if not NAME_RE.match(str(out)):
                        issues.append(Issue("SYNTAX", p + ".out", f"bad variable name {out!r}"))
                    else:
                        env.define(out, "rec:" + prim)
            elif op == "if":
                expr_type(st.get("cond"), p + ".cond", "bool")
                for br in ("then", "else"):
                    if br in st:
                        env.push()
                        walk(st[br], f"{p}.{br}", depth + 1, mult)
                        env.pop()
                if "then" not in st:
                    issues.append(Issue("SYNTAX", p, "'if' needs 'then'"))
            elif op in ("repeat", "for_each"):
                mx = st.get("max")
                if not isinstance(mx, int) or isinstance(mx, bool) or not 1 <= mx <= MAX_REPEAT:
                    issues.append(Issue("POLICY", p + ".max", f"loop bound 'max' must be an integer 1..{MAX_REPEAT}"))
                    mx = MAX_REPEAT
                var = st.get("var", "")
                if not NAME_RE.match(str(var)):
                    issues.append(Issue("SYNTAX", p + ".var", f"bad loop variable {var!r}"))
                if op == "repeat":
                    expr_type(st.get("count"), p + ".count", "number")
                    vt = "number"
                else:
                    expr_type(st.get("list"), p + ".list", "list")
                    vt = "any"
                env.push()
                env.define(var, vt)
                walk(st.get("body"), p + ".body", depth + 1, mult * mx)
                env.pop()
            elif op == "append":
                name = st.get("var", "")
                t = env.lookup(name)
                if t is None:
                    issues.append(Issue("INVALID_ARGUMENT", p, f"append to undefined list {name!r}"))
                elif not _compatible("list", t):
                    issues.append(Issue("INVALID_ARGUMENT", p, f"append target {name!r} is {t}, not a list"))
                expr_type(st.get("expr"), p + ".expr")
            elif op == "assert":
                expr_type(st.get("cond"), p + ".cond", "bool")
                if not isinstance(st.get("code", ""), str) or not re.match(r"^[A-Z][A-Z0-9_]{0,40}$", st.get("code", "X")):
                    issues.append(Issue("SYNTAX", p + ".code", "assert code must be UPPER_SNAKE"))
            elif op == "output":
                if not NAME_RE.match(str(st.get("key", ""))):
                    issues.append(Issue("SYNTAX", p + ".key", "bad output key"))
                expr_type(st.get("expr"), p + ".expr")
            else:
                issues.append(Issue("SYNTAX", p + ".op", f"unknown op {op!r} (let, call, if, repeat, for_each, append, assert, output)"))

    walk(steps, "$.steps", 1, 1)
    if stats["statements"] > MAX_STATEMENTS:
        issues.append(Issue("POLICY", "$.steps", f"{stats['statements']} statements > {MAX_STATEMENTS}"))
    if stats["call_sites"] > MAX_CALL_SITES:
        issues.append(Issue("POLICY", "$.steps", f"{stats['call_sites']} primitive call sites > {MAX_CALL_SITES}"))
    if stats["max_unit_cost"] > max_units:
        issues.append(Issue("POLICY", "$.steps", f"worst-case units {stats['max_unit_cost']} > limit {max_units}"))
    if stats["max_vehicles"] > max_vehicles:
        issues.append(Issue("POLICY", "$.steps", f"worst-case vehicles {stats['max_vehicles']} > limit {max_vehicles}"))
    stats["primitives"] = sorted(stats["primitives"])
    stats["capabilities"] = sorted(stats["capabilities"])
    return ValidationResult(not issues, issues, stats)


# =====================================================================
# TRANSLATION TO SQF
# =====================================================================
def sqf_str(s: str) -> str:
    return '"' + str(s).replace('"', '""') + '"'


def sqf_value(v) -> str:
    """Python literal value -> SQF literal (used for parameters)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise DSLError("non-finite number")
        return repr(int(v)) if float(v).is_integer() else repr(round(float(v), 4))
    if isinstance(v, str):
        return sqf_str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(sqf_value(x) for x in v) + "]"
    if v is None:
        return "nil"
    raise DSLError(f"cannot pass {type(v).__name__} to SQF")


_BIN_SQF = {"and": "&&", "or": "||", "==": "isEqualTo", "!=": "isNotEqualTo"}


def expr_sqf(node) -> str:
    k = node[0]
    if k == "num":
        return sqf_value(node[1])
    if k == "str":
        return sqf_str(node[1])
    if k == "bool":
        return "true" if node[1] else "false"
    if k == "list":
        return "[" + ", ".join(expr_sqf(x) for x in node[1]) + "]"
    if k == "input":
        return f"_i_{node[1]}"
    if k == "var":
        return f"_v_{node[1]}"
    if k == "field":
        return f"([{expr_sqf(node[1])}, {sqf_str(node[2])}] call AIZ3_fnc_get)"
    if k == "call":
        tmpl = EXPR_FUNCTIONS[node[1]][2]
        return tmpl.format(*[expr_sqf(a) for a in node[2]])
    if k == "un":
        return f"(!({expr_sqf(node[2])}))" if node[1] == "not" else f"(-({expr_sqf(node[2])}))"
    if k == "bin":
        op = node[1]
        # ==/!= : numbers compare by value with isEqualTo too; strings case-sensitive (documented)
        return f"(({expr_sqf(node[2])}) {_BIN_SQF.get(op, op)} ({expr_sqf(node[3])}))"
    raise DSLError(f"cannot translate {k}")


def translate(impl: dict, inputs: dict[str, str]) -> str:
    """Translate a VALIDATED program into an SQF code block body."""
    lines = ['params ["_in"];']
    for name in inputs:
        lines.append(f"private _i_{name} = [_in, {sqf_str(name)}] call AIZ3_fnc_get;")
    loop_vars: list[str] = []

    def step_key(sid):
        if not loop_vars:
            return sqf_str(sid)
        fmt = sid + "".join("/%" + str(i + 1) for i in range(len(loop_vars)))
        return f"(format [{sqf_str(fmt)}, {', '.join('_ix_' + v for v in loop_vars)}])"

    def emit(block, ind):
        pad = "    " * ind
        for st in block:
            op = st["op"]
            if op == "let":
                lines.append(f"{pad}private _v_{st['var']} = {expr_sqf(parse_expr(st['expr']))};")
            elif op == "call":
                c = PRIMITIVES[st["primitive"]]
                args = [step_key(st["id"])]
                for a in c["args"]:
                    if a["name"] in st.get("args", {}):
                        args.append(expr_sqf(parse_expr(st["args"][a["name"]])))
                    else:
                        args.append(sqf_value(a.get("default")))
                call = f"[{', '.join(args)}] call {c['sqf']}"
                lines.append(f"{pad}private _v_{st['out']} = {call};" if st.get("out") else f"{pad}{call};")
            elif op == "if":
                lines.append(f"{pad}if ({expr_sqf(parse_expr(st['cond']))}) then {{")
                emit(st["then"], ind + 1)
                if st.get("else"):
                    lines.append(f"{pad}}} else {{")
                    emit(st["else"], ind + 1)
                lines.append(f"{pad}}};")
            elif op == "repeat":
                v = st["var"]
                cnt = f"((floor ({expr_sqf(parse_expr(st['count']))})) min {int(st['max'])})"
                lines.append(f'{pad}for "_ix_{v}" from 0 to ({cnt} - 1) do {{')
                lines.append(f"{pad}    private _v_{v} = _ix_{v};")
                loop_vars.append(v)
                emit(st["body"], ind + 1)
                loop_vars.pop()
                lines.append(f"{pad}}};")
            elif op == "for_each":
                v = st["var"]
                lines.append(f"{pad}{{")
                lines.append(f"{pad}    private _v_{v} = _x;")
                lines.append(f"{pad}    private _ix_{v} = _forEachIndex;")
                loop_vars.append(v)
                emit(st["body"], ind + 1)
                loop_vars.pop()
                lines.append(f"{pad}}} forEach (({expr_sqf(parse_expr(st['list']))}) select [0, {int(st['max'])}]);")
            elif op == "append":
                lines.append(f"{pad}_v_{st['var']} pushBack ({expr_sqf(parse_expr(st['expr']))});")
            elif op == "assert":
                lines.append(f"{pad}[{expr_sqf(parse_expr(st['cond']))}, {sqf_str(st['code'])}, "
                             f"{sqf_str(st.get('message', st['code']))}, \"assert\"] call AIZ3_fnc_assert;")
            elif op == "output":
                lines.append(f"{pad}[{sqf_str(st['key'])}, {expr_sqf(parse_expr(st['expr']))}] call AIZ3_fnc_out;")
    emit(impl["steps"], 0)
    return "\n".join(lines)


def action_command(action_id: str, skill_id: str, version: int, body: str, params: dict) -> str:
    """Full command file text that runs one action through the engine ledger."""
    pairs = "[" + ", ".join(f"[{sqf_str(k)}, {sqf_value(v)}]" for k, v in params.items()) + "]"
    indented = "\n".join("    " + ln for ln in body.splitlines())
    return (f"[{sqf_str(action_id)}, {sqf_str(skill_id)}, {int(version)}, {{\n{indented}\n}}, {pairs}]"
            f" call AIZ3_fnc_runAction;\n")


# =====================================================================
# PYTHON INTERPRETER (offline logic tests / simulator - same semantics)
# =====================================================================
class PrimitiveFailure(Exception):
    def __init__(self, category, code, message, step=""):
        super().__init__(f"{category}/{code}: {message}")
        self.category, self.code, self.message, self.step = category, code, message, step

    def as_list(self):
        return [self.category, self.code, self.message, self.step]


def _pos3(p):
    if not isinstance(p, (list, tuple)) or len(p) < 2:
        raise PrimitiveFailure("INVALID_ARGUMENT", "BAD_POSITION", f"expected [x,y] got {p!r}")
    return [float(p[0]), float(p[1]), 0.0]


def _offset(p, d, b):
    p = _pos3(p)
    return [p[0] + d * math.sin(math.radians(b)), p[1] + d * math.cos(math.radians(b)), 0.0]


def _bearing(a, b):
    a, b = _pos3(a), _pos3(b)
    return (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360


class Interpreter:
    def __init__(self, impl, inputs: dict, prim_call: Callable[[str, str, dict], dict],
                 players_center: Callable[[], list] = lambda: [0, 0, 0]):
        self.impl, self.inputs, self.prim_call, self.pc = impl, inputs, prim_call, players_center
        self.outputs: dict[str, Any] = {}

    def ev(self, node, scope):
        k = node[0]
        if k in ("num", "str", "bool"):
            return node[1]
        if k == "list":
            return [self.ev(x, scope) for x in node[1]]
        if k == "input":
            if node[1] not in self.inputs:
                raise PrimitiveFailure("RUNTIME", "MISSING_FIELD", f"record has no field '{node[1]}'")
            return self.inputs[node[1]]
        if k == "var":
            for s in reversed(scope):
                if node[1] in s:
                    return s[node[1]]
            raise PrimitiveFailure("RUNTIME", "UNDEFINED", node[1])
        if k == "field":
            rec = self.ev(node[1], scope)
            if not isinstance(rec, dict):
                raise PrimitiveFailure("RUNTIME", "BAD_RECORD", f"field '{node[2]}' requested from a non-record value")
            if node[2] not in rec:
                raise PrimitiveFailure("RUNTIME", "MISSING_FIELD", f"record has no field '{node[2]}'")
            return rec[node[2]]
        if k == "call":
            a = [self.ev(x, scope) for x in node[2]]
            f = node[1]
            if f == "offset":
                return _offset(*a)
            if f == "distance":
                p, q = _pos3(a[0]), _pos3(a[1])
                return math.hypot(p[0] - q[0], p[1] - q[1])
            if f == "bearing":
                return _bearing(*a)
            if f == "players_center":
                return list(self.pc())
            if f == "min":
                return min(a)
            if f == "max":
                return max(a)
            if f == "clamp":
                return min(max(a[0], a[1]), a[2])
            if f == "round":
                return math.floor(a[0] + 0.5)
            if f == "floor":
                return math.floor(a[0])
            if f == "abs":
                return abs(a[0])
            if f == "norm_bearing":
                return ((a[0] % 360) + 360) % 360
            if f == "len":
                return len(a[0])
            if f == "item":
                if not isinstance(a[0], list) or not 0 <= a[1] < len(a[0]):
                    raise PrimitiveFailure("RUNTIME", "INDEX_OUT_OF_RANGE", f"index {a[1]}")
                return a[0][int(a[1])]
            if f == "str":
                return json.dumps(a[0]) if not isinstance(a[0], str) else a[0]
            raise PrimitiveFailure("RUNTIME", "BAD_FUNCTION", f)
        if k == "un":
            v = self.ev(node[2], scope)
            return (not v) if node[1] == "not" else -v
        if k == "bin":
            op, l, r = node[1], self.ev(node[2], scope), self.ev(node[3], scope)
            if op == "and":
                return bool(l) and bool(r)
            if op == "or":
                return bool(l) or bool(r)
            if op == "==":
                return l == r
            if op == "!=":
                return l != r
            if op == "<":
                return l < r
            if op == "<=":
                return l <= r
            if op == ">":
                return l > r
            if op == ">=":
                return l >= r
            if op == "+":
                return l + r
            if op == "-":
                return l - r
            if op == "*":
                return l * r
            if op == "/":
                if r == 0:
                    raise PrimitiveFailure("RUNTIME", "DIV_ZERO", "division by zero")
                return l / r
            if op == "%":
                return math.fmod(l, r)
        raise PrimitiveFailure("RUNTIME", "BAD_NODE", k)

    def run(self):
        self._block(self.impl["steps"], [dict()], [])
        return self.outputs

    def _block(self, block, scope, loop_ix):
        for st in block:
            op = st["op"]
            if op == "let":
                scope[-1][st["var"]] = self.ev(parse_expr(st["expr"]), scope)
            elif op == "call":
                key = st["id"] + "".join(f"/{i}" for i in loop_ix)
                args = {k: self.ev(parse_expr(v), scope) for k, v in st.get("args", {}).items()}
                res = self.prim_call(st["primitive"], key, args)
                if st.get("out"):
                    scope[-1][st["out"]] = res
            elif op == "if":
                if self.ev(parse_expr(st["cond"]), scope):
                    self._block(st["then"], scope + [{}], loop_ix)
                elif st.get("else"):
                    self._block(st["else"], scope + [{}], loop_ix)
            elif op == "repeat":
                n = min(int(math.floor(self.ev(parse_expr(st["count"]), scope))), int(st["max"]))
                for i in range(max(0, n)):
                    self._block(st["body"], scope + [{st["var"]: i}], loop_ix + [i])
            elif op == "for_each":
                lst = self.ev(parse_expr(st["list"]), scope)[: int(st["max"])]
                for i, v in enumerate(lst):
                    self._block(st["body"], scope + [{st["var"]: v}], loop_ix + [i])
            elif op == "append":
                for s in reversed(scope):
                    if st["var"] in s:
                        s[st["var"]].append(self.ev(parse_expr(st["expr"]), scope))
                        break
            elif op == "assert":
                if not self.ev(parse_expr(st["cond"]), scope):
                    raise PrimitiveFailure("POSTCONDITION", st["code"], st.get("message", st["code"]), "assert")
            elif op == "output":
                self.outputs[st["key"]] = self.ev(parse_expr(st["expr"]), scope)
