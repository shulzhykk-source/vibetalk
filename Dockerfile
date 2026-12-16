ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Запуск не от root
RUN useradd --uid 10001 --create-home bot && mkdir /data && chown bot /data
COPY --chown=bot src/ ./
COPY --chown=bot scripts/healthcheck.py /usr/local/bin/healthcheck.py

USER bot
ENV DB_PATH=/data/vibetalk.db \
    BACKUP_DIR=/data/backups \
    LOG_DIR=/data/logs
VOLUME /data

HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "/usr/local/bin/healthcheck.py"]

CMD ["python", "bot.py"]