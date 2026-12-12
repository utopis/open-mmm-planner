# QA Changelog — Open MMM Planner

Adversarial QA audit, hole-patching, UI/UX polish, and standalone repo alignment pass for `https://github.com/utopis/open-mmm-planner`.

---

## Bugs & Holes Found and Fixed

### 1. Backend API Validation, Crashes (500s), and Consistency (`app/`)
- **`POST /api/dataset/upload` crash vectors (`app/main.py`):**
  - *Bug:* Non-numeric strings, `NaN` cells (where Python's `float(np.nan or 0.0)` evaluated to `nan`), negative revenue/spend, unparseable `week_start` dates, and duplicate `week_start` keys caused unhandled `ValueError` or `sqlite3.IntegrityError` (HTTP 500). Furthermore, `replace_weekly_data()` ran before `fit_builtin_mmm()`, so a modeling failure could overwrite valid stored data.
  - *Fix:* Added 20 MB upload cap, empty-file check, strict row-by-row date/numeric/finite/non-negative validation, duplicate `week_start` rejection (HTTP 400 with exact row/column messages), and fit-before-replace execution so failed uploads never wipe existing data.
- **Saved budget plan schema mismatch (`app/db.py`):**
  - *Bug:* `save_budget_plan()` persisted core columns but omitted `allocated_budget`, `unallocated_savings`, `expected_roas`, and `current_profit_p50`. Loading a saved scenario in the UI displayed `0.00x iROAS` and lost profit-mode unallocated-savings messaging.
  - *Fix:* Rehydrated `allocated_budget`, `unallocated_savings`, `expected_roas`, and `current_profit_p50` in `Database.list_budget_plans()` from stored allocations and plan totals.
- **`POST /api/plan` input validation & silent floor override (`app/main.py`, `app/optimizer.py`):**
  - *Bug:* Channel constraints with `min > max`, unknown channel keys, and non-finite (`NaN`/`Inf`) budgets were not rejected. `optimize_budget()` also silently raised budgets `< $1,000` to `$1,000`.
  - *Fix:* Added Pydantic finite-float validators, `min <= max` enforcement, channel key allowlist validation (HTTP 422), and exact positive budget handling in `optimize_budget()`.
- **`POST /api/lift-tests` validation (`app/main.py`):**
  - *Bug:* Arbitrary date strings, `end_date < start_date`, and whitespace-only `test_name` values were accepted.
  - *Fix:* Enforced ISO `YYYY-MM-DD` date parsing, `end_date >= start_date`, trimmed non-empty `test_name`, and finite-number bounds (HTTP 422).
- **`POST /api/settings` `.env` corruption & validation (`app/config.py`, `app/main.py`):**
  - *Bug:* `save_env_settings()` wrote raw values into `.env` without rejecting newlines (allowing env-line injection), invalid `DEFAULT_CONTRIBUTION_MARGIN` values, broken regexes in campaign patterns, or unsupported `DATABASE_URL` schemes (which caused subsequent requests to crash with 500).
  - *Fix:* Added `validate_env_updates()` checking newline characters, margin range (`0.10`–`0.95`), regex compilation, and `DATABASE_URL` scheme/driver readiness, returning HTTP 400 with clear messages on bad input.
- **`POST /api/dataset/sync` unhandled network exceptions (`app/main.py`):**
  - *Bug:* External connector HTTP/network failures propagated as unhandled 500s, and successful live syncs did not refit the MMM or refresh Evidence pages.
  - *Fix:* Wrapped `run_dlt_sync()` to return HTTP 502 on upstream HTTP/network errors (HTTP 400 on other failures), and auto-refit the MMM + refresh Evidence exports when >= 24 weeks are synced.
- **`GET /api/curves` zero-division guard (`app/main.py`):**
  - *Bug:* `current_expected_revenue` computed raw `x^a / (x^a + g^a)` instead of using `hill_saturation()`, risking `ZeroDivisionError` when spend and gamma are 0.
  - *Fix:* Delegated to `hill_saturation()`.
- **Empty CSV exports & stale Evidence exports (`app/main.py`, `app/evidence_export.py`):**
  - *Bug:* Exporting plans or lift tests as CSV when 0 rows existed returned a 0-byte file with no headers; deleting plans or lift tests did not refresh static Evidence Markdown pages.
  - *Fix:* Added `default_fieldnames` to `_rows_to_csv_response()` so empty CSV exports preserve header rows, refreshed Evidence pages on delete, and clearly labeled demo reports in `evidence_export.py`.
- **SPA catch-all route edge cases (`app/main.py`):**
  - *Bug:* `GET /api` (without trailing slash) fell through to `index.html` instead of 404, and static file lookups did not check resolved containment inside `web/dist`.
  - *Fix:* Handled `full_path == "api"` as 404 and enforced `candidate.resolve().is_relative_to(WEB_DIST.resolve())`.

### 2. Frontend UI, Responsive Mobile (375px), Light Mode & States (`web/src/`)
- **Broken mobile layout at 375px (`Sidebar.tsx`, `App.tsx`):**
  - *Bug:* Fixed `w-64` (256px) sidebar remained permanently open on narrow viewports, crushing main content to ~119px on 375px screens.
  - *Fix:* Built a responsive navigation shell with a sticky top header bar + slide-over drawer on viewports `< 1024px` (`lg:hidden`) and persistent sidebar on desktop (`hidden lg:flex`).
- **Light-mode contrast & invisible chart elements (`index.css`, `index.html`, all pages):**
  - *Bug:* Hardcoded dark-mode Tailwind colors (`text-indigo-300`, `text-amber-300`, `text-emerald-300`, `text-rose-300`) were pale/unreadable in light mode; Recharts `Actual` line (`#e4e4e7`) and `ErrorBar` (`#e4e4e7`) were nearly invisible on white; page reload in light mode flashed dark before React hydrated.
  - *Fix:* Added CSS variables `--chart-actual`, `--chart-errorbar`, `--card-shadow`, an inline anti-flash theme script in `web/index.html`, and `dark:` utility pairs across all components and pages.
- **Missing loading, error, retry, and empty states across pages:**
  - `OverviewPage.tsx`: Surfaced rerun errors even when prior data is visible, cleared stale errors before rerun, added Retry button and table empty message.
  - `CurvesPage.tsx`: Added `error` state with Retry button and empty state.
  - `PlannerPage.tsx`: Added initial `loading` state, Retry on init failure, error handling + busy indicator on delete, form-control sync when clicking **Load** on a saved scenario, proportional budget/guardrail scaling when changing `periodWeeks`, dynamic slider range, **Reset** guardrails button, and saved-scenarios empty state.
  - `DiagnosticsPage.tsx`: Added `loading`/`error` + Retry, `exporting` busy state + error catch on Evidence export, empty state for Evidence files, and a **Model Run History** switcher wired to `/api/diagnostics?run_id=...`.
  - `LiftTestsPage.tsx`: Added `error` state + Retry, `catch` blocks on create/toggle/delete, `busyId` lock to prevent duplicate concurrent recalibrations, client-side date/amount validation, and empty state.
  - `DataPage.tsx`: Added `loading`/`error` + Retry and empty state.
  - `SettingsPage.tsx`: Added `loading`/`error` + Retry and `catch` block surfacing backend validation errors.
- **`DataTable.tsx` pagination & CSV export bugs:**
  - *Bug:* Deleting rows on later pages could leave `page` out of range (blank table); action columns (`Action` / `""`) were included in CSV exports as raw internal IDs.
  - *Fix:* Clamped `safePage = Math.min(page, totalPages - 1)`, added `exportable?: boolean` (set `false` on Action columns), disabled Export CSV when empty, and added distinct empty vs. zero-filter-match states with a **Clear filter** action.

### 3. Startup Script, Standalone Branding, Docker & Documentation
- **`start.sh`:** Added reliable port-in-use preflight check before starting native `uvicorn` or Docker Compose (fails with exit code 1 and a clear message when port `8108` is occupied), honored shell-level `PORT` overrides, and updated branding to **Open MMM Planner**.
- **Standalone rename & cleanup:** Replaced all old `Free MMM Planner` / `free-mmm-planner` / `free-tools/free-mmm-planner` / `utopis/ai-commerce-community` repo path references across `README.md`, `BLUEPRINT.md`, `pyproject.toml`, `uv.lock`, `start.sh`, `docker-compose.yml`, `.env.example`, `.dockerignore`, `app/`, `pipelines/`, `scripts/run_robyn.R`, `web/`, and `tests/`. Removed stale `AGY_PROMPT.md` entry from `.dockerignore`.
- **`README.md`:** Rewritten in the `open-ad-spy` style with Option 1 (1-Prompt Setup), Option 2 (1-Command Terminal Setup on port `8108`), Option 3 (Docker Compose), configuration table, honest limitations, AI Commerce Community CTA, and accurate upstream open-source attribution.

---

## Observed Test & Verification Results

### Automated Pytest Suite
Command: `uv run pytest -q`
```text
......ss...............                                                  [100%]
21 passed, 2 skipped, 1 warning in 8.33s
```
*(The 2 skipped tests are `@pytest.mark.slow` MCMC integration tests for optional `pymc` / `meridian` extras, skipped by default unless `RUN_SLOW=1`.)*

### Frontend TypeScript Check & Production Build
Command: `cd web && npm install && npm run build` (`tsc -b && vite build`)
```text
✓ 2005 modules transformed.
dist/index.html                   1.04 kB │ gzip:   0.54 kB
dist/assets/index-UP9Cr1T2.css   20.67 kB │ gzip:   4.71 kB
dist/assets/index-DBxhdLOt.js   676.83 kB │ gzip: 186.32 kB
✓ built in 2.50s
```

### Live Server (`./start.sh` on Port 8108) & `curl` Verification
- Fresh `.env` creation from `.env.example` and server startup on `http://0.0.0.0:8108`: **PASS**
- Duplicate `./start.sh` while port `8108` is occupied: **PASS** (exited with code `1` and message `❌ Port 8108 is already in use.`)
- Exercised 48 live `curl` checks across all API routes (GET/POST/PATCH/DELETE, JSON + CSV exports, bad CSV uploads returning `400`, invalid plan constraints/budgets returning `422`, invalid lift-test dates/channels returning `422`/`400`, bad settings/newline injection returning `400`, missing IDs/run IDs returning `404`, all 7 SPA routes returning `200`, unknown `/api/nonexistent` returning `404`): **48/48 PASS**
- Post-QA cleanup: Stopped live server and verified port `8108` is free.
