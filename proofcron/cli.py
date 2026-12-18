"""Argparse CLI for proofcron subcommands."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from proofcron import __version__
from proofcron.errors import (
    EXIT_CONFLICT,
    EXIT_DATAERR,
    EXIT_INTERNAL,
    EXIT_NO_MATCH,
    EXIT_OK,
    EXIT_USAGE,
    ProofCronError,
    usage_error,
    write_error_stderr,
)
from proofcron.explain import explain_at, format_explain_text
from proofcron.iso import parse_iso
from proofcron.parse import fields_summary_json, parse_expression
from proofcron.proof import build_proof
from proofcron.schedule import match_instant
from proofcron.search import next_fire
from proofcron.tzutil import (
    instant_to_wall,
    load_timezone,
    localize_naive_wall,
    parse_limit_duration,
)
from proofcron.verify import load_proof_document, verify_proof_object

MAX_NTH = 10_000


def main(argv: list[str] | None = None) -> None:
    try:
        _main_inner(argv)
    except ProofCronError as e:
        write_error_stderr(e)
        raise SystemExit(e.exit_code)
    except SystemExit:
        raise
    except Exception as e:
        err = ProofCronError(
            code="E_INTERNAL",
            kind="internal",
            message=str(e) or type(e).__name__,
            exit_code=EXIT_INTERNAL,
        )
        write_error_stderr(err)
        raise SystemExit(EXIT_INTERNAL)


def _main_inner(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        raise SystemExit(EXIT_USAGE)

    fmt_json = getattr(args, "format", "text") == "json"
    quiet = getattr(args, "quiet", False)
    tz_name = getattr(args, "tz", None) or os.environ.get("PROOFCRON_TZ", "UTC")
    tz = load_timezone(tz_name)
    amb = getattr(args, "dst_ambiguous", None) or os.environ.get(
        "PROOFCRON_DST_AMBIGUOUS", "earlier"
    )
    if amb not in ("earlier", "later", "both"):
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message=f"invalid PROOFCRON_DST_AMBIGUOUS / --dst-ambiguous: {amb!r}",
            expected="earlier, later, or both",
            exit_code=EXIT_CONFLICT,
        )

    if args.command == "validate":
        _cmd_validate(args.expr, fmt_json)
    elif args.command == "next":
        if amb == "both":
            raise ProofCronError(
                code="E_CONFLICT",
                kind="conflict",
                message="--dst-ambiguous both is not allowed for next",
                exit_code=EXIT_CONFLICT,
            )
        _cmd_next(args, tz, tz_name, amb, fmt_json, quiet)
    elif args.command == "explain":
        _cmd_explain(args, tz, tz_name, amb, fmt_json)
    elif args.command == "match":
        _cmd_match(args, tz, amb, fmt_json)
    elif args.command == "verify-proof":
        _cmd_verify_proof(args, fmt_json)


def _add_global_flags(p: argparse.ArgumentParser, *, suppress_defaults: bool = False) -> None:
    default_fmt: object = argparse.SUPPRESS if suppress_defaults else "text"
    default_tz: object = argparse.SUPPRESS if suppress_defaults else None
    default_dst: object = argparse.SUPPRESS if suppress_defaults else None
    p.add_argument("--format", choices=("text", "json"), default=default_fmt)
    p.add_argument("-q", "--quiet", action="store_true", default=argparse.SUPPRESS if suppress_defaults else False)
    p.add_argument("--tz", default=default_tz, help="IANA timezone (default UTC)")
    p.add_argument(
        "--dst-ambiguous",
        choices=("earlier", "later", "both"),
        default=default_dst,
        dest="dst_ambiguous",
    )


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="proofcron", description="ProofCron cron calculator")
    p.add_argument(
        "--version",
        action="version",
        version=f"proofcron {__version__} (Python >=3.10)",
    )
    _add_global_flags(p)
    common = argparse.ArgumentParser(add_help=False)
    _add_global_flags(common, suppress_defaults=True)

    sub = p.add_subparsers(dest="command")

    v = sub.add_parser(
        "validate", help="validate cron expression", parents=[common]
    )
    v.add_argument("expr")

    n = sub.add_parser("next", help="compute next fire time", parents=[common])
    n.add_argument("expr")
    n.add_argument("--from", dest="from_iso", default=None)
    n.add_argument("--nth", type=int, default=1)
    n.add_argument("--limit", default="8y")
    n.add_argument("--proof", action="store_true")

    e = sub.add_parser("explain", help="explain match at time", parents=[common])
    e.add_argument("expr")
    e.add_argument("--at", required=True, dest="at_iso")
    e.add_argument(
        "--why-not-earlier",
        nargs="?",
        const=1440,
        default=None,
        type=int,
        dest="why_not",
        metavar="MINUTES",
    )

    m = sub.add_parser("match", help="test if time matches", parents=[common])
    m.add_argument("expr")
    m.add_argument("--at", required=True, dest="at_iso")

    vp = sub.add_parser(
        "verify-proof",
        help="independently verify a next --proof JSON object",
        parents=[common],
    )
    vp.add_argument(
        "path",
        help="proof JSON file path, or - for stdin (pipe from next --format json --proof)",
    )

    return p


def _parse_anchor(from_iso: str | None, tz, amb: str) -> datetime:
    if from_iso is None:
        return datetime.now(timezone.utc)
    parsed = parse_iso(from_iso, default_tz=tz)
    if parsed.is_naive_wall:
        loc = localize_naive_wall(
            parsed.naive_wall, tz, amb, reject_gap=True
        )
        assert loc.instant is not None
        return loc.instant
    return parsed.instant_utc


def _cmd_validate(expr: str, fmt_json: bool) -> None:
    cron = parse_expression(expr)
    if fmt_json:
        out = {"status": "ok", "fields": fields_summary_json(cron)}
        sys.stdout.write(json.dumps(out, separators=(",", ":")) + "\n")
    else:
        sys.stdout.write("OK\n")


def _cmd_next(args, tz, tz_name: str, amb: str, fmt_json: bool, quiet: bool) -> None:
    if args.nth < 1:
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message=f"--nth must be >= 1, got {args.nth}",
            exit_code=EXIT_CONFLICT,
        )
    if args.nth > MAX_NTH:
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message=f"--nth {args.nth} exceeds maximum {MAX_NTH}",
            hint="use a smaller --nth or widen --limit only after reducing nth",
            exit_code=EXIT_CONFLICT,
        )
    anchor = _parse_anchor(args.from_iso, tz, amb)
    limit = parse_limit_duration(args.limit)
    cron = parse_expression(args.expr)
    instant = next_fire(cron, anchor, tz, nth=args.nth, limit=limit, ambiguous=amb)
    wall = instant_to_wall(instant, tz)

    if fmt_json:
        payload = {
            "next": wall.isoformat(),
            "instant_utc": instant.astimezone(timezone.utc).isoformat(),
            "tz": tz_name,
            "nth": args.nth,
        }
        if args.proof:
            payload["proof"] = build_proof(
                cron, instant, tz, anchor, ambiguous=amb, nth=args.nth
            )
        sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    else:
        line = (
            f"{wall.isoformat()} (Instant UTC: "
            f"{instant.astimezone(timezone.utc).isoformat()})"
        )
        if args.proof and not quiet:
            proof = build_proof(cron, instant, tz, anchor, ambiguous=amb, nth=args.nth)
            line += f" [proof: dom_dow_or={proof['match']['dom_dow_or']}]"
        if len(line) > 8192 and not quiet:
            sys.stderr.write(
                "proofcron: WARNING: text output truncated; use --format json\n"
            )
            line = line[:8192]
        sys.stdout.write(line + "\n")


def _cmd_explain(args, tz, tz_name: str, amb: str, fmt_json: bool) -> None:
    wne = args.why_not if args.why_not is not None else 0
    if wne < 0:
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message="--why-not-earlier must be non-negative",
            exit_code=EXIT_CONFLICT,
        )
    if wne > 10080:
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message=f"--why-not-earlier {wne} exceeds maximum 10080",
            exit_code=EXIT_CONFLICT,
        )
    cron = parse_expression(args.expr)
    parsed = parse_iso(args.at_iso, default_tz=tz)
    if parsed.is_naive_wall:
        data = explain_at(
            cron,
            None,
            tz,
            ambiguous=amb,
            why_not_earlier_minutes=wne,
            wall_naive=parsed.naive_wall,
        )
    else:
        data = explain_at(
            cron,
            parsed.instant_utc,
            tz,
            ambiguous=amb,
            why_not_earlier_minutes=wne,
        )
    if fmt_json:
        sys.stdout.write(json.dumps(data, separators=(",", ":")) + "\n")
    else:
        sys.stdout.write(format_explain_text(data) + "\n")


def _cmd_verify_proof(args, fmt_json: bool) -> None:
    if args.path == "-":
        raw = sys.stdin.read()
    else:
        with open(args.path, encoding="utf-8") as f:
            raw = f.read()
    proof = load_proof_document(raw)
    verify_proof_object(proof)
    if fmt_json:
        sys.stdout.write(json.dumps({"status": "ok"}, separators=(",", ":")) + "\n")
    else:
        sys.stdout.write("OK\n")


def _cmd_match(args, tz, amb: str, fmt_json: bool) -> None:
    cron = parse_expression(args.expr)
    parsed = parse_iso(args.at_iso, default_tz=tz)
    if parsed.is_naive_wall:
        loc = localize_naive_wall(parsed.naive_wall, tz, amb, reject_gap=False)
        if loc.instant is None:
            ok = False
        else:
            ok = match_instant(cron, loc.instant, tz, ambiguous=amb)
    else:
        ok = match_instant(cron, parsed.instant_utc, tz, ambiguous=amb)
    if fmt_json:
        sys.stdout.write(
            json.dumps({"match": ok}, separators=(",", ":")) + "\n"
        )
    else:
        sys.stdout.write(("true" if ok else "false") + "\n")