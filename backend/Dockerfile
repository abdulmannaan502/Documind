# --- DocuMind backend (FastAPI) ---
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# curl is used by the container HEALTHCHECK below. psycopg2-binary ships
# libpq statically, so no Postgres client headers are needed at build time.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Note: this pulls in a CPU-only torch build for sentence-transformers
# (see requirements.txt) — expect a noticeably larger image than Phase 2's
# (several hundred MB more), unavoidable for local embedding generation.
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/storage/documents /home/appuser/.cache/huggingface \
    && chown -R appuser:appuser /app /home/appuser
# The hf_cache volume (see docker-compose.yml) mounts over
# /home/appuser/.cache/huggingface — pre-creating it here with appuser
# ownership is what makes Docker initialize that volume as writable by
# appuser on first mount, instead of root-owned.
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Alembic owns the schema (see alembic/) — migrations run before the
# server starts so the image works correctly on its own, not just under
# docker-compose's command override.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
