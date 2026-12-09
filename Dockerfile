FROM ghcr.io/astral-sh/uv:0.12.13 AS uv

FROM python:3.11.16-slim-bookworm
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
COPY config/models.yaml ./config/models.yaml
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable \
    && groupadd --gid 10001 planner \
    && useradd --uid 10001 --gid planner --no-create-home planner

USER planner
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn planner.api:app --host 0.0.0.0 --port 8000 --workers \"${WORKERS:-2}\" --no-access-log"]
