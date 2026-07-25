FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

ENTRYPOINT ["sortmark"]
CMD ["--help"]

# The health command exits non-zero when the database integrity
# or foreign-key check fails, so it doubles as the container
# healthcheck against $SORTMARK_DB.
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
  CMD ["sortmark", "health"]
