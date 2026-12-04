# Build from the repo root: docker build -f modules/docs-worker/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
# pdftotext and pdftoppm for PDFs; Tesseract with Arabic and English data for scans and photos
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY packages/contracts-py /app/packages/contracts-py
COPY packages/testkit /app/packages/testkit
COPY modules/docs-worker /app/modules/docs-worker
WORKDIR /app/modules/docs-worker
RUN uv sync --frozen --no-dev
ENV PATH="/app/modules/docs-worker/.venv/bin:$PATH"
RUN useradd --system --uid 10001 app
USER app
CMD ["barn-docs-worker"]
