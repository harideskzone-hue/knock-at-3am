# Phase 0 plan: foundation only

Source of truth: `docs/BLUEPRINT.md` v1.0 (frozen; sha256 `665c6032…d05c`). Out of scope: detection
rules, scoring, CSV import, replay, real screens.

## Files to create

| Path | Purpose |
| --- | --- |
| `pyproject.toml`, `uv.lock`, `.python-version` | Python 3.12 project, locked |
| `web/package.json`, `pnpm-lock.yaml`, `web/…` | React + TS + Vite, locked |
| `Makefile`, `.github/workflows/ci.yml` | `setup`, `dev`, `test`, `check`; CI runs `make check` |
| `engine/` `events.py ordering.py alerts.py evidence.py links.py statements.py review.py audit.py` | Typed contracts, validation only, stdlib only |
| `server/db/connection.py` | The only place a SQLite connection may be created (roles `core`, `learner`) |
| `server/db/migrate.py`, `server/db/migrations/0001_initial.sql` | Versioned migrations, full section 12 schema |
| `server/db/audit.py` | Appends to and verifies the hash-chained audit log |
| `server/app.py`, `server/main.py`, `server/config.py` | `GET /api/health`, CSP, loopback-only |
| `tools/gen_api_types.py` | OpenAPI → TypeScript; `--check` fails on a stale file |
| `tools/check_connections.py`, `tools/check_engine_imports.py` | Automated checks, also exercised by tests |
| `web/src/…` | One page that shows the real health result or a clear error |
| `tests/unit tests/contract tests/property tests/e2e` | The twelve required tests and their support |
| `evals/` | Placeholder package marker only (scikit-learn/SciPy are not installed in Phase 0) |
| `docs/DECISIONS.md STATUS.md TRACEABILITY.md` | Decision log, status, requirement traceability |

## Tools and versions

Versions are the latest stable at install time and are pinned by the two lockfiles. The actual numbers
are recorded in `DECISIONS.md` after install.

- Python 3.12 via uv (uv 0.11.x). FastAPI + uvicorn (API), pytest + Hypothesis (tests), ruff (format and
  lint), mypy `--strict` (types), Playwright for Python (browser test).
- Node LTS via pnpm. React, TypeScript, Vite, Biome (format and lint), `openapi-typescript` (generated types).
- SQLite from the Python 3.12 build uv installs (the system Python 3.10 is not used).

## Risks

1. **`INSERT OR REPLACE` bypass.** It skips the delete trigger unless `recursive_triggers` is ON. Mitigation: one
   connection factory that sets and verifies the pragma; test 2 proves the setting matters.
2. **Authorizer gaps.** Learner role must also stop `ATTACH`, `DROP TABLE`, `ALTER`, trigger creation, not
   just the listed writes. It is a guard against defects in learner code, not against hostile code in the same process.
3. **Python cannot truly freeze objects.** `object.__setattr__` can bypass frozen dataclasses. Mitigation: frozen +
   slots, tests, and the database triggers as the real guarantee.
4. **"Confirmed" and "verified" can only be enforced by convention inside one process.** Mitigation: private
   gate on `Review`, an automated check that `evals/` and the learner code never reference the factory, and a
   database foreign key to a real `review` row.
5. **Hash chain cannot see truncation of the tail** without an externally saved head hash (blueprint admits this).
6. **Local Node is v25 (not LTS).** Setup will warn, not install another Node.
7. **Playwright needs a browser download** during `make setup` (network needed once; tests run offline).
8. **8 GB RAM.** No heavy dependencies; Chromium headless is the largest process.

## Open questions (none block Phase 0)

See `DECISIONS.md`. Short list: types and keys inferred for section 12; "four required fields" versus the
longer required list in Appendix A; whether `it_was_them` counts as "confirmed" for Statement labels;
health body fields (section 13 vs this phase's brief); `schema_migration` table added; learner also denied
`import_batch` and `rejected_row`.
