FROM ghcr.io/astral-sh/uv:0.12.13 AS uv

FROM python:3.11.16-slim-bookworm AS runtime
COPY --from=uv /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project

COPY planner/ ./planner/
COPY config/models.yaml config/pipeline.yaml ./config/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable \
    && groupadd --gid 10001 planner \
    && useradd --uid 10001 --gid planner --no-create-home planner

USER planner
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn planner.api:app --host 0.0.0.0 --port 8000 --workers \"${WORKERS:-2}\" --no-access-log"]

FROM python:3.11.16-slim-bookworm AS document-tools
RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer fonts-liberation tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

FROM document-tools AS ingestion
COPY --from=runtime /app /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"
RUN groupadd --gid 10001 planner \
    && useradd --uid 10001 --gid planner --create-home planner
WORKDIR /app
USER planner
ENTRYPOINT ["python", "-m", "planner.cli"]
CMD ["ingest"]

FROM runtime AS api
