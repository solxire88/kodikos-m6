# Module-local targets. Run from the repo root as `make -C modules/simulator <target>`.
export UV_LINK_MODE ?= copy
IMAGE ?= barn/simulator:dev

.PHONY: install run backfill demo dry-run fixtures test lint fmt docker clean
install:
	uv sync --frozen 2>/dev/null || uv sync
run:  ## live, real time, against MQTT (env: MQTT_*)
	uv run barn-simulator run --mode live
backfill:  ## 30 days as fast as possible, then exit
	uv run barn-simulator run --mode backfill
demo:  ## backfill, then live with the scripted demo events
	uv run barn-simulator run --mode demo --scenario demo
dry-run:  ## 30-day backfill to out.jsonl, no broker
	uv run barn-simulator run --mode backfill --dry-run out.jsonl
fixtures:  ## regenerate fixtures/ (records CSVs and a short message sample)
	uv run python -m barnsim.fixtures
test:
	uv run pytest -q
lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run python -m barnsim.fixtures --check
fmt:
	uv run ruff check --fix src tests
	uv run ruff format src tests
docker:
	docker build -f Dockerfile -t $(IMAGE) ../..
clean:
	rm -rf .venv .pytest_cache .ruff_cache
