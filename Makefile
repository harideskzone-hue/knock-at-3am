# VIZHI commands. Python 3.12 via uv, Node + pnpm for web/. Everything runs on this computer only.
.PHONY: setup dev test check gen format format-check lint types build node-check

node-check:
	@node -e 'const m=+process.versions.node.split(".")[0]; if(m<24){console.error("Node 24 or newer is required, found "+process.version);process.exit(1)} if(m%2){console.warn("warning: Node "+process.version+" is not an LTS release (even major numbers are)")}'

setup: node-check
	uv sync --frozen
	pnpm --dir web install --frozen-lockfile
	uv run playwright install chromium

dev:
	@trap 'kill 0' EXIT INT TERM; \
	uv run python -m server.main & \
	pnpm --dir web dev & \
	wait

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
