FROM ghcr.io/astral-sh/uv:0.9.6 AS uv
FROM python:3.11.14-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups --no-install-project
COPY agent ./agent
COPY services ./services
COPY policy ./policy
RUN python -m pip uninstall -y wheel setuptools pip && rm -f /usr/local/bin/uv
RUN useradd --system --uid 10003 --no-create-home controller
USER controller
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8001
CMD ["uvicorn", "services.controller.app:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
