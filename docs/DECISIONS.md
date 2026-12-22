# Decisions

Each entry: what, why. Blueprint v1.0 is frozen; these fill gaps and never change it.

## Gaps filled

- **D1. Column types, keys, indexes.** Section 12 lists names only. Added `INTEGER PRIMARY KEY AUTOINCREMENT`
  ids (AUTOINCREMENT so deleted ids are never reused), NOT NULL, CHECK and foreign keys. Times are UTC milliseconds as INTEGER.
- **D2. `schema_migration` table.** Needed to version migrations. It is insert-only too (cheap and safer).
- **D3. Learner denied also on `import_batch` and `rejected_row`.** Phase 0 brief names six tables; the other two insert-only facts get the same protection. Stricter, never looser.
- **D4. LoginEvent required fields.** Brief says "four required fields"; Appendix A lists more. The four user-supplied ones
  (`user_name`, `ts_utc`, `city_raw`, `success`) are required from a source; the provenance fields
  (`user_key`, `raw_text`, `batch_id`, `line_no`, `received_at`, `order_key`) are required on a stored event. `place_id`, `event_id`, `ip`, `device_id`, `session_id` are optional.
- **D5. "Confirmed".** *Superseded by R7 below.* (Originally: any stored Review except `not_sure`.)
- **D6. Health body.** Section 13 says version, queue length, latency; this phase's brief says version, schema version, database status. The brief wins for Phase 0; HTTP 503 with the same body when the database is unreachable.
- **D7. OrderKey text form.** `ts_utc` zero-padded to 19 digits, then fields joined by U+001F, `occurrence` zero-padded to 10 digits. Fields may not contain control characters U+0000 to U+001F, so text order equals tuple order. `ts_utc` must be ≥ 0.
- **D8. Priority rows.** `PointRow` stores raw value, limit, history factor, weight and points. Phase 0 checks that the totals add up, not that raw × weight = points (that is the Phase 5 algorithm).
- **D9. Playwright for Python** drives the browser test, so one pytest run can start and stop the server.
- **D10. Node.** *Superseded by R8 below.*
- **D11. CSP in dev.** The strict policy is set by the API server and applies to the built page it serves (also what the browser test uses). Vite's dev server injects an inline script for hot reload and is exempt.

## Dependencies (one-line reason each)

Versions are those installed on 22 Dec 2026 and pinned by `uv.lock` and `web/pnpm-lock.yaml`.

| Dependency | Version | Reason |
| --- | --- | --- |
| fastapi | 0.168.4 | API server and OpenAPI schema (blueprint section 14) |
| uvicorn | 0.58.0 | Serves the FastAPI app on 127.0.0.1 |
| pydantic | 2.14.4 (via fastapi) | Typed API response models that produce the schema |
| pytest | 9.2.0 | Test runner (section 17) |
| hypothesis | 6.177.3 | Random-input tests, required for OrderKey (test 7) |
| ruff | 0.17.8 | One tool for Python format and lint |
| mypy | 2.5.0 | Strict static types; also proves bits + points is a type error |
| httpx2 | 2.18.1 | Required by FastAPI's TestClient (the `httpx` route is deprecated and warns) |
| pytest-playwright / playwright | 0.10.0 / 1.66.1 | Real-browser test with the network blocked (test 11) |
| react, react-dom | 19.3.1 | Frontend (section 14) |
| vite, @vitejs/plugin-react | 8.4.5, 6.3.1 | Build and dev server (section 14) |
| typescript | 5.9.3 | Pinned to 5.x: openapi-typescript 7.13 declares a peer range of ^5, and 7.x would leave an unmet peer |
| openapi-typescript | 7.13.0 | Generates TypeScript types from the API schema, so none are handwritten |
| @biomejs/biome | 2.6.11 | One tool for web format and lint instead of ESLint plus Prettier |
| @types/node | 26.6.12 | Vite's own type declarations use `Buffer`; `tsc` fails without it |

Not installed yet, on purpose: NumPy (section 14, needed from Phase 5), scikit-learn and SciPy (evals only, Phase 4), Vitest (no frontend logic worth a unit test yet; the browser test covers the one page), D3.

## More decisions made while building

- **D12. Connection settings are verified, not assumed.** The factory reads back journal mode, foreign keys and recursive triggers and raises if they are not WAL/1/1. In-memory databases are refused because they cannot use WAL.
- **D13. Learner authorizer also denies** every PRAGMA (including reads), CREATE/DROP of triggers, DROP/ALTER TABLE, DROP VIEW, ATTACH and DETACH. Settings of a learner connection are captured at creation, because the learner may not read PRAGMAs afterwards. See R2: this is protection against mistakes, not a sandbox.
- **D14. Review gate.** `Review` can only be built by `Review.from_human_action` (a private token). This is convention inside one process; a test also forbids `evals/` and `server/learner/` from mentioning it, and the database refuses a `verified` link without a real `review` row.
- **D15. Audit chain.** The hash is SHA-256 over a JSON array of previous hash and every field. The first row's previous hash is 64 zeros. A cut-off tail is detectable only with a hash saved elsewhere (passed as `expected_head`), exactly as section 12 says.
- **D16. Health check never creates a database** and answers 503 for a missing file or a schema behind the shipped migrations.
- **D17. API docs pages are off** (`/docs`, `/redoc`) because they load scripts from a CDN; `/api/openapi.json` stays. Requests whose Host header is not `127.0.0.1` or `localhost` are refused.
- **D18. `engine/` uses an import allowlist** (pure standard-library modules plus `engine`) instead of a block list. NumPy will need a written reason here before Phase 5.

## Supervisor rulings after Phase 0 review (22 Dec 2026)

- **R1. Approved as proposed:** the health body (D6), the LoginEvent field split (D4), the `'quiet'` value of `blind_spot.tier`, the wider learner deny-list (D3), the TypeScript 5 pin, and deferring alert audit rows to Phase 2.
- **R2. The learner role is protection against mistakes, not a sandbox.** The authorizer stops learner code that accidentally writes a protected table, drops a trigger or changes a PRAGMA. It does not stop hostile code running in the same process, which could remove the authorizer or open its own connection. Nothing in this repository claims more than that. The only automated defence against a second connection is `tools/check_connections.py`, which checks source code, not behaviour.
- **R3. A review has a meaning, and only `not_them` can support a takeover.** `Review.decision` is one of `it_was_them`, `not_them`, `not_sure`.
  - A confirmed `Statement` carries a `claim` (`takeover` or `benign`) and exposes its `decision`. `takeover` needs a `not_them` review, `benign` needs `it_was_them`, `not_sure` supports nothing.
  - A `verified` `CaseLink` needs a stored review whose decision is `not_them`; it carries `review_decision`. `it_was_them` and `not_sure` are rejected.
  - The database enforces the same: migration 0002 adds two triggers on `case_link` (insert and update) that refuse a `verified` link unless the referenced review says `not_them`. They fire for every role and for raw SQL. `review` is insert-only, so a stored decision cannot be changed afterwards. Migration 0001 was not edited.
- **R4. `make demo` is the only way to demo.** It builds the page and serves it from the Python server under the strict content security policy. The Vite dev server (`make dev`) is for working on the page and has no such policy.
- **R5. `make dev` is `tools/dev.py`,** which starts the API and Vite each in its own process group and stops both on Ctrl-C or SIGTERM (or if either one dies). Ports can be set with `VIZHI_PORT` and `VIZHI_WEB_PORT` (used by the tests).
- **R6. Audit anchor.** `python -m server.audit_cli head` prints `length=N head=HASH`; `verify --length N --head HASH` also checks that the first N rows are exactly as saved, which catches a removed last row. Without a saved pair, `verify` says plainly that a removed last row would not show. Save the pair somewhere the database's owner cannot edit.
- **R7. Supersedes D5.** See R3.
- **R8. Node is pinned to one current LTS: 26.15.1 ("Lithium", released 17 Dec 2026, checked against nodejs.org).** `.nvmrc` says `26.15.1`, `web/package.json` engines say `>=26.15.1 <27`, CI reads `node-version-file: .nvmrc`. `make setup` fails with a clear message if the Node major differs from `.nvmrc`. A test keeps the three in step.

## Part A: closing the learner holes (supervisor attack findings)

- **D19. The learner authorizer is an allow-list** (`server/db/connection.py`): read, transactions and savepoints; INSERT into `assessment, case_file, case_member, case_alert, case_link, learning_state, checkpoint, blind_spot`; UPDATE only `is_current` of `assessment` and `case_file`. Every other action, including any SQLite action added later and every future table, is denied. This is still protection against mistakes, not a sandbox (R2).
- **D20. Learned tables refuse deletes (added in migration 0003, beyond the three items asked).** `INSERT OR REPLACE` deletes the old row without the authorizer ever seeing a DELETE, so an allowed INSERT could still overwrite or remove a `case_link` or `case_file` row. Eight `*_never_deleted` triggers close that, for every role. Consequence: learned rows are only added, as section 12 says ("new versions are added; is_current moves"). A later phase that really needs to delete learned rows needs a new migration and a ruling. Upsert (`ON CONFLICT DO UPDATE`) is denied by the authorizer because it is an UPDATE.
- **D21. Migration 0003** (0001 and 0002 untouched): a verified `case_link` needs a `not_them` review whose `case_key` equals the link's case's `case_key` (replaces the 0002 triggers, same names); `trust` needs an `it_was_them` review; `import_batch.rows_skipped INTEGER NOT NULL DEFAULT 0`. *The open point about the learner inserting verified links was rejected: see R9.*
- **D22. A database newer than the code is refused** by `migrate()` (and so by server start), and reported by `/api/health`.
- **D23. Schema check at start-up and in health.** `server/db/schema_check.py` builds the expected schema by running the migrations into a temporary database and compares tables, triggers and indexes by name and normalised SQL. Missing, extra or changed items are named, and the server refuses to start. It compares what `sqlite_master` holds, not data, and ignores SQLite's own `sqlite_*` objects.
- **D24. (Superseded: the three input files arrived and are committed unchanged, see D40.) Part B was waiting on input files.** `data_seed/` and `samples/` are empty: `places.csv`, `place_aliases.csv` and `sample_logins.csv` do not exist anywhere on this machine. Coordinates and the 5,658-row sample cannot be invented.

## Supervisor rulings after Part A (22 Dec 2026)

- **R9. D20 approved; D21 rejected.** Learned rows are never deleted (D20). The learner may never insert a verified link, even when a matching review exists: the supervisor used one `not_them` review to link two unrelated people. Closed with a TEMP trigger `learner_no_verified_link` (BEFORE INSERT ON main.case_link WHEN NEW.strength = 'verified' -> RAISE(ABORT)) that the factory creates on every learner connection before installing the authorizer. It lives in the connection's temp schema, so it is not in the stored schema and the start-up schema check is unaffected; the authorizer denies dropping it. Core is unaffected; suspected links still work.
- **R10. For Phase 7 (planned, not built):** `trust.user_key` must belong to the case that the review is about. Recorded in TRACEABILITY as K-9, planned.

## Phase 1: ingestion (22 Dec 2026)

No new Python or Node dependency was added. Two standard-library modules were added to the `engine/` import allowlist, each with its reason:

- **D25. `unicodedata`** (engine allowlist): NFC for user names and accent-folding for place matching. **`zoneinfo`** (engine allowlist): company time zone and clock-change rules. Python's `zoneinfo` reads the operating system's time-zone data; a machine without it fails with "unknown time zone" rather than guessing. (Python's `tzdata` package would fix that; not added until a machine needs it.)
- **D26. Own CSV record splitter, not the `csv` module.** *(Corrected by R11: the original text claimed a stray quote could not swallow the lines after it. That was false: a value that STARTS with a quote, such as a user name of one `"`, opened a quoted value that ran across line breaks and hid every row until the next quote; one such line before 4,998 rows lost 1,687.)* The standard module cannot return each record's exact original text and line number, which `raw_text` and `line_no` require. Blank lines are rejected visibly; a single final line ending is not a record.
- **D27. Slash dates are day-first.** A value that only makes sense month-first (`12/25/2026`) refuses the whole file with the line number; interpretations are never mixed. A time with no offset is in the company zone; a time that does not exist (clock change) is rejected; one that occurs twice uses the first and is counted (`ambiguous_times`, in the response and audit row).
- **D28. Overlap rule.** For rows without `event_id`: file has k copies, database has m (stored without an `event_id`): store max(0, k-m), the first m in the file are skipped (`rejected_row.reason = "already imported"`, `rows_skipped`). Occurrence numbers continue from every stored copy. Rows that carry an `event_id` do not use this rule: a repeated `event_id` with the same content is skipped, with different content it is rejected. **Keep-all** turns the rule off. **Preview** (`dry_run`) runs everything and rolls back, because a re-import of the same file is refused by sha256. A refused file writes nothing. Known cost of the default: times without seconds make two real failures in one minute look like a repeat, so the page, the API and the summary always show the skipped count.
- **D29. Live records.** `POST /api/events` takes one object, a list or `{"events": [...]}` (max 10,000). Each request is its own batch with fingerprint `live:<uuid>`, so identical posts are both stored. All-or-nothing: any invalid item (422) or event_id conflict (409) stores nothing. A replay with the same `event_id` and content returns the stored record (200, `duplicate: true`, no new batch). `raw_text` is the canonical JSON of the record. Status 201 when something was stored.
- **D30. Write guard.** Every write needs header `X-VIZHI-Request: 1` and an Origin that is absent or exactly `scheme://Host` of this server; `Sec-Fetch-Site` other than same-origin or none is refused; content type must be `text/csv` or `application/json` (415). No CORS headers are ever sent, so a browser blocks cross-site JSON posts at the preflight. Bodies are read as a stream and stop at the limit (50 MB imports, 5 MB events).
- **D31. Busy database.** Writes wait for the write lock up to 30 s (`BEGIN IMMEDIATE` with the connection's busy timeout, configurable). If it is not obtained: HTTP 503 `{"detail": "not stored, send again"}`; nothing is stored. Success is only reported after COMMIT. The import's transaction only holds the lock while writing; parsing happens before it.
- **D32. Clock problem** = `ts_utc > received_at + 5 minutes`. Derived, not stored; counted in responses and `/api/data-quality`.
- **D33. Places.** `PlaceMatcher` ignores case, accents, punctuation and spaces and accepts `City, Country` only when the country agrees. A name that matches two places is unknown (never guessed). An unknown city keeps the record, `place_id` is empty and it is counted. The server loads the seed into an empty place table at start-up; a non-empty table must equal the seed or the server refuses to start. Coordinates are never edited.
- **D34. Learner connections need a migrated database** (the R9 TEMP trigger needs `case_link`); otherwise `ConnectionConfigError`, never a silent skip.
- **D35. Endpoints beyond B4, to make the page possible:** `GET /api/imports/{id}/events` (paged), `kind=all|bad|skipped` on `.../rejected`, `dry_run` and `keep_all` on `POST /api/imports`, `limit/offset` bounds (max 500).
- **D36. Memory.** An import body is read fully (max 50 MB), parsed into row objects, then written in one transaction. Measured 147 MB peak for 100,000 rows; 1,000,000 rows has NOT been measured and is expected to need roughly ten times that.
- **D37. `import_batch` counts:** `rows_ok` stored, `rows_bad` rejected by validation (or event_id conflict), `rows_skipped` overlap skips. Unknown-city counts are derived from `event.place_id IS NULL`.
- **D38. Audit.** One `import` or `live_event` row per committed batch, appended in the same transaction. A request that stores nothing writes nothing.
- **D39. The page** has Preview and Import, the keep-all box and a list of earlier imports. All file text is rendered as React text; the first 200 rejected rows and the first 20 accepted records are shown.
- **D40. Input files** `data_seed/places.csv` (136 rows), `data_seed/place_aliases.csv` (22) and `samples/sample_logins.csv` (5,658) were verified by sha256 and committed unchanged (`c93cfd4`); a test pins their hashes.

## Supervisor rulings after Phase 1 review (22 Dec 2026): Part A import fixes

- **R11. A record is always ONE physical line** (replaces the multi-line part of D26). Line breaks inside quotes are no longer supported. Quoting (RFC 4180 quotes and doubled quotes) applies within the line. A line whose quote does not close on that line is rejected on its own and the next line is parsed normally; an over-long line (64 KB) is rejected on its own. A property test inserts hostile lines anywhere and checks no other line changes.
- **R12. Skipping a failed login is never decided for the owner.** `overlap` is `ask` (default), `skip` or `keep_all` (replaces the `keep_all` flag of D28). With `ask`, if the overlap rule would skip any FAILED login the import stores nothing and returns 409 with `needs_choice`, `records`, `rows_skipped` and `rows_skipped_failed`; the page asks in plain words and offers "Skip the copies" or "Keep them all". Skips of successful logins only, and exact `event_id` repeats, need no choice. A preview reports `needs_choice` instead of refusing.
- **R13. Look-alike names.** U+200B, U+2060, U+FEFF and the bidirectional controls (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069) are rejected in user and city ("invisible or direction-changing character"). U+200C and U+200D stay in the shown name but are removed from `user_key` (`engine.events.make_user_key`: trim, lower case, NFC, joiners removed). `LoginEvent` checks the same function.
- **R14. Slash dates that could all be read either way** (every slash date in the file has both parts 12 or less) import day-first with a warning naming one example, e.g. "'02/01/2026 10:00' as 2 January 2026". The warning is in the import result, the audit detail and the page.
- **R15. Machine.** `sysctl -n hw.model machdep.cpu.brand_string hw.memsize` prints `MacBookAir10,1`, `Apple M1`, `8589934592` (8 GB). Phase 0 was right. The Phase 1 report's "not the M1 Air" was wrong: Phase 1's timings were measured on this MacBook Air M1 8 GB.

## Phase 2: rule guard (23 Dec 2026)

No new dependency. `engine/rules.py` uses `math`, `datetime`, `zoneinfo` (already allowed).

- **D41. Rule definitions** are exactly the supervisor's (Prompt 2, B2). Limits are named constants in `engine/rules.py` (`RULE_VERSION = "rules-1"`), stored in every alert's `params_json` with the rule version. NIGHT uses the company-local time of day from `zoneinfo`, so in a repeated autumn hour both real logins at 01:30 count, and the skipped spring hour has no local time to match.
- **D42. Second checker.** `tests/reference/slow_rules.py` was committed (`7251c0e`) before `engine/rules.py` existed. It shares only the place list with the engine. Boundary tests run against both; test 4 compares both on 200 generated companies.
- **D43. Alert rows.** The records of a new group are `alert_event` rows with role `trigger`; records added later are `extension` rows. `trigger_event_id` is the group's last record in time order (ties by id) and `fired_ts` its time. `alert_key` is `rules-1/RULE/PAIR/first-record-id`, which is unique because a record belongs to at most one group per rule and pair. The TWO_CITY place pair is not stored; it is the two places of the alert's records.
- **D44. Reconciling.** For every user touched by new records, the rules run over ALL that user's records (both sides of the new time). Each stored alert must lie inside one group found now (the rules only ever grow groups); otherwise `RulesInconsistent` is raised, which aborts the transaction instead of repairing silently. New records of a group already held go to its lowest-id alert as extensions. A group spanning several alerts gives each a `merged_with` note `{"alerts": [...]}`, once per new link. Cost: a live record re-reads its user's whole history; measured fine (test 12), not measured for users with very long histories.
- **D45. Late record** = a new record whose time is earlier than the latest time among the records of that user stored before this transaction. A late record that creates or extends an alert adds a `late_record` note listing it.
- **D46. Same transaction.** Records, alerts, extensions, notes, their audit rows (`alert_created`, `alert_extended`, `alert_note`), rule coverage and the import or live audit row commit together. If the rules raise, `RulesFailed` aborts everything; the API answers 500 "the alert rules could not run ...; nothing was stored, send again". A preview (dry run) does not run the rules.
- **D47. Coverage (migration 0004).** `rule_coverage(rule_version, from_event_id, to_event_id, covered_at)`, insert-only, records the id ranges each rule version checked. Each write covers its own new records. At start-up `prepare_database` checks every record not covered by the current version, in one transaction; a second run finds nothing and adds nothing. 0004 also adds indexes on `alert(user_key, rule, rule_version)`, `alert_event(event_id)` and `alert_note(alert_id, kind)`.
- **D48. Current view** (`server/alerts_view.py`): alerts linked by `merged_with` notes are one group (lowest id first); all records are listed in time order; the reason is rebuilt from them (minutes are rounded up, at least 1); the stored reasons are returned as `original_reasons`. Newest first by the group's last record. Date filter: `since` drops groups that end earlier, `until` drops groups that start later.
- **D49. Reasons.** BURST "N failed logins in M minutes from CITY[, CITY and CITY]". NIGHT "Successful login at HH:MM:SS company time (ZONE) from CITY". TWO_CITY "Logins from A (x succeeded, y failed) and B (...), D km apart, N records within M minutes" (it says which succeeded).
- **D50. Distance not checked** is the number of stored records with an unknown city (they can never join a TWO_CITY pair). It is in `GET /api/alerts` and on the page.
- **D51. No ranking.** `GET /api/alerts` returns `ranked: false` and the note "Alerts are not ranked yet: they are listed newest first."; no severity field exists.
- **D52. Tools, not `make check`:** `tools/mutate_rules.py` (test 13, about 40 s), `tools/sample_report.py` (bundle item 6), and the 60-second live load in `tools/measure_import.py --live-seconds 60`. The boundary, agreement, storage, safety, API and browser tests are in `make check`; so is the 100,000-row import with rules.
- **D53. Test pace for live load:** open loop, request i is sent at start + i/50 s by a pool of 32 threads; each record is a successful login at 02:30 company time so it raises a NIGHT alert; the time measured is request to response, and the response only arrives after the record and its alert committed.

## Phase 3: first dashboard (23 Dec 2026)

One new dependency:

- **axe-core** (web devDependency, `^4.14.1`): the accessibility checker the brief names; it is read from `web/node_modules` and injected by the browser tests only, never shipped in the page or fetched from the network.

Engine allowlist: `bisect` (pure stdlib binary search, TWO_CITY lookup).

- **D54. Dates that cannot be stored** (before 1970-01-01 UTC, or past year 9999 once converted) are a `TimeProblem` with a plain reason: a file row is rejected with it, a live post gets the normal 422 "item N: ...". A property test feeds generated text (with dates at both ends of the range) to the CSV parser and the live path; only `LiveRejected` and `EventConflict` may come out.
- **D55. Islands.** `ISLAND_GAP_MS = max(BURST_WINDOW_MS, BURST_JOIN_MS, TWO_CITY_WINDOW_MS, TWO_CITY_JOIN_MS) = 3,600,000`. Records more than this apart, with nothing between, can never share a group, so a live write reads outward from its new records until a gap of more than 3,600,000 ms, runs the rules over that island only, and reconciles only the stored alerts holding its records. Records exactly 3,600,000 ms apart are one island. Limit: an island with no such gap (50,000 logins with no hour's pause) is evaluated whole; measured 167.8 ms on the final code, over the 50 ms target.
- **D56. TWO_CITY** keeps each place's times sorted and finds the first time inside the window by binary search. The stored-alert lookup is keyed by (rule, pair, first record id). "Latest time before" is a query ordered by time, skipping the records being added.
- **D57. Clock problems do not make others late.** `FUTURE_MS` (5 minutes ahead of the server clock) lives in `server/alerts_store.py`; records beyond it are ignored when deciding whether another record is late.
- **D58. Order "order-1"** (`engine/alert_order.py`, pure, computed on read, never stored, never hides an alert): facts GUESSED, TOO_FAST, TWO_RULES, REPEATS exactly as the brief; levels and sort key as the brief; ties last by alert id. `tests/reference/slow_order.py` came first. Reasons say "may have been guessed", never "hacked". The API returns `order_version` and "Ordered by fixed rules. No AI score yet."; no percentage or score exists.
- **D59. Never-stale cache.** All tables the view reads are insert-only, so the largest rowid of `event`, `alert`, `alert_event`, `alert_note` and `place` names the state. The cache keeps the last ordered view per user with that key; a request reads the key inside its own read transaction and recomputes only the users whose rows came after it. A test compares the cached answer with an uncached one after 40 random writes and after a row added without the audit path.
- **D60. Stream.** `GET /api/stream` (SSE) sends `hello` with the committed state on connect, `changed` when the committed state moves on, and a comment every second. A notifier reads the state through its own connection, so an uncommitted write is invisible to it: nothing can be sent before a commit. The writer wakes it after COMMIT; it also looks once a second. A closed client is dropped at its next message. uvicorn stops with `timeout_graceful_shutdown=2`; it re-raises SIGTERM after a clean shutdown, so exit code -15 with "Application shutdown complete." is a clean stop.
- **D61. Page refetch.** Every `hello` and `changed` asks the screens to refetch, at most once every 250 ms (4 a second), and always after a reconnect (a reconnect sends `hello`).
- **D62. "New".** The page notes the largest alert id when it opens (`newest_id` from the API); an alert with a larger id is marked "New" for 20 s after it is first shown. An alert that was only extended is not new.
- **D63. Overview dots.** The latest 30 days of the data (earlier and later by 30 days). Over 6,000 dots, records are combined per day, 15-minute block and kind, and the page says so; the page draws on a canvas above 1,500 dots and says so. Local day and minute are computed per 15-minute UTC block, which is exact for every zone offset in use (all are multiples of 15 minutes).
- **D64. Screens.** Hash routes (`#/`, `#/alerts?...`, `#/alerts/ID`, `#/import`, `#/add`) so filters and pages live in the address. One accent colour (dark red) is used only for High, always with the word and a ▲. Tables become stacked cards under 700 px. The night band label sits in the chart's margin ("1–4") and is explained in the legend.
- **D65. Demo database.** `make demo` uses `data/demo.db` (or `VIZHI_DB`) and loads `samples/sample_logins.csv` through the real import only when the database holds no records. `make demo-reset` deletes `data/demo.db` and its `-wal`/`-shm` files only; it refuses a `VIZHI_DB` naming any other file and a link.
- **D66. Offline proof.** `tools/no_network.sb` is a macOS sandbox profile that refuses every non-loopback connection; the offline demo test runs `make demo` inside it and first proves that an outside connection fails.
- **D67. Tools, not `make check`:** `tools/measure_attack.py`, `tools/measure_api.py`, `tools/measure_live_ui.py` (60 s at 50/s), `tools/mutate_rules.py`, `tools/mutate_phase3.py` (about 15 minutes) and `tools/screens.py`.
- **D68. Requests never create a database.** Found by a flaky Phase 0 browser test: after the database file was deleted, a Phase 3 page request recreated an empty one (schema 0). `connect(..., create=False)` opens with SQLite `mode=rw`, so a missing file raises `DatabaseMissing` with no gap between checking and opening; every API route, the writer, the stream and the start-up warm-up use it, and the app answers `DatabaseMissing` with 500 "the database file is missing: NAME; nothing was read or stored". Only start-up (`prepare_database`) creates a database.
