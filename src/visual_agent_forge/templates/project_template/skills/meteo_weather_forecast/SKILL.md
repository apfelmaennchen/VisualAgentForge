---
name: open_meteo_weather
description: Direct guidance for querying current, hourly, and daily weather data from the Open-Meteo API using generic_api_request without trial-and-error iterations.
tools:
  - generic_api_request
  - osm_geocode_search
  - datetime_tool
version: 1.0.0
tags:
  - weather
  - api
  - open-meteo
---

# Open-Meteo API Skill

Provides exact parameter specs, coordinate mappings, and execution patterns for fetching weather forecasts and historical data via `generic_api_request` in a single tool call turn.

## Core Rules & Optimization
1. **No Authentication**: Do not set `api_key_env_var` or auth headers.
2. **Always Include Timezone**: Always pass `"timezone": "auto"` in `params` so response timestamps match local target time rather than UTC.
3. **Coordinate Format**: Latitude and longitude must be decimal floats (e.g., `53.5511` and `9.9937`).

---

## Quick Coordinate Reference
Use these directly if the location matches to skip extra geocoding lookup turns:

| City | Latitude | Longitude |
| :--- | :--- | :--- |
| Hamburg, DE | `53.5511` | `9.9937` |
| Berlin, DE | `52.5200` | `13.4050` |
| Munich, DE | `48.1351` | `11.5820` |
| Frankfurt, DE | `50.1109` | `8.6821` |
| London, UK | `51.5074` | `-0.1278` |
| Glastonbury, UK | `51.1462` | `-2.7188` |
| New York, US | `40.7128` | `-74.0060` |

If the target city is not listed, use the `osm_geocode_search`.
If the tool is not available you can query the free geocoding endpoint:
`https://geocoding-api.open-meteo.com/v1/search?name=CITYNAME&count=1`

---

## API Parameter Guide

* **Base URL**: `https://api.open-meteo.com/v1/forecast`
* **Method**: `GET`

### Key Query Parameters (`params` dict)
* `latitude` *(float, required)*: Target latitude.
* `longitude` *(float, required)*: Target longitude.
* `current_weather` *(boolean)*: Pass `true` for instant current temperature, wind speed, wind direction, and WMO weather code.
* `daily` *(comma-separated string)*: E.g., `"temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,weathercode"`.
* `hourly` *(comma-separated string)*: E.g., `"temperature_2m,relative_humidity_2m,precipitation_probability,weathercode"`.
* `forecast_days` *(int)*: Number of forecast days (1 to 16, default is 7).
* `timezone` *(string)*: Always use `"auto"`.

---

## Canonical Tool Call Patterns

### Pattern A: Current Weather + 3-Day Forecast
```json
{
  "url": "[https://api.open-meteo.com/v1/forecast](https://api.open-meteo.com/v1/forecast)",
  "method": "GET",
  "params": {
    "latitude": 53.5511,
    "longitude": 9.9937,
    "current_weather": true,
    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,weathercode",
    "forecast_days": 3,
    "timezone": "auto"
  }
}
```

### Pattern B: Hourly Temperature & Rain Risk for Today
```json
{
  "url": "[https://api.open-meteo.com/v1/forecast](https://api.open-meteo.com/v1/forecast)",
  "method": "GET",
  "params": {
    "latitude": 53.5511,
    "longitude": 9.9937,
    "hourly": "temperature_2m,precipitation_probability,weathercode",
    "forecast_days": 1,
    "timezone": "auto"
  }
}
```

### WMO Weather Code Quick Decoder
Interpret the weathercode numeric values returned by the API as follows:
- 0: Clear sky
- 1, 2, 3: Mainly clear, partly cloudy, overcast
- 45, 48: Fog and depositing rime fog
- 51, 53, 55: Drizzle (light, moderate, dense)
- 61, 63, 65: Rain (slight, moderate, heavy)
- 71, 73, 75: Snow fall (slight, moderate, heavy)
- 80, 81, 82: Rain showers
- 95, 96, 99: Thunderstorm