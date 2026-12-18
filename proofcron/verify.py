"""Independent verification of proof-carrying JSON from ``next --proof``."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.errors import EXIT_DATAERR, EXIT_NO_MATCH, ProofCronError
from proofcron.fields import match_day
from proofcron.iso import parse_iso
from proofcron.parse import parse_expression
from proofcron.proof import build_match_witness
from proofcron.search import next_fire
from proofcron.tzutil import DstKind, dst_info_for_instant, load_timezone, wall_to_instant

_REQUIRED_PROOF_KEYS = frozenset(
    {
        "expr_normalized",
        "tz",
        "anchor_utc",
        "instant_utc",
        "match",
        "dst",
    }
)
_REQUIRED_MATCH_FIELDS = frozenset(
    {"second", "minute", "hour", "dom", "month", "dow", "dom_dow_or", "dom_matched", "dow_matched"}
)


class VerifyFailure(ProofCronError):
    """Proof JSON is well-formed but fails an independent check."""

    def __init__(self, check: str, detail: str) -> None:
        super().__init__(
            code="E_LIMIT",
            kind="verify",
            message=f"proof verification failed: {check}: {detail}",
            exit_code=EXIT_NO_MATCH,
        )
        self.check = check


def load_proof_document(raw: str) -> dict:
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message=f"malformed JSON: {e.msg}",
            location=f"json position {e.pos}",
            exit_code=EXIT_DATAERR,
        ) from e
    if not isinstance(doc, dict):
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message="proof document must be a JSON object",
            exit_code=EXIT_DATAERR,
        )
    if "proof" in doc and isinstance(doc["proof"], dict):
        return doc["proof"]
    return doc


def verify_proof_object(proof: dict) -> None:
    """Raise VerifyFailure or ProofCronError on failure; return silently on success."""
    _check_schema(proof)
    expr = proof["expr_normalized"]
    tz_name = proof["tz"]
    cron = parse_expression(expr)
    tz = load_timezone(tz_name)

    anchor = parse_iso(proof["anchor_utc"]).instant_utc
    instant = parse_iso(proof["instant_utc"]).instant_utc

    if instant <= anchor:
        raise VerifyFailure("ordering", "instant_utc must be strictly after anchor_utc")

    amb = proof.get("dst_ambiguous", "earlier")
    if amb not in ("earlier", "later", "both"):
        raise VerifyFailure("dst_ambiguous", f"unsupported policy {amb!r}")

    wall = instant.astimezone(tz).replace(tzinfo=None)
    wm = proof["match"]
    _check_witness(cron, wall, wm)

    _check_dst(proof["dst"], instant, tz, wall, amb)

    nth = int(proof.get("nth", 1))
    if nth < 1:
        raise VerifyFailure("nth", "must be >= 1")
    limit_years = 8
    from datetime import timedelta

    recomputed = next_fire(
        cron,
        anchor,
        tz,
        nth=nth,
        limit=timedelta(days=365 * limit_years),
        ambiguous=amb if amb != "both" else "earlier",
    )
    if recomputed != instant:
        raise VerifyFailure(
            "minimality",
            f"recomputed next {recomputed.isoformat()} != claimed {instant.isoformat()}",
        )


def _check_schema(proof: dict) -> None:
    missing = _REQUIRED_PROOF_KEYS - proof.keys()
    if missing:
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message=f"proof missing required keys: {sorted(missing)}",
            exit_code=EXIT_DATAERR,
        )
    for key in _REQUIRED_PROOF_KEYS:
        if not isinstance(proof[key], str) and key not in ("match", "dst"):
            raise ProofCronError(
                code="E_PARSE",
                kind="verify",
                message=f"proof field {key!r} has wrong type",
                exit_code=EXIT_DATAERR,
            )
    m = proof["match"]
    if not isinstance(m, dict):
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message="proof.match must be an object",
            exit_code=EXIT_DATAERR,
        )
    if _REQUIRED_MATCH_FIELDS - m.keys():
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message="proof.match missing required witness fields",
            exit_code=EXIT_DATAERR,
        )
    d = proof["dst"]
    if not isinstance(d, dict) or "kind" not in d:
        raise ProofCronError(
            code="E_PARSE",
            kind="verify",
            message="proof.dst must be an object with kind",
            exit_code=EXIT_DATAERR,
        )


def _check_witness(cron, wall, wm: dict) -> None:
    truth = build_match_witness(cron, wall)
    for fname in ("second", "minute", "hour", "dom", "month", "dow"):
        w = wm[fname]
        t = truth[fname]
        if w.get("value") != t["value"]:
            raise VerifyFailure(fname, f"witness value {w.get('value')} != wall {t['value']}")
        if bool(w.get("ok")) != bool(t["ok"]):
            raise VerifyFailure(fname, f"ok flag {w.get('ok')} != actual match {t['ok']}")
    if bool(wm.get("dom_dow_or")) != truth["dom_dow_or"]:
        raise VerifyFailure("dom_dow_or", "OR attribution mismatch")
    if bool(wm.get("dom_matched")) != truth["dom_matched"]:
        raise VerifyFailure("dom_matched", "dom_matched mismatch")
    if bool(wm.get("dow_matched")) != truth["dow_matched"]:
        raise VerifyFailure("dow_matched", "dow_matched mismatch")

    day_detail = match_day(cron, wall)
    if not day_detail.day_ok:
        raise VerifyFailure("match", "claimed instant does not satisfy dom/dow day rule")


def _check_dst(dst: dict, instant: datetime, tz: ZoneInfo, wall, amb: str) -> None:
    loc = wall_to_instant(
        wall.year,
        wall.month,
        wall.day,
        wall.hour,
        wall.minute,
        wall.second,
        tz,
        ambiguous=amb if amb != "both" else "earlier",
    )
    kind = dst.get("kind")
    if loc.kind == DstKind.GAP:
        if kind != DstKind.GAP.value:
            raise VerifyFailure("dst", f"wall is DST gap but proof claims {kind!r}")
        return
    if loc.kind == DstKind.FOLD:
        if kind != DstKind.FOLD.value:
            raise VerifyFailure("dst", f"wall is ambiguous fold but proof claims {kind!r}")
        if not dst.get("ambiguous"):
            raise VerifyFailure("dst", "fold requires ambiguous=true")
        if dst.get("fold") != loc.fold:
            raise VerifyFailure("dst", "fold index mismatch")
        return
    if kind in (DstKind.GAP.value, DstKind.FOLD.value):
        raise VerifyFailure("dst", f"proof claims {kind} but wall localizes normally")
    base = dst_info_for_instant(instant, tz)
    if kind != base["kind"]:
        raise VerifyFailure("dst", f"kind {kind!r} != expected {base['kind']!r}")