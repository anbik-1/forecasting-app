# syntax=docker/dockerfile:1.7
#
# himalayan-arb — MVP-Zero container image.
#
# Two-stage build:
#   1. builder  → installs the package (with build deps) into /opt/venv
#   2. runtime  → slim image running as non-root user `arb`
#
# The image intentionally has NO hardcoded region/account/URL.  Everything is
# read from environment at runtime (see shared/config.py).

# ---------------------------------------------------------------------------
# Stage 1 — builder
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

# Build-time system deps for lxml, psycopg, etc.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libxml2-dev \
        libxslt1-dev \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Create an isolated venv so we can copy just /opt/venv into the runtime image.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml README.md ./
COPY shared/       ./shared/
COPY ingestion/    ./ingestion/
COPY forecast/     ./forecast/
COPY dashboard/    ./dashboard/
COPY scripts/      ./scripts/
COPY migrations/   ./migrations/

RUN pip install --upgrade pip \
 && pip install -e .

# ---------------------------------------------------------------------------
# Stage 2 — runtime
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}"

# Minimal runtime deps for lxml + libpq client.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libxml2 \
        libxslt1.1 \
        libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system arb \
    && useradd  --system --gid arb --create-home --home-dir /home/arb arb

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=arb:arb . /app/

USER arb

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "from shared.config import Config; Config()" || exit 1

# Default command — Streamlit dashboard.  Override with `docker run ... <cmd>`
# for one-off jobs (init-db, ingestion, forecast).
CMD ["streamlit", "run", "dashboard/app.py", "--server.address", "0.0.0.0"]
