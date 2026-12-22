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
- **D5. "Confirmed".** Appendix A: `not_sure` changes nothing. So a `confirmed` Statement needs a stored Review (has an id) whose decision is `it_was_them` or `not_them`.
- **D6. Health body.** Section 13 says version, queue length, latency; this phase's brief says version, schema version, database status. The brief wins for Phase 0; HTTP 503 with the same body when the database is unreachable.
- **D7. OrderKey text form.** `ts_utc` zero-padded to 19 digits, then fields joined by U+001F, `occurrence` zero-padded to 10 digits. Fields may not contain control characters U+0000 to U+001F, so text order equals tuple order. `ts_utc` must be ≥ 0.
- **D8. Priority rows.** `PointRow` stores raw value, limit, history factor, weight and points. Phase 0 checks that the totals add up, not that raw × weight = points (that is the Phase 5 algorithm).
- **D9. Playwright for Python** drives the browser test, so one pytest run can start and stop the server.
- **D10. Node.** `.nvmrc` says `lts/*`; local Node v25 is not LTS and is accepted with a warning.
- **D11. CSP in dev.** The strict policy is set by the API server and applies to the built page it serves (also what the browser test uses). Vite's dev server injects an inline script for hot reload and is exempt.

## Dependencies (one-line reason each)

Filled in as they are added; versions pinned by `uv.lock` and `pnpm-lock.yaml`.
