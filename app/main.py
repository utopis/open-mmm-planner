"""FastAPI backend + SPA static server for Open MMM Planner."""

from __future__ import annotations

import csv
import io
import logging
import math
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any, Literal

import httpx
import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from app.config import (
    CHANNEL_MAP,
    CHANNELS,
    EVIDENCE_DIR,
    PROJECT_ROOT,
    get_brand_name,
    get_default_margin,
    get_integrations_status,
    get_masked_settings,
    get_port,
    has_live_connector_keys,
    save_env_settings,
)
from app.db import Database
from app.evidence_export import export_evidence_pages
from app.models.builtin_mmm import fit_builtin_mmm, hill_saturation
from app.models.run_meridian import run_meridian_mmm
from app.models.run_pymc import AdapterNotInstalledError, AdapterRuntimeError, run_pymc_mmm
from app.optimizer import optimize_budget
from app.seed import DEMO_SEED, seed_demo_database
from pipelines.dlt_warehouse import check_pipeline_readiness, run_dlt_sync

logger = logging.getLogger(__name__)
WEB_DIST = PROJECT_ROOT / "web" / "dist"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB CSV limit


def get_db() -> Database:
    return Database()


def _ensure_bootstrapped(db: Database) -> None:
    """Auto-seed deterministic demo data on first start if database is empty."""
    if db.count_weeks() == 0:
        seed_demo_database(db)
    elif db.get_latest_model_run() is None:
        weekly = db.get_weekly_data()
        lifts = db.list_lift_tests(active_only=True)
        run_rec, ch_res = fit_builtin_mmm(weekly, lift_tests=lifts, seed=DEMO_SEED)
        db.save_model_run(run_rec, ch_res)
        full_run = db.get_latest_model_run(run_rec["id"])
        if full_run:
            export_evidence_pages(full_run, db.list_budget_plans(), db.get_ground_truth())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db = get_db()
    _ensure_bootstrapped(db)
    yield


app = FastAPI(
    title="Open MMM Planner",
    description="Self-hosted Marketing Mix Model & Budget Planner for DTC brands.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ─────────────────────────────────────────────────────────────
def _rows_to_csv_response(
    rows: list[dict[str, Any]],
    filename: str,
    default_fieldnames: list[str] | None = None,
) -> StreamingResponse:
    buf = io.StringIO()
    fieldnames = list(rows[0].keys()) if rows else (default_fieldnames or [])
    if fieldnames:
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _require_finite(val: float | None, field_name: str) -> float | None:
    if val is not None and not math.isfinite(val):
        raise ValueError(f"{field_name} must be a finite number.")
    return val


def _parse_iso_date(raw: str, field_name: str) -> str:
    cleaned = raw.strip()
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid YYYY-MM-DD date (got '{raw}').") from exc
    return parsed.isoformat()


def _parse_finite_float(val: Any, col: str, row_num: int, *, min_val: float | None = None, default: float | None = None) -> float:
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        if default is not None:
            return default
        raise ValueError(f"Row {row_num}: missing value for '{col}'.")
    try:
        parsed = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Row {row_num}: invalid number '{val}' in column '{col}'.") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"Row {row_num}: non-finite number in column '{col}'.")
    if min_val is not None and parsed < min_val:
        raise ValueError(f"Row {row_num}: '{col}' must be >= {min_val} (got {parsed}).")
    return parsed


def _parse_int_field(val: Any, col: str, row_num: int, *, min_val: int = 0, default: int = 0) -> int:
    if val is None or pd.isna(val) or str(val).strip() == "":
        return default
    try:
        fval = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Row {row_num}: invalid integer '{val}' in column '{col}'.") from exc
    if not math.isfinite(fval):
        raise ValueError(f"Row {row_num}: non-finite integer in column '{col}'.")
    ival = int(round(fval))
    if ival < min_val:
        raise ValueError(f"Row {row_num}: '{col}' must be >= {min_val} (got {ival}).")
    return ival


def _require_latest_run(db: Database, run_id: str | None = None) -> dict[str, Any]:
    run = db.get_latest_model_run(run_id)
    if not run:
        _ensure_bootstrapped(db)
        run = db.get_latest_model_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="No model run available.")
    return run


# ── Pydantic Request Schemas ────────────────────────────────────────────
class ModelRunRequest(BaseModel):
    engine: Literal["builtin", "pymc", "meridian"] = "builtin"
    target_metric: Literal["revenue", "new_customer_revenue"] = "revenue"
    holdout_weeks: int = Field(default=16, ge=4, le=52)


class ChannelConstraint(BaseModel):
    min: float | None = Field(default=None, ge=0.0, le=1_000_000_000.0)
    max: float | None = Field(default=None, ge=0.0, le=1_000_000_000.0)

    @field_validator("min", "max")
    @classmethod
    def check_finite(cls, v: float | None) -> float | None:
        return _require_finite(v, "constraint bound")

    @model_validator(mode="after")
    def check_order(self) -> "ChannelConstraint":
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError(f"Constraint min ({self.min}) cannot exceed max ({self.max}).")
        return self


class BudgetPlanRequest(BaseModel):
    total_budget: float = Field(..., gt=0.0, le=1_000_000_000.0)
    period_weeks: int = Field(default=4, ge=1, le=52)
    objective: Literal["revenue", "profit"] = "revenue"
    contribution_margin: float | None = Field(default=None, ge=0.10, le=0.95)
    constraints: dict[str, ChannelConstraint] | None = None
    save: bool = False
    name: str | None = Field(default=None, max_length=160)

    @field_validator("total_budget", "contribution_margin")
    @classmethod
    def check_finite_fields(cls, v: float | None) -> float | None:
        return _require_finite(v, "numeric field")

    @field_validator("constraints")
    @classmethod
    def check_constraint_channels(
        cls, v: dict[str, ChannelConstraint] | None
    ) -> dict[str, ChannelConstraint] | None:
        if v is None:
            return None
        unknown = [k for k in v if k not in CHANNEL_MAP]
        if unknown:
            raise ValueError(
                f"Unknown channel(s) in constraints: {', '.join(unknown)}. "
                f"Valid: {', '.join(CHANNEL_MAP.keys())}"
            )
        return v

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        return stripped or None


class LiftTestCreate(BaseModel):
    channel: str
    test_name: str = Field(..., min_length=2, max_length=140)
    test_type: Literal["geo_holdout", "conversion_lift", "switchback"] = "geo_holdout"
    start_date: str
    end_date: str
    spend_delta: float = Field(..., gt=0.0, le=1_000_000_000.0)
    incremental_revenue: float = Field(..., ge=0.0, le=10_000_000_000.0)
    measured_roi: float | None = Field(default=None, ge=0.0, le=1000.0)
    roi_std_error: float = Field(default=0.30, gt=0.01, le=5.0)
    confidence_level: float = Field(default=0.90, ge=0.50, le=0.99)
    active: bool = True
    notes: str = Field(default="", max_length=1000)
    recalibrate: bool = True

    @field_validator("test_name")
    @classmethod
    def clean_test_name(cls, v: str) -> str:
        stripped = v.strip()
        if len(stripped) < 2:
            raise ValueError("test_name must be at least 2 non-whitespace characters.")
        return stripped

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_dates(cls, v: str, info) -> str:
        return _parse_iso_date(v, info.field_name)

    @field_validator("spend_delta", "incremental_revenue", "measured_roi", "roi_std_error", "confidence_level")
    @classmethod
    def check_finite_lift(cls, v: float | None) -> float | None:
        return _require_finite(v, "numeric field")

    @model_validator(mode="after")
    def check_date_order(self) -> "LiftTestCreate":
        if date.fromisoformat(self.end_date) < date.fromisoformat(self.start_date):
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class LiftTestToggle(BaseModel):
    active: bool
    recalibrate: bool = True


class SettingsUpdate(BaseModel):
    values: dict[str, str]


# ── Health & Status ─────────────────────────────────────────────────────
@app.get("/api/health")
def health() -> dict[str, Any]:
    db = get_db()
    _ensure_bootstrapped(db)
    is_demo = db.is_demo_dataset()
    live_keys = has_live_connector_keys()
    mode = "live" if (live_keys or not is_demo) else "demo"
    latest = db.get_latest_model_run()
    return {
        "status": "ok",
        "mode": mode,
        "is_demo_data": is_demo,
        "brand_name": get_brand_name(),
        "version": "0.1.0",
        "port": get_port(),
        "weeks_loaded": db.count_weeks(),
        "active_run_id": latest["id"] if latest else None,
        "default_contribution_margin": get_default_margin(),
        "integrations": get_integrations_status(),
    }


@app.get("/api/channels")
def list_channels() -> dict[str, Any]:
    return {
        "channels": [
            {
                "key": c.key,
                "spend_col": c.spend_col,
                "label": c.label,
                "short_label": c.short_label,
                "category": c.category,
                "color": c.color,
            }
            for c in CHANNELS
        ]
    }


# ── Weekly Dataset Endpoints ────────────────────────────────────────────
@app.get("/api/dataset")
def get_dataset(format: Literal["json", "csv"] = Query(default="json")):
    db = get_db()
    _ensure_bootstrapped(db)
    rows = db.get_weekly_data()
    if format == "csv":
        return _rows_to_csv_response(rows, "open_mmm_weekly_dataset.csv")

    spend_cols = [c.spend_col for c in CHANNELS]
    total_rev = sum(r["revenue"] for r in rows)
    total_spend = sum(sum(r[sc] for sc in spend_cols) for r in rows)
    return {
        "is_demo_data": db.is_demo_dataset(),
        "weeks_count": len(rows),
        "date_range": {
            "start": rows[0]["week_start"] if rows else None,
            "end": rows[-1]["week_start"] if rows else None,
        },
        "summary": {
            "total_revenue": round(total_rev, 2),
            "avg_weekly_revenue": round(total_rev / max(len(rows), 1), 2),
            "annualized_revenue": round((total_rev / max(len(rows), 1)) * 52.0, 2),
            "total_spend": round(total_spend, 2),
            "blended_roas": round(total_rev / max(total_spend, 1.0), 3),
        },
        "rows": rows,
    }


@app.get("/api/dataset/template")
def download_dataset_template() -> PlainTextResponse:
    cols = [
        "week_start",
        "revenue",
        "new_customer_revenue",
        "orders",
        "spend_meta_prospecting",
        "spend_meta_retargeting",
        "spend_tiktok",
        "spend_google_brand",
        "spend_google_nonbrand_pmax",
        "spend_youtube",
        "spend_email_sms",
        "email_sms_sends",
        "promo_flag",
        "promo_name",
        "holiday_bfcm",
        "holiday_valentines",
        "holiday_mothers_day",
        "holiday_gifting",
        "price_index",
    ]
    sample_rows = [
        [
            "2025-01-06", "342500", "195200", "4080",
            "38500", "9800", "14200", "7100", "18400", "11200", "4800", "560000",
            "0", "", "0", "0", "0", "0", "1.0000",
        ],
        [
            "2025-01-13", "358900", "201000", "4260",
            "41200", "10500", "16800", "7400", "19200", "12400", "5100", "590000",
            "0", "", "0", "0", "0", "0", "1.0000",
        ],
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols)
    writer.writerows(sample_rows)
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="mmm_weekly_template.csv"'},
    )


@app.post("/api/dataset/upload")
async def upload_dataset_csv(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"CSV file exceeds maximum size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid CSV file: {exc}") from exc

    required = ["week_start", "revenue", *[c.spend_col for c in CHANNELS]]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"CSV missing required columns: {', '.join(missing)}",
        )
    if len(df) < 24:
        raise HTTPException(
            status_code=400,
            detail=f"Upload has only {len(df)} weeks. Need at least 24 weeks (104+ recommended).",
        )

    rows: list[dict[str, Any]] = []
    seen_weeks: set[str] = set()
    try:
        for idx, r in df.iterrows():
            row_num = int(idx) + 2  # 1-based CSV line including header
            raw_date = r["week_start"]
            if pd.isna(raw_date) or not str(raw_date).strip():
                raise ValueError(f"Row {row_num}: missing 'week_start' date.")
            parsed_ts = pd.to_datetime(str(raw_date).strip(), errors="coerce")
            if pd.isna(parsed_ts):
                raise ValueError(
                    f"Row {row_num}: invalid 'week_start' date '{raw_date}'. Use YYYY-MM-DD format."
                )
            wk_str = parsed_ts.date().isoformat()
            if wk_str in seen_weeks:
                raise ValueError(f"Row {row_num}: duplicate week_start '{wk_str}' in CSV.")
            seen_weeks.add(wk_str)

            rev = _parse_finite_float(r["revenue"], "revenue", row_num, min_val=0.01)
            nc_rev = (
                _parse_finite_float(
                    r["new_customer_revenue"], "new_customer_revenue", row_num, min_val=0.0, default=round(rev * 0.58, 2)
                )
                if "new_customer_revenue" in df.columns
                else round(rev * 0.58, 2)
            )
            orders = (
                _parse_int_field(r["orders"], "orders", row_num, min_val=0, default=max(int(rev / 85.0), 1))
                if "orders" in df.columns
                else max(int(rev / 85.0), 1)
            )
            price_idx = (
                _parse_finite_float(r["price_index"], "price_index", row_num, min_val=0.01, default=1.0)
                if "price_index" in df.columns
                else 1.0
            )

            spend_vals = {
                c.spend_col: _parse_finite_float(r[c.spend_col], c.spend_col, row_num, min_val=0.0, default=0.0)
                for c in CHANNELS
            }

            rows.append(
                {
                    "week_start": wk_str,
                    "revenue": round(rev, 2),
                    "new_customer_revenue": round(nc_rev, 2),
                    "orders": orders,
                    **spend_vals,
                    "email_sms_sends": _parse_int_field(r["email_sms_sends"], "email_sms_sends", row_num, min_val=0, default=0)
                    if "email_sms_sends" in df.columns
                    else 0,
                    "promo_flag": 1 if ("promo_flag" in df.columns and _parse_int_field(r["promo_flag"], "promo_flag", row_num, min_val=0, default=0) > 0) else 0,
                    "promo_name": str(r["promo_name"]).strip()[:120]
                    if "promo_name" in df.columns and pd.notna(r["promo_name"])
                    else "",
                    "holiday_bfcm": 1 if ("holiday_bfcm" in df.columns and _parse_int_field(r["holiday_bfcm"], "holiday_bfcm", row_num, min_val=0, default=0) > 0) else 0,
                    "holiday_valentines": 1 if ("holiday_valentines" in df.columns and _parse_int_field(r["holiday_valentines"], "holiday_valentines", row_num, min_val=0, default=0) > 0) else 0,
                    "holiday_mothers_day": 1 if ("holiday_mothers_day" in df.columns and _parse_int_field(r["holiday_mothers_day"], "holiday_mothers_day", row_num, min_val=0, default=0) > 0) else 0,
                    "holiday_gifting": 1 if ("holiday_gifting" in df.columns and _parse_int_field(r["holiday_gifting"], "holiday_gifting", row_num, min_val=0, default=0) > 0) else 0,
                    "price_index": round(price_idx, 4),
                }
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    rows.sort(key=lambda item: item["week_start"])

    db = get_db()
    lifts = db.list_lift_tests(active_only=True)
    # Fit MMM before replacing stored dataset so a failed fit never wipes existing data
    try:
        run_rec, ch_res = fit_builtin_mmm(rows, lift_tests=lifts, seed=DEMO_SEED)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Model fit failed on uploaded CSV: {exc}") from exc

    count = db.replace_weekly_data(rows, is_demo=False)
    db.save_model_run(run_rec, ch_res)
    full_run = _require_latest_run(db, run_rec["id"])
    export_evidence_pages(full_run, db.list_budget_plans(), [])

    return {
        "status": "ok",
        "weeks_imported": count,
        "run_id": run_rec["id"],
        "r2_train": run_rec["r2_train"],
        "r2_holdout": run_rec["r2_holdout"],
    }


@app.post("/api/dataset/reset-demo")
def reset_demo_data() -> dict[str, Any]:
    db = get_db()
    summary = seed_demo_database(db)
    return {"status": "ok", **summary}


@app.post("/api/dataset/sync")
def sync_live_pipeline(lookback_weeks: int = Query(default=130, ge=24, le=260)) -> dict[str, Any]:
    db = get_db()
    try:
        result = run_dlt_sync(db, lookback_weeks=lookback_weeks)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Upstream API returned HTTP {exc.response.status_code} during live sync. Check API credentials in Settings.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Network error contacting live connector: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Live sync failed: {exc}",
        ) from exc

    if result.get("status") == "ok" and db.count_weeks() >= 24:
        weekly = db.get_weekly_data()
        lifts = db.list_lift_tests(active_only=True)
        run_rec, ch_res = fit_builtin_mmm(weekly, lift_tests=lifts, seed=DEMO_SEED)
        db.save_model_run(run_rec, ch_res)
        full_run = _require_latest_run(db, run_rec["id"])
        export_evidence_pages(full_run, db.list_budget_plans(), [])
        result["run_id"] = run_rec["id"]

    return result


@app.get("/api/pipeline/status")
def pipeline_status() -> dict[str, Any]:
    return check_pipeline_readiness()


# ── Model Results & Execution ───────────────────────────────────────────
@app.get("/api/model/results")
def get_model_results(
    run_id: str | None = Query(default=None),
    format: Literal["json", "csv"] = Query(default="json"),
):
    db = get_db()
    run = _require_latest_run(db, run_id)
    if format == "csv":
        export_rows = [
            {
                "channel": c["channel"],
                "label": c["label"],
                "total_spend": c["total_spend"],
                "avg_weekly_spend": c["avg_weekly_spend"],
                "current_weekly_spend": c["current_weekly_spend"],
                "contribution_revenue": c["contribution_revenue"],
                "contribution_pct": round(c["contribution_pct"] * 100.0, 2),
                "roi_mean": c["roi_mean"],
                "roi_ci_low": c["roi_ci_low"],
                "roi_ci_high": c["roi_ci_high"],
                "mroi_current": c["mroi_current"],
                "adstock_decay": c["adstock_decay"],
                "hill_alpha": c["hill_alpha"],
                "hill_gamma": c["hill_gamma"],
                "saturation_point": c["saturation_point"],
                "saturation_pct": round(c["saturation_pct"] * 100.0, 1),
                "lift_calibrated": c["lift_calibrated"],
            }
            for c in run["channels"]
        ]
        return _rows_to_csv_response(export_rows, f"mmm_channel_results_{run['id']}.csv")

    return {
        "is_demo_data": db.is_demo_dataset(),
        "run": run,
        "history": db.list_model_runs(limit=15),
    }


@app.post("/api/model/run")
def run_model(req: ModelRunRequest) -> dict[str, Any]:
    db = get_db()
    _ensure_bootstrapped(db)
    weekly = db.get_weekly_data()
    lifts = db.list_lift_tests(active_only=True)

    try:
        if req.engine == "builtin":
            run_rec, ch_res = fit_builtin_mmm(
                weekly_rows=weekly,
                lift_tests=lifts,
                target_metric=req.target_metric,
                holdout_weeks=req.holdout_weeks,
                seed=DEMO_SEED,
            )
        elif req.engine == "pymc":
            run_rec, ch_res = run_pymc_mmm(
                weekly_rows=weekly,
                lift_tests=lifts,
                target_metric=req.target_metric,
                holdout_weeks=req.holdout_weeks,
            )
        elif req.engine == "meridian":
            run_rec, ch_res = run_meridian_mmm(
                weekly_rows=weekly,
                lift_tests=lifts,
                target_metric=req.target_metric,
                holdout_weeks=req.holdout_weeks,
            )
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported engine: {req.engine}")
    except HTTPException:
        raise
    except AdapterNotInstalledError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AdapterRuntimeError as exc:
        logger.warning("Optional engine '%s' runtime error: %s", req.engine, exc)
        raise HTTPException(
            status_code=422,
            detail=(
                f"Optional engine '{req.engine}' failed at runtime: {exc}. "
                "Use the built-in MMM engine ('builtin') or adjust sampling env vars."
            ),
        ) from exc
    except Exception as exc:
        if req.engine in ("pymc", "meridian"):
            logger.exception("Unexpected runtime failure in optional engine '%s'", req.engine)
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Optional engine '{req.engine}' encountered a runtime error "
                    f"({type(exc).__name__}: {exc}). "
                    "Use the built-in MMM engine ('builtin') or check sampler settings."
                ),
            ) from exc
        raise

    db.save_model_run(run_rec, ch_res)
    full_run = _require_latest_run(db, run_rec["id"])
    export_evidence_pages(full_run, db.list_budget_plans(), db.get_ground_truth())
    return {"status": "ok", "run": full_run}


# ── Response Curves ─────────────────────────────────────────────────────
@app.get("/api/curves")
def get_response_curves(
    run_id: str | None = Query(default=None),
    format: Literal["json", "csv"] = Query(default="json"),
):
    db = get_db()
    run = _require_latest_run(db, run_id)
    curves = []
    flat_rows = []
    for ch in run["channels"]:
        spec = CHANNEL_MAP.get(ch["channel"])
        curves.append(
            {
                "channel": ch["channel"],
                "label": ch["label"],
                "category": spec.category if spec else "Paid",
                "color": spec.color if spec else "#6366f1",
                "current_weekly_spend": ch["current_weekly_spend"],
                "current_expected_revenue": round(
                    float(
                        ch["beta"]
                        * hill_saturation(
                            ch["current_weekly_spend"], ch["hill_alpha"], ch["hill_gamma"]
                        )
                    ),
                    2,
                ),
                "roi_mean": ch["roi_mean"],
                "mroi_current": ch["mroi_current"],
                "mroi_ci_low": ch["mroi_ci_low"],
                "mroi_ci_high": ch["mroi_ci_high"],
                "adstock_decay": ch["adstock_decay"],
                "hill_alpha": ch["hill_alpha"],
                "hill_gamma": ch["hill_gamma"],
                "saturation_point": ch["saturation_point"],
                "saturation_pct": ch["saturation_pct"],
                "headroom_dollars": round(max(ch["saturation_point"] - ch["current_weekly_spend"], 0.0), 2),
                "lift_calibrated": ch["lift_calibrated"],
                "points": ch["response_curve"],
            }
        )
        for pt in ch["response_curve"]:
            flat_rows.append(
                {
                    "channel": ch["channel"],
                    "label": ch["label"],
                    "weekly_spend": pt["spend"],
                    "expected_revenue": pt["revenue"],
                    "revenue_low": pt["revenue_low"],
                    "revenue_high": pt["revenue_high"],
                    "marginal_roi": pt["mroi"],
                }
            )

    if format == "csv":
        return _rows_to_csv_response(flat_rows, f"mmm_response_curves_{run['id']}.csv")

    return {
        "run_id": run["id"],
        "engine": run["engine"],
        "curves": curves,
    }


# ── Budget Optimizer & Saved Plans ──────────────────────────────────────
@app.post("/api/plan")
def run_budget_plan(req: BudgetPlanRequest) -> dict[str, Any]:
    db = get_db()
    run = _require_latest_run(db)
    margin = req.contribution_margin if req.contribution_margin is not None else get_default_margin()
    raw_constraints = (
        {
            k: {"min": v.min, "max": v.max}
            for k, v in req.constraints.items()
        }
        if req.constraints
        else None
    )
    plan = optimize_budget(
        model_run=run,
        total_budget=req.total_budget,
        period_weeks=req.period_weeks,
        objective=req.objective,
        contribution_margin=margin,
        constraints=raw_constraints,
        name=req.name,
    )
    if req.save:
        db.save_budget_plan(plan)
        export_evidence_pages(run, db.list_budget_plans(), db.get_ground_truth())
    return {"status": "ok", "saved": req.save, "plan": plan}


@app.get("/api/plans")
def list_plans(format: Literal["json", "csv"] = Query(default="json")):
    db = get_db()
    _ensure_bootstrapped(db)
    plans = db.list_budget_plans()
    if format == "csv":
        flat = [
            {
                "id": p["id"],
                "name": p["name"],
                "created_at": p["created_at"],
                "period_weeks": p["period_weeks"],
                "total_budget": p["total_budget"],
                "objective": p["objective"],
                "contribution_margin": p["contribution_margin"],
                "expected_revenue_p10": p["expected_revenue_p10"],
                "expected_revenue_p50": p["expected_revenue_p50"],
                "expected_revenue_p90": p["expected_revenue_p90"],
                "expected_lift_revenue": p["expected_lift_revenue"],
                "expected_lift_pct": p["expected_lift_pct"],
                "expected_profit_p50": p["expected_profit_p50"],
            }
            for p in plans
        ]
        return _rows_to_csv_response(
            flat,
            "mmm_saved_budget_plans.csv",
            default_fieldnames=[
                "id",
                "name",
                "created_at",
                "period_weeks",
                "total_budget",
                "objective",
                "contribution_margin",
                "expected_revenue_p10",
                "expected_revenue_p50",
                "expected_revenue_p90",
                "expected_lift_revenue",
                "expected_lift_pct",
                "expected_profit_p50",
            ],
        )
    return {"plans": plans}


@app.delete("/api/plans/{plan_id}")
def delete_plan(plan_id: str) -> dict[str, Any]:
    db = get_db()
    ok = db.delete_budget_plan(plan_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Plan not found.")
    latest = db.get_latest_model_run()
    if latest:
        export_evidence_pages(latest, db.list_budget_plans(), db.get_ground_truth())
    return {"status": "ok", "deleted": plan_id}


# ── Lift Tests (Incrementality Priors) ──────────────────────────────────
@app.get("/api/lift-tests")
def get_lift_tests(format: Literal["json", "csv"] = Query(default="json")):
    db = get_db()
    _ensure_bootstrapped(db)
    tests = db.list_lift_tests()
    if format == "csv":
        return _rows_to_csv_response(
            tests,
            "mmm_lift_tests.csv",
            default_fieldnames=[
                "id",
                "created_at",
                "channel",
                "test_name",
                "test_type",
                "start_date",
                "end_date",
                "spend_delta",
                "incremental_revenue",
                "measured_roi",
                "roi_std_error",
                "confidence_level",
                "active",
                "notes",
            ],
        )
    return {"lift_tests": tests}


@app.post("/api/lift-tests")
def create_lift_test(req: LiftTestCreate) -> dict[str, Any]:
    if req.channel not in CHANNEL_MAP:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown channel '{req.channel}'. Valid: {', '.join(CHANNEL_MAP.keys())}",
        )
    db = get_db()
    _ensure_bootstrapped(db)
    roi = req.measured_roi if req.measured_roi is not None else round(req.incremental_revenue / req.spend_delta, 4)
    item = {
        "id": f"lift_{uuid.uuid4().hex[:8]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "channel": req.channel,
        "test_name": req.test_name,
        "test_type": req.test_type,
        "start_date": req.start_date,
        "end_date": req.end_date,
        "spend_delta": round(req.spend_delta, 2),
        "incremental_revenue": round(req.incremental_revenue, 2),
        "measured_roi": round(roi, 4),
        "roi_std_error": round(req.roi_std_error, 4),
        "confidence_level": req.confidence_level,
        "active": req.active,
        "notes": req.notes,
    }
    db.create_lift_test(item)

    recalibrated_run_id = None
    if req.recalibrate:
        weekly = db.get_weekly_data()
        lifts = db.list_lift_tests(active_only=True)
        run_rec, ch_res = fit_builtin_mmm(weekly, lift_tests=lifts, seed=DEMO_SEED)
        db.save_model_run(run_rec, ch_res)
        recalibrated_run_id = run_rec["id"]
        full_run = _require_latest_run(db, recalibrated_run_id)
        export_evidence_pages(full_run, db.list_budget_plans(), db.get_ground_truth())

    return {
        "status": "ok",
        "lift_test": item,
        "recalibrated_run_id": recalibrated_run_id,
    }


@app.patch("/api/lift-tests/{test_id}")
def toggle_lift_test(test_id: str, req: LiftTestToggle) -> dict[str, Any]:
    db = get_db()
    ok = db.toggle_lift_test(test_id, req.active)
    if not ok:
        raise HTTPException(status_code=404, detail="Lift test not found.")

    recalibrated_run_id = None
    if req.recalibrate:
        weekly = db.get_weekly_data()
        lifts = db.list_lift_tests(active_only=True)
        run_rec, ch_res = fit_builtin_mmm(weekly, lift_tests=lifts, seed=DEMO_SEED)
        db.save_model_run(run_rec, ch_res)
        recalibrated_run_id = run_rec["id"]
        full_run = _require_latest_run(db, recalibrated_run_id)
        export_evidence_pages(full_run, db.list_budget_plans(), db.get_ground_truth())

    return {"status": "ok", "id": test_id, "active": req.active, "recalibrated_run_id": recalibrated_run_id}


@app.delete("/api/lift-tests/{test_id}")
def delete_lift_test(test_id: str, recalibrate: bool = Query(default=True)) -> dict[str, Any]:
    db = get_db()
    ok = db.delete_lift_test(test_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Lift test not found.")
    recalibrated_run_id = None
    if recalibrate:
        weekly = db.get_weekly_data()
        lifts = db.list_lift_tests(active_only=True)
        run_rec, ch_res = fit_builtin_mmm(weekly, lift_tests=lifts, seed=DEMO_SEED)
        db.save_model_run(run_rec, ch_res)
        recalibrated_run_id = run_rec["id"]
        full_run = _require_latest_run(db, recalibrated_run_id)
        export_evidence_pages(full_run, db.list_budget_plans(), db.get_ground_truth())
    return {"status": "ok", "deleted": test_id, "recalibrated_run_id": recalibrated_run_id}


# ── Diagnostics & Ground-Truth Audit ────────────────────────────────────
@app.get("/api/diagnostics")
def get_diagnostics(
    run_id: str | None = Query(default=None),
    format: Literal["json", "csv"] = Query(default="json"),
):
    db = get_db()
    run = _require_latest_run(db, run_id)
    gt_rows = db.get_ground_truth()
    gt_map = {g["channel"]: g for g in gt_rows}

    ground_truth_compare = []
    for ch in run["channels"]:
        gt = gt_map.get(ch["channel"])
        if gt:
            roi_err_pct = ((ch["roi_mean"] - gt["true_roi"]) / max(gt["true_roi"], 1e-4)) * 100.0
            in_ci = ch["roi_ci_low"] <= gt["true_roi"] <= ch["roi_ci_high"]
            ground_truth_compare.append(
                {
                    "channel": ch["channel"],
                    "label": ch["label"],
                    "true_roi": gt["true_roi"],
                    "fitted_roi": ch["roi_mean"],
                    "roi_ci_low": ch["roi_ci_low"],
                    "roi_ci_high": ch["roi_ci_high"],
                    "roi_error_pct": round(roi_err_pct, 1),
                    "true_in_90_ci": in_ci,
                    "true_adstock": gt["true_adstock"],
                    "fitted_adstock": ch["adstock_decay"],
                    "true_mroi": gt["true_mroi"],
                    "fitted_mroi": ch["mroi_current"],
                    "true_contribution": gt["true_total_contribution"],
                    "fitted_contribution": ch["contribution_revenue"],
                }
            )

    if format == "csv":
        export_rows = ground_truth_compare if ground_truth_compare else [
            {
                "week_start": w["week_start"],
                "actual": w["actual"],
                "predicted": w["predicted"],
                "residual": w["residual"],
                "is_holdout": w["is_holdout"],
            }
            for w in run["weekly_decomposition"]
        ]
        return _rows_to_csv_response(export_rows, f"mmm_diagnostics_{run['id']}.csv")

    checks = [
        {
            "metric": "Train R²",
            "value": run["r2_train"],
            "threshold": ">= 0.85",
            "status": "pass" if run["r2_train"] >= 0.85 else ("warn" if run["r2_train"] >= 0.72 else "fail"),
            "note": "Explained variance on training weeks.",
        },
        {
            "metric": "Holdout R²",
            "value": run["r2_holdout"],
            "threshold": ">= 0.75",
            "status": "pass" if run["r2_holdout"] >= 0.75 else ("warn" if run["r2_holdout"] >= 0.60 else "fail"),
            "note": f"Out-of-sample fit on final {run['weeks_holdout']} held-out weeks.",
        },
        {
            "metric": "MAPE (%)",
            "value": run["mape"],
            "threshold": "< 10%",
            "status": "pass" if run["mape"] < 10.0 else ("warn" if run["mape"] < 15.0 else "fail"),
            "note": "Mean absolute percentage prediction error.",
        },
        {
            "metric": "NRMSE",
            "value": run["nrmse"],
            "threshold": "< 0.12",
            "status": "pass" if run["nrmse"] < 0.12 else ("warn" if run["nrmse"] < 0.18 else "fail"),
            "note": "Normalized root mean square error.",
        },
        {
            "metric": "Decomp RSSD",
            "value": run["rssd"],
            "threshold": "< 0.25",
            "status": "pass" if run["rssd"] < 0.25 else ("warn" if run["rssd"] < 0.35 else "fail"),
            "note": "Distance between channel spend share and modeled contribution share.",
        },
        {
            "metric": "Durbin-Watson",
            "value": run["durbin_watson"],
            "threshold": "1.5 - 2.5",
            "status": "pass" if 1.45 <= run["durbin_watson"] <= 2.55 else "warn",
            "note": "Checks residual autocorrelation (~2.0 = white noise residuals).",
        },
    ]

    return {
        "is_demo_data": db.is_demo_dataset(),
        "run_id": run["id"],
        "engine": run["engine"],
        "created_at": run["created_at"],
        "weeks_total": run["weeks_total"],
        "weeks_train": run["weeks_train"],
        "weeks_holdout": run["weeks_holdout"],
        "metrics": {
            "r2_train": run["r2_train"],
            "r2_holdout": run["r2_holdout"],
            "r2_full": run["config"].get("r2_full", run["r2_train"]),
            "mape": run["mape"],
            "holdout_mape": run["config"].get("holdout_mape", run["mape"]),
            "nrmse": run["nrmse"],
            "holdout_nrmse": run["config"].get("holdout_nrmse", run["nrmse"]),
            "rssd": run["rssd"],
            "durbin_watson": run["durbin_watson"],
            "lift_tests_used": run["lift_tests_used"],
        },
        "checks": checks,
        "series": [
            {
                "week_start": w["week_start"],
                "actual": w["actual"],
                "predicted": w["predicted"],
                "predicted_holdout_model": w["predicted_holdout_model"],
                "residual": w["residual"],
                "is_holdout": w["is_holdout"],
            }
            for w in run["weekly_decomposition"]
        ],
        "ground_truth_compare": ground_truth_compare,
        "control_coefs": run["config"].get("control_coefs", {}),
        "history": db.list_model_runs(limit=12),
    }


# ── Evidence Static Markdown Export ─────────────────────────────────────
@app.post("/api/evidence/export")
def trigger_evidence_export() -> dict[str, Any]:
    db = get_db()
    run = _require_latest_run(db)
    files = export_evidence_pages(run, db.list_budget_plans(), db.get_ground_truth())
    return {"status": "ok", "run_id": run["id"], "files": files}


@app.get("/api/evidence/files")
def list_evidence_files() -> dict[str, Any]:
    files = []
    if EVIDENCE_DIR.exists():
        for p in sorted(EVIDENCE_DIR.rglob("*.md")):
            try:
                rel = str(p.relative_to(PROJECT_ROOT))
            except ValueError:
                rel = str(p)
            files.append(
                {
                    "path": rel,
                    "name": p.name,
                    "content": p.read_text(encoding="utf-8"),
                }
            )
    return {"files": files}


# ── Settings & Integrations ─────────────────────────────────────────────
@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return {
        "settings": get_masked_settings(),
        "integrations": get_integrations_status(),
        "pipeline_readiness": check_pipeline_readiness(),
    }


@app.post("/api/settings")
def update_settings(req: SettingsUpdate) -> dict[str, Any]:
    try:
        res = save_env_settings(req.values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "status": "ok",
        **res,
        "settings": get_masked_settings(),
        "integrations": get_integrations_status(),
    }


# ── Frontend Static SPA Serving ─────────────────────────────────────────
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(WEB_DIST / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")
    index_file = WEB_DIST / "index.html"
    if full_path:
        candidate = (WEB_DIST / full_path).resolve()
        if candidate.is_relative_to(WEB_DIST.resolve()) and candidate.is_file():
            return FileResponse(candidate)
    if index_file.is_file():
        return FileResponse(index_file)
    return PlainTextResponse(
        "Frontend not built yet. Run `cd web && npm install && npm run build` or `./start.sh`.",
        status_code=503,
    )
