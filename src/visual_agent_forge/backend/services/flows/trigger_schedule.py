"""
Visual Agent Forge - Trigger Schedules
======================================
When a flow's trigger is due: the time arithmetic of cron expressions and
intervals, from APScheduler's triggers (cron fields, time zones, daylight
saving). The trigger service drives them itself instead of running
APScheduler's scheduler, because a fire needs its planned time: the fire key
in the project DB (one run per trigger and slot, however many processes)
and the catch-up after a restart are both computed from it.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from tzlocal import get_localzone

from visual_agent_forge.schemas.flows import FlowTrigger, every_seconds

# Cron counts weekdays from Sunday = 0 (7 is Sunday too), APScheduler 3 from
# Monday = 0: "0 7 * * 1" would fire on Tuesdays. Numbers become names.
_DAY_NAMES = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
# A catch-up looks at most this far back (a laptop closed for a month)
MAX_CATCH_UP = timedelta(days=35)


def local_zone() -> Any:
    return get_localzone()


def _weekdays(field: str) -> str:
    """The weekday field with cron numbers turned into day names; names
    and '*' stay as they are."""
    items = []
    for item in field.split(","):
        base, _, step = item.partition("/")
        if not (base == "*" and step) and not any(ch.isdigit() for ch in base):
            items.append(item)  # '*', 'mon-fri', 'sun'
            continue
        if base == "*":
            low, high = 0, 6
        elif "-" in base:
            low_text, high_text = base.split("-", 1)
            low, high = int(low_text), int(high_text)
        else:
            low = high = int(base)
            if step:
                high = 6  # '1/2': from Monday every second day
        if not (0 <= low <= 7 and 0 <= high <= 7) or low > high:
            raise ValueError(f"Weekday '{item}' is not valid (0-7, 0 and 7 are Sunday).")
        days = range(low, high + 1, int(step) if step else 1)
        items += [_DAY_NAMES[day % 7] for day in days]
    return ",".join(dict.fromkeys(items))  # 0 and 7 both Sunday: once


def cron_trigger(expression: str, zone: Any = None) -> CronTrigger:
    """A standard 5-field cron expression; ValueError with the reason."""
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError(f"'{expression}' needs 5 fields (minute hour day month weekday).")
    minute, hour, day, month, weekday = fields
    try:
        return CronTrigger(minute=minute, hour=hour, day=day, month=month,
                           day_of_week=_weekdays(weekday), timezone=zone or local_zone())
    except ValueError as err:
        raise ValueError(f"'{expression}': {err}") from None


def make(trigger: FlowTrigger, anchor: datetime, zone: Any = None) -> CronTrigger | IntervalTrigger:
    """The APScheduler trigger; `anchor` is where an interval starts
    counting (when the trigger was switched on)."""
    if trigger.schedule:
        return cron_trigger(trigger.schedule, zone)
    return IntervalTrigger(seconds=every_seconds(trigger.every or ""), start_date=anchor,
                           timezone=zone or local_zone())


def next_after(schedule: CronTrigger | IntervalTrigger, after: datetime) -> datetime | None:
    """The first planned time strictly after `after`."""
    return schedule.get_next_fire_time(after, after)


def latest_missed(schedule: CronTrigger | IntervalTrigger, last: datetime, now: datetime) -> datetime | None:
    """The latest planned time in (last, now], looking back at most
    MAX_CATCH_UP; None if nothing was missed. Growing windows keep an
    every-minute schedule from stepping through a month of minutes."""
    for window in (timedelta(hours=1), timedelta(days=1), MAX_CATCH_UP):
        start = max(last, now - window)
        missed = None
        slot = next_after(schedule, start)
        while slot is not None and slot <= now:
            missed = slot
            slot = next_after(schedule, slot)
        if missed is not None or start == last:
            return missed
    return None


def utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)
