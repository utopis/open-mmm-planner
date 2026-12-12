# Open MMM Planner — Free Self-Hosted Marketing Mix Model & Budget Planner

Stop paying for expensive MMM retainers or add-ons just to answer *"where should the next ad dollar go?"*

**Open MMM Planner** is a free, open-source, obsidian dark-mode (with light-mode toggle) Marketing Mix Model & Budget Planner built by the **[AI Commerce Community](https://ai-commerce-community.up.railway.app)**. It brings together open-source MMM modeling patterns from Google Meridian, Meta Robyn, PyMC-Marketing, dlt, and Evidence into one local dashboard so e-commerce operators and media buyers can inspect channel incrementality, saturation curves, and constrained budget splits for **$0/mo** — no sales calls, no lock-in, and your data stays on your machine.

---

## What It Does

- **Instant Demo Mode (Synthetic Demo Data):** Boots immediately on a deterministic 134-week synthetic DTC dataset (clearly badged **DEMO DATA** in the UI) across Meta Prospecting, Meta Retargeting, TikTok, Google Brand, Google Non-Brand/PMax, YouTube, and Email/SMS — including ground-truth parameter recovery diagnostics.
- **Built-In MMM Engine + Optional Full MCMC Cross-Checks:** Models geometric adstock carryover, Hill diminishing-returns saturation, baseline + trend + Fourier seasonality, holiday/promo flags, and price index with bootstrap 90% credible intervals. Optionally install **PyMC-Marketing** (`pymc`), **Google Meridian** (`meridian`), or run the **Meta Robyn** R script (`scripts/run_robyn.R`).
- **Response Curves & Marginal ROI (`/mmm/curves`):** Inspect each channel's Hill saturation curve, current spend marker, marginal ROI (`mROI`) at current spend, and 80% saturation headroom.
- **Budget Optimizer & Scenario Planner (`/mmm/plan`):** Optimize spend over 4, 8, or 13 weeks for **Revenue** or **Contribution Profit** with per-channel min/max guardrails, P10 / P50 / P90 revenue ranges, and side-by-side saved scenario comparison.
- **Geo-Holdout Lift-Test Calibration (`/lift-tests`):** Log geo-holdout, conversion-lift, or switchback experiments to calibrate channel ROI priors in the built-in MMM and optional PyMC-Marketing / Meridian adapters.
- **Diagnostics, CSV & Evidence-Style Static Reports (`/mmm/diagnostics`):** Out-of-sample holdout R², MAPE, NRMSE, Decomposition RSSD, Durbin-Watson residual checks, CSV export on every table, and one-click **Evidence.dev** Markdown exports (`evidence/pages/*.md`).

---

## Option 1 · 1-Prompt Setup (Claude Code / Antigravity / Cursor) — Fastest

This repo includes built-in **[`SKILL.md`](./SKILL.md)** and **[`CLAUDE.md`](./CLAUDE.md)** files so AI coding agents can boot the server, upload weekly CSV data, calibrate lift tests, and run budget optimization scenarios directly against the local REST API.

Paste this single sentence into Claude Code, Antigravity, or Cursor:

> *"Clone `https://github.com/utopis/open-mmm-planner`, run `./start.sh`, and give me the local URL so I can open Open MMM Planner and inspect the response curves and budget optimizer."*

---

## Option 2 · 1-Command Terminal Setup (Mac / Linux)

Requires Python 3.13+, [`uv`](https://docs.astral.sh/uv/), and Node.js 20+:

```bash
git clone https://github.com/utopis/open-mmm-planner.git && cd open-mmm-planner && ./start.sh
```

Then open **`http://localhost:8108`** in your browser.

`./start.sh` automatically copies `.env.example` to `.env` on first run, checks that port `8108` is free, syncs Python dependencies with `uv`, builds `web/dist` if missing, and starts the server.

Reset the deterministic synthetic demo dataset at any time:

```bash
uv run python -m app.seed
```

---

## Option 3 · Docker Compose

Prefer running in a container?

```bash
git clone https://github.com/utopis/open-mmm-planner.git
cd open-mmm-planner
docker compose up --build
```

Then open **`http://localhost:8108`**. Local SQLite state and Evidence exports persist in `./data` and `./evidence`.

*(You can also run `USE_DOCKER=1 ./start.sh` to check port availability and boot via Docker Compose in detached mode.)*

---

## Loading Your Real Data & Configuration

Out of the box, Open MMM Planner runs in **DEMO MODE** with zero external API calls. To switch to your own data:

1. **Fastest — Weekly CSV Upload:** Open **Weekly Data** (`/data`), download the CSV template, drop in your weekly revenue and channel spend rows (24+ weeks minimum; 104+ weeks recommended), and click **Upload Weekly CSV**.
2. **Optional — Live API Sync:** Open **Settings & Connect** (`/settings`) or edit `.env` to add read-only credentials. Secret keys are masked on read and stored locally in `.env` only.

### Configuration Reference (`.env`)

| Env Variable | Default | Required For | Notes |
|---|---|---|---|
| `PORT` | `8108` | HTTP server port | Change if `8108` is already in use. |
| `HOST` | `0.0.0.0` | Bind interface | Local server bind host. |
| `DATABASE_URL` | `sqlite:///./data/mmm.db` | Local SQLite or Postgres | Leave default for SQLite; Postgres requires `uv pip install -e '.[postgres]'`. |
| `BRAND_NAME` | `AuraGlow Jewelry` | Dashboard & report title | Demo placeholder brand name; change to your brand. |
| `DEFAULT_CONTRIBUTION_MARGIN` | `0.68` | Profit-mode budget optimizer | Gross margin net of variable fulfillment/payment costs (`0.10`–`0.95`). |
| `SHOPIFY_STORE_DOMAIN`, `SHOPIFY_ACCESS_TOKEN` | *(blank)* | Live daily revenue sync | Shopify Admin custom app with `read_orders` scope. |
| `META_AD_ACCOUNT_ID`, `META_ACCESS_TOKEN` | *(blank)* | Meta Prospecting & Retargeting spend | Meta Business Suite System User token (`ads_read`). |
| `META_RETARGETING_CAMPAIGN_PATTERN` | `retarget\|rmkt\|dpa\|bof` | Split Meta Retargeting vs Prospecting | Case-insensitive regex applied to campaign names. |
| `GOOGLE_ADS_CUSTOMER_ID`, `GOOGLE_ADS_DEVELOPER_TOKEN`, `GOOGLE_ADS_CLIENT_ID`, `GOOGLE_ADS_CLIENT_SECRET`, `GOOGLE_ADS_REFRESH_TOKEN` | *(blank)* | Google Brand, Non-Brand/PMax & YouTube spend | Google Ads API Center + OAuth2 credentials. |
| `GOOGLE_BRAND_CAMPAIGN_PATTERN` | `brand\|branded` | Split Google Brand vs Non-Brand/PMax | Case-insensitive regex applied to Search campaign names. |
| `TIKTOK_ADVERTISER_ID`, `TIKTOK_ACCESS_TOKEN` | *(blank)* | TikTok Ads spend | TikTok For Business Marketing API read-only token. |
| `KLAVIYO_API_KEY` | *(blank)* | Optional Email & SMS metadata | Klaviyo read-only Private API Key. |
| `PYMC_DRAWS`, `PYMC_TUNE`, `PYMC_CHAINS`, `PYMC_TARGET_ACCEPT` | `200` / `200` / `1` / `0.85` | Optional PyMC-Marketing engine | Only used if you install `.[pymc]`. |
| `MERIDIAN_CHAINS`, `MERIDIAN_ADAPT`, `MERIDIAN_BURNIN`, `MERIDIAN_KEEP`, `MERIDIAN_PRIOR_DRAWS` | `1` / `150` / `100` / `150` / `100` | Optional Google Meridian engine | Only used if you install `.[meridian]`. |

### Optional Heavy Modeling Extras

The default install stays fast and lightweight using the built-in NumPy/SciPy MMM engine. When you want full MCMC cross-checks:

```bash
# PyMC-Marketing (Bayesian MCMC + lift-test calibration)
uv pip install -e '.[pymc]'

# Google Meridian (Bayesian MMM)
uv pip install -e '.[meridian]'

# dlt warehouse loader (raw DuckDB staging)
uv pip install -e '.[dlt]'

# Meta Robyn (R script template — requires R + Robyn package)
curl http://localhost:8108/api/dataset?format=csv -o data/weekly_mmm.csv
Rscript scripts/run_robyn.R data/weekly_mmm.csv data/robyn_output.json
```

---

## Honest Limitations

- **Needs 2+ years of weekly data with real spend variation:** Flat budgets across channels produce unidentifiable, unreliable response curves. If a channel never varied meaningfully in spend, treat its saturation estimate skeptically.
- **Directional monthly/quarterly planning — not daily media buying:** Keep platform attribution and MER/nCAC reporting for day-to-day bidding and creative decisions. MMM guides macro budget shifts across channels, not which ad set to pause this afternoon.
- **Always sanity-check diagnostics:** A misspecified MMM can produce confident-looking wrong answers. Review Holdout R², MAPE, NRMSE, Decomposition RSSD, and residual plots every run, and anchor key channels with real geo-holdout lift tests.
- **Demo dataset is synthetic:** The bundled 134-week dataset for *AuraGlow Jewelry* is synthetically generated solely to demonstrate workflows and parameter recovery out of the box.
- **Where managed MMM vendors still win:** Paid platforms like Recast and Haus provide hands-on econometrician support, custom hierarchical priors, and managed geo-experiment design.

---

## Want to Scale Winning Creatives Behind Your Optimal Budget Split?

Knowing where to allocate your next ad dollar should be free. **Building and scaling the creatives to fill that budget with AI** is what we focus on inside the **[AI Commerce Community](https://ai-commerce-community.up.railway.app)**:

- **Agentic ad workflows** built for Claude Code, Antigravity, and Cursor
- **AI B-roll & creative iteration systems** for e-commerce operators
- **Practical playbooks & peer reviews** with active DTC operators sharing what works right now

👉 **[Check out the AI Commerce Community →](https://ai-commerce-community.up.railway.app)**

---

---

## Unlock All 13+ Free E-Commerce Repos & Private AI Agent Skills

This tool is just **1 of 13+ open-source e-commerce SaaS replacements** built by the **[AI Commerce Community](https://ai-commerce-community.up.railway.app)** — covering Creative Analytics, 1st-Party Attribution, Store & Meta Ad Spy, GEO/SEO AI Search, AI Ad Ripper, Creator CRM, Landing Page Builder, MMM Budget Planner, Server-Side Tracking, AI Helpdesk, LTV Cohorts, AI Shopping Agent, and SMS Commerce.

Inside the **[AI Commerce Community](https://ai-commerce-community.up.railway.app)** you get:
- **Every free & member-only e-commerce repo** in one place (with `SKILL.md` agent setups for Claude Code, Antigravity & Cursor)
- **Private agentic ad-creation, AI B-roll, and one-shot creative workflows**
- **50%+ off frontier AI models** and 40+ 8- and 9-figure operators sharing what is working right now

👉 **[Join the AI Commerce Community for all our other repos →](https://ai-commerce-community.up.railway.app)**


## License & Attribution

MIT License — see [LICENSE](LICENSE). Built by the [AI Commerce Community](https://ai-commerce-community.up.railway.app).

Upstream open-source projects integrated or adapted:
- [`google/meridian`](https://github.com/google/meridian) (Apache-2.0) — optional Meridian Bayesian MMM adapter (`app/models/run_meridian.py`) and normalized adstock/Hill modeling pattern
- [`facebookexperimental/Robyn`](https://github.com/facebookexperimental/Robyn) (MIT) — R cross-check script template (`scripts/run_robyn.R`) and Decomposition RSSD diagnostic metric
- [`pymc-labs/pymc-marketing`](https://github.com/pymc-labs/pymc-marketing) (Apache-2.0) — optional PyMC-Marketing Bayesian MCMC adapter with lift-test calibration (`app/models/run_pymc.py`)
- [`dlt-hub/dlt`](https://github.com/dlt-hub/dlt) (Apache-2.0) — optional warehouse staging pattern (`pipelines/dlt_warehouse.py`)
- [`evidence-dev/evidence`](https://github.com/evidence-dev/evidence) (MIT) — SQL-in-Markdown static report export format (`app/evidence_export.py` -> `evidence/pages/`)
