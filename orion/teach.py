"""3D models and quizzes (Phase 7b): "show me a 3D model of methane", "quiz me on DBMS normal forms".

Both are data, never code, like cards. A 3D model is one of ORION's own built-in shapes (points and
lines it computes itself); the brain only picks its name. A quiz is plain questions and answers the
brain writes; ORION shuffles the answers, checks them and keeps the score. The windows only draw.
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from orion.speech_text import strip_emoji

Vec = tuple[float, float, float]
MAX_QUESTIONS = 10
MAX_OPTIONS = 4


def _text(value: Any, limit: int) -> str:
    text = " ".join(strip_emoji(str(value)).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


# -- shapes ---------------------------------------------------------------------------------------


def _ring(n: int, radius: float, z: float = 0.0, turn: float = 0.0) -> list[Vec]:
    return [
        (radius * math.cos(turn + 2 * math.pi * i / n), radius * math.sin(turn + 2 * math.pi * i / n), z)
        for i in range(n)
    ]


def _loop(start: int, n: int) -> list[tuple[int, int]]:
    return [(start + i, start + (i + 1) % n) for i in range(n)]


def _prism(n: int, cone: bool = False) -> tuple[list[Vec], list[tuple[int, int]]]:
    bottom = _ring(n, 1.0, -1.0)
    if cone:
        return [*bottom, (0.0, 0.0, 1.2)], [*_loop(0, n), *[(i, n) for i in range(n)]]
    top = _ring(n, 1.0, 1.0)
    return [*bottom, *top], [*_loop(0, n), *_loop(n, n), *[(i, i + n) for i in range(n)]]


def _sphere(rings: int = 7, sides: int = 16) -> tuple[list[Vec], list[tuple[int, int]]]:
    points, edges = [], []
    for r in range(1, rings + 1):
        lat = math.pi * r / (rings + 1) - math.pi / 2
        start = len(points)
        points += _ring(sides, math.cos(lat), math.sin(lat))
        edges += _loop(start, sides)
    for s in range(sides):  # meridians
        edges += [((r - 1) * sides + s, r * sides + s) for r in range(1, rings)]
    return points, edges


def _torus(major: int = 16, minor: int = 8) -> tuple[list[Vec], list[tuple[int, int]]]:
    points, edges = [], []
    for i in range(major):
        a = 2 * math.pi * i / major
        for j in range(minor):
            b = 2 * math.pi * j / minor
            r = 1.0 + 0.4 * math.cos(b)
            points.append((r * math.cos(a), r * math.sin(a), 0.4 * math.sin(b)))
    for i in range(major):
        for j in range(minor):
            here = i * minor + j
            edges += [(here, i * minor + (j + 1) % minor), (here, ((i + 1) % major) * minor + j)]
    return points, edges


def _helix() -> tuple[list[Vec], list[tuple[int, int]]]:
    """DNA: two strands and the base pairs between them."""
    points, edges, n = [], [], 28
    for i in range(n):
        a, z = i * 0.45, -1.6 + 3.2 * i / (n - 1)
        points += [(math.cos(a), math.sin(a), z), (math.cos(a + math.pi), math.sin(a + math.pi), z)]
    for i in range(n):
        if i:
            edges += [(2 * i - 2, 2 * i), (2 * i - 1, 2 * i + 1)]
        if i % 2 == 0:
            edges.append((2 * i, 2 * i + 1))
    return points, edges


_TETRA = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
_CUBE = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
_OCTA = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


def _all_close(points: list[Vec], dist: float) -> list[tuple[int, int]]:
    return [
        (i, j)
        for i in range(len(points))
        for j in range(i + 1, len(points))
        if abs(math.dist(points[i], points[j]) - dist) < 1e-6
    ]


# Molecules: (atoms [(element, position)], bonds [(i, j, order)]). Positions in ångström-ish units.
_T = 1.0 / math.sqrt(3)
MOLECULES: dict[str, tuple[list[tuple[str, Vec]], list[tuple[int, int, int]]]] = {
    "water": ([("O", (0, 0, 0)), ("H", (0.76, 0.59, 0)), ("H", (-0.76, 0.59, 0))], [(0, 1, 1), (0, 2, 1)]),
    "carbon dioxide": ([("C", (0, 0, 0)), ("O", (1.16, 0, 0)), ("O", (-1.16, 0, 0))], [(0, 1, 2), (0, 2, 2)]),
    "methane": (
        [("C", (0, 0, 0)), *[("H", (1.09 * x * _T, 1.09 * y * _T, 1.09 * z * _T)) for x, y, z in _TETRA]],
        [(0, i, 1) for i in range(1, 5)],
    ),
    "ammonia": (
        [("N", (0, 0, 0.12)), *[("H", (0.94 * math.cos(a), 0.94 * math.sin(a), -0.27)) for a in (0, 2.094, 4.189)]],
        [(0, i, 1) for i in range(1, 4)],
    ),
    "oxygen": ([("O", (-0.6, 0, 0)), ("O", (0.6, 0, 0))], [(0, 1, 2)]),
    "nitrogen": ([("N", (-0.55, 0, 0)), ("N", (0.55, 0, 0))], [(0, 1, 3)]),
    "ethene": (
        [
            ("C", (-0.67, 0, 0)),
            ("C", (0.67, 0, 0)),
            ("H", (-1.23, 0.92, 0)),
            ("H", (-1.23, -0.92, 0)),
            ("H", (1.23, 0.92, 0)),
            ("H", (1.23, -0.92, 0)),
        ],
        [(0, 1, 2), (0, 2, 1), (0, 3, 1), (1, 4, 1), (1, 5, 1)],
    ),
    "benzene": (
        [*[("C", p) for p in _ring(6, 1.4)], *[("H", p) for p in _ring(6, 2.48)]],
        [*[(i, (i + 1) % 6, 2 if i % 2 == 0 else 1) for i in range(6)], *[(i, i + 6, 1) for i in range(6)]],
    ),
}
ALIASES = {
    "h2o": "water",
    "co2": "carbon dioxide",
    "ch4": "methane",
    "nh3": "ammonia",
    "o2": "oxygen",
    "n2": "nitrogen",
    "c2h4": "ethene",
    "ethylene": "ethene",
    "c6h6": "benzene",
    "dna": "dna helix",
    "double helix": "dna helix",
    "dna double helix": "dna helix",
    "box": "cube",
    "cuboid": "cube",
    "ball": "sphere",
    "globe": "sphere",
    "donut": "torus",
    "doughnut": "torus",
    "triangular prism": "prism",
    "square pyramid": "pyramid",
    "cylinder": "cylinder",
}


def _shape(name: str) -> tuple[list[Vec], list[tuple[int, int]]] | None:
    if name == "cube":
        return [tuple(float(v) for v in p) for p in _CUBE], _all_close([tuple(map(float, p)) for p in _CUBE], 2.0)
    if name == "tetrahedron":
        pts = [tuple(float(v) for v in p) for p in _TETRA]
        return pts, _all_close(pts, math.sqrt(8))
    if name == "octahedron":
        pts = [tuple(float(v) for v in p) for p in _OCTA]
        return pts, _all_close(pts, math.sqrt(2))
    if name == "pyramid":
        base = [(-1.0, -1.0, -0.8), (1.0, -1.0, -0.8), (1.0, 1.0, -0.8), (-1.0, 1.0, -0.8)]
        return [*base, (0.0, 0.0, 1.0)], [*_loop(0, 4), *[(i, 4) for i in range(4)]]
    if name == "prism":
        return _prism(3)
    if name == "cylinder":
        return _prism(20)
    if name == "cone":
        return _prism(20, cone=True)
    if name == "sphere":
        return _sphere()
    if name == "torus":
        return _torus()
    if name == "dna helix":
        return _helix()
    return None


SHAPES = ("cube", "tetrahedron", "octahedron", "pyramid", "prism", "cylinder", "cone", "sphere", "torus", "dna helix")


def known_models() -> list[str]:
    return [*SHAPES, *MOLECULES]


def build_model(name: str) -> dict | None:
    """A 3D model card: {"kind": "model", "title", "points": [[x,y,z]], "edges": [[i,j,order]], "atoms": [str]}."""
    key = " ".join(re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split())
    before = None
    while before != key:  # "a 3d model of the methane molecule" -> "methane"
        before = key
        for filler in ("a ", "an ", "the ", "model of ", "3d ", "molecule of ", "shape of ", "of "):
            key = key.removeprefix(filler)
    key = key.removesuffix(" molecule").removesuffix(" shape").removesuffix(" model")
    key = ALIASES.get(key, key)
    if key in MOLECULES:
        atoms, bonds = MOLECULES[key]
        points = [list(p) for _e, p in atoms]
        return _fit(
            {
                "kind": "model",
                "title": key.title(),
                "points": points,
                "edges": [list(b) for b in bonds],
                "atoms": [e for e, _p in atoms],
            }
        )
    shape = _shape(key)
    if shape is None:
        return None
    points, edges = shape
    return _fit(
        {
            "kind": "model",
            "title": key.title(),
            "points": [list(p) for p in points],
            "edges": [[a, b, 1] for a, b in edges],
            "atoms": [],
        }
    )


def _fit(model: dict) -> dict:
    """Centre the model and scale it to fit a unit sphere."""
    pts = model["points"]
    centre = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
    pts = [[p[i] - centre[i] for i in range(3)] for p in pts]
    size = max(math.sqrt(sum(v * v for v in p)) for p in pts) or 1.0
    model["points"] = [[round(v / size, 4) for v in p] for p in pts]
    return model


def rotate(point: list[float], yaw: float, pitch: float) -> Vec:
    x, y, z = point
    x, y = x * math.cos(yaw) - y * math.sin(yaw), x * math.sin(yaw) + y * math.cos(yaw)
    y, z = y * math.cos(pitch) - z * math.sin(pitch), y * math.sin(pitch) + z * math.cos(pitch)
    return x, y, z


def project(point: Vec, size: float, distance: float = 3.2) -> tuple[float, float, float]:
    """Perspective onto a square of `size` pixels: (x, y, depth); depth > 0 is nearer."""
    x, y, z = point
    scale = size * 0.36 * distance / (distance - y)
    return size / 2 + x * scale, size / 2 - z * scale, y


# -- quizzes ----------------------------------------------------------------------------------------


@dataclass
class Question:
    text: str
    options: list[str]
    answer: int  # index into options


def parse_quiz(questions: str, shuffle: Callable[[list], None] = random.shuffle) -> list[Question]:
    """One question per line: 'question | right answer | wrong answer | wrong answer'."""
    out: list[Question] = []
    for line in re.split(r"\n|;;", questions or ""):
        parts = [p.strip() for p in line.split("|")]
        parts = [re.sub(r"^\s*(?:\d+[.)]|[A-D][.)]|q:|-)\s*", "", p, flags=re.IGNORECASE).strip() for p in parts]
        parts = [p for p in parts if p]
        if len(parts) < 3:
            continue
        text, right, wrong = (
            _text(parts[0], 200),
            _text(parts[1], 90),
            [_text(p, 90) for p in parts[2 : MAX_OPTIONS + 1]],
        )
        wrong = [w for w in dict.fromkeys(wrong) if w.lower() != right.lower()]
        if not wrong:
            continue
        options = [right, *wrong]
        shuffle(options)
        out.append(Question(text, options, options.index(right)))
        if len(out) >= MAX_QUESTIONS:
            break
    return out


@dataclass
class Quiz:
    topic: str
    questions: list[Question]
    answers: dict[int, int] = field(default_factory=dict)  # question -> chosen option

    def card(self) -> dict:
        return {
            "kind": "quiz",
            "title": self.topic,
            "questions": [{"q": q.text, "options": q.options} for q in self.questions],
        }

    def answer(self, question: int, option: int) -> tuple[bool, int] | None:
        """Your click. (right?, the right option), or None if it doesn't count (already answered, out of range)."""
        if not (0 <= question < len(self.questions)) or question in self.answers:
            return None
        q = self.questions[question]
        if not (0 <= option < len(q.options)):
            return None
        self.answers[question] = option
        return option == q.answer, q.answer

    @property
    def score(self) -> int:
        return sum(1 for i, o in self.answers.items() if self.questions[i].answer == o)

    @property
    def done(self) -> bool:
        return len(self.answers) == len(self.questions)


def clean_scene(kind: str, data: Any) -> dict | None:
    """The windows' check on a 3D model or a quiz (they never draw anything else)."""
    if not isinstance(data, dict):
        return None
    if kind == "model":
        points, edges = data.get("points"), data.get("edges")
        if not isinstance(points, list) or not isinstance(edges, list) or not 2 <= len(points) <= 400:
            return None
        pts = []
        for p in points:
            if not (isinstance(p, list) and len(p) == 3 and all(isinstance(v, int | float) and abs(v) <= 2 for v in p)):
                return None
            pts.append([float(v) for v in p])
        good = []
        for e in edges[:1200]:
            if isinstance(e, list) and len(e) == 3 and all(isinstance(v, int) for v in e):
                a, b, order = e
                if 0 <= a < len(pts) and 0 <= b < len(pts) and 1 <= order <= 3:
                    good.append([a, b, order])
        atoms = [str(a)[:2] for a in (data.get("atoms") or [])][: len(pts)]
        return {"title": _text(data.get("title", ""), 60), "points": pts, "edges": good, "atoms": atoms}
    if kind == "quiz":
        qs = []
        for q in (data.get("questions") or [])[:MAX_QUESTIONS]:
            if isinstance(q, dict) and isinstance(q.get("options"), list) and 2 <= len(q["options"]) <= MAX_OPTIONS:
                qs.append({"q": _text(q.get("q", ""), 200), "options": [_text(o, 90) for o in q["options"]]})
        return {"title": _text(data.get("title", ""), 60), "questions": qs} if qs else None
    return None


class Teacher:
    """The tools. `show(kind, data)` puts a model or a quiz on screen."""

    def __init__(self, show: Callable[[str, dict], None] | None = None) -> None:
        self.show = show or (lambda _kind, _data: None)
        self.quiz: Quiz | None = None
        self.missed: Quiz | None = None  # the questions you got wrong in the last quiz, for a retry
        self.on_finished: Callable[[str], None] = lambda _text: None

    def show_3d_model(self, name: str) -> str:
        """Show a 3D model the user can turn with the mouse: a shape (cube, pyramid, sphere, cone, cylinder, torus,
        prism, tetrahedron, octahedron), a molecule (water, carbon dioxide, methane, ammonia, oxygen, nitrogen,
        ethene, benzene) or a DNA helix."""
        model = build_model(name)
        if model is None:
            return f"ORION has no 3D model of '{name}'. It has: {', '.join(known_models())}."
        self.show("model", model)
        return f"A 3D model of {model['title'].lower()} is on screen; drag it to turn it."

    def start_quiz(self, topic: str, questions: str) -> str:
        """Put a quiz on screen that the user answers by clicking. Write 3-6 questions, one per line, each as
        'question | the right answer | a wrong answer | another wrong answer'. ORION shuffles and marks them."""
        parsed = parse_quiz(questions)
        if not parsed:
            return "No usable questions. Write each as 'question | right answer | wrong answer | wrong answer'."
        self.quiz = Quiz(_text(topic or "Quiz", 60), parsed)
        self.show("quiz", self.quiz.card())
        return f"A {len(parsed)}-question quiz on {self.quiz.topic} is on screen. Don't give the answers away."

    def answered(self, question: int, option: int) -> dict | None:
        """A click in the quiz window. Returns what to show: {"question", "right", "answer", "score", "done"}."""
        quiz = self.quiz
        if quiz is None:
            return None
        result = quiz.answer(question, option)
        if result is None:
            return None
        right, answer = result
        reply = {"question": question, "right": right, "answer": answer, "score": quiz.score, "done": quiz.done}
        if quiz.done:
            wrong = [q for i, q in enumerate(quiz.questions) if quiz.answers.get(i) != q.answer]
            self.missed = Quiz(quiz.topic, wrong) if wrong else None
            reply["missed"] = len(wrong)
            total = len(quiz.questions)
            self.on_finished(
                f"You got {quiz.score} out of {total}"
                + (", all right. Well done, sir." if quiz.score == total else ".")
            )
            self.quiz = None
        return reply

    def retry_missed(self) -> bool:
        """Only the questions you got wrong, reshuffled, as a new quiz on screen. False if there are none."""
        if self.missed is None:
            return False
        questions = []
        for q in self.missed.questions:
            options = list(q.options)
            right = options[q.answer]
            random.shuffle(options)
            questions.append(Question(q.text, options, options.index(right)))
        self.quiz, self.missed = Quiz(self.missed.topic, questions), None
        self.show("quiz", self.quiz.card())
        return True
