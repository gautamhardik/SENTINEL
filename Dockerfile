# Scoring API
FROM python:3.11-slim AS builder
WORKDIR /build
COPY requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.11-slim AS runner
# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && adduser --system --group --no-create-home sentinel
WORKDIR /app
COPY --from=builder /install /usr/local
COPY src/fraud_detection/ /app/src/fraud_detection/
# The registry, the champion and any promoted candidate (.dockerignore excludes the rest).
COPY models/ /app/models/
COPY configs/app.yaml /app/configs/app.yaml

ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Only the DuckDB folder is writable; code and models are not.
RUN mkdir /app/data && chown sentinel:sentinel /app/data
USER sentinel

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.getenv('PORT', '8000')}/health\", timeout=4)"]

# PORT is set by some hosting providers. Idle connections stay open longer than clients and proxies keep them, so that
# a reused connection is not closed in the middle of a request.
CMD ["sh", "-c", "exec uvicorn fraud_detection.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-keep-alive 75"]
