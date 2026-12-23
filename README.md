# VIZHI

**All data here is made up.** Vizhi runs on one laptop at 127.0.0.1, with no cloud, paid
service, GPU or LLM; nothing is sent anywhere.

## What Vizhi does

Vizhi reads a company's login records (user, time, city, succeeded or failed) and shows which
ones a person should look at first, and why. Every alert says which rule raised it and shows
the original lines exactly as received.

**The three rules** raise every required alert:

- **Burst of failed logins**: 5 or more failed logins of one user within 10 minutes.
- **Two far-apart cities**: one user at two known places at least 200 km apart within an hour.
- **Night login**: a successful login from 1 to 4 a.m. company time.

Alerts are High, Medium or Low by fixed, visible rules ("order-1"), always written as a word.

**Beyond the three rules** are two fixed extra checks that never raise or hide a required alert:
a successful login from a country the person has never logged in from (after at least 10
earlier successful logins on at least 5 days), and a *suspected* shared source (3 or more
accounts with failed logins from one city new to each, within 6 hours; suspected, never proof). The page also groups
each person's alerts into cases, offers an optional learned order, a blind-spot map, reviews
with undo, and a Judge challenge that runs a made-up attack through the real rules.

## Start

    make setup   once (needs network once; Node is pinned in .nvmrc)
    make demo    then open http://127.0.0.1:8765: 248 alerts, 24 High, 13 Medium, 211 Low

Stop the server with Ctrl+C; `make demo-reset` then starts the demo from scratch.
`docs/DEMO.md` has the stage steps.

## How well it works, on made-up worlds

`uv run python -m evals.full_product` (writes `evals/results_full_product.json`): 200 made-up
companies in each of two worlds, on seeds never used for tuning; five cases read a week,
weeks 2 to 4; a case counts as finding an attack only if at least half its records belong to
that attack.

| | Required rules only | Isolation Forest | Vizhi with its extra checks |
|---|---|---|---|
| World A: attacks found | 59.0% | 53.8% | 74.0% |
| World A: cases read that found one (precision) | 35.0% | 33.2% | 38.0% |
| World B: attacks found | 12.6% | 53.3% | 63.1% |
| World B: precision | 2.5% | 27.6% | 12.5% |

Vizhi minus Isolation Forest, attacks found, 95% interval: World A +17.2 to +23.5 points,
World B +6.6 to +12.9 points. In World B the Isolation Forest is more precise (27.6% against
12.5%). **Both worlds have one author, so this is not independent.**

Design: `docs/BLUEPRINT.md` (v1.0, frozen). Decisions: `docs/DECISIONS.md`.

## Commands

    make setup   install Python 3.12 + Node dependencies and the test browser (needs network once)
    make dev     working on the page: API on :8765, Vite dev server on :5173 (not for demos)
    make demo    DEMOS: the built page served by the Python server under the strict CSP, :8765.
                 Uses data/demo.db; if it is empty, loads samples/sample_logins.csv first.
    make demo-reset   delete data/demo.db (only that file; refuses any other path)
    make test    build the web page, then run all tests
    make check   format, lint, types, generated-types check, build, tests
    make gen     regenerate the TypeScript API types from the server schema
    make audit-head                         print the audit chain's length and head hash
    make audit-verify LENGTH=N HEAD=hash    verify, and detect a removed last row

Node is pinned in `.nvmrc` (one LTS release); `make setup` refuses a different major version.

## Importing logins (Phase 1)

Open the page, choose a CSV file with `user`, `time`, `city`, `success` columns (common alternative
header names, `,` `;` or tab separators and UTF-8 are accepted) and press Preview or Import.
Slash dates are read day-first (`DD/MM/YYYY`); a file that can only be read month-first is refused,
never guessed. Times with no offset are in the company time zone (default Asia/Kolkata).

Every record ends up counted as accepted, rejected (with line number, original text and reason) or
skipped. **Skipped** means the row looks identical to one already stored (overlapping exports). With
times that have no seconds, two real failed logins in the same minute can look identical, so the
page always shows the skipped count; tick "keep every row" to store them all.

`samples/sample_logins.csv` (made-up, 5,658 records, all accepted) and `samples/messy_logins.csv`
(made-up, 42 records written by `tools/make_messy_sample.py`) are included. The messy file's
expected result is **42 records: 25 accepted, 17 rejected, 0 skipped, 2 unknown cities**. It holds
every kind of rejected row, an unknown city, five identical failures, a decomposed-accent name, a zero-width-space look-alike of `priya` and
hostile user names (`<img src=x onerror=alert(1)>`, `=HYPERLINK(...)`), which are stored and shown
as plain text. `tests/contract/test_messy_sample.py` checks these counts.

    python tools/measure_import.py   import 100,000 made-up rows over HTTP and report time and memory

## Alerts (Phase 2)

Every stored record is checked by three rules, in the same transaction that stores it:
NIGHT (a successful login from 01:00 to 04:00 company time), BURST (5 or more failed logins of
one user within 10 minutes) and TWO_CITY (one user at two known places at least 200 km apart
within an hour). The page lists them newest first; they are not ranked. Records with an unknown
city are counted as "distance not checked".

    python tools/sample_report.py      alerts raised by samples/sample_logins.csv
    python tools/mutate_rules.py       change each rule limit and bound; every change must fail a test
    python tools/measure_import.py --live-seconds 60   100,000 rows, then 50 live records a second

The Phase 2 sentence "they are not ranked" is replaced in Phase 3: see below.

## First dashboard (Phase 3)

Five screens, all on made-up data: Overview (a sentence, counts, every login as a dot by day
and hour with the 1-4 a.m. band, the five worst alerts), Alert centre (one list, worst first,
filters, real paging), Alert detail (why it is placed where it is, every record with the
original line, file and line number, observed vs calculated), Import, and Add a login (through
the real `POST /api/events`). Alerts are ordered by fixed rules ("order-1"): High, Medium, Low,
then repeats, then newest ("Ordered by fixed, visible rules."). New alerts appear without a reload through
`GET /api/stream`.

    python tools/measure_api.py        API times on the 18,761-alert database
    python tools/measure_attack.py     next live login under attack-sized histories
    python tools/measure_live_ui.py    request sent -> alert on screen, 50 a second for 60 s
    python tools/mutate_phase3.py      break order, paging, a rule, the stream, the cache, the page
    python tools/screens.py            screenshots of every screen at 1366x768 and 390 px
