# Build from the repo root: docker build -f modules/vision/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
# ffmpeg: frame grabber and clip recorder (stream copy)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY packages/contracts-py /app/packages/contracts-py
COPY packages/testkit /app/packages/testkit
COPY modules/vision /app/modules/vision
WORKDIR /app/modules/vision
RUN uv sync --frozen --no-dev
ENV PATH="/app/modules/vision/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app \
    && mkdir -p /data/clips /data/clip-buffer /data/models && chown -R app /data
ENV CLIP_STORE=/data/clips CLIP_BUFFER=/data/clip-buffer MODEL_STORE=/data/models
VOLUME /data
USER app
CMD ["barn-vision", "run"]
