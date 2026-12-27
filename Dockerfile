FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Install C/C++, Node.js, and Java runtimes for Unstuck's multi-language verification sandbox
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    gcc \
    nodejs \
    openjdk-17-jdk-headless \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY services ./services
COPY web ./web
COPY benchmarks ./benchmarks
COPY experiments/metrics_ledger.csv ./experiments/metrics_ledger.csv
COPY experiments/v3_3_council_eval.json ./experiments/v3_3_council_eval.json
COPY experiments/v7_safety_results.json ./experiments/v7_safety_results.json
COPY experiments/v7_holdout_bakeoff.json ./experiments/v7_holdout_bakeoff.json
COPY experiments/v8_adaptive_sim.json ./experiments/v8_adaptive_sim.json
COPY experiments/v9_finetune_eval.json ./experiments/v9_finetune_eval.json

RUN useradd -m -u 10001 appuser \
    && mkdir -p /data /app/experiments \
    && chown -R appuser:appuser /app /data

USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "DATA_DIR=\"${RAILWAY_VOLUME_MOUNT_PATH:-/data}\"; mkdir -p \"$DATA_DIR\"; if [ \"$(id -u)\" = \"0\" ]; then chown -R 10001:10001 \"$DATA_DIR\" && exec setpriv --reuid=10001 --regid=10001 --clear-groups uvicorn services.api.app:app --host 0.0.0.0 --port \"${PORT:-8000}\"; else exec uvicorn services.api.app:app --host 0.0.0.0 --port \"${PORT:-8000}\"; fi"]