"""Proof-carrying output schema construction."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.fields import match_day, match_time_fields, weekday_cron
from proofcron.parse import ParsedCron
from proofcron.tzutil import dst_info_for_instant, wall_to_instant


def build_proof(
    cron: ParsedCron,
    instant: datetime,
    tz: ZoneInfo,
    anchor_utc: datetime,
    ambiguous: str = "earlier",
) -> dict:
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    wall = instant.astimezone(tz).replace(tzinfo=None)
    tm = match_time_fields(cron, wall)
    day_detail = match_day(cron, wall)

    rules = cron.field_rules
    r_sec, r_min, r_hr, r_dom, r_mon, r_dow = rules

    loc = wall_to_instant(
        wall.year,
        wall.month,
        wall.day,
        wall.hour,
        wall.minute,
        wall.second,
        tz,
        ambiguous=ambiguous,
    )
    dst = dst_info_for_instant(instant, tz)
    if loc.ambiguous:
        dst = {
            "kind": "ambiguous_local_time",
            "ambiguous": True,
            "fold": loc.fold,
        }

    return {
        "expr_normalized": cron.normalized,
        "tz": getattr(tz, "key", "UTC"),
        "anchor_utc": anchor_utc.astimezone(timezone.utc).isoformat(),
        "match": {
            "second": {
                "value": wall.second,
                "rule": r_sec,
                "ok": tm["second"],
            },
            "minute": {
                "value": wall.minute,
                "rule": r_min,
                "ok": tm["minute"],
            },
            "hour": {"value": wall.hour, "rule": r_hr, "ok": tm["hour"]},
            "dom": {"value": wall.day, "rule": r_dom, "ok": day_detail.dom_ok},
            "month": {
                "value": wall.month,
                "rule": r_mon,
                "ok": tm["month"],
            },
            "dow": {
                "value": weekday_cron(wall),
                "rule": r_dow,
                "ok": day_detail.dow_ok,
            },
            "dom_dow_or": day_detail.dom_dow_or,
            "dom_matched": day_detail.dom_matched,
            "dow_matched": day_detail.dow_matched,
        },
        "dst": dst,
        "instant_utc": instant.astimezone(timezone.utc).isoformat(),
    }