---
name: Plan a day out
description: A one-day plan for a destination, fitted to the weather and the traveller's wishes.
input_variables:
  - destination
  - date
  - weather
  - travel
  - style
  - wishes
---

Plan a day in **{{ destination }}** on {{ date }}.

- Weather: {{ weather }}
- Getting there: {{ travel }}
- Kind of day: {{ style }}
- Wishes: {{ wishes }}

Use websearch at most twice, to find the places worth seeing and whether
they are open on that day. If the search finds nothing useful, plan from
what you know and say so.

Answer in Markdown:

- a heading with the destination and the date,
- one line each for weather and travel,
- a table of 4 to 6 stops (time, place, why, rough cost),
- a short "If plans change" note with one alternative.
