"""Ranks weekend trip destinations (used by flows/weekend_trip.md).

A script, not an agent: comparing numbers is exact and the same every time
in code. A flow step names the function (`script: rank_trips`); the checked
destinations come in as `options`.
"""


def rank_trips(options, travel_mode="driving"):
    """Best first: little rain, pleasant temperature, short travel."""
    checked = [o for o in options or [] if isinstance(o, dict) and not o.get("error")]
    failed = [str(o.get("item", "?")) for o in options or [] if isinstance(o, dict) and o.get("error")]
    for option in checked:
        option["score"] = round(_score(option))
    checked.sort(key=lambda o: o["score"], reverse=True)

    rows = [
        "| # | Destination | Weekend weather | Rain | Max | Travel | Score |",
        "|---|---|---|---|---|---|---|",
    ]
    for rank, option in enumerate(checked, 1):
        rows.append(
            f"| {rank} | **{option.get('destination', '?')}** | {_icon(option)} {option.get('weather', '')} "
            f"| {_number(option.get('rain_probability'))} % | {_number(option.get('max_temp_c'))} °C "
            f"| {_number(option.get('travel_minutes'))} min ({_number(option.get('distance_km'))} km, {travel_mode}) "
            f"| {option['score']} |"
        )
    table = "\n".join(rows)
    if checked:
        table += "\n\n" + "\n".join(f"- **{o.get('destination')}**: {o.get('highlight', '')}" for o in checked)
    if failed:
        table += "\n\n⚠️ Could not be checked: " + ", ".join(failed)
    return {
        "best": checked[0].get("destination", "") if checked else "",
        "table": table,
        "ranked": checked,
    }


def _score(option):
    rain = _float(option.get("rain_probability"), 50)
    temp = _float(option.get("max_temp_c"), 15)
    minutes = _float(option.get("travel_minutes"), 120)
    dry = 100 - rain                                 # 0..100
    pleasant = max(0.0, 40 - abs(temp - 21) * 3)     # best around 21 °C
    travel = min(minutes, 240) / 4                   # an hour costs 15 points
    return dry + pleasant - travel


def _icon(option):
    rain = _float(option.get("rain_probability"), 50)
    return "☀️" if rain < 30 else "⛅" if rain < 60 else "🌧️"


def _float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _number(value):
    number = _float(value, float("nan"))
    return "?" if number != number else f"{number:.0f}"
