.PHONY: install format check test build compose-up compose-down smoke

install:
	python3.12 -m venv .venv
	./.venv/bin/pip install -e "backend[dev]"
	corepack enable
	corepack pnpm --dir web install --frozen-lockfile

format:
	./.venv/bin/ruff format backend

check:
	./.venv/bin/ruff check backend
	./.venv/bin/ruff format --check backend
	./.venv/bin/pytest backend
	corepack pnpm --dir web lint
	corepack pnpm --dir web exec tsc -b
	corepack pnpm --dir web test -- --run
	corepack pnpm --dir web build

test:
	./.venv/bin/pytest backend
	corepack pnpm --dir web test -- --run

build:
	docker compose build

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

smoke:
	python3 scripts/smoke_test.py http://localhost:8080
