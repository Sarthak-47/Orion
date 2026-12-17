"""Maths cards: solve, simplify, factor, expand, differentiate, integrate and plot, done exactly by sympy.

The text is never run as code: it is read into Python's syntax tree, every part is checked against a short
list (numbers, one-letter variables, + - * / ^, brackets and a few named functions), and only then turned
into sympy objects by hand. Anything else is refused. The result goes on a card as numbers and text; a
plot is a list of points drawn by ORION's own code.
"""

from __future__ import annotations

import ast
import math
import re
import threading
from dataclasses import dataclass, field

MAX_CHARS = 160
MAX_POWER = 50
TIME_LIMIT = 8.0  # seconds; sympy can take forever on a hard problem
POINTS = 160
TASKS = ("solve", "simplify", "factor", "expand", "differentiate", "integrate", "plot", "evaluate")
VARIABLES = set("xyztnabckmpqrsuvw")
FUNCTIONS = {"sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh", "sqrt", "log", "ln", "exp", "abs"}
CONSTANTS = {"pi", "e", "E"}
TASK_WORDS = {
    "solve": "solve", "roots": "solve", "zeros": "solve", "simplify": "simplify", "factor": "factor",
    "factorise": "factor", "factorize": "factor", "expand": "expand", "differentiate": "differentiate",
    "derivative": "differentiate", "diff": "differentiate", "integrate": "integrate", "integral": "integrate",
    "plot": "plot", "graph": "plot", "draw": "plot", "evaluate": "evaluate", "calculate": "evaluate",
}  # fmt: skip


class MathsError(ValueError):
    pass


@dataclass
class Result:
    task: str
    problem: str
    lines: list[str]  # what the card says, one step per line
    spoken: str
    points: list[tuple[float, float | None]] = field(default_factory=list)  # a plot; None: a gap
    marks: list[tuple[float, float, str]] = field(default_factory=list)  # roots and such on the plot
    x_range: tuple[float, float] = (-10.0, 10.0)


def _prepare(text: str) -> str:
    text = " ".join(str(text).split())
    if len(text) > MAX_CHARS:
        raise MathsError("That's too long for me to work on.")
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**").replace("²", "**2")
    text = text.replace("³", "**3").replace("√", "sqrt")
    names = "|".join(sorted(FUNCTIONS, key=len, reverse=True))
    text = re.sub(rf"\b({names})\s+([a-zA-Z]|\d+(?:\.\d+)?)\b", r"\1(\2)", text)  # sin x -> sin(x)
    text = re.sub(r"(?<=\d)\s*(?=[a-zA-Z(])", "*", text)  # 2x -> 2*x, 3(x+1) -> 3*(x+1)
    text = re.sub(r"\)\s*(?=[\w(])", ")*", text)  # (x+1)(x-1) -> (x+1)*(x-1)
    text = re.sub(r"\b([a-zA-Z])\s*(?=\()", lambda m: m.group(1) + ("*" if m.group(1) in VARIABLES else ""), text)
    text = re.sub(r"\b([a-zA-Z])\s+(?=[a-zA-Z(])", lambda m: m.group(1) + "*", text)  # x y -> x*y
    return text


def _to_sympy(node: ast.AST, sp):
    """Only the parts on the list become sympy objects; everything else is refused."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return sp.Rational(str(node.value)) if isinstance(node.value, float) else sp.Integer(node.value)
    if isinstance(node, ast.Name):
        if node.id in ("pi",):
            return sp.pi
        if node.id in ("e", "E"):
            return sp.E
        if len(node.id) == 1 and node.id in VARIABLES:
            return sp.Symbol(node.id)
        if 1 < len(node.id) <= 4 and set(node.id) <= VARIABLES:  # xy -> x*y
            return sp.Mul(*[sp.Symbol(c) for c in node.id])
        raise MathsError(f"I don't know '{node.id}'. Use one-letter variables like x and y.")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _to_sympy(node.operand, sp)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        a, b = _to_sympy(node.left, sp), _to_sympy(node.right, sp)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return a / b
        if isinstance(node.op, ast.Pow):
            if b.is_number and abs(float(b)) > MAX_POWER:
                raise MathsError("That power is too large.")
            return a**b
        if isinstance(node.op, ast.Mod):
            return sp.Mod(a, b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS:
        if node.keywords or len(node.args) != 1:
            raise MathsError(f"{node.func.id}() takes one value.")
        arg = _to_sympy(node.args[0], sp)
        name = {"ln": "log", "abs": "Abs"}.get(node.func.id, node.func.id)
        if node.func.id == "log":
            return sp.log(arg, 10)
        return getattr(sp, name)(arg)
    raise MathsError("I can only work with numbers, letters like x, + - * / ^, brackets and sin, cos, sqrt, log...")


def parse(text: str):
    """'x^2 - 5x + 6' -> a sympy expression; 'x^2 = 4' -> an equation (left - right)."""
    import sympy as sp

    prepared = _prepare(text)
    if prepared.count("=") > 1 or any(op in prepared for op in ("==", "<", ">", "!")):
        raise MathsError("One equation at a time, with a single '='.")
    sides = prepared.split("=")
    exprs = []
    for side in sides:
        try:
            tree = ast.parse(side.strip() or "0", mode="eval")
        except SyntaxError as exc:
            raise MathsError(f"I couldn't read '{text}' as maths.") from exc
        exprs.append(_to_sympy(tree.body, sp))
    return (exprs[0] - exprs[1], True) if len(exprs) == 2 else (exprs[0], False)


def show(expr) -> str:
    """Plain, readable maths: x**2 -> x^2, no '*' between a number and a letter."""
    import sympy as sp

    text = sp.sstr(expr).replace("**", "^").replace("log(", "ln(")
    text = re.sub(r"(?<![\^.\w])(\d+)\*(?=[a-zA-Z(])", r"\1", text)  # 3*x -> 3x (not x^3*cos)
    text = re.sub(r"\bI\b", "i", text)  # the imaginary unit
    return text.replace("*", "·")


def speakable(text: str) -> str:
    """Maths read aloud: 'x^2 + 3x' -> 'x squared + 3x'."""
    text = re.sub(r"\^2\b", " squared", text)
    text = re.sub(r"\^3\b", " cubed", text)
    text = re.sub(r"\^\(?([\w./-]+)\)?", r" to the power \1", text)
    text = text.replace("sqrt(", "root of (").replace("·", " ").replace("/", " over ")
    return " ".join(text.split())


def _number(value) -> str:
    if not getattr(value, "is_real", True):
        return show(value)
    try:
        f = float(value)
    except (TypeError, ValueError):
        return show(value)
    return f"{f:.6g}"


def _sample(expr, var, lo: float, hi: float) -> list[tuple[float, float | None]]:
    import sympy as sp

    f = sp.lambdify(var, expr, modules=["math"])
    points: list[tuple[float, float | None]] = []
    for i in range(POINTS + 1):
        x = lo + (hi - lo) * i / POINTS
        try:
            y = float(f(x))
            points.append((x, y if math.isfinite(y) and abs(y) < 1e9 else None))
        except (ValueError, ZeroDivisionError, OverflowError, TypeError):
            points.append((x, None))
    return points


def _work(task: str, text: str, x_from: float, x_to: float) -> Result:
    import sympy as sp

    expr, equation = parse(text)
    symbols = sorted(expr.free_symbols, key=lambda s: (s.name != "x", s.name))
    var = symbols[0] if symbols else sp.Symbol("x")
    shown = show(expr) + (" = 0" if equation else "")
    lines = [f"Problem: {text.strip()}"]
    if task == "evaluate":
        if symbols:
            raise MathsError("There are letters in it: say 'solve' or 'simplify' instead.")
        value = sp.nsimplify(expr) if expr.is_rational else expr
        exact, approx = show(sp.simplify(value)), _number(sp.N(expr, 12))
        lines.append(f"= {exact}" + (f" = {approx}" if exact != approx else ""))
        return Result(task, text, lines, f"It's {approx}.")
    if task == "solve":
        roots = sp.solve(sp.Eq(expr, 0), var)
        lines.append(f"Solve {shown} for {var}")
        if not roots:
            lines.append("No solutions.")
            return Result(task, text, lines, "It has no solutions.")
        real = [r for r in roots if r.is_real]

        def approx(r) -> str:
            return f"  (about {_number(sp.N(r))})" if r.is_real and r.is_number and not r.is_Integer else ""

        lines += [f"{var} = {show(r)}{approx(r)}" for r in roots[:8]]
        said = ", ".join(f"{var} = {_number(sp.N(r)) if r.is_real and r.is_number else show(r)}" for r in roots[:4])
        if all(r.is_real is False for r in roots):
            said = "There are no real solutions: " + said
        result = Result(task, text, lines, speakable(f"{said}."))
        if len(symbols) <= 1 and real:
            xs = [float(sp.N(r)) for r in real]
            lo, hi = min(xs), max(xs)
            pad = max(2.0, (hi - lo) * 0.4)
            result.x_range = (lo - pad, hi + pad)
            result.points = _sample(expr, var, *result.x_range)
            result.marks = [(x, 0.0, f"{var} = {_number(x)}") for x in xs[:6]]
        return result
    if task == "plot":
        if equation and "y" in {s.name for s in expr.free_symbols}:
            solved = sp.solve(sp.Eq(expr, 0), sp.Symbol("y"))  # y = x^2 - 4 (or 2y = x) -> the right side
            if len(solved) != 1:
                raise MathsError("Give it as y = something in x.")
            expr, equation = solved[0], False
            symbols = sorted(expr.free_symbols, key=lambda s: (s.name != "x", s.name))
            var = symbols[0] if symbols else sp.Symbol("x")
        if len(symbols) > 1:
            raise MathsError("I can plot one variable at a time, like y = x^2 - 3x.")
        body = expr
        lo, hi = (x_from, x_to) if x_to > x_from else (-10.0, 10.0)
        lines.append(f"y = {show(body)}, for {var} from {_number(lo)} to {_number(hi)}")
        result = Result(task, text, lines, speakable(f"Here's the graph of y = {show(body)}."), x_range=(lo, hi))
        result.points = _sample(body, var, lo, hi)
        try:
            roots = [float(sp.N(r)) for r in sp.solve(body, var) if r.is_real]
            result.marks = [(x, 0.0, f"{_number(x)}") for x in roots if lo <= x <= hi][:6]
        except Exception:
            pass
        return result
    if equation:
        raise MathsError("That's an equation: say 'solve' to find the answer.")
    if task == "simplify":
        out = sp.simplify(expr)
    elif task == "factor":
        out = sp.factor(expr)
    elif task == "expand":
        out = sp.expand(expr)
    elif task == "differentiate":
        out = sp.diff(expr, var)
        lines.append(f"d/d{var} of {show(expr)}")
    elif task == "integrate":
        out = sp.integrate(expr, var)
        lines.append(f"Integral of {show(expr)} d{var}")
        lines.append(f"= {show(out)} + C")
        return Result(task, text, lines, speakable(f"The integral is {show(out)}, plus a constant."))
    else:
        raise MathsError(f"I can {', '.join(TASKS)}.")
    lines.append(f"= {show(out)}")
    return Result(task, text, lines, speakable(f"It's {show(out)}."))


def work(task: str, problem: str, x_from: float = -10.0, x_to: float = 10.0) -> Result:
    """Do one maths task, in a time limit. Raises MathsError with a sentence to say."""
    task = TASK_WORDS.get(task.strip().lower(), task.strip().lower())
    if task not in TASKS:
        raise MathsError(f"I can {', '.join(TASKS)}.")
    import sympy  # noqa: F401 - loaded first (a few seconds the first time), so it doesn't eat the time limit

    box: dict = {}

    def run() -> None:
        try:
            box["result"] = _work(task, problem, float(x_from), float(x_to))
        except MathsError as exc:
            box["error"] = exc
        except Exception as exc:  # sympy giving up on something
            box["error"] = MathsError(f"I couldn't work that out ({type(exc).__name__}).")

    thread = threading.Thread(target=run, daemon=True, name="maths")
    thread.start()
    thread.join(TIME_LIMIT)
    if thread.is_alive():
        raise MathsError("That one is taking too long, so I stopped.")
    if "error" in box:
        raise box["error"]
    return box["result"]


def plot_card(result: Result, title: str = "") -> dict | None:
    from orion.cards import make_card

    extra = {}
    if result.points:
        extra = {
            "points": [[x, y] for x, y in result.points],
            "marks": [[x, y, label] for x, y, label in result.marks],
        }
    kind = "plot" if result.points else "text"
    return make_card(
        kind, title or f"Maths: {result.task}", lines=result.lines, note="Worked out exactly by sympy.", **extra
    )


class Maths:
    """The do_maths tool."""

    def __init__(self, show_card=lambda _card: None) -> None:
        self.show_card = show_card

    def do_maths(self, task: str, problem: str, x_from: float = -10.0, x_to: float = 10.0) -> str:
        """Do maths exactly and show it on a card: task is solve, simplify, factor, expand, differentiate,
        integrate, plot or evaluate; problem is the maths, like 'x^2 - 5x + 6 = 0' or 'sin(x)/x'. Use it for
        every algebra, calculus or graph question; never work it out yourself."""
        try:
            result = work(task, problem, x_from, x_to)
        except MathsError as exc:
            return f"Couldn't do it: {exc}"
        card = plot_card(result)
        if card is not None:
            self.show_card(card)
        steps = " | ".join(result.lines[1:])
        drawn = " The graph is on screen." if result.points else " It's on a card on screen."
        return f"Say it in plain words, no LaTeX or symbols: {result.spoken} (worked: {steps}){drawn}"
