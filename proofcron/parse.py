"""Cron expression lexer/parser."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple

from proofcron.digits import parse_ascii_int
from proofcron.errors import ProofCronError, EXIT_DATAERR

MAX_EXPR_LEN = 512
MAX_LIST_ITEMS = 64
MAX_FIELD_TOKENS = 60

MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}

DOW_NAMES = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6,
}

ALIASES = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}

UNSUPPORTED_TOKENS = frozenset({"?", "L", "W", "#"})

FIELD_BOUNDS = {
    "second": (0, 59),
    "minute": (0, 59),
    "hour": (0, 23),
    "dom": (1, 31),
    "month": (1, 12),
    "dow": (0, 7),
}


@dataclass(frozen=True)
class ParsedCron:
    raw: str
    normalized: str
    has_seconds: bool
    second: FrozenSet[int]
    minute: FrozenSet[int]
    hour: FrozenSet[int]
    dom: FrozenSet[int]
    month: FrozenSet[int]
    dow: FrozenSet[int]
    # Original field strings for explain/proof
    field_rules: Tuple[str, ...]

    @property
    def dom_restricted(self) -> bool:
        return self.dom != frozenset(range(1, 32))

    @property
    def dow_restricted(self) -> bool:
        return self.dow != frozenset(range(0, 7))


def parse_expression(expr: str) -> ParsedCron:
    expr = expr.strip()
    if len(expr) > MAX_EXPR_LEN:
        raise ProofCronError(
            code="E_PARSE",
            kind="parse",
            message=f"expression length {len(expr)} exceeds maximum {MAX_EXPR_LEN}",
            location="expression",
            exit_code=EXIT_DATAERR,
        )
    if not expr:
        raise ProofCronError(
            code="E_PARSE",
            kind="parse",
            message="empty expression",
            location="expression",
            exit_code=EXIT_DATAERR,
        )

    lower = expr.lower()
    if lower.startswith("@"):
        if lower not in ALIASES:
            raise ProofCronError(
                code="E_PARSE",
                kind="parse",
                message=f"unknown alias {expr!r}",
                location=f"char 0",
                exit_code=EXIT_DATAERR,
            )
        expanded = ALIASES[lower]
        inner = _parse_fields(expanded, alias_src=expr)
        return inner

    return _parse_fields(expr, alias_src=None)


def _parse_fields(expr: str, alias_src: Optional[str]) -> ParsedCron:
    # Split on whitespace (space or tab)
    parts = re.split(r"[ \t]+", expr.strip())
    parts = [p for p in parts if p]
    if len(parts) not in (5, 6):
        raise ProofCronError(
            code="E_PARSE",
            kind="parse",
            message=f"expected 5 or 6 fields, got {len(parts)}",
            location="field 0",
            expected="5 or 6 fields",
            actual=str(len(parts)),
            exit_code=EXIT_DATAERR,
        )

    has_seconds = len(parts) == 6
    if has_seconds:
        names = ("second", "minute", "hour", "dom", "month", "dow")
    else:
        names = ("minute", "hour", "dom", "month", "dow")

    parsed: dict = {}
    rules: list = []
    for idx, (name, token) in enumerate(zip(names, parts)):
        _check_unsupported(token, idx, names)
        lo, hi = FIELD_BOUNDS[name if name != "dow" else "dow"]
        values = _parse_field_token(token, name, lo, hi, idx)
        if name == "dow" and token == "*":
            values = list(range(0, 7))
        parsed[name] = frozenset(values)
        rules.append(token)

    if not has_seconds:
        parsed["second"] = frozenset({0})
        field_rules = ("0",) + tuple(rules)
    else:
        field_rules = tuple(rules)

    if has_seconds:
        normalized = " ".join(field_rules)
    else:
        normalized = " ".join(rules)

    raw = alias_src if alias_src else expr.strip()

    if not has_seconds:
        pc = ParsedCron(
            raw=raw,
            normalized=normalized,
            has_seconds=False,
            second=parsed["second"],
            minute=parsed["minute"],
            hour=parsed["hour"],
            dom=parsed["dom"],
            month=parsed["month"],
            dow=_normalize_dow_set(parsed["dow"]),
            field_rules=field_rules,
        )
    else:
        pc = ParsedCron(
            raw=raw,
            normalized=" ".join(field_rules),
            has_seconds=True,
            second=parsed["second"],
            minute=parsed["minute"],
            hour=parsed["hour"],
            dom=parsed["dom"],
            month=parsed["month"],
            dow=_normalize_dow_set(parsed["dow"]),
            field_rules=field_rules,
        )
    return pc


def _normalize_dow_set(s: FrozenSet[int]) -> FrozenSet[int]:
    out = set()
    for v in s:
        if v == 7:
            out.add(0)
        else:
            out.add(v)
    if 0 in out:
        out.add(0)
    return frozenset(out)


def _check_unsupported(token: str, idx: int, names: tuple) -> None:
    del names
    if token in ("?", "L", "W", "#"):
        raise ProofCronError(
            code="E_PARSE",
            kind="parse",
            message=f"unexpected {token!r} (not supported in v1)",
            location=f"field {idx} '{token}'",
            hint="Quartz-only tokens ? L W # are unsupported",
            exit_code=EXIT_DATAERR,
        )
    for part in token.split(","):
        head = part.split("/")[0]
        for piece in head.split("-"):
            up = piece.upper()
            if piece in ("?", "L", "W", "#"):
                raise ProofCronError(
                    code="E_PARSE",
                    kind="parse",
                    message=f"unexpected {piece!r} (not supported in v1)",
                    location=f"field {idx} '{token}'",
                    exit_code=EXIT_DATAERR,
                )
            if up in MONTH_NAMES or up in DOW_NAMES:
                continue
            if "?" in piece:
                raise ProofCronError(
                    code="E_PARSE",
                    kind="parse",
                    message="unexpected '?'",
                    location=f"field {idx} '{token}'",
                    exit_code=EXIT_DATAERR,
                )


def _parse_field_token(
    token: str, field_name: str, lo: int, hi: int, field_idx: int
) -> FrozenSet[int]:
    if token == "*":
        return frozenset(range(lo, hi + 1))

    items = token.split(",")
    if len(items) > MAX_LIST_ITEMS:
        raise ProofCronError(
            code="E_RANGE",
            kind="parse",
            message=f"list has {len(items)} items, maximum is {MAX_LIST_ITEMS}",
            location=f"field {field_idx} '{token}'",
            exit_code=EXIT_DATAERR,
        )
    if len(items) > MAX_FIELD_TOKENS:
        raise ProofCronError(
            code="E_PARSE",
            kind="parse",
            message="too many tokens in field",
            location=f"field {field_idx}",
            exit_code=EXIT_DATAERR,
        )

    result: set[int] = set()
    for part in items:
        if not part:
            raise ProofCronError(
                code="E_PARSE",
                kind="parse",
                message="empty list element",
                location=f"field {field_idx} '{token}'",
                exit_code=EXIT_DATAERR,
            )
        for v in _expand_part(part, field_name, lo, hi, field_idx, token):
            result.add(v)
    return frozenset(sorted(result))


def _expand_part(
    part: str, field_name: str, lo: int, hi: int, field_idx: int, full_token: str
) -> list[int]:
    # Plain value, wildcard, or range without step
    if "/" not in part:
        if part == "*":
            return list(range(lo, hi + 1))
        if "-" in part:
            ab = part.split("-")
            if len(ab) != 2:
                raise ProofCronError(
                    code="E_PARSE",
                    kind="parse",
                    message=f"invalid range {part!r}",
                    location=f"field {field_idx} '{full_token}'",
                    exit_code=EXIT_DATAERR,
                )
            dow_ep = field_name == "dow"
            a = _parse_atom(
                ab[0], field_name, lo, hi, field_idx, full_token, dow_endpoint=dow_ep
            )
            b = _parse_atom(
                ab[1], field_name, lo, hi, field_idx, full_token, dow_endpoint=dow_ep
            )
            if a > b:
                raise ProofCronError(
                    code="E_RANGE",
                    kind="parse",
                    message=f"invalid range {part!r}: start {a} > end {b}",
                    location=f"field {field_idx} '{full_token}'",
                    expected="start <= end",
                    actual=f"{a}>{b}",
                    hint=(
                        "wrapping dow ranges like FRI-SUN are rejected"
                        if field_name == "dow"
                        else ""
                    ),
                    exit_code=EXIT_DATAERR,
                )
            return _expand_inclusive_range(a, b, field_name)
        return [_parse_atom(part, field_name, lo, hi, field_idx, full_token)]

    step = 1
    base = part
    if "/" in part:
        pieces = part.split("/")
        if len(pieces) != 2:
            raise ProofCronError(
                code="E_PARSE",
                kind="parse",
                message=f"invalid step syntax in {part!r}",
                location=f"field {field_idx} '{full_token}'",
                exit_code=EXIT_DATAERR,
            )
        base, step_s = part.split("/", 1)
        try:
            step = parse_ascii_int(
                step_s,
                location=f"field {field_idx} '{full_token}'",
            )
        except ProofCronError:
            raise
        if step < 1:
            raise ProofCronError(
                code="E_RANGE",
                kind="parse",
                message=f"step must be >= 1, got {step}",
                location=f"field {field_idx} '{full_token}'",
                expected="step >= 1",
                actual=str(step),
                exit_code=EXIT_DATAERR,
            )

    if base == "*":
        a, b = lo, hi
    elif "-" in base:
        ab = base.split("-")
        if len(ab) != 2:
            raise ProofCronError(
                code="E_PARSE",
                kind="parse",
                message=f"invalid range {base!r}",
                location=f"field {field_idx} '{full_token}'",
                exit_code=EXIT_DATAERR,
            )
        dow_ep = field_name == "dow"
        a = _parse_atom(
            ab[0], field_name, lo, hi, field_idx, full_token, dow_endpoint=dow_ep
        )
        b = _parse_atom(
            ab[1], field_name, lo, hi, field_idx, full_token, dow_endpoint=dow_ep
        )
        if a > b:
            raise ProofCronError(
                code="E_RANGE",
                kind="parse",
                message=f"invalid range {base!r}: start {a} > end {b}",
                location=f"field {field_idx} '{full_token}'",
                expected="start <= end",
                actual=f"{a}>{b}",
                hint="wrapping dow ranges like FRI-SUN are rejected",
                exit_code=EXIT_DATAERR,
            )
    else:
        # Vixie-style: n/step means n..max/step
        a = _parse_atom(base, field_name, lo, hi, field_idx, full_token)
        b = hi

    if a < lo or b > hi or a > hi or b < lo:
        raise ProofCronError(
            code="E_RANGE",
            kind="parse",
            message=f"value out of bounds for {field_name}",
            location=f"field {field_idx} '{full_token}'",
            expected=f"{lo}-{hi}",
            actual=f"{a}-{b}",
            exit_code=EXIT_DATAERR,
        )

    vals = []
    v = a
    while v <= b:
        vals.append(v)
        v += step
    return vals


def _expand_inclusive_range(a: int, b: int, field_name: str) -> list[int]:
    vals = []
    for v in range(a, b + 1):
        if field_name == "dow" and v == 7:
            vals.append(0)
        else:
            vals.append(v)
    return vals


def _parse_atom(
    s: str,
    field_name: str,
    lo: int,
    hi: int,
    field_idx: int,
    full_token: str,
    *,
    dow_endpoint: bool = False,
) -> int:
    s_up = s.upper()
    if field_name == "month" and s_up in MONTH_NAMES:
        return MONTH_NAMES[s_up]
    if field_name == "dow" and s_up in DOW_NAMES:
        return DOW_NAMES[s_up]

    try:
        v = parse_ascii_int(
            s, location=f"field {field_idx} '{full_token}'"
        )
    except ProofCronError as e:
        if e.code == "E_PARSE" and "non-ASCII" not in e.message:
            raise ProofCronError(
                code="E_PARSE",
                kind="parse",
                message=f"invalid token {s!r}",
                location=f"field {field_idx} '{full_token}'",
                exit_code=EXIT_DATAERR,
            ) from e
        raise

    if field_name == "dow":
        if dow_endpoint:
            if v < 0 or v > 7:
                raise ProofCronError(
                    code="E_RANGE",
                    kind="parse",
                    message=f"value {v} out of range for dow",
                    location=f"field {field_idx} '{full_token}'",
                    expected="0-7",
                    actual=str(v),
                    exit_code=EXIT_DATAERR,
                )
            return v
        if v == 7:
            v = 0
    if v < lo or v > hi:
        raise ProofCronError(
            code="E_RANGE",
            kind="parse",
            message=f"value {v} out of range for {field_name}",
            location=f"field {field_idx} '{full_token}'",
            expected=f"{lo}-{hi}",
            actual=str(v),
            exit_code=EXIT_DATAERR,
        )
    return v


def fields_summary_json(cron: ParsedCron) -> dict:
    """Compact field summary for validate --format json."""

    def summ(name: str, s: FrozenSet[int], lo: int, hi: int) -> dict:
        full = set(range(lo, hi + 1))
        if name == "dow":
            full = set(range(0, 7))
            s = frozenset(x if x != 7 else 0 for x in s)
        if s == frozenset(full) or (name == "dom" and s == frozenset(range(1, 32))):
            return {"wildcard": True, "count": hi - lo + 1}
        return {"wildcard": False, "values": sorted(s), "count": len(s)}

    return {
        "second": summ("second", cron.second, 0, 59),
        "minute": summ("minute", cron.minute, 0, 59),
        "hour": summ("hour", cron.hour, 0, 23),
        "dom": summ("dom", cron.dom, 1, 31),
        "month": summ("month", cron.month, 1, 12),
        "dow": summ("dow", cron.dow, 0, 6),
        "has_seconds": cron.has_seconds,
        "normalized": cron.normalized,
    }