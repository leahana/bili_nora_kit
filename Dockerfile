FROM python:3.12-slim

ARG INSTALL_BILI_CLI=false
ARG PIP_INDEX_URL=""

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    PORT=8791 \
    DATA_DIR=/data

WORKDIR /app

RUN groupadd -g 1000 appuser && useradd -u 1000 -g 1000 -m -s /bin/bash appuser

RUN if [ "$INSTALL_BILI_CLI" = "true" ]; then \
      if [ -n "$PIP_INDEX_URL" ]; then \
        pip install --no-cache-dir -i "$PIP_INDEX_URL" bili-agent; \
      else \
        pip install --no-cache-dir bili-agent; \
      fi; \
    fi

COPY prompts/ /app/prompts/
COPY personas/ /app/personas/
COPY mvp/main.py /app/mvp/main.py
COPY mvp/config.example.json /app/mvp/config.example.json
COPY mvp/nora_mvp/ /app/mvp/nora_mvp/
COPY docker/entrypoint.sh /app/docker/entrypoint.sh

RUN sed -i 's/\r$//' /app/docker/entrypoint.sh && \
    chmod +x /app/docker/entrypoint.sh && \
    mkdir -p /data/personas && \
    chown -R appuser:appuser /data /app

USER appuser

VOLUME ["/data"]
EXPOSE 8791

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8791/api/status', timeout=3).read()" || exit 1

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["python3", "/app/mvp/main.py", "serve"]
