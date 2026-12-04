# Barn monorepo. `make help` lists targets.
SHELL := /bin/bash
.DEFAULT_GOAL := help
export UV_LINK_MODE ?= copy

MODULES := infra db simulator ingest detection api web vision orchestrator agents docs-worker edge-devices
PY_MODULES := simulator ingest detection api vision orchestrator agents docs-worker edge-devices
COMPOSE := docker compose
TOOLS := uv run --project scripts python

.PHONY: help up down logs test test-all lint fmt codegen contracts-check check-imports module-new board clean install

help: ## List targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""
	@echo "  Modules: $(MODULES)"

install: ## Install all toolchains (uv envs for scripts, packages and modules; pnpm workspace)
	uv sync --project scripts
	cd packages/testkit && uv sync --all-extras
	@for m in $(PY_MODULES) db; do echo "== $$m"; (cd modules/$$m && uv sync) || exit 1; done
	pnpm install

up: ## Start shared infra (Mosquitto, Postgres/TimescaleDB) and run DB migrations
	@test -f .env || (echo "missing .env: cp .env.example .env and set passwords" && exit 1)
	$(COMPOSE) up -d --wait mosquitto postgres
	$(COMPOSE) up --build db-migrate

down: ## Stop everything (keeps volumes)
	$(COMPOSE) --profile '*' down

logs: ## Follow logs of running services
	$(COMPOSE) logs -f --tail=100

test: ## Test one module: make test MODULE=<name>
	@test -n "$(MODULE)" || (echo "usage: make test MODULE=<name>  ($(MODULES))" && exit 2)
	@test -d modules/$(MODULE) || (echo "unknown module: $(MODULE)" && exit 2)
	$(MAKE) -C modules/$(MODULE) test

test-all: contracts-check ## Contracts, packages and every module's tests
	cd packages/testkit && uv run --all-extras pytest -q
	cd packages/contracts-ts && pnpm exec tsc --noEmit
	@set -e; for m in $(MODULES); do echo "== $$m"; $(MAKE) --no-print-directory -C modules/$$m test; done

lint: check-imports ## Lint scripts, packages and every module
	uv run --project scripts ruff check scripts packages/testkit contracts/model-adapter
	uv run --project scripts ruff format --check scripts packages/testkit contracts/model-adapter
	pnpm exec prettier --check .
	@set -e; for m in $(MODULES); do echo "== $$m"; $(MAKE) --no-print-directory -C modules/$$m lint; done

fmt: ## Format scripts, packages and every module
	uv run --project scripts ruff format scripts packages/testkit contracts/model-adapter
	uv run --project scripts ruff check --fix scripts packages/testkit contracts/model-adapter
	pnpm exec prettier --write .
	@for m in $(MODULES); do $(MAKE) --no-print-directory -C modules/$$m fmt || true; done

codegen: ## Regenerate packages/contracts-py and packages/contracts-ts from contracts/
	$(TOOLS) scripts/codegen.py

contracts-check: ## Validate schemas, examples and OpenAPI; check generated packages are up to date
	$(TOOLS) scripts/check_contracts.py
	$(TOOLS) scripts/codegen.py --check

check-imports: ## Enforce: no module imports another module
	$(TOOLS) scripts/check_imports.py

module-new: ## Create a module from templates/module: make module-new NAME=<name>
	@test -n "$(NAME)" || (echo "usage: make module-new NAME=<name>" && exit 2)
	scripts/module-new.sh $(NAME)

board: ## Print the module status board
	@python3 scripts/board.py $(if $(STATUS),--status "$(STATUS)") $(if $(WAVE),--wave $(WAVE))

clean: ## Remove local virtualenvs, caches and build output (not Docker volumes)
	find . -type d \( -name .venv -o -name .pytest_cache -o -name .ruff_cache -o -name __pycache__ -o -name node_modules -o -name dist \) -prune -exec rm -rf {} +
