"""Weather and air quality for the briefing and the orb's mood, from Open-Meteo (free, no key).

Only used when you set a city under [proactive] and the internet switch is on. Sent: the city
name and then its coordinates. India's AQI is worked out here from PM2.5 and PM10 with CPCB's
breakpoints (24-hour averages), so it is close to, but not exactly, the official number.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from orion.tools.weather import FORECAST_URL, GEOCODE_URL, describe

AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# (from, to) concentration -> (from, to) index; CPCB's National AQI.
_PM25 = ((0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300), (120, 250, 300, 400))
_PM10 = ((0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300), (350, 430, 300, 400))
_CATEGORIES = ((50, "good"), (100, "satisfactory"), (200, "moderate"), (300, "poor"), (400, "very poor"))
RAIN_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})


def _sub_index(value: float, table) -> float:
    for lo_c, hi_c, lo_i, hi_i in table:
        if value <= hi_c:
            return lo_i + (hi_i - lo_i) * (value - lo_c) / (hi_c - lo_c)
    lo_c, hi_c, lo_i, hi_i = table[-1]
    return min(500.0, hi_i + (value - hi_c) * 100 / (hi_c - lo_c))  # "severe": 401-500


def india_aqi(pm25: float | None, pm10: float | None) -> int | None:
    """India's AQI from 24-hour average PM2.5 and PM10 (µg/m³): the worse of the two."""
    parts = [_sub_index(v, t) for v, t in ((pm25, _PM25), (pm10, _PM10)) if v is not None and v >= 0]
    return round(max(parts)) if parts else None


def aqi_category(aqi: int) -> str:
    return next((name for top, name in _CATEGORIES if aqi <= top), "severe")


@dataclass(frozen=True)
class Outdoor:
    place: str
    temp: float | None
    feels: float | None
    code: int | None
    high: float | None
    low: float | None
    rain_chance: int | None
    aqi_india: int | None = None
    aqi_us: int | None = None
    aqi_eu: int | None = None

    @property
    def raining(self) -> bool:
        return self.code in RAIN_CODES

    def spoken(self) -> str:
        parts = []
        if self.temp is not None:
            parts.append(f"In {self.place} it's {round(self.temp)} degrees and {describe(self.code)}")
            if self.high is not None:
                parts[-1] += f", up to {round(self.high)} today"
            if self.rain_chance:
                parts[-1] += f", {self.rain_chance}% chance of rain"
        if self.aqi_india is not None:
            parts.append(f"Air quality is {aqi_category(self.aqi_india)}, an AQI of about {self.aqi_india}")
        return ". ".join(parts) + "." if parts else ""

    def lines(self) -> list[str]:
        out = []
        if self.temp is not None:
            out.append(
                f"{self.place}: {round(self.temp)}°C, {describe(self.code)}"
                + (
                    f" ({round(self.low)} to {round(self.high)}°C)"
                    if self.high is not None and self.low is not None
                    else ""
                )
                + (f", rain {self.rain_chance}%" if self.rain_chance is not None else "")
            )
        if self.aqi_india is not None:
            scales = [f"India {self.aqi_india} ({aqi_category(self.aqi_india)})"]
            scales += [f"US {self.aqi_us}"] if self.aqi_us is not None else []
            scales += [f"EU {self.aqi_eu}"] if self.aqi_eu is not None else []
            out.append("Air quality: " + ", ".join(scales))
        return out


def _day_average(hourly: dict, name: str, now_hour: str) -> float | None:
    """The average of the 24 hours up to now (what India's AQI is based on)."""
    times, values = hourly.get("time") or [], hourly.get(name) or []
    if now_hour not in times:
        return None
    end = times.index(now_hour) + 1
    window = [v for v in values[max(0, end - 24) : end] if v is not None]
    return sum(window) / len(window) if window else None


class OutdoorService:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0))
        self._places: dict[str, dict | None] = {}

    def fetch(self, city: str) -> Outdoor | None:
        """Today's weather and air quality for the city; None if it can't be reached or found."""
        try:
            place = self._place(city)
            if place is None:
                return None
            where = {"latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto"}
            weather = self._client.get(
                FORECAST_URL,
                params={
                    **where,
                    "current": "temperature_2m,apparent_temperature,weather_code",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "forecast_days": 1,
                },
            )
            weather.raise_for_status()
            w = weather.json()
            air = self._air(where)
        except (httpx.HTTPError, ValueError, KeyError):
            return None
        now, daily = w.get("current", {}), w.get("daily", {})

        def first(name):
            values = daily.get(name) or [None]
            return values[0]

        return Outdoor(
            place=place.get("name", city),
            temp=now.get("temperature_2m"),
            feels=now.get("apparent_temperature"),
            code=now.get("weather_code"),
            high=first("temperature_2m_max"),
            low=first("temperature_2m_min"),
            rain_chance=first("precipitation_probability_max"),
            **air,
        )

    def _air(self, where: dict) -> dict:
        try:
            resp = self._client.get(
                AIR_URL,
                params={
                    **where,
                    "current": "us_aqi,european_aqi",
                    "hourly": "pm2_5,pm10",
                    "past_days": 1,
                    "forecast_days": 1,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            return {}  # weather without air quality is still worth saying
        current = data.get("current", {})
        now_hour = str(current.get("time", ""))[:13] + ":00"
        hourly = data.get("hourly", {})
        return {
            "aqi_india": india_aqi(_day_average(hourly, "pm2_5", now_hour), _day_average(hourly, "pm10", now_hour)),
            "aqi_us": current.get("us_aqi"),
            "aqi_eu": current.get("european_aqi"),
        }

    def _place(self, city: str) -> dict | None:
        key = city.strip().lower()
        if key not in self._places:
            resp = self._client.get(GEOCODE_URL, params={"name": city, "count": 1, "language": "en", "format": "json"})
            resp.raise_for_status()
            results = resp.json().get("results") or []
            self._places[key] = results[0] if results else None
        return self._places[key]
