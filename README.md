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
