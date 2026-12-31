FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ORBITGUARD_ENV=production \
    ORBITGUARD_DB_PATH=/app/data/orbitguard_history.db

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY data/sample_tles.txt ./data/sample_tles.txt
COPY data/snapshot_tles.txt ./data/snapshot_tles.txt
COPY run_prod.py .

RUN addgroup --system orbit && adduser --system --ingroup orbit orbit \
    && mkdir -p /app/data/cache \
    && chown -R orbit:orbit /app/data

USER orbit
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["python", "run_prod.py"]
