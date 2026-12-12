#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "🚀 Starting Open MMM Planner..."

if [ ! -f .env ] && [ -f .env.example ]; then
  echo "⚙️  First-time setup detected — copying .env.example to .env..."
  cp .env.example .env
fi

ENV_PORT=$(grep -E '^PORT=' .env 2>/dev/null | tail -n 1 | cut -d'=' -f2 | tr -d '[:space:]' || true)
PORT=${PORT:-${ENV_PORT:-8108}}

check_port_free() {
  local port="$1"
  if command -v python3 >/dev/null 2>&1; then
    if ! python3 - "$port" <<'PY'
import socket, sys
port = int(sys.argv[1])
# 1. Check if anything is actively listening on loopback
for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
    try:
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex((host, port)) == 0:
                sys.exit(1)
    except OSError:
        pass
# 2. Verify we can bind 0.0.0.0:port cleanly
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    try:
        s.bind(("0.0.0.0", port))
    except OSError:
        sys.exit(1)
sys.exit(0)
PY
    then
      echo "❌ Port ${port} is already in use."
      echo "   Stop the process using port ${port}, or set a different PORT in .env (e.g. PORT=8109)."
      exit 1
    fi
  elif command -v lsof >/dev/null 2>&1 && lsof -iTCP:"${port}" -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "❌ Port ${port} is already in use."
    echo "   Stop the process using port ${port}, or set a different PORT in .env (e.g. PORT=8109)."
    exit 1
  elif command -v ss >/dev/null 2>&1 && ss -ltn | awk '{print $4}' | grep -Eq "(:|\\.)${port}$"; then
    echo "❌ Port ${port} is already in use."
    echo "   Stop the process using port ${port}, or set a different PORT in .env (e.g. PORT=8109)."
    exit 1
  fi
}

check_port_free "${PORT}"

if [ "${USE_DOCKER:-0}" = "1" ]; then
  if ! command -v docker >/dev/null 2>&1; then
    echo "❌ Docker is not installed. Run without USE_DOCKER=1 for native uv mode, or install Docker Desktop."
    exit 1
  fi
  echo "🐳 Booting Open MMM Planner via Docker Compose on port ${PORT}..."
  PORT="${PORT}" docker compose up -d --build
  echo ""
  echo "✅ Open MMM Planner is running in Docker!"
  echo "👉 Open http://localhost:${PORT} in your browser"
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "❌ uv is not installed. Install it free in 5 seconds: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi

if [ ! -d .venv ]; then
  echo "📦 Installing Python dependencies with uv..."
  uv sync --extra dev
else
  echo "📦 Syncing Python environment with uv..."
  uv sync --extra dev >/dev/null 2>&1 || uv sync --extra dev
fi

if [ ! -d web/dist ] || [ ! -f web/dist/index.html ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "❌ Node.js / npm is not installed. Install Node.js 20+ to build the frontend."
    exit 1
  fi
  echo "🎨 Building obsidian dark-mode frontend (web/dist)..."
  (cd web && npm install && npm run build)
fi

mkdir -p data evidence/pages

echo ""
echo "✅ Open MMM Planner is starting up!"
echo "👉 Open http://localhost:${PORT} in your browser"
echo "💡 Press Ctrl+C to stop. Reset demo data anytime with: uv run python -m app.seed"
echo ""

exec uv run uvicorn app.main:app --host 0.0.0.0 --port "${PORT}"
