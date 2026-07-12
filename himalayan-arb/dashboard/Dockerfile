# syntax=docker/dockerfile:1.7
#
# himalayan-arb — dashboard (Streamlit) image.
#
# Runs streamlit on port 8501, behind the ALB path /dashboard*.
# No hardcoded region / account / URL — everything env-driven at runtime.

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
COPY dashboard/    ./dashboard/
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

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "dashboard/app.py", \
     "--server.address", "0.0.0.0", \
     "--server.port", "8501", \
     "--server.headless", "true", \
     "--browser.gatherUsageStats", "false"]
