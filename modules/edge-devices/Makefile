# Module-local targets. Run from the repo root as `make -C modules/edge-devices <target>`.
export UV_LINK_MODE ?= copy
IMAGE ?= barn/edge-devices:dev

.PHONY: install run test lint fmt docker clean
install:
	uv sync --frozen 2>/dev/null || uv sync
run:
	uv run barn-edge-devices
test:
	uv run pytest -q
lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
fmt:
	uv run ruff check --fix src tests
	uv run ruff format src tests
docker:
	docker build -f Dockerfile -t $(IMAGE) ../..
clean:
	rm -rf .venv .pytest_cache .ruff_cache
