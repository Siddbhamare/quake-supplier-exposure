# Used by compose.yaml. The version of uv is the one in the GitHub workflows.
FROM ghcr.io/astral-sh/uv:0.13.7-python3.12-trixie-slim@sha256:d4a752dd52f42e0c508bb0b6a912f15922bb32e42f66af30671c3fdc0d759f21

RUN apt-get update && apt-get install --yes --no-install-recommends make && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home app && install --directory --owner app /app /app/data
USER app
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV UV_NO_SYNC=1

COPY --chown=app . .
