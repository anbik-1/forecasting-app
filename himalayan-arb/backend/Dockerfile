# syntax=docker/dockerfile:1.7
#
# himalayan-arb — backend (FastAPI) image.
#
# Runs uvicorn on port 8000, behind the ALB (health check /health).
# No hardcoded region / account / URL — everything is env-driven at runtime.

FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libxml2-dev \
        libxslt1-dev \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml README.md ./
COPY shared/       ./shared/
COPY ingestion/    ./ingestion/
COPY extraction/   ./extraction/
COPY forecast/     ./forecast/
COPY reconciliation/ ./reconciliation/
COPY backtest/     ./backtest/
COPY alerting/     ./alerting/
COPY backend/      ./backend/
COPY worker/       ./worker/
COPY scripts/      ./scripts/
COPY migrations/   ./migrations/

RUN pip install --upgrade pip \
 && pip install --no-cache-dir -e .

# ---------------------------------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
        libxml2 \
        libxslt1.1 \
        libpq5 \
        curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system arb \
    && useradd --system --gid arb --create-home --home-dir /home/arb arb

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=arb:arb . /app/

USER arb

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

CMD ["uvicorn", "backend.app:create_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
