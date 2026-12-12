# Stage 1: Build React + Vite frontend
FROM node:22-slim AS web-builder
WORKDIR /build/web
COPY web/package.json web/package-lock.json* ./
RUN npm ci || npm install
COPY web/ ./
RUN npm run build

# Stage 2: Python 3.13 runtime with uv
FROM python:3.13-slim
WORKDIR /app

# Install uv binary for fast reproducible installs
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml README.md LICENSE .env.example ./
COPY app ./app
COPY pipelines ./pipelines
COPY sql ./sql
COPY scripts ./scripts
COPY evidence ./evidence
COPY --from=web-builder /build/web/dist ./web/dist

RUN uv venv /app/.venv \
    && uv pip install --python /app/.venv/bin/python --no-cache .

ENV PATH="/app/.venv/bin:$PATH"
ENV PORT=8108
ENV HOST=0.0.0.0
ENV FORWARDED_ALLOW_IPS="127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"

RUN mkdir -p /app/data /app/evidence/pages

EXPOSE 8108

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8108\")}/api/health', timeout=3)"

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8108}"]
