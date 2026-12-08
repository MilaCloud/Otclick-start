# Fitly / Отклик. Сборка: docker build -t fitly .
# Запуск: docker run -p 8000:8000 -v fitly-data:/data --env-file .env fitly
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FITLY_HOST=0.0.0.0 \
    FITLY_PORT=8000 \
    FITLY_DB_PATH=/data/fitly.sqlite3

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY fitly ./fitly
COPY static ./static
COPY scripts ./scripts

RUN useradd --system --uid 10001 fitly && mkdir -p /data && chown fitly /data
USER fitly
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"

CMD ["python", "app.py"]
