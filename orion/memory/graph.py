"""The knowledge graph in the memory viewer: the people, places and things in what ORION remembers.

Built from your remembered facts by plain rules, with no AI (so nothing new can creep into memory):
named things in a fact (capitalised names, short acronyms like DBMS, dates) become nodes, joined to
"You" (labelled "sister" in "My sister Ananya ...") and to the other things named in the same fact.
Each node keeps the facts that mention it, which the viewer shows when you point at it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

YOU = "You"
MAX_NODES = 36
MONTHS = (
    "january february march april may june july august september october november december "
    "jan feb mar apr jun jul aug sep sept oct nov dec"
).split()
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
RELATIONS = {
    "sister", "brother", "mother", "mom", "mum", "father", "dad", "wife", "husband", "son", "daughter",
    "friend", "girlfriend", "boyfriend", "partner", "boss", "manager", "teacher", "professor", "prof",
    "roommate", "cousin", "uncle", "aunt", "grandmother", "grandfather", "grandma", "grandpa", "colleague",
    "mentor", "doctor", "dog", "cat", "pet",
}  # fmt: skip
# Capitalised only because they start the sentence (or are just words): never a node on their own.
NOT_NAMES = {
    "i", "i'm", "i've", "my", "me", "the", "a", "an", "he", "she", "they", "we", "it", "his", "her", "their",
    "user", "user's", "owner", "prefers", "prefer", "likes", "like", "loves", "love", "hates", "hate",
    "dislikes", "has", "have", "had", "is", "was", "are", "lives", "live", "works", "work", "studies",
    "study", "wants", "want", "uses", "use", "needs", "need", "always", "never", "usually", "sometimes",
    "favourite", "favorite", "birthday", "exam", "on", "in", "at", "for", "to", "from", "and", "or", "but",
    "with", "every", "next", "last", "this", "that", "call", "calls", "goes", "plays", "drinks", "eats",
    "speaks", "reads", "watches", "doesn't", "don't", "does", "do", "not", "no", "yes", "mr", "mrs", "ms", "dr",
} | RELATIONS  # fmt: skip
_TOKEN = re.compile(r"[A-Za-z][A-Za-z'.&-]*|\d{1,4}(?:st|nd|rd|th)?")
_DATE = re.compile(
    r"\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:"
    + "|".join(MONTHS)
    + r")\b|(?:"
    + "|".join(MONTHS)
    + r")\s+\d{1,2}(?:st|nd|rd|th)?\b)",
    re.IGNORECASE,
)


@dataclass
class Node:
    name: str
    facts: list[str] = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0


@dataclass
class Graph:
    nodes: dict[str, Node]
    edges: dict[tuple[str, str], str]  # (a, b) with a < b, or (YOU, b): a label ("sister") or ""


def _clean(token: str) -> str:
    return token.strip(".'-&").removesuffix("'s")


def things_in(fact: str) -> list[tuple[str, str]]:
    """The named things in one fact, with the relation word before each ('sister' for 'Sister Ananya')."""
    found: list[tuple[str, str]] = []
    for m in _DATE.finditer(fact):
        found.append((" ".join(w.capitalize() if w.isalpha() else w for w in m.group(0).split()), ""))
    text = _DATE.sub(" , ", fact)
    tokens = [(m.group(0), m.start()) for m in _TOKEN.finditer(text)]
    run: list[str] = []
    relation = ""
    previous = ""

    def close() -> None:
        nonlocal run
        if run:
            name = " ".join(run)
            if name.lower() not in DAYS:
                found.append((name, relation))
        run = []

    for i, (token, start) in enumerate(tokens):
        word = _clean(token)
        lower = word.lower()
        gap = text[tokens[i - 1][1] + len(tokens[i - 1][0]) : start] if i else ""
        if run and re.search(r"[,;:!?()]|\.\s", gap):
            close()
            relation = ""
        acronym = 2 <= len(word) <= 6 and word.isupper() and word.isalpha()
        named = word[:1].isupper() and lower not in NOT_NAMES and (len(word) > 1)
        if (acronym or named) and lower not in NOT_NAMES:
            if not run:
                relation = previous if previous in RELATIONS else ""
            run.append(word)
        else:
            close()
            relation = ""
        if token.endswith("'s") and run:
            close()  # "Ananya's college": Ananya, then the next name
        previous = lower
    close()
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name, rel in found:
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append((name, rel))
    return out


def build_graph(facts: list[str], max_nodes: int = MAX_NODES) -> Graph:
    mentions: dict[str, Node] = {}
    labels: dict[str, str] = {}
    pairs: dict[tuple[str, str], int] = {}
    for fact in facts:
        things = things_in(fact)
        for name, rel in things:
            key = name.lower()
            node = mentions.setdefault(key, Node(name))
            if fact not in node.facts:
                node.facts.append(fact)
            if rel and not labels.get(key):
                labels[key] = rel
        keys = sorted({n.lower() for n, _r in things})
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                pairs[(a, b)] = pairs.get((a, b), 0) + 1
    kept = sorted(mentions, key=lambda k: (-len(mentions[k].facts), k))[:max_nodes]
    nodes = {YOU: Node(YOU, facts=[])}
    edges: dict[tuple[str, str], str] = {}
    people = {k for k in kept if labels.get(k)}  # "sister Ananya": what's said with her hangs off her
    for key in kept:
        node = mentions[key]
        nodes[node.name] = node
        with_person = any(tuple(sorted((key, p))) in pairs for p in people if p != key)
        if key in people or not with_person:
            edges[(YOU, node.name)] = labels.get(key, "")
    for (a, b), _count in pairs.items():
        if a in kept and b in kept:
            na, nb = mentions[a].name, mentions[b].name
            edges[(na, nb)] = ""
    layout(Graph(nodes, edges))
    return Graph(nodes, edges)


def layout(graph: Graph) -> None:
    """You in the middle; the rest on one ring, or two when there are many (most mentioned inside).
    Things mentioned together sit next to each other. Coordinates are in -1..1."""
    others = [n for n in graph.nodes if n != YOU]
    if not others:
        return
    linked: dict[str, set[str]] = {n: set() for n in others}
    for a, b in graph.edges:
        if a != YOU and b != YOU:
            linked[a].add(b)
            linked[b].add(a)
    # Order: walk each group of linked things together, the most mentioned groups first.
    order: list[str] = []
    for start in sorted(others, key=lambda n: (-len(graph.nodes[n].facts), n)):
        if start in order:
            continue
        stack = [start]
        while stack:
            n = stack.pop(0)
            if n in order:
                continue
            order.append(n)
            stack += sorted(linked[n] - set(order), key=lambda m: (-len(graph.nodes[m].facts), m))
    rings = [order] if len(order) <= 14 else [order[: len(order) // 3], order[len(order) // 3 :]]
    radii = [0.8] if len(rings) == 1 else [0.45, 0.88]
    for ring, radius in zip(rings, radii, strict=True):
        for i, name in enumerate(ring):
            angle = -math.pi / 2 + 2 * math.pi * i / len(ring) + (0.2 if radius < 0.5 else 0.0)
            graph.nodes[name].x = radius * math.cos(angle)
            graph.nodes[name].y = radius * math.sin(angle)
    _relax(graph)


def _relax(graph: Graph, rounds: int = 300) -> None:
    """A few rounds of springs (linked things pull together, all things push apart), You fixed in the
    middle. Same facts, same picture: there is no randomness."""
    names = [n for n in graph.nodes if n != YOU]
    k = 1.6 / math.sqrt(len(names) + 1)
    for step in range(rounds):
        heat = 0.08 * (1 - step / rounds) + 0.004
        move = {n: [0.0, 0.0] for n in names}
        for i, a in enumerate([YOU, *names]):
            na = graph.nodes[a]
            for b in names[i:]:
                if a == b:
                    continue
                nb = graph.nodes[b]
                dx, dy = nb.x - na.x, nb.y - na.y
                d = max(math.hypot(dx, dy), 0.02)
                push = k * k / d
                if b in move:
                    move[b][0] += dx / d * push
                    move[b][1] += dy / d * push
                if a in move:
                    move[a][0] -= dx / d * push
                    move[a][1] -= dy / d * push
        for a, b in graph.edges:
            na, nb = graph.nodes[a], graph.nodes[b]
            dx, dy = nb.x - na.x, nb.y - na.y
            d = max(math.hypot(dx, dy), 0.02)
            pull = d * d / k
            if b in move:
                move[b][0] -= dx / d * pull
                move[b][1] -= dy / d * pull
            if a in move:
                move[a][0] += dx / d * pull
                move[a][1] += dy / d * pull
        for n in names:
            dx, dy = move[n]
            d = math.hypot(dx, dy) or 1.0
            node = graph.nodes[n]
            node.x += dx / d * min(d, heat)
            node.y += dy / d * min(d, heat)
    # Fit into -1..1 around You.
    reach = max((max(abs(graph.nodes[n].x), abs(graph.nodes[n].y)) for n in names), default=1.0) or 1.0
    for n in names:
        graph.nodes[n].x /= reach
        graph.nodes[n].y /= reach
