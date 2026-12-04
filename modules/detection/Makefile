# Module-local targets. Run from the repo root as `make -C modules/detection <target>`.
export UV_LINK_MODE ?= copy
IMAGE ?= barn/detection:dev

.PHONY: install run test lint fmt docker clean
install:
	uv sync --frozen 2>/dev/null || uv sync
run:
	uv run barn-detection
test:
	uv run pytest -q
lint:
	uv run ruff check src tests ml/*.py
	uv run ruff format --check src tests ml/*.py
fmt:
	uv run ruff check --fix src tests
	uv run ruff format src tests
docker:
	docker build -f Dockerfile -t $(IMAGE) ../..
clean:
	rm -rf .venv .pytest_cache .ruff_cache
