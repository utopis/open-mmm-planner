---
name: open-mmm-planner
description: Operate Open MMM Planner locally — a self-hosted Marketing Mix Model (MMM), Hill response-curve explorer, lift-test calibrator, and constrained budget optimizer running on FastAPI + SQLite/Postgres at http://localhost:8108.
---

# Open MMM Planner — Agent Skill

Use this skill to boot, load weekly spend/revenue data, fit MMM runs, calibrate lift tests, and optimize marketing budgets for a DTC brand via **Open MMM Planner**.

## 1. Boot & Health Check

Start the local server (creates `.venv`, syncs dependencies, and builds `web/dist` automatically if missing):

```bash
./start.sh
```

Default URL: **`http://localhost:8108`** (override with `PORT=8109 ./start.sh`).

Verify readiness:

```bash
curl -s http://localhost:8108/api/health
```

Expected response includes `"status": "ok"`, `"mode": "demo" | "live"`, `"is_demo_data"`, `"weeks_loaded"`, `"active_run_id"`, `"default_contribution_margin"`, and `"integrations"`. On first start, the app auto-seeds a deterministic 134-week synthetic DTC dataset (`AuraGlow Jewelry`) and fits the built-in MMM.

## 2. Live REST API Reference

Base URL: `http://localhost:8108/api`

### Health, Channels & Weekly Dataset
- `GET /api/health` — Server status, mode, loaded weeks, active model run ID, and connector/engine readiness.
- `GET /api/channels` — List the 7 supported channels (`meta_prospecting`, `meta_retargeting`, `tiktok`, `google_brand`, `google_nonbrand_pmax`, `youtube`, `email_sms`) and their CSV spend column names.
- `GET /api/dataset` — Full weekly dataset + summary KPIs (`?format=json` or `?format=csv`).
- `GET /api/dataset/template` — Download starter CSV template with required columns.
- `POST /api/dataset/upload` — Upload a real weekly CSV (`multipart/form-data`, field `file`; minimum 24 weeks, 104+ recommended). Fits the built-in MMM before replacing stored data so a failed fit never wipes existing rows:
  ```bash
  curl -s -X POST http://localhost:8108/api/dataset/upload \
    -F "file=@./my_weekly_mmm.csv"
  ```
- `POST /api/dataset/sync` — Pull live Shopify + ad platform data via the configured pipeline (`?lookback_weeks=130`) and refit the MMM.
- `GET /api/pipeline/status` — Check readiness of live data connectors and optional `dlt`.
- `POST /api/dataset/reset-demo` — Reset database back to the 134-week synthetic demo dataset.

### Model Fitting, Response Curves & Diagnostics
- `GET /api/model/results` — Latest (or `?run_id=<id>`) model run with per-channel ROI, 90% CIs, mROI, adstock decay, Hill alpha/gamma, saturation %, and weekly decomposition (`?format=json|csv`).
- `POST /api/model/run` — Fit a new MMM run (`engine`: `"builtin"` | `"pymc"` | `"meridian"`, `target_metric`: `"revenue"` | `"new_customer_revenue"`, `holdout_weeks`: `4`–`52`):
  ```bash
  curl -s -X POST http://localhost:8108/api/model/run \
    -H "Content-Type: application/json" \
    -d '{"engine":"builtin","target_metric":"revenue","holdout_weeks":16}'
  ```
- `GET /api/curves` — Hill saturation response curves, current spend markers, marginal ROI (`mroi_current`), and 80% saturation headroom (`?run_id=<id>&format=json|csv`).
- `GET /api/diagnostics` — Train/Holdout R², MAPE, NRMSE, Decomposition RSSD, Durbin-Watson checks, actual-vs-predicted residual series, and ground-truth comparison in demo mode (`?run_id=<id>&format=json|csv`).

### Budget Optimizer & Saved Plans
- `POST /api/plan` — Optimize budget across the 7 channels for `"revenue"` or `"profit"` with optional per-channel `min`/`max` spend guardrails and P10/P50/P90 uncertainty bands:
  ```bash
  curl -s -X POST http://localhost:8108/api/plan \
    -H "Content-Type: application/json" \
    -d '{
      "total_budget": 500000,
      "period_weeks": 4,
      "objective": "profit",
      "contribution_margin": 0.68,
      "constraints": {
        "meta_prospecting": {"min": 100000, "max": 250000},
        "google_brand": {"min": 20000, "max": 45000}
      },
      "save": true,
      "name": "Q4 Profit-Max $500k"
    }'
  ```
- `GET /api/plans` — List saved budget plans (`?format=json|csv`).
- `DELETE /api/plans/{plan_id}` — Delete a saved budget plan.

### Lift-Test Calibration (Incrementality Priors)
- `GET /api/lift-tests` — List logged geo-holdout, conversion-lift, and switchback tests (`?format=json|csv`).
- `POST /api/lift-tests` — Log a lift test and optionally recalibrate the MMM immediately (`recalibrate: true`):
  ```bash
  curl -s -X POST http://localhost:8108/api/lift-tests \
    -H "Content-Type: application/json" \
    -d '{
      "channel": "meta_prospecting",
      "test_name": "Q3 Geo-Holdout Texas/Ohio",
      "test_type": "geo_holdout",
      "start_date": "2026-07-06",
      "end_date": "2026-08-03",
      "spend_delta": 45000,
      "incremental_revenue": 117000,
      "roi_std_error": 0.25,
      "confidence_level": 0.90,
      "active": true,
      "recalibrate": true
    }'
  ```
- `PATCH /api/lift-tests/{test_id}` — Toggle a lift test active/inactive (`{"active": false, "recalibrate": true}`).
- `DELETE /api/lift-tests/{test_id}` — Delete a lift test (`?recalibrate=true`).

### Evidence Reports & Settings
- `POST /api/evidence/export` — Regenerate static Evidence.dev SQL-in-Markdown report pages under `evidence/pages/`.
- `GET /api/evidence/files` — Read exported Evidence Markdown files.
- `GET /api/settings` — Masked `.env` settings, integration statuses, and pipeline readiness.
- `POST /api/settings` — Save allowed `.env` settings (`{"values": {"BRAND_NAME": "My Brand", "DEFAULT_CONTRIBUTION_MARGIN": "0.65"}}`).

## 3. Environment Keys (`.env`)

| Key | Default | Unlocks | How to Get / Configure |
|---|---|---|---|
| `PORT` / `HOST` | `8108` / `0.0.0.0` | Server port & bind address | Set in `.env` or pass `PORT=8109 ./start.sh` |
| `DATABASE_URL` | `sqlite:///./data/mmm.db` | Local SQLite or Postgres storage | Use `postgresql://...` (requires `uv pip install -e '.[postgres]'`) |
| `BRAND_NAME` | `AuraGlow Jewelry` | Dashboard & Evidence report branding | Your brand name |
| `DEFAULT_CONTRIBUTION_MARGIN` | `0.68` | Default profit-mode margin (`0.10`–`0.95`) | Gross margin net of variable fulfillment/payment fees |
| `SHOPIFY_STORE_DOMAIN`, `SHOPIFY_ACCESS_TOKEN` | *(blank)* | Live Shopify revenue sync | Shopify Admin → Settings → Apps → Develop apps (`read_orders`) |
| `META_AD_ACCOUNT_ID`, `META_ACCESS_TOKEN` | *(blank)* | Live Meta Prospecting & Retargeting spend | Meta Business Settings → System Users (`ads_read`) |
| `META_RETARGETING_CAMPAIGN_PATTERN` | `retarget\|rmkt\|dpa\|bof` | Splits Meta spend into Retargeting vs. Prospecting | Case-insensitive regex |
| `GOOGLE_ADS_CUSTOMER_ID`, `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN` | *(blank)* | Live Google Brand, Non-Brand/PMax & YouTube spend | Google Ads API Center + Google Cloud OAuth2 |
| `GOOGLE_BRAND_CAMPAIGN_PATTERN` | `brand\|branded` | Splits Google Search into Brand vs. Non-Brand/PMax | Case-insensitive regex |
| `TIKTOK_ADVERTISER_ID`, `TIKTOK_ACCESS_TOKEN` | *(blank)* | Live TikTok Ads spend | TikTok For Business Marketing API |
| `KLAVIYO_API_KEY` | *(blank)* | Optional Email & SMS campaign metadata | Klaviyo Private API Key (read-only) |
| `PYMC_DRAWS`, `PYMC_TUNE`, `PYMC_CHAINS`, `PYMC_TARGET_ACCEPT` | `200`/`200`/`1`/`0.85` | Optional PyMC-Marketing MCMC engine | Requires `uv pip install -e '.[pymc]'` |
| `MERIDIAN_CHAINS`, `MERIDIAN_ADAPT`, `MERIDIAN_BURNIN`, `MERIDIAN_KEEP`, `MERIDIAN_PRIOR_DRAWS` | `1`/`150`/`100`/`150`/`100` | Optional Google Meridian engine | Requires `uv pip install -e '.[meridian]'` |

## 4. Operator Workflows

1. **Load a founder's real weekly spend & revenue CSV:**
   Fetch the schema from `GET /api/dataset/template`, map the founder's Shopify/ad CSVs into those columns, upload via `POST /api/dataset/upload`, and report `r2_train`, `r2_holdout`, and channel ROIs from `GET /api/model/results`.
2. **Audit diminishing returns & find untapped headroom:**
   Call `GET /api/curves` and rank channels by `mroi_current` and `headroom_dollars` to show which channels are saturated vs. under-invested.
3. **Run constrained budget scenarios (Revenue vs. Contribution Profit):**
   Call `POST /api/plan` for multiple budget tiers (e.g. current budget, +20%, +40%) with `save: true`, then compare P10/P50/P90 revenue and profit lift across `GET /api/plans`.
4. **Anchor the MMM with a real geo-holdout lift test:**
   Log the experiment via `POST /api/lift-tests` with `recalibrate: true`, then compare the updated `GET /api/model/results` and `GET /api/diagnostics` against the prior run.
5. **Model fit health check & executive Markdown report:**
   Inspect `GET /api/diagnostics` (flag any `warn`/`fail` checks on Holdout R², MAPE, RSSD, or Durbin-Watson), then call `POST /api/evidence/export` to refresh `evidence/pages/*.md`.

## 5. Troubleshooting

- **Port 8108 already in use:** Stop the process on `8108` (`lsof -i :8108`) or run `PORT=8109 ./start.sh`.
- **Missing `uv` or Node.js:** Install `uv` (`curl -LsSf https://astral.sh/uv/install.sh | sh`) and Node.js 20+.
- **CSV upload rejected:** Ensure at least 24 weekly rows, unique ISO `YYYY-MM-DD` dates in `week_start`, positive `revenue`, and all 7 `spend_*` columns.
- **Resetting the database:** Call `POST /api/dataset/reset-demo`, run `uv run python -m app.seed`, or delete `./data/mmm.db` and restart `./start.sh`.
