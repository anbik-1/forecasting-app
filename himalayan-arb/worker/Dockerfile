# syntax=docker/dockerfile:1.7
#
# himalayan-arb — worker image.
#
# Multi-stage build:
#   1. builder → installs the package + its deps into /opt/venv
#   2. runtime → slim image running as non-root user ``arb``
#
# Entry point: ``python -m worker.main`` (dispatches on --task argument).
# Every EventBridge rule overrides the CMD with a task-specific argv.
#
# No hardcoded region / account / URL — everything is env-driven at runtime
# (see shared/config.py).

# ---------------------------------------------------------------------------
# Stage 1 — builder
# ---------------------------------------------------------------------------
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

# Copy manifest + source directories needed for install.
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
# Stage 2 — runtime
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
        libxml2 \
        libxslt1.1 \
        libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system arb \
    && useradd --system --gid arb --create-home --home-dir /home/arb arb

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=arb:arb . /app/

USER arb

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "from shared.config import Config; Config()" || exit 1

# Default command runs the local-dev scheduler; EventBridge rules override
# with --task ingest/reconcile/forecast/alerts/backtest.
CMD ["python", "-m", "worker.main", "--task", "scheduler"]
