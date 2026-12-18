"""Human and JSON explanations; why-not-earlier bounded scan."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from proofcron.fields import field_rule_map, match_day, match_time_fields, weekday_cron
from proofcron.parse import ParsedCron
from proofcron.schedule import _match_wall, match_instant
from proofcron.tzutil import wall_to_instant


def explain_at(
    cron: ParsedCron,
    at: datetime | None,
    tz: ZoneInfo,
    ambiguous: str = "earlier",
    why_not_earlier_minutes: int = 0,
    *,
    wall_naive: datetime | None = None,
) -> dict:
    rmap = field_rule_map(cron)

    if wall_naive is not None:
        wall = wall_naive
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
        if loc.instant is not None:
            instant_utc = loc.instant.astimezone(timezone.utc).isoformat()
        else:
            instant_utc = ""
    else:
        if at is None:
            raise ValueError("at or wall_naive required")
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        wall = at.astimezone(tz).replace(tzinfo=None)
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
        instant_utc = at.astimezone(timezone.utc).isoformat()

    tm = match_time_fields(cron, wall)
    day_detail = match_day(cron, wall)

    fields = []
    fields.append(
        _field_row(
            "second",
            rmap["second"],
            wall.second,
            tm["second"],
        )
    )
    fields.append(
        _field_row("minute", rmap["minute"], wall.minute, tm["minute"])
    )
    fields.append(_field_row("hour", rmap["hour"], wall.hour, tm["hour"]))
    fields.append(
        _field_row("month", rmap["month"], wall.month, tm["month"])
    )
    fields.append(
        _field_row("dom", rmap["dom"], wall.day, day_detail.dom_ok)
    )
    fields.append(
        _field_row(
            "dow",
            rmap["dow"],
            weekday_cron(wall),
            day_detail.dow_ok,
        )
    )

    day_note = ""
    if day_detail.dom_dow_or:
        day_note = (
            f"day OK via OR: dom={day_detail.dom_matched}, "
            f"dow={day_detail.dow_matched}"
        )
    elif cron.dom_restricted or cron.dow_restricted:
        day_note = f"day match={day_detail.day_ok}"

    matched = _match_wall(cron, wall)
    if loc.instant is None:
        matched = False
        fields.append(
            {
                "field": "dst",
                "requirement": "existent local time",
                "actual": "nonexistent_local_time",
                "matched": False,
                "note": "nonexistent_local_time",
            }
        )

    result = {
        "matched": matched,
        "fields": fields,
        "tz": str(tz.key) if hasattr(tz, "key") else str(tz),
        "wall": wall.isoformat(),
        "instant_utc": instant_utc,
        "day_or_note": day_note,
    }

    if why_not_earlier_minutes > 0 and matched and loc.instant is not None:
        anchor = loc.instant if wall_naive is not None else at
        wne = _why_not_earlier(
            cron, anchor, tz, ambiguous, why_not_earlier_minutes
        )
        result["why_not_earlier"] = wne

    return result


def _field_row(field, requirement, actual, matched, note="") -> dict:
    row = {
        "field": field,
        "requirement": requirement,
        "actual": actual,
        "matched": matched,
    }
    if note:
        row["note"] = note
    return row


def _why_not_earlier(
    cron: ParsedCron,
    at: datetime,
    tz: ZoneInfo,
    ambiguous: str,
    window_minutes: int,
) -> dict | None:
    """Find latest minute in (at - window, at) that did not match."""
    latest = None
    for k in range(1, window_minutes + 1):
        candidate = at - timedelta(minutes=k)
        if not match_instant(cron, candidate, tz, ambiguous=ambiguous):
            wall = candidate.astimezone(tz).replace(tzinfo=None)
            latest = {
                "minutes_before": k,
                "wall": wall.isoformat(sep=" "),
                "instant_utc": candidate.astimezone(timezone.utc).isoformat(),
                "blocking": _first_blocking_field(cron, wall, tz, ambiguous),
            }
    return latest


def _first_blocking_field(cron, wall, tz, ambiguous):
    tm = match_time_fields(cron, wall)
    for name in ("second", "minute", "hour", "month"):
        if not tm[name]:
            return name
    dd = match_day(cron, wall)
    if not dd.day_ok:
        if cron.dom_restricted and cron.dow_restricted:
            return "dom/dow (OR)"
        if cron.dom_restricted:
            return "dom"
        return "dow"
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
    if loc.instant is None:
        return "dst_gap"
    return None


def format_explain_text(data: dict) -> str:
    lines = [
        f"match: {data['matched']}",
        f"wall ({data['tz']}): {data['wall']}",
    ]
    if data.get("instant_utc"):
        lines.append(f"instant_utc: {data['instant_utc']}")
    elif any(f.get("field") == "dst" for f in data["fields"]):
        lines.append("instant_utc: (none — wall time does not exist)")
    if data.get("day_or_note"):
        lines.append(data["day_or_note"])
    for f in data["fields"]:
        mark = "OK" if f["matched"] else "FAIL"
        extra = ""
        if f.get("note") == "nonexistent_local_time":
            extra = " — local wall time does not exist (DST gap)"
        lines.append(
            f"  {f['field']}: actual={f['actual']} rule={f['requirement']} [{mark}]{extra}"
        )
    wne = data.get("why_not_earlier")
    if wne:
        lines.append(
            f"why-not-earlier: at -{wne['minutes_before']}min wall={wne['wall']} "
            f"blocked by {wne['blocking']}"
        )
    return "\n".join(lines)