---
name: Check a destination
description: Travel time and weekend weather of one destination, as data a script can rank.
input_variables:
  - home
  - destination
  - travel_mode
  - saturday
  - sunday
output_format: "json"
output_schema:
  type: "object"
  properties:
    destination:
      type: "string"
    weather:
      type: "string"
      description: "A few words for both days, e.g. 'Sat sunny, Sun showers'"
    rain_probability:
      type: "integer"
      description: "Highest precipitation probability of the two days, 0-100"
    max_temp_c:
      type: "number"
      description: "Highest temperature of the two days in °C"
    distance_km:
      type: "number"
    travel_minutes:
      type: "number"
    highlight:
      type: "string"
      description: "One sentence: what the place is worth a visit for"
  required: ["destination", "weather", "rain_probability", "max_temp_c", "distance_km", "travel_minutes", "highlight"]
---

Check **{{ destination }}** as a weekend trip from **{{ home }}**
({{ travel_mode }}), for Saturday {{ saturday }} and Sunday {{ sunday }}.

1. Find the coordinates of {{ home }} and {{ destination }} (geocode_search).
2. Get the route between them with mode '{{ travel_mode }}' (route_planner).
3. Get the daily weather of {{ destination }} for exactly these two days from
   the Open-Meteo API: `start_date` {{ saturday }}, `end_date` {{ sunday }},
   `daily` = temperature_2m_max, precipitation_probability_max, weathercode,
   `timezone` auto.
4. Add one sentence on what {{ destination }} is worth a visit for (from what
   you know; no search needed).
