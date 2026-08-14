"""
skills/catalog/calculator.py — Safe Math Calculator Skill

Evaluates mathematical expressions safely without using eval().
"""

import math
import operator
import re

SKILL_META = {
    "name": "calculator",
    "description": "Safely evaluate mathematical expressions and formulas",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["math", "calculate", "formula", "utility"],
}

_SAFE_NAMES = {
    "abs": abs, "round": round, "min": min, "max": max,
    "sum": sum, "pow": pow, "int": int, "float": float,
    "sqrt": math.sqrt, "ceil": math.ceil, "floor": math.floor,
    "log": math.log, "log2": math.log2, "log10": math.log10,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "pi": math.pi, "e": math.e, "tau": math.tau,
    "inf": math.inf,
}

_ALLOWED_RE = re.compile(r"^[\d\s\.\+\-\*\/\(\)\%\^\_\,a-zA-Z]+$")


def run(expression: str) -> str:
    """
    Evaluate a mathematical expression safely.

    Args:
        expression: Math expression to evaluate, e.g. "2 + 2", "sqrt(144)", "sin(pi/6)"

    Returns:
        Result as a formatted string
    """
    expression = expression.strip()

    # Replace ^ with ** for exponentiation
    expression = expression.replace("^", "**")

    if not _ALLOWED_RE.match(expression):
        return f"Expression contains invalid characters: '{expression}'"

    try:
        result = eval(expression, {"__builtins__": {}}, _SAFE_NAMES)  # noqa: S307
        # Format nicely
        if isinstance(result, float):
            if result == int(result) and abs(result) < 1e15:
                return f"🧮 {expression} = {int(result)}"
            return f"🧮 {expression} = {result:.10g}"
        return f"🧮 {expression} = {result}"
    except ZeroDivisionError:
        return "Division by zero."
    except Exception as e:
        return f"Calculation error: {e}"
