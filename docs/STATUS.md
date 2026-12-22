# Status

**Phase 0 (foundation): conditionally approved; the four conditions are closed (see DECISIONS R3 to R8), awaiting final sign-off.** Phase 1 approved with fixes (Part A done). Phase 2 approved with fixes (Phase 3 Part A done). Phase 3 (first dashboard) was reviewed; the Phase 3.1 fixes from the screen review are built and awaiting review. Learning, evidence bits, uncertainty, cases, the blind-spot map and Judge Challenge have not been started.

## Built in Phase 0
- Repository layout, uv (Python 3.12) and pnpm lockfiles, `make setup | dev | test | check`, GitHub Actions workflow (never run: no remote exists).
- `engine/` typed contracts: LoginEvent, RejectedRow, RequiredAlert, AlertExtension, AlertNote, EvidenceBits, PriorityPoints, CaseLink, Statement, Review, OrderKey, audit hash chain. Validation only, no algorithms.
- SQLite: migration 0001 with the full section 12 schema, insert-only triggers, one connection factory with `core` and `learner` roles, hash-chained audit log with verify.
- `GET /api/health`, one plain page, generated TypeScript types, strict CSP, loopback-only.

## Built in Phase 1
Place tables and matching, the pure CSV/time parser in `engine/`, import and live storage with the overlap rule, the ingestion API with its write guard, the plain import page, `samples/messy_logins.csv`, `tools/measure_import.py`. See DECISIONS D25 to D40.

## Built in Phase 2
The three rules in `engine/rules.py`, a slow second checker, alert storage in the record's transaction with extensions, merge and late notes, rule coverage and start-up catch-up (migration 0004), the current view, `GET /api/alerts`, `GET /api/alerts/{id}` and a plain alerts table. See DECISIONS D41 to D53.

## Built in Phase 3
Part A fixes (dates that cannot be stored, island-only live evaluation, TWO_CITY binary search, clock-problem records never make others late, forged-alert test), the fixed-rule order "order-1" with a slow version first, `GET /api/alerts` worst first with filters, paging and counts, `GET /api/overview`, `GET /api/stream`, a never-stale cache, and the five screens. `make demo` loads the sample into an empty demo database; `make demo-reset`. See DECISIONS D54 to D67.

## Built in Phase 3.1
The ranking fact beside every reason, the High headline, company dates everywhere, a 30-company-day chart with spread dots, canvas clicks and tooltips, the one-screen overview layout, a plainer detail page, a files-only import list and a "then a success" button. See DECISIONS D69 to D76.

## Not built (by design)
Learning, evidence bits, uncertainty, cases, the blind-spot map, Judge Challenge, scoring, replay, evaluation worlds, Vitest, D3, NumPy, scikit-learn, SciPy.

## Known limits
See the report and `docs/TRACEABILITY.md`. Never mark anything done without a passing test.
