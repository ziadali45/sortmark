FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --python 3.12

ENTRYPOINT ["/app/.venv/bin/sortmark"]
CMD ["--help"]
