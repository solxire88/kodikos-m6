# Build from the repo root: docker build -f modules/edge-devices/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY packages/contracts-py /app/packages/contracts-py
COPY packages/testkit /app/packages/testkit
COPY modules/edge-devices /app/modules/edge-devices
WORKDIR /app/modules/edge-devices
RUN uv sync --frozen --no-dev
ENV PATH="/app/modules/edge-devices/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app
USER app
CMD ["barn-edge-devices", "run"]
