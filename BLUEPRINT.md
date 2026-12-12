# Open MMM Planner — Architecture Blueprint

Self-hosted Marketing Mix Model & Budget Planner built for DTC e-commerce brands.

## Upstream Open-Source Components
| Repo | License | Role in Open MMM Planner |
|---|---|---|
| [google/meridian](https://github.com/google/meridian) | `Apache-2.0` | Optional Bayesian MMM adapter (`app/models/run_meridian.py`) and adstock/Hill curve patterns. |
| [facebookexperimental/Robyn](https://github.com/facebookexperimental/Robyn) | `MIT` | R cross-check script template (`scripts/run_robyn.R`) and Decomposition RSSD metric. |
| [pymc-labs/pymc-marketing](https://github.com/pymc-labs/pymc-marketing) | `Apache-2.0` | Optional Bayesian MCMC adapter with lift-test calibration priors (`app/models/run_pymc.py`). |
| [dlt-hub/dlt](https://github.com/dlt-hub/dlt) | `Apache-2.0` | Optional daily spend + revenue staging pipeline (`pipelines/dlt_warehouse.py`). |
| [evidence-dev/evidence](https://github.com/evidence-dev/evidence) | `MIT` | Static SQL-in-Markdown report exports (`evidence/pages/mmm/*.md`). |

## Architecture & Data Flow
1. Weekly dataset (`weekly_data`): date, revenue (and new-customer revenue), spend by channel (Meta prospecting, Meta retargeting, TikTok, Google brand, Google non-brand/PMax, YouTube, Email/SMS), promo/holiday flags, and price index.
2. Model engine runs the built-in NumPy/SciPy adstock + Hill MMM (or optional PyMC-Marketing / Meridian / Robyn) on 2+ years of weekly data with active geo-holdout lift tests as priors.
3. Outputs: channel contribution %, ROI with 90% credible intervals, Hill response curves, and diagnostics stored in SQLite (`./data/mmm.db`).
4. Budget optimizer (`POST /api/plan`): SciPy SLSQP constrained allocation returning recommended channel splits and P10/P50/P90 revenue projections.
5. Interactive dashboard (`/`, `/mmm/curves`, `/mmm/plan`, `/mmm/diagnostics`, `/lift-tests`, `/data`, `/settings`) and static Evidence Markdown exports (`evidence/pages/`).

## Honest Limitations
- Requires ~2+ years of weekly data with real spend variation; flat budgets produce unidentifiable curves.
- MMM is directional for monthly/quarterly budget allocation, not daily ad-set optimization.
- Always sanity-check diagnostics (Holdout R², MAPE, NRMSE, RSSD, residuals) and calibrate with lift tests.
