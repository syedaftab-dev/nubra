FROM ghcr.io/astral-sh/uv:0.12.13 AS uv

FROM python:3.11.16-slim-bookworm AS dependencies
COPY --from=uv /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project

FROM dependencies AS embedding-cache
RUN python -c 'from fastembed import TextEmbedding, SparseTextEmbedding; path = "/opt/nubra/embeddings"; TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=path, threads=2); SparseTextEmbedding("Qdrant/bm25", cache_dir=path, threads=2)'

FROM dependencies AS runtime
COPY --from=embedding-cache /opt/nubra/embeddings /opt/nubra/embeddings
ENV NUBRA_EMBEDDING_CACHE=/opt/nubra/embeddings
COPY README.md ./
COPY planner/ ./planner/
COPY config/models.yaml config/pipeline.yaml ./config/
# Refresh the local wheel when source changes behind a shared uv cache.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable --reinstall-package nubra-compliance-planner \
    && groupadd --gid 10001 planner \
    && useradd --uid 10001 --gid planner --no-create-home planner

USER planner
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn planner.api:app --host 0.0.0.0 --port 8000 --workers \"${WORKERS:-2}\" --no-access-log"]

FROM dependencies AS document-tools
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer fonts-liberation tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

FROM document-tools AS ingestion
COPY planner/ ./planner/
COPY --from=embedding-cache /opt/nubra/embeddings /opt/nubra/embeddings
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    NUBRA_EMBEDDING_CACHE=/opt/nubra/embeddings \
    PATH="/app/.venv/bin:$PATH"
RUN groupadd --gid 10001 planner \
    && useradd --uid 10001 --gid planner --create-home planner
WORKDIR /app
USER planner
ENTRYPOINT ["python", "-m", "planner.cli"]
CMD ["ingest"]

FROM runtime AS api
