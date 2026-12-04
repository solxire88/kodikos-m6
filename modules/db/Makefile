# Database migrations with dbmate (run in Docker, no local install needed).
# Run from the repo root as `make -C modules/db <target>`. Needs DATABASE_URL (root .env).
export UV_LINK_MODE ?= copy
-include ../../.env
export
DBMATE_IMAGE ?= ghcr.io/amacneil/dbmate:2
# Host networking: Postgres publishes on the host's 127.0.0.1 only (Linux, see ADRs).
DBMATE = docker run --rm --network host \
	-v $(CURDIR)/migrations:/db/migrations -e DATABASE_URL="$(DATABASE_URL)" \
	$(DBMATE_IMAGE) --migrations-dir /db/migrations --no-dump-schema

.PHONY: install migrate rollback status new seed gen-seed test lint fmt docker clean
install:
	uv sync --frozen 2>/dev/null || uv sync
migrate:
	$(DBMATE) --wait up
rollback:
	$(DBMATE) rollback
status:
	$(DBMATE) status
new:
	@test -n "$(NAME)" || (echo "usage: make new NAME=<name>"; exit 2)
	$(DBMATE) new $(NAME)
seed:  ## needs DATABASE_URL; admin user only when SEED_ADMIN_PASSWORD is set
	uv run python -m tools.seed
gen-seed:  ## regenerate seed/002 and seed/003 from shared sources
	uv run python -m tools.gen_seed
test:
	uv run pytest -q
lint:
	uv run ruff check tests tools
	uv run ruff format --check tests tools
	uv run python -m tools.gen_seed --check
fmt:
	uv run ruff check --fix tests tools
	uv run ruff format tests tools
docker:
	docker build -f Dockerfile -t barn/db-migrate:dev ../..
clean:
	rm -rf .venv .pytest_cache .ruff_cache
