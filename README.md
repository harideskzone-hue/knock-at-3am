# VIZHI

Local login-record watchman. Design: `docs/BLUEPRINT.md` (v1.0, frozen). Status: `docs/STATUS.md`.
Everything here uses made-up data and runs on one laptop with no cloud, paid API, GPU or LLM.

    make setup   install Python 3.12 + Node dependencies and the test browser (needs network once)
    make dev     API on http://127.0.0.1:8765 and the web page on http://127.0.0.1:5173
    make test    build the web page, then run all tests
    make check   format, lint, types, generated-types check, build, tests
    make gen     regenerate the TypeScript API types from the server schema
