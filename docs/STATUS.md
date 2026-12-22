# Status

**Phase 0 (foundation): conditionally approved; the four conditions are closed (see DECISIONS R3 to R8), awaiting final sign-off.** Phase 1 approved with fixes (Part A done). Phase 2 (rule guard: NIGHT, BURST, TWO_CITY) is built and awaiting review. Scoring, learning and tiers have not been started.

## Built in Phase 0
- Repository layout, uv (Python 3.12) and pnpm lockfiles, `make setup | dev | test | check`, GitHub Actions workflow (never run: no remote exists).
- `engine/` typed contracts: LoginEvent, RejectedRow, RequiredAlert, AlertExtension, AlertNote, EvidenceBits, PriorityPoints, CaseLink, Statement, Review, OrderKey, audit hash chain. Validation only, no algorithms.
- SQLite: migration 0001 with the full section 12 schema, insert-only triggers, one connection factory with `core` and `learner` roles, hash-chained audit log with verify.
- `GET /api/health`, one plain page, generated TypeScript types, strict CSP, loopback-only.

## Built in Phase 1
Place tables and matching, the pure CSV/time parser in `engine/`, import and live storage with the overlap rule, the ingestion API with its write guard, the plain import page, `samples/messy_logins.csv`, `tools/measure_import.py`. See DECISIONS D25 to D40.

## Built in Phase 2
The three rules in `engine/rules.py`, a slow second checker, alert storage in the record's transaction with extensions, merge and late notes, rule coverage and start-up catch-up (migration 0004), the current view, `GET /api/alerts`, `GET /api/alerts/{id}` and a plain alerts table. See DECISIONS D41 to D53.

## Not built (by design)
Scoring, replay, real screens, evaluation worlds, Vitest, D3, NumPy, scikit-learn, SciPy.

## Known limits
See the report and `docs/TRACEABILITY.md`. Never mark anything done without a passing test.
