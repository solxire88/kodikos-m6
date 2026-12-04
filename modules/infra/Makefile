# infra targets. Run from the repo root as `make -C modules/infra <target>`.
ROOT := $(abspath ../..)
COMPOSE := docker compose -f $(ROOT)/docker-compose.yml

.PHONY: install test lint up down logs config role-passwords backup docker
install:
	@echo "infra: nothing to install (Docker only)"
test:
	./tests/test_infra.sh
lint:
	@command -v shellcheck >/dev/null && shellcheck backup/*.sh postgres/*.sh mosquitto/*.sh tests/*.sh || echo "shellcheck not installed; skipped"
up:
	$(COMPOSE) up -d --wait mosquitto postgres
	$(COMPOSE) up db-migrate
down:
	$(COMPOSE) down
logs:
	$(COMPOSE) logs -f --tail=100
config:
	$(COMPOSE) --env-file $(ROOT)/.env.example config -q && echo "compose config ok"
role-passwords:
	$(COMPOSE) exec -T postgres bash < postgres/set-role-passwords.sh
backup:
	./backup/backup.sh
docker:
	docker build -f Dockerfile -t barn/mosquitto:dev $(ROOT)
