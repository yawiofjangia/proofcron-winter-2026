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
| `verify-proof PATH` | Independently check JSON from `next --format json --proof` (`-` = stdin) |

`next` flags: `--from ISO` (default: now UTC), `--nth N` (default 1, max **10000** / `MAX_NTH`), `--limit DURATION` (default **`8y`**, max 8 years), `--proof`.

Global flags: `--format text|json`, `--tz ZONE`, `--dst-ambiguous earlier|later|both` (`both` forbidden for `next`), `-q`, `--version`.

Environment: `PROOFCRON_TZ`, `PROOFCRON_DST_AMBIGUOUS` (invalid value → **66** `E_CONFLICT`; CLI wins over env).

### verify-proof

Recomputes `next` from the proof’s `anchor_utc`, `expr_normalized`, `tz`, `nth`, and `dst_ambiguous`; checks witness values, dom/dow OR flags, and DST block. Unknown top-level keys are ignored; missing required proof keys → **64**. False proof → **65**; valid → `OK` or `{"status":"ok"}`.

```bash
python3 -m proofcron --format json next "0 9 * * *" \
  --from 2026-01-01T00:00:00Z --tz UTC --proof | python3 -m proofcron verify-proof -
```

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 2 | Usage |
| 64 | Bad expression, timezone, or ISO |
| 65 | No fire within `--limit`, proof failed verification, or datetime outside years **1–9999** |
| 66 | Conflicting options (`nth<1`, `nth>MAX_NTH`, `both`+`next`, `--why-not-earlier` > 10080, bad `PROOFCRON_DST_AMBIGUOUS`) |
| 70 | Unexpected internal error (`E_INTERNAL`; should not appear on valid CLI inputs) |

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
- **Numeric tokens**: ASCII digits `0-9` only (Unicode digits rejected with `E_PARSE` / `E_ISO`)
- **DOW ranges**: `5-7` = Fri–Sun; `0-7` / `SUN-SAT` = whole week; `7` or `7-7` = Sunday; wrapping ranges like `FRI-SUN` (5→0) still **rejected**
- **Steps**: `*/n`, `a-b/n`, Vixie-style `n/n` (e.g. `2/5` → `2..59/5` on minute field)
- **Lists**: deduplicated, max **64** items per field; expression max **512** chars
- **DOM + DOW**: when **both** are restricted (not `*`), match days by **OR** (Vixie/cronie), not AND

### Not supported (v1)

- Quartz `?`, `L`, `W`, `#`
- Wrapping dow ranges (e.g. `FRI-SUN` → rejected with clear range error)
- Time zone suffixes inside the cron string
- Fixed-offset names like `UTC+5` (use IANA, e.g. `Etc/GMT-5`)

### ISO subset (`--from`, `--at`, proof timestamps)

- **Date-only** `YYYY-MM-DD` → midnight `00:00:00` on that calendar day (naive wall if no suffix; use `--tz` or add offset)
- **Separator**: `T` or **space** between date and time
- **Offset**: `Z` or `±HH:MM` with hours **00–23**, minutes **00–59**, total magnitude strictly under 24h (e.g. `+24:00` → **64** `E_ISO`)
- **Fractional seconds** optional; components use ASCII digits only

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
| `B_ISO_OFFSET_24H` | `+24:00` offset → 64, no traceback | `test_pass3#test_offset_hours_24_rejected` |
| `B_UNICODE_DIGIT` | Arabic-Indic digit in field → 64 | `test_pass3#test_arabic_indic_minute_rejected` |
| `B_DOW_RANGE_5_7` | `5-7` includes Sunday via 7 | `test_pass3#test_B_DOW_RANGE_5_7` |
| `B_DATETIME_OVERFLOW` | Anchor near 9999 → 65 `E_LIMIT` | `test_pass3#test_next_near_9999_no_traceback` |
| `B_ENV_DST_AMBIGUOUS` | Bad `PROOFCRON_DST_AMBIGUOUS` → 66 | `test_pass3#test_B_ENV_DST_AMBIGUOUS_INVALID` |
| `B_VERIFY_PROOF` | Pipe `next --proof` → `verify-proof -` | `test_pass3#test_pipe_next_verify` |

### Self-verification (mutation spot-check, DESIGN §4.3)

Intentionally break dom/dow OR in `fields.py` (restore afterward):

```bash
sed -i 's/day_ok = dom_ok or dow_ok/day_ok = dom_ok and dow_ok/' proofcron/fields.py
python3 -m unittest tests.test_fields.TestFields.test_B_DOM_DOW_OR_dom_hit \
  tests.test_fields.TestFields.test_B_DOM_DOW_OR_dow_hit -v
# FAILED — AssertionError: False is not true (2 failures)
git checkout -- proofcron/fields.py
```

(Differential oracle tests share `match_instant` and may still pass; the field unit tests catch OR semantics.)

## Design summary

- **Search**: field-jumping odometer over allowed second/minute/hour/day/month sets, with dom/dow OR; each candidate wall time is localized through `tzutil` (gap skip, fold policy) and checked against shared `fields` predicates. Hard cap **2_000_000** iterations; `--limit` default **8y**.
- **Oracle**: `tests/oracle/brute.py` minute- or second-step scanner using `match_instant` only — **does not import** `proofcron.search`; differential tests in `test_diff_oracle.py` (UTC, New York, London; six-field shorter window).
- **Proof**: `--proof` embeds normalized expr, `nth`, `dst_ambiguous`, per-field witness, dom/dow OR attribution, and DST kind; **`verify-proof`** recomputes minimality (`proof.py` / `verify.py`).
- **No traceback discipline**: CLI catches `E_INTERNAL` (70); `test_pass3#test_fuzz_hostile_cli_corpus` hammers **300** seeded hostile argv/ISO strings in-process (exit ∈ {0,2,64,65,66} only).

Full pre-window design: [`DESIGN.md`](DESIGN.md).

## AI tools disclosure

- **Cursor Agent** (Composer): implementation of modules, tests, README drafting, and refactors during the 72h build window.
- **Human-directed** frozen spec: `DESIGN.md` (written before the window); DST golden values and oracle agreement reviewed manually.
- The team can walk through `tzutil.py`, `search.py`, `parse.py`, and the independent oracle line-by-line.

## Demo video

[`docs/demo.mp4`](docs/demo.mp4) — 34-second terminal demo (real command
output): full test suite → DST gap skip → proof-carrying JSON →
`verify-proof` pipe → `explain` on a nonexistent wall time → hostile input
failing loudly. Direct link:
https://github.com/yawiofjangia/proofcron-winter-2026/blob/main/docs/demo.mp4

## Team / registration

<!-- TODO: team names and registration emails before submission -->

**Placeholder:** _team roster and emails_

## Repository layout

```text
proofcron/          # library + CLI package
tests/              # unittest suite (hostile inputs, DST, oracle, CLI)
tests/oracle/       # brute-force reference scanner
examples/demo.sh    # optional judge demo script
docs/demo.mp4       # 34s terminal demo video
DESIGN.md           # frozen design spec
README.md           # this file
```