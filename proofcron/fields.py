"""Field matching predicates and dom/dow OR day logic."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from proofcron.parse import ParsedCron


def field_rule_map(cron: ParsedCron) -> dict[str, str]:
    """Map logical field names to original cron tokens (5- and 6-field)."""
    rules = cron.field_rules
    if cron.has_seconds:
        names = ("second", "minute", "hour", "dom", "month", "dow")
        return dict(zip(names, rules))
    return {
        "second": "0",
        "minute": rules[1],
        "hour": rules[2],
        "dom": rules[3],
        "month": rules[4],
        "dow": rules[5],
    }


@dataclass
class DayMatchDetail:
    dom_ok: bool
    dow_ok: bool
    day_ok: bool
    dom_dow_or: bool
    dom_matched: bool
    dow_matched: bool


def weekday_cron(dt: datetime) -> int:
    """Monday=1 .. Sunday=0 in cron convention (0 and 7 = Sunday)."""
    # dt.weekday(): Mon=0, Sun=6
    w = dt.weekday()
    return (w + 1) % 7  # Sun=0, Mon=1, ... Sat=6


def match_time_fields(cron: ParsedCron, dt: datetime) -> dict:
    """Match sub-day fields; dt should be naive wall or tz-aware local."""
    wall = dt.replace(tzinfo=None) if dt.tzinfo else dt
    return {
        "second": wall.second in cron.second,
        "minute": wall.minute in cron.minute,
        "hour": wall.hour in cron.hour,
        "month": wall.month in cron.month,
    }


def match_dom(cron: ParsedCron, dom: int) -> bool:
    return dom in cron.dom


def match_dow(cron: ParsedCron, dt: datetime) -> bool:
    return weekday_cron(dt) in cron.dow


def match_day(cron: ParsedCron, dt: datetime) -> DayMatchDetail:
    """Vixie OR semantics when both dom and dow are restricted."""
    dom_ok = match_dom(cron, dt.day)
    dow_ok = match_dow(cron, dt)
    dom_r = cron.dom_restricted
    dow_r = cron.dow_restricted
    if dom_r and dow_r:
        day_ok = dom_ok or dow_ok
        return DayMatchDetail(
            dom_ok=dom_ok,
            dow_ok=dow_ok,
            day_ok=day_ok,
            dom_dow_or=True,
            dom_matched=dom_ok,
            dow_matched=dow_ok,
        )
    if dom_r:
        day_ok = dom_ok
    elif dow_r:
        day_ok = dow_ok
    else:
        day_ok = True
    return DayMatchDetail(
        dom_ok=dom_ok,
        dow_ok=dow_ok,
        day_ok=day_ok,
        dom_dow_or=False,
        dom_matched=dom_ok if dom_r else True,
        dow_matched=dow_ok if dow_r else True,
    )


def valid_calendar_day(year: int, month: int, day: int) -> bool:
    return 1 <= day <= calendar.monthrange(year, month)[1]


def match_wall_components(
    cron: ParsedCron,
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    second: int,
) -> bool:
    if month not in cron.month:
        return False
    if not valid_calendar_day(year, month, day):
        return False
    dt = datetime(year, month, day, hour, minute, second)
    tm = match_time_fields(cron, dt)
    if not all(tm.values()):
        return False
    return match_day(cron, dt).day_ok