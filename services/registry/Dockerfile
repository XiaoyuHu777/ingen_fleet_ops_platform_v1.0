FROM ghcr.io/astral-sh/uv:0.9.6 AS uv
FROM python:3.11.14-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups --group azure --no-install-project
COPY services ./services
COPY agent ./agent
COPY policy ./policy
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
RUN python -m pip uninstall -y wheel setuptools pip && rm -f /usr/local/bin/uv
RUN useradd --system --uid 10001 --no-create-home registry
USER registry
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "services.registry.app:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
