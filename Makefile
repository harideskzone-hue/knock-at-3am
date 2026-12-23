# VIZHI commands. Python 3.12 via uv, Node + pnpm for web/. Everything runs on this computer only.
.PHONY: setup dev demo demo-reset test check gen format format-check lint types build node-check audit-head audit-verify

# One pinned Node LTS: .nvmrc, web/package.json "engines" and the CI workflow must all match.
node-check:
	@want=$$(tr -d 'v \n' < .nvmrc); \
	have=$$(node --version | tr -d 'v'); \
	if [ "$${want%%.*}" != "$${have%%.*}" ]; then \
	  echo "error: Node $$want (major $${want%%.*}) is pinned in .nvmrc, found $$have."; \
	  echo "       Use that version, e.g. 'nvm use' or 'fnm use'."; exit 1; fi

setup: node-check
	uv sync --frozen
	pnpm --dir web install --frozen-lockfile
	uv run playwright install chromium

# Working on the page: API on 8765, Vite dev server on 5173. NOT for demos.
dev:
	uv run python tools/dev.py

# Demos: the BUILT page served by the Python server under the strict content security policy.
# The demo database is data/demo.db (or VIZHI_DB); when empty it is loaded with the sample file.
demo: build
	@echo "VIZHI demo: http://127.0.0.1:$${VIZHI_PORT:-8765}  (Ctrl-C to stop)"
	uv run python tools/demo.py

# Evaluation lab (Phase 4): writes evals/results.json. Made-up companies only.
eval:
	uv run python -m evals.run

# Deletes data/demo.db only; refuses any other path.
demo-reset:
	uv run python tools/demo.py reset

# Audit chain: print length and head hash; verify against a saved pair.
audit-head:
	uv run python -m server.audit_cli head

audit-verify:
	uv run python -m server.audit_cli verify $(if $(LENGTH),--length $(LENGTH) --head $(HEAD),)

gen:
	uv run python tools/gen_api_types.py

format:
	uv run ruff format .
	pnpm --dir web run format

format-check:
	uv run ruff format --check .
	pnpm --dir web run format:check

lint:
	uv run ruff check .
	pnpm --dir web run lint
	uv run python tools/check_engine_imports.py
	uv run python tools/check_connections.py

types:
	uv run mypy
	pnpm --dir web run typecheck
	uv run python tools/gen_api_types.py --check

build:
	pnpm --dir web run build

test: build
	uv run pytest

check: format-check lint types build test
