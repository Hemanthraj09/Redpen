"""Read the small notebook grammar while preserving the student's expression structure."""

import re
from dataclasses import dataclass
from typing import Literal

import sympy as sp
from sympy.parsing.sympy_parser import (
    auto_number, convert_xor, implicit_multiplication, parse_expr, rationalize,
)

Kind = Literal["equation", "chain", "roots"]
Branch = tuple[sp.Expr, ...]
OPERATORS = str.maketrans({"×": "*", "÷": "/", "−": "-", "²": "^2", "³": "^3"})
TOKEN = re.compile(r"\d+(?:\.\d+)?|sqrt|[a-zA-Z]|\*\*|[+*/^()-]")
TRANSFORMS = (auto_number, rationalize, convert_xor, implicit_multiplication)


@dataclass(frozen=True)
class Line:
    kind: Kind
    branches: tuple[Branch, ...]
    variable: sp.Symbol


def variable_for(text: str) -> sp.Symbol:
    names = set(re.findall(r"[A-Za-z]+", text)) - {"sqrt", "or", "and"}
    if len(names) > 1 or any(len(name) != 1 for name in names):
        raise ValueError("Expected one variable")
    return sp.Symbol(next(iter(names), "x"), real=True)


def parse_expression(text: str, variable: sp.Symbol) -> sp.Expr:
    text = text.strip().translate(OPERATORS)
    text = re.sub(r"√\s*(\d+(?:\.\d+)?|[A-Za-z])", r"sqrt(\1)", text)
    text = re.sub(r"√\s*\(", "sqrt(", text)
    if not text or len(text) > 400 or "//" in text:
        raise ValueError("Unsupported expression")

    # parse_expr uses eval internally; validate every token before calling it.
    # https://docs.sympy.org/latest/modules/parsing.html#sympy.parsing.sympy_parser.parse_expr
    tokens = TOKEN.findall(text)
    if "".join(tokens) != re.sub(r"\s+", "", text):
        raise ValueError("Unsupported symbol")
    for token in tokens:
        if token.isalpha() and token not in {variable.name, "sqrt"}:
            raise ValueError("Unexpected name")
        if len(token) > 32:
            raise ValueError("Number too large")
    if re.search(r"\d\s+\d", text):
        raise ValueError("Missing operator")
    allowed = {name: getattr(sp, name) for name in ("Integer", "Float", "Rational", "Pow", "Add", "Mul")}
    allowed["__builtins__"] = {}
    expr = parse_expr(
        text, local_dict={variable.name: variable, "sqrt": sp.sqrt},
        global_dict=allowed, transformations=TRANSFORMS, evaluate=False,
    )
    if not isinstance(expr, sp.Expr):
        raise ValueError("Expected a mathematical expression")
    # Bound expensive powers before simplification can construct enormous integers.
    for power in expr.atoms(sp.Pow):
        exponent = power.exp
        if exponent.has(sp.Pow) or exponent.free_symbols or abs(exponent) > 128:
            raise ValueError("Unsupported power")
    return expr


def parse_line(text: str, variable: sp.Symbol) -> Line:
    if len(text) > 1000:
        raise ValueError("Line too long")
    alternatives = re.split(r"\s*(?:,|\bor\b|\band\b)\s*", text.strip())
    branches: list[Branch] = []
    for alternative in alternatives:
        if "=" not in alternative and len(alternatives) > 1:
            # A comma-separated list can omit the repeated variable after its first root.
            if not branches or any(len(b) != 2 or b[0] is not variable for b in branches):
                raise ValueError("Ambiguous root list")
            alternative = variable.name + "=" + alternative
        if alternative.count("±") > 1:
            raise ValueError("Ambiguous plus/minus")
        choices = [alternative.replace("±", sign) for sign in ("+", "-")] if "±" in alternative else [alternative]
        for choice in choices:
            parts = tuple(parse_expression(part, variable) for part in choice.split("="))
            if len(parts) < 2:
                raise ValueError("Expected an equality")
            branches.append(parts)

    explicit_roots = all(len(b) == 2 and b[0] is variable and not b[1].free_symbols for b in branches)
    if explicit_roots or len(branches) > 1:
        if any(len(b) != 2 for b in branches):
            raise ValueError("Expected alternative equations")
        kind: Kind = "roots"
    elif len(branches[0]) > 2 or not any(e.free_symbols for e in branches[0]):
        kind = "chain"
    else:
        kind = "equation"
    return Line(kind, tuple(branches), variable)
