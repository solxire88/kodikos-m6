# Build from the repo root: docker build -f modules/api/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY packages/contracts-py /app/packages/contracts-py
COPY packages/testkit /app/packages/testkit
COPY modules/api /app/modules/api
WORKDIR /app/modules/api
RUN uv sync --frozen --no-dev
ENV PATH="/app/modules/api/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app \
    && mkdir -p /data/documents && chown -R app /data
ENV DOCUMENT_STORE=/data/documents
VOLUME /data
USER app
EXPOSE 8000
# Fixed port: API_PORT in .env is the host port (compose maps it to 8000) and must not move the listener
CMD ["barn-api", "--host", "0.0.0.0", "--port", "8000"]
