# ProofCron — Code Olympics Winter Championship 2026 (Precision)

Timezone-aware **Unix-style cron** next-fire calculator with structured errors, field-level **explain**, and optional **proof-carrying** JSON (`--proof`). Python **>= 3.10**, **standard library only**.

## Requirements

- Python 3.10+ (`zoneinfo` in the stdlib)
- No `pip install`

## Commands (judge path)

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

Optional demo:

```bash
sh examples/demo.sh
```

## Quick start

```bash
python3 -m proofcron validate "0 30 9 * * MON-FRI"
python3 -m proofcron next "@daily" --from 2026-06-01T00:00:00Z --tz Asia/Tokyo
python3 -m proofcron match "0 0 1 1 *" --at 2026-01-01T00:00:00Z --tz UTC
python3 -m proofcron explain "0 * * * *" --at 2026-06-01T12:00:00Z --tz UTC --why-not-earlier 60
```

## CLI reference

| Subcommand | Purpose |
|---|---|
| `validate EXPR` | Parse and check semantics only |
| `next EXPR` | Next fire strictly after anchor (`--from`, `--nth`, `--limit`, `--proof`) |
| `explain EXPR --at ISO` | Per-field match breakdown; optional `--why-not-earlier [MINUTES]` (default 1440 when flag given alone) |
| `match EXPR --at ISO` | `true` / `false` |

Global flags: `--format text|json`, `--tz ZONE`, `--dst-ambiguous earlier|later|both` (`both` forbidden for `next`), `-q`, `--version`.

Environment: `PROOFCRON_TZ`, `PROOFCRON_DST_AMBIGUOUS` (CLI wins).

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 2 | Usage |
| 64 | Bad expression, timezone, or ISO |
| 65 | No fire within `--limit` (default `8y`) |
| 66 | Conflicting options (`nth<1`, `both`+`next`, `--why-not-earlier` > 10080) |

Errors are **stderr-only**, single structured block:

```text
proofcron: ERROR [E_PARSE] parse: ... (at field 0 'token')
  expected: ...
  actual: ...
  hint: ...
```

## Cron dialect

- **5 fields**: `minute hour dom month dow`
- **6 fields**: `second minute hour dom month dow` (seconds enabled)
- **Aliases**: `@yearly`/`@annually`, `@monthly`, `@weekly`, `@daily`/`@midnight`, `@hourly`
- **Names**: months `JAN`–`DEC`, dow `SUN`–`SAT` (case-insensitive); dow **0** and **7** = Sunday
- **Steps**: `*/n`, `a-b/n`, Vixie-style `n/n` (e.g. `2/5` → `2..59/5` on minute field)
- **Lists**: deduplicated, max **64** items per field; expression max **512** chars
- **DOM + DOW**: when **both** are restricted (not `*`), match days by **OR** (Vixie/cronie), not AND

### Not supported (v1)

- Quartz `?`, `L`, `W`, `#`
- Wrapping dow ranges (e.g. `FRI-SUN` → rejected with clear range error)
- Time zone suffixes inside the cron string
- Fixed-offset names like `UTC+5` (use IANA, e.g. `Etc/GMT-5`)

## Timezone and DST

- IANA zones via `zoneinfo` only
- **Gap** (spring forward): nonexistent local times **do not match**; `next` **skips** to the next valid wall time
- **Fold** (fall back): default **`earlier`** instance (`--dst-ambiguous later` for the second pass); `match`/`explain` allow `both` to treat either instant as matching

Example (New York gap):

```bash
python3 -m proofcron match "30 2 * * *" \
  --tz America/New_York --at "2020-03-08T02:30:00"
# false — nonexistent local time (wall preserved; explain labels DST gap)

python3 -m proofcron next "30 2 * * *" \
  --from 2020-03-07T12:00:00 --tz America/New_York
# 2020-03-09T02:30:00-04:00 — skips the 2020-03-08 gap

# Naive --from/--at in a gap is a loud E_DST error (64), not silent reinterpretation:
python3 -m proofcron next "30 2 * * *" \
  --from 2020-03-08T02:30:00 --tz America/New_York
# exit 64, E_DST
```

`-q` / `--quiet`: suppresses optional text extras (e.g. `[proof: …]` suffix and truncation warnings); primary stdout line or JSON is unchanged.

## Boundary cases

| ID | Behavior | Test |
|---|---|---|
| `B_EMPTY_EXPR` | Empty / missing expr → non-zero, `E_PARSE` / usage | `test_hostile_inputs#test_B_EMPTY_EXPR` |
| `B_FEW_FIELDS` | Wrong field count → 64 | `test_hostile_inputs#test_malformed_few_fields` |
| `B_BAD_RANGE` | `a>b` range (e.g. `FRI-SUN`) → 64 | `test_parse#test_B_BAD_RANGE` |
| `B_LIST_OVERFLOW` | >64 list items → 64 | `test_parse#test_B_LIST_OVERFLOW` |
| `B_DOM_DOW_OR` | dom ∪ dow when both set | `test_fields#test_B_DOM_DOW_OR_dom_hit` |
| `B_FEB_31` | Feb 31 unsatisfiable → 65 within limit | `test_hostile_inputs#test_B_FEB_31` |
| `B_LEAP_FEB_29` | Feb 29 only in leap years | `test_fields#test_B_LEAP_FEB_29` |
| `B_DST_GAP_SPRING` | Gap wall time → no match | `test_dst_gap#test_B_DST_GAP_SPRING_match_false` |
| `B_DST_FOLD_FALL_EARLIER` | Fold resolves earlier UTC by 1h vs later | `test_dst_fold#test_B_DST_FOLD_FALL_EARLIER` |
| `B_DST_FOLD_FALL_LATER` | `later` uses `fold=1` | `test_dst_fold#test_B_DST_FOLD_FALL_LATER` |
| `B_TZ_INVALID` | Bad IANA / `UTC+5` → `E_TZ` | `test_hostile_inputs#test_B_TZ_INVALID`, `#test_tz_fixed_offset` |
| `B_ISO_INVALID` | Bad ISO → `E_ISO` | `test_iso#test_B_ISO_INVALID`, `test_hostile_inputs#test_B_ISO_INVALID_cli` |
| `B_LIMIT_NO_MATCH` | Sparse expr hits `--limit` → 65 | `test_hostile_inputs#test_B_LIMIT_NO_MATCH` |
| `B_EXPR_TOO_LONG` | >512 chars → 64 | `test_parse#test_B_EXPR_TOO_LONG` |
| `B_NTH_ZERO` | `--nth 0` → 66 | `test_cli_integration#test_B_NTH_ZERO` |
| `B_AMBIGUOUS_BOTH_WITH_NEXT` | `both` + `next` → 66 | `test_cli_integration#test_B_AMBIGUOUS_BOTH_WITH_NEXT` |

## Design summary

- **Search**: field-jumping odometer over allowed second/minute/hour/day/month sets, with dom/dow OR; each candidate wall time is localized through `tzutil` (gap skip, fold policy) and checked against shared `fields` predicates. Hard cap **2_000_000** iterations; `--limit` default **8y**.
- **Oracle**: `tests/oracle/brute.py` minute- or second-step scanner using `match_instant` only — **does not import** `proofcron.search`; differential tests in `test_diff_oracle.py` (UTC, New York, London; six-field shorter window).
- **Proof**: `--proof` embeds normalized expr, per-field witness, dom/dow OR attribution, and DST kind (`proof.py` schema in `DESIGN.md` §2.5).

Full pre-window design: [`DESIGN.md`](DESIGN.md).

## AI tools disclosure

- **Cursor Agent** (Composer): implementation of modules, tests, README drafting, and refactors during the 72h build window.
- **Human-directed** frozen spec: `DESIGN.md` (written before the window); DST golden values and oracle agreement reviewed manually.
- The team can walk through `tzutil.py`, `search.py`, `parse.py`, and the independent oracle line-by-line.

## Demo video

<!-- TODO: paste screencast URL before submission (clone → unittest → explain/proof/DST CLI) -->

**Placeholder:** _video link goes here_

## Team / registration

<!-- TODO: team names and registration emails before submission -->

**Placeholder:** _team roster and emails_

## Repository layout

```text
proofcron/          # library + CLI package
tests/              # unittest suite (hostile inputs, DST, oracle, CLI)
tests/oracle/       # brute-force reference scanner
examples/demo.sh    # optional judge demo script
DESIGN.md           # frozen design spec
README.md           # this file
```