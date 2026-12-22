# Status

**Phase 0 (foundation): conditionally approved; the four conditions are closed (see DECISIONS R3 to R8), awaiting final sign-off.** Phase 1 (ingestion, Part B) is built and awaiting review; detection rules have not been started.

## Built in Phase 0
- Repository layout, uv (Python 3.12) and pnpm lockfiles, `make setup | dev | test | check`, GitHub Actions workflow (never run: no remote exists).
- `engine/` typed contracts: LoginEvent, RejectedRow, RequiredAlert, AlertExtension, AlertNote, EvidenceBits, PriorityPoints, CaseLink, Statement, Review, OrderKey, audit hash chain. Validation only, no algorithms.
- SQLite: migration 0001 with the full section 12 schema, insert-only triggers, one connection factory with `core` and `learner` roles, hash-chained audit log with verify.
- `GET /api/health`, one plain page, generated TypeScript types, strict CSP, loopback-only.

## Built in Phase 1
Place tables and matching, the pure CSV/time parser in `engine/`, import and live storage with the overlap rule, the ingestion API with its write guard, the plain import page, `samples/messy_logins.csv`, `tools/measure_import.py`. See DECISIONS D25 to D40.

## Not built (by design)
Detection rules, scoring, replay, real screens, evaluation worlds, Vitest, D3, NumPy, scikit-learn, SciPy.

## Known limits
See the report and `docs/TRACEABILITY.md`. Never mark anything done without a passing test.
