"""
actions/weather_report.py — current weather and forecast (Tier 0).

Uses Open-Meteo, which needs no account or key. Only the city name is sent.
"""
from __future__ import annotations

import requests

_GEO = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"
_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
    81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "severe thunderstorms with hail",
}


def get_weather(city: str) -> dict:
    """Fetch current conditions and a 3-day forecast. Raises on network or lookup failure."""
    geo = requests.get(_GEO, params={"name": city, "count": 1}, timeout=8)
    geo.raise_for_status()
    places = geo.json().get("results") or []
    if not places:
        raise LookupError(f"I couldn't find a place called '{city}'.")
    place = places[0]
    resp = requests.get(_FORECAST, timeout=8, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    })
    resp.raise_for_status()
    data = resp.json()
    return {"place": place["name"], "country": place.get("country", ""),
            "current": data["current"], "daily": data["daily"]}


def weather_action(parameters: dict, player=None, session_memory=None) -> str:
    city = str((parameters or {}).get("city") or "").strip()
    if not city:
        return "Which city do you want the weather for?"
    try:
        w = get_weather(city)
    except LookupError as e:
        return str(e)
    except Exception as e:
        return f"I couldn't reach the weather service: {e}"

    now, daily = w["current"], w["daily"]
    lines = [
        f"{w['place']}, {w['country']}: {now['temperature_2m']:.0f}°C, "
        f"{_CODES.get(now['weather_code'], 'unknown conditions')}, feels like {now['apparent_temperature']:.0f}°C. "
        f"Humidity {now['relative_humidity_2m']}%, wind {now['wind_speed_10m']:.0f} km/h."
    ]
    for i, label in enumerate(("Today", "Tomorrow", "Day after")[:len(daily["time"])]):
        rain = daily["precipitation_probability_max"][i]
        lines.append(
            f"{label}: {_CODES.get(daily['weather_code'][i], '—')}, "
            f"{daily['temperature_2m_min'][i]:.0f} to {daily['temperature_2m_max'][i]:.0f}°C"
            + (f", {rain}% chance of rain" if rain is not None else "")
        )
    return "\n".join(lines)
