"""Map cards: where places are, how far apart and in which direction, drawn on a simple grid.

Places are found with Open-Meteo's free place search (the same one the weather uses), so this goes
online and the internet switch applies. The card holds only names and coordinates; the windows draw
dots on a latitude/longitude grid (no map pictures are downloaded). Distances are worked out exactly
(great-circle, as the crow flies), never guessed by the brain.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable

import httpx

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
MAX_PLACES = 6
EARTH_KM = 6371.0
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lon) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def direction(a: tuple[float, float], b: tuple[float, float]) -> str:
    """Which way b is from a: 'north-west'."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    bearing = (math.degrees(math.atan2(y, x)) + 360) % 360
    return COMPASS[int((bearing + 22.5) // 45) % 8]


def split_places(text: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|\band\b|\bto\b|\bfrom\b|\bvs\.?\b|&|\n)\s*", text or "", flags=re.IGNORECASE)
    out = []
    for part in parts:
        name = " ".join(part.split()).strip(" .")
        if name and name.lower() not in {p.lower() for p in out}:
            out.append(name[:60])
    return out[:MAX_PLACES]


def _km(km: float) -> str:
    return f"{km:,.0f} km" if km >= 10 else f"{km:.1f} km"


def map_card(points: list[tuple[str, float, float]], title: str = "") -> dict | None:
    from orion.cards import make_card

    lines = []
    for (n1, la1, lo1), (n2, la2, lo2) in zip(points, points[1:], strict=False):
        km = distance_km((la1, lo1), (la2, lo2))
        lines.append(f"{n2} is {_km(km)} {direction((la1, lo1), (la2, lo2))} of {n1}")
    return make_card(
        "map",
        title or "Map",
        lines=lines,
        places=[[name, lat, lon] for name, lat, lon in points],
        note="As the crow flies. Places found with Open-Meteo.",
    )


class Places:
    """The show_map tool."""

    def __init__(self, show_card=lambda _card: None, find: Callable[[str], dict | None] | None = None) -> None:
        self.show_card = show_card
        self._client: httpx.Client | None = None
        self.find = find or self._find

    def _find(self, name: str) -> dict | None:
        if self._client is None:
            self._client = httpx.Client(timeout=10.0)
        resp = self._client.get(GEOCODE_URL, params={"name": name, "count": 1, "language": "en", "format": "json"})
        resp.raise_for_status()
        results = resp.json().get("results") or []
        return results[0] if results else None

    def show_map(self, places: str, title: str = "") -> str:
        """Show places on a map card with the distance and direction between them (as the crow flies):
        places are names separated by commas, e.g. 'Pune, Mumbai' or 'Delhi, Agra, Jaipur'. Use it for
        'where is', 'how far is X from Y' and 'show me X on a map'."""
        names = split_places(places)
        if not names:
            return "Which places? Name one or more."
        points: list[tuple[str, float, float]] = []
        missing: list[str] = []
        for name in names:
            try:
                found = self.find(name)
            except httpx.HTTPError as exc:
                return f"The place search could not be reached ({type(exc).__name__}). Say so; do not guess."
            if not found or "latitude" not in found:
                missing.append(name)
                continue
            where = ", ".join(x for x in (found.get("name"), found.get("country")) if x)
            points.append((where or name, float(found["latitude"]), float(found["longitude"])))
        if not points:
            return f"I couldn't find {', '.join(missing)}."
        card = map_card(points, title)
        if card is not None:
            self.show_card(card)
        said = [f"{n}: {lat:.2f}, {lon:.2f}" for n, lat, lon in points]
        said += card["lines"] if card else []
        if missing:
            said.append(f"Not found: {', '.join(missing)}")
        return "; ".join(said) + ". The map is on screen."
