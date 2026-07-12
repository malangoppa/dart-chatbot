# syntax=docker/dockerfile:1.7
FROM python:3.11-slim AS runtime

ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/app \
    HF_HOME=/model-cache \
    MODEL_CACHE_DIR=/model-cache \
    RUNTIME_DATA_DIR=/app/runtime-data

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --create-home app \
    && mkdir -p /app /model-cache /tmp/dart-chat \
    && chown -R app:app /app /model-cache /tmp/dart-chat

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY web ./web
RUN python -m pip install --index-url "${TORCH_INDEX_URL}" torch \
    && python -m pip install .

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).read()"]
CMD ["uvicorn", "dart_chat.api:app", "--host", "0.0.0.0", "--port", "8000"]
