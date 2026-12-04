# Database migrations with dbmate (run in Docker, no local install needed).
# Run from the repo root as `make -C modules/db <target>`. Needs DATABASE_URL (root .env).
export UV_LINK_MODE ?= copy
-include ../../.env
export
DBMATE_IMAGE ?= ghcr.io/amacneil/dbmate:2
DB_URL_DOCKER = $(subst @localhost,@host.docker.internal,$(DATABASE_URL))
DBMATE = docker run --rm --add-host=host.docker.internal:host-gateway \
	-v $(CURDIR)/migrations:/db/migrations -e DATABASE_URL="$(DB_URL_DOCKER)" \
	$(DBMATE_IMAGE) --migrations-dir /db/migrations --no-dump-schema

.PHONY: install migrate rollback status new seed test lint fmt docker clean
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
seed:
	@for f in seed/*.sql; do echo "seed $$f"; docker compose -f ../../docker-compose.yml exec -T postgres psql -v ON_ERROR_STOP=1 -U $(POSTGRES_USER) -d $(POSTGRES_DB) < $$f; done
test:
	uv run pytest -q
lint:
	uv run ruff check tests
	uv run ruff format --check tests
fmt:
	uv run ruff check --fix tests
	uv run ruff format tests
docker:
	docker build -f Dockerfile -t barn/db-migrate:dev ../..
clean:
	rm -rf .venv .pytest_cache .ruff_cache
