FROM python:3.12-slim

ARG INSTALL_ZHIHU_CLI=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    DB_PATH=/app/instance/standpoint.db \
    ZHIHU_CLI_BIN=/usr/local/bin/zhihu-cli \
    PREWARM_SEEDS_DIR=/app/sources/seeds

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY scripts/install_zhihu_cli.sh /tmp/install_zhihu_cli.sh
RUN if [ "$INSTALL_ZHIHU_CLI" = "1" ]; then \
      sh /tmp/install_zhihu_cli.sh; \
    fi \
    && rm -f /tmp/install_zhihu_cli.sh

COPY . /app
RUN mkdir -p /app/instance

VOLUME ["/app/instance"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"

# 单工作进程 + 多线程：保证容器内只有唯一后台生成消费者线程并安全访问 SQLite WAL 持久盘
CMD ["gunicorn", "-w", "1", "-k", "gthread", "--threads", "4", "-b", "0.0.0.0:8000", "--timeout", "120", "app:app"]
