"""Weather (Tier 0) from Open-Meteo: free, no account and no API key.

Sent over the internet: the city name (to find its coordinates) and then the coordinates.
Nothing about you, your PC or the conversation.
"""

from __future__ import annotations

import httpx

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Not real places: what a model fills in when the user named no city.
_PLACEHOLDERS = {"", "your city", "my city", "city", "current location", "my location", "here", "unknown", "home"}

# WMO weather codes, in plain words.
_CODES = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "freezing fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light showers",
    81: "showers",
    82: "heavy showers",
    85: "snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}


def describe(code: int | None) -> str:
    return _CODES.get(int(code), "unknown conditions") if code is not None else "unknown conditions"


class WeatherService:
    def __init__(self, home_city: str = "", client: httpx.Client | None = None) -> None:
        self.home_city = home_city.strip()
        self._client = client or httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0))

    def weather(self, city: str = "") -> str:
        """Current weather and today's and tomorrow's forecast for a city."""
        city = (city or "").strip()
        if city.lower() in _PLACEHOLDERS:
            city = self.home_city
        if not city:
            return "No city given and no home city is set. Ask the user which city they mean."
        try:
            place = self._find(city)
            if place is None:
                if not city.isascii():
                    return (
                        f"Could not find {city!r}: call weather again with the city's English spelling (e.g. 'Delhi')."
                    )
                return f"Could not find a place called {city!r}. Ask the user to check the name."
            data = self._client.get(
                FORECAST_URL,
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": "auto",
                    "forecast_days": 2,
                },
            )
            data.raise_for_status()
        except httpx.HTTPError as exc:
            return f"The weather service could not be reached ({type(exc).__name__}). Say so; do not guess."
        return format_forecast(place, data.json())

    def _find(self, city: str) -> dict | None:
        resp = self._client.get(GEOCODE_URL, params={"name": city, "count": 1, "language": "en", "format": "json"})
        resp.raise_for_status()
        results = resp.json().get("results") or []
        return results[0] if results else None


def format_forecast(place: dict, data: dict) -> str:
    where = ", ".join(x for x in (place.get("name"), place.get("admin1"), place.get("country")) if x)
    now = data.get("current", {})
    lines = [
        f"Weather in {where} now: {describe(now.get('weather_code'))}, {now.get('temperature_2m')}°C "
        f"(feels like {now.get('apparent_temperature')}°C), humidity {now.get('relative_humidity_2m')}%, "
        f"wind {now.get('wind_speed_10m')} km/h."
    ]
    daily = data.get("daily", {})
    for i, label in enumerate(("Today", "Tomorrow")):
        try:
            lines.append(
                f"{label}: {describe(daily['weather_code'][i])}, {daily['temperature_2m_min'][i]}"
                f" to {daily['temperature_2m_max'][i]}°C, "
                f"{daily['precipitation_probability_max'][i]}% chance of rain."
            )
        except (KeyError, IndexError, TypeError):
            break
    return "\n".join(lines)
