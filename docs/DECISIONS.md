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
- **D13. Learner authorizer also denies** every PRAGMA (including reads), CREATE/DROP of triggers, DROP/ALTER TABLE, DROP VIEW, ATTACH and DETACH. Settings of a learner connection are captured at creation, because the learner may not read PRAGMAs afterwards.
- **D14. Review gate.** `Review` can only be built by `Review.from_human_action` (a private token). This is convention inside one process; a test also forbids `evals/` and `server/learner/` from mentioning it, and the database refuses a `verified` link without a real `review` row.
- **D15. Audit chain.** The hash is SHA-256 over a JSON array of previous hash and every field. The first row's previous hash is 64 zeros. A cut-off tail is detectable only with a hash saved elsewhere (passed as `expected_head`), exactly as section 12 says.
- **D16. Health check never creates a database** and answers 503 for a missing file or a schema behind the shipped migrations.
- **D17. API docs pages are off** (`/docs`, `/redoc`) because they load scripts from a CDN; `/api/openapi.json` stays. Requests whose Host header is not `127.0.0.1` or `localhost` are refused.
- **D18. `engine/` uses an import allowlist** (pure standard-library modules plus `engine`) instead of a block list. NumPy will need a written reason here before Phase 5.
