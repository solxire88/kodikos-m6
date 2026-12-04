# Build from the repo root: docker build -f modules/detection/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
# LightGBM needs the OpenMP runtime, which the slim image does not ship
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY packages/contracts-py /app/packages/contracts-py
COPY packages/testkit /app/packages/testkit
COPY modules/detection /app/modules/detection
WORKDIR /app/modules/detection
RUN uv sync --frozen --no-dev
ENV PATH="/app/modules/detection/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app
USER app
CMD ["barn-detection", "run"]
