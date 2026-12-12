# CLAUDE.md — Open MMM Planner

This repository is **Open MMM Planner**, a self-hosted Marketing Mix Model (MMM), response-curve explorer, lift-test calibrator, and budget optimizer (FastAPI + SQLite/Postgres + React).

## Agent Instructions

1. **Read [`SKILL.md`](./SKILL.md) first** — it lists every live REST endpoint, `.env` key, and operator workflow.
2. **Start the app** by running `./start.sh` from the repo root (default port `8108`; override with `PORT=8109 ./start.sh`).
3. **Verify health** by checking `GET http://localhost:8108/api/health` returns `"status": "ok"`.
4. **Automate via the local REST API** (`http://localhost:8108/api/*`):
   - Configure brand name, margin, and live connector credentials (`POST /api/settings`).
   - Upload weekly CSV data (`POST /api/dataset/upload`) or sync live connectors (`POST /api/dataset/sync`).
   - Fit models (`POST /api/model/run`), inspect curves (`GET /api/curves`), run diagnostics (`GET /api/diagnostics`), log lift tests (`POST /api/lift-tests`), and optimize budgets (`POST /api/plan`).
5. **Never commit `.env` or `data/*.db` / `data/*.duckdb*`** — keep credentials and local databases strictly local.
