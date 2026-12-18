"""Proof-carrying output schema construction."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.fields import field_rule_map, match_day, match_time_fields, weekday_cron
from proofcron.parse import ParsedCron
from proofcron.tzutil import DstKind, dst_info_for_instant, wall_to_instant


def build_match_witness(
    cron: ParsedCron,
    wall,
    *,
    ambiguous: str = "earlier",
    tz: ZoneInfo | None = None,
) -> dict:
    """Shared per-field match map for proof JSON and explain."""
    tm = match_time_fields(cron, wall)
    day_detail = match_day(cron, wall)
    rmap = field_rule_map(cron)
    return {
        "second": {
            "value": wall.second,
            "rule": rmap["second"],
            "ok": tm["second"],
        },
        "minute": {
            "value": wall.minute,
            "rule": rmap["minute"],
            "ok": tm["minute"],
        },
        "hour": {"value": wall.hour, "rule": rmap["hour"], "ok": tm["hour"]},
        "dom": {"value": wall.day, "rule": rmap["dom"], "ok": day_detail.dom_ok},
        "month": {
            "value": wall.month,
            "rule": rmap["month"],
            "ok": tm["month"],
        },
        "dow": {
            "value": weekday_cron(wall),
            "rule": rmap["dow"],
            "ok": day_detail.dow_ok,
        },
        "dom_dow_or": day_detail.dom_dow_or,
        "dom_matched": day_detail.dom_matched,
        "dow_matched": day_detail.dow_matched,
    }


def build_proof(
    cron: ParsedCron,
    instant: datetime,
    tz: ZoneInfo,
    anchor_utc: datetime,
    ambiguous: str = "earlier",
    *,
    nth: int = 1,
) -> dict:
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    wall = instant.astimezone(tz).replace(tzinfo=None)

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
    dst = _dst_payload(loc, instant, tz)

    return {
        "expr_normalized": cron.normalized,
        "tz": getattr(tz, "key", "UTC"),
        "anchor_utc": anchor_utc.astimezone(timezone.utc).isoformat(),
        "instant_utc": instant.astimezone(timezone.utc).isoformat(),
        "nth": nth,
        "dst_ambiguous": ambiguous,
        "match": build_match_witness(cron, wall, ambiguous=ambiguous, tz=tz),
        "dst": dst,
    }


def _dst_payload(loc, instant: datetime, tz: ZoneInfo) -> dict:
    if loc.kind == DstKind.GAP:
        return {
            "kind": DstKind.GAP.value,
            "ambiguous": False,
            "fold": 0,
        }
    if loc.kind == DstKind.FOLD:
        return {
            "kind": DstKind.FOLD.value,
            "ambiguous": True,
            "fold": loc.fold,
        }
    base = dst_info_for_instant(instant, tz)
    return base