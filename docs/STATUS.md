# Status

**Phase 0 (foundation): conditionally approved; the four conditions are closed (see DECISIONS R3 to R8), awaiting final sign-off.** Phase 1 has not been started.

## Built in Phase 0
- Repository layout, uv (Python 3.12) and pnpm lockfiles, `make setup | dev | test | check`, GitHub Actions workflow (never run: no remote exists).
- `engine/` typed contracts: LoginEvent, RejectedRow, RequiredAlert, AlertExtension, AlertNote, EvidenceBits, PriorityPoints, CaseLink, Statement, Review, OrderKey, audit hash chain. Validation only, no algorithms.
- SQLite: migration 0001 with the full section 12 schema, insert-only triggers, one connection factory with `core` and `learner` roles, hash-chained audit log with verify.
- `GET /api/health`, one plain page, generated TypeScript types, strict CSP, loopback-only.

## Not built (by design)
Detection rules, scoring, CSV import, replay, real screens, evaluation worlds, Vitest, D3, NumPy, scikit-learn, SciPy.

## Known limits
See the report and `docs/TRACEABILITY.md`. Never mark anything done without a passing test.
