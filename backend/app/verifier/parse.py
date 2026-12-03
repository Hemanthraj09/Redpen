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
TOKEN = re.compile(r"\d+(?:\.\d+)?|sqrt|pi|[a-zA-Z]|\*\*|[+*/^()-]")
TRANSFORMS = (auto_number, rationalize, convert_xor, implicit_multiplication)
RESERVED_NAMES = {"sqrt", "pi", "or", "and"}


def normalize_math_symbols(text: str) -> str:
    """Translate unicode operators, pi, radicals and stray LaTeX syntax into ASCII grammar.

    Purely syntactic notation conversion: never repairs or alters mathematical meaning.
    """
    text = text.translate(OPERATORS)
    # Unwrap simple LaTeX wrappers that local vision models occasionally emit in normalized fields.
    text = re.sub(r"\\left\s*([(\[{|])", r"\1", text)
    text = re.sub(r"\\right\s*([)\]}|])", r"\1", text)
    for _ in range(3):
        updated = re.sub(r"\\boxed\{([^{}]+)\}", r"\1", text)
        updated = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", updated)
        updated = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", updated)
        if updated == text:
            break
        text = updated
    text = re.sub(r"\\(?:times|cdot)\b", "*", text)
    text = re.sub(r"\\div\b", "/", text)
    text = re.sub(r"\\pm\b", "±", text)
    text = re.sub(r"\\pi\b", "(pi)", text)
    # Parenthesise unicode pi so 2πx and π^2 keep unambiguous implicit-multiplication boundaries.
    text = text.replace("π", "(pi)")
    text = re.sub(r"√\s*(\d+(?:\.\d+)?|[A-Za-z])", r"sqrt(\1)", text)
    text = re.sub(r"√\s*\(", "sqrt(", text)
    # Split jammed root alternatives like "x=20orx=8" without touching ordinary identifiers.
    text = re.sub(r"(?<=[\d)])or(?=[a-zA-Z]\s*=)", " or ", text)
    return text


def pi_override(text: str) -> str | None:
    """Return an explicit textbook pi approximation stated in the problem (e.g. '22/7' or '3.14')."""
    cleaned = normalize_math_symbols(text).replace("(pi)", "pi")
    match = re.search(r"(?<![a-zA-Z])pi\s*[=≈]\s*\(?\(?(22)\)?\s*/\s*\(?(7)\)?\)?", cleaned, re.I)
    if match:
        return "22/7"
    if re.search(r"(?<![a-zA-Z])pi\s*[=≈]\s*3\.14\b", cleaned, re.I):
        return "3.14"
    return None


@dataclass(frozen=True)
class Line:
    kind: Kind
    branches: tuple[Branch, ...]
    variable: sp.Symbol


def variable_for(text: str) -> sp.Symbol:
    names = set(re.findall(r"[A-Za-z]+", normalize_math_symbols(text))) - RESERVED_NAMES
    if len(names) > 1 or any(len(name) != 1 for name in names):
        raise ValueError("Expected one variable")
    return sp.Symbol(next(iter(names), "x"), real=True)


def parse_expression(text: str, variable: sp.Symbol) -> sp.Expr:
    text = normalize_math_symbols(text.strip())
    if not text or len(text) > 400 or "//" in text:
        raise ValueError("Unsupported expression")

    # parse_expr uses eval internally; validate every token before calling it.
    # https://docs.sympy.org/latest/modules/parsing.html#sympy.parsing.sympy_parser.parse_expr
    tokens = TOKEN.findall(text)
    if "".join(tokens) != re.sub(r"\s+", "", text):
        raise ValueError("Unsupported symbol")
    for token in tokens:
        if token.isalpha() and token not in {variable.name, "sqrt", "pi"}:
            raise ValueError("Unexpected name")
        if len(token) > 32:
            raise ValueError("Number too large")
    if re.search(r"\d\s+\d", text):
        raise ValueError("Missing operator")
    allowed = {name: getattr(sp, name) for name in ("Integer", "Float", "Rational", "Pow", "Add", "Mul")}
    allowed["__builtins__"] = {}
    expr = parse_expr(
        text, local_dict={variable.name: variable, "sqrt": sp.sqrt, "pi": sp.pi},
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
    cleaned = normalize_math_symbols(text.strip())
    alternatives = re.split(r"\s*(?:,|\bor\b|\band\b)\s*", cleaned)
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
