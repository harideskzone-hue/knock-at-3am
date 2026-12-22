# VIZHI

Local login-record watchman. Design: `docs/BLUEPRINT.md` (v1.0, frozen). Status: `docs/STATUS.md`.
Everything here uses made-up data and runs on one laptop with no cloud, paid API, GPU or LLM.

    make setup   install Python 3.12 + Node dependencies and the test browser (needs network once)
    make dev     working on the page: API on :8765, Vite dev server on :5173 (not for demos)
    make demo    DEMOS: the built page served by the Python server under the strict CSP, :8765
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
