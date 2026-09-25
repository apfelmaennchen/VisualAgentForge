---
name: Weekend trip planner
description: Checks your weekend destinations (route, weather), ranks them, lets you pick one and plans the day. No API keys needed.
session_history: false
inputs:
  - name: home
    type: text
    label: Starting point
    default: Hamburg
  - name: destinations
    type: list
    label: Destinations
    description: Two to four places, one per line or separated by commas
    default: Lübeck, Bremen, Schwerin
  - name: travel_mode
    type: choice
    label: Travel by
    options: [driving, cycling, walking]
    default: driving
output: plan
steps:
  # 1. Inline Python (the block at the end of this file): no model needed
  - id: weekend
    type: script
    script: next_weekend
    execution_mode: python

  # 2. A loop: one agent run per destination. The task has an output schema,
  #    so every result is data (rain_probability, travel_minutes, ...).
  #    on_error: collect keeps going if one place cannot be checked.
  - id: scout
    type: loop
    over: "{{ inputs.destinations }}"
    item_var: destination
    concurrency: 1
    on_error: collect
    steps:
      - id: check
        type: agent
        agent_id: trip_planner
        task_id: check_destination
        inputs:
          home: "{{ inputs.home }}"
          destination: "{{ destination }}"
          travel_mode: "{{ inputs.travel_mode }}"
          saturday: "{{ steps.weekend.saturday }}"
          sunday: "{{ steps.weekend.sunday }}"

  # 3. A script from scripts/rank_trips.py: numbers are compared by code
  - id: ranking
    type: script
    script: rank_trips
    execution_mode: python
    inputs:
      options: "{{ steps.scout }}"
      travel_mode: "{{ inputs.travel_mode }}"

  # 4. You decide: the run waits here, the best place is already filled in
  - id: choose
    type: hitl
    message: "Your options for the weekend of **{{ steps.weekend.saturday }}**. Where do you want to go?"
    show: "{{ steps.ranking.table }}"
    form:
      - name: destination
        type: text
        label: Destination
        default: "{{ steps.ranking.best }}"
      - name: wishes
        type: textarea
        label: Any wishes? (with kids, on a budget, food, ...)
        required: false

  - id: picked
    type: script
    script: pick
    execution_mode: python
    inputs:
      ranked: "{{ steps.ranking.ranked }}"
      choice: "{{ steps.choose.destination }}"

  # 5. The weather decides what kind of day gets planned
  - id: plan
    type: condition
    condition: "steps.picked.rain_probability >= 50"
    then:
      - id: rainy_day
        type: agent
        agent_id: trip_planner
        task_id: day_plan
        inputs:
          destination: "{{ steps.picked.destination }}"
          date: "{{ steps.weekend.saturday }}"
          weather: "{{ steps.picked.weather }}"
          travel: "{{ steps.picked.travel }}"
          style: "a rainy day: mostly indoors (museums, cafés, market halls, pools), short walks between showers"
          wishes: "{{ steps.choose.wishes or 'none' }}"
    else:
      - id: fine_day
        type: agent
        agent_id: trip_planner
        task_id: day_plan
        inputs:
          destination: "{{ steps.picked.destination }}"
          date: "{{ steps.weekend.saturday }}"
          weather: "{{ steps.picked.weather }}"
          travel: "{{ steps.picked.travel }}"
          style: "a fine day: mostly outdoors (old town, parks, waterfront, a viewpoint)"
          wishes: "{{ steps.choose.wishes or 'none' }}"
---

### Weekend trip planner

A tour of what flows can do, without a single API key: OpenStreetMap for
places and routes, Open-Meteo for the weather (the agent learns the API from
the skill `open_meteo_weather`), DuckDuckGo for sights.

| Step | Shows |
|---|---|
| `weekend` | an inline Python function (below) |
| `scout` | a loop over the start form's list, an agent with its own tools and a skill, a task with an output schema |
| `ranking` | a script from `scripts/`: exact numbers by code, a Markdown table |
| `choose` | a review step: the run waits for you, the form is prefilled from earlier steps |
| `plan` | a condition: rain or not decides which plan gets written |

Try it: *Flows › Run*, keep the defaults or enter your own places, ▶.
Scripts can also call programs (`execution_mode: cli`, e.g.
`script: "pandoc --version"`).

```python
import datetime


def next_weekend():
    """The coming Saturday and Sunday (today, if it is Saturday)."""
    today = datetime.date.today()
    saturday = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
    return {"saturday": saturday.isoformat(), "sunday": (saturday + datetime.timedelta(days=1)).isoformat()}


def pick(ranked, choice):
    """The checked record of the chosen place; a place typed in by hand
    that was not checked gets neutral values."""
    wanted = str(choice or "").strip().lower()
    for option in ranked or []:
        if str(option.get("destination", "")).strip().lower() == wanted:
            break
    else:
        option = {"destination": str(choice).strip(), "weather": "not checked", "rain_probability": 0}
    minutes = option.get("travel_minutes")
    travel = f"about {minutes:.0f} minutes" if isinstance(minutes, (int, float)) else "not checked"
    return {**option, "travel": travel}
```
