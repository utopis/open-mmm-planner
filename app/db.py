"""Thin data-access layer backed by SQLite (./data/mmm.db) with Postgres swap seam."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import DATA_DIR, get_database_url


def _resolve_sqlite_path(db_url: str | None = None) -> Path:
    url = db_url or get_database_url()
    if url.startswith("sqlite:///"):
        raw = url.removeprefix("sqlite:///")
        p = Path(raw)
        if not p.is_absolute():
            p = (Path(__file__).resolve().parent.parent / p).resolve()
        return p
    if url.startswith("postgresql://") or url.startswith("postgres://"):
        # Seamless fallback note: production Postgres deployments install the `postgres` extra
        # and swap the connection factory below to psycopg.connect(url).
        raise RuntimeError(
            "Postgres DATABASE_URL detected. Install the optional `postgres` extra "
            "(`uv pip install -e '.[postgres]'`) or use `sqlite:///./data/mmm.db` for local mode."
        )
    return (DATA_DIR / "mmm.db").resolve()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weekly_data (
    week_start TEXT PRIMARY KEY,
    revenue REAL NOT NULL,
    new_customer_revenue REAL NOT NULL,
    orders INTEGER NOT NULL,
    spend_meta_prospecting REAL NOT NULL,
    spend_meta_retargeting REAL NOT NULL,
    spend_tiktok REAL NOT NULL,
    spend_google_brand REAL NOT NULL,
    spend_google_nonbrand_pmax REAL NOT NULL,
    spend_youtube REAL NOT NULL,
    spend_email_sms REAL NOT NULL,
    email_sms_sends INTEGER NOT NULL DEFAULT 0,
    promo_flag INTEGER NOT NULL DEFAULT 0,
    promo_name TEXT NOT NULL DEFAULT '',
    holiday_bfcm INTEGER NOT NULL DEFAULT 0,
    holiday_valentines INTEGER NOT NULL DEFAULT 0,
    holiday_mothers_day INTEGER NOT NULL DEFAULT 0,
    holiday_gifting INTEGER NOT NULL DEFAULT 0,
    price_index REAL NOT NULL DEFAULT 1.0,
    is_demo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS ground_truth (
    channel TEXT PRIMARY KEY,
    true_adstock REAL NOT NULL,
    true_hill_alpha REAL NOT NULL,
    true_hill_gamma REAL NOT NULL,
    true_beta REAL NOT NULL,
    true_total_contribution REAL NOT NULL,
    true_roi REAL NOT NULL,
    true_mroi REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS model_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    engine TEXT NOT NULL,
    status TEXT NOT NULL,
    target_metric TEXT NOT NULL DEFAULT 'revenue',
    weeks_total INTEGER NOT NULL,
    weeks_train INTEGER NOT NULL,
    weeks_holdout INTEGER NOT NULL,
    r2_train REAL NOT NULL,
    r2_holdout REAL NOT NULL,
    mape REAL NOT NULL,
    nrmse REAL NOT NULL,
    rssd REAL NOT NULL,
    durbin_watson REAL NOT NULL,
    baseline_share REAL NOT NULL,
    paid_share REAL NOT NULL,
    total_revenue REAL NOT NULL,
    total_spend REAL NOT NULL,
    blended_roas REAL NOT NULL,
    incremental_roas REAL NOT NULL,
    lift_tests_used INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL,
    weekly_decomp_json TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS channel_results (
    run_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    label TEXT NOT NULL,
    total_spend REAL NOT NULL,
    avg_weekly_spend REAL NOT NULL,
    current_weekly_spend REAL NOT NULL,
    contribution_revenue REAL NOT NULL,
    contribution_pct REAL NOT NULL,
    roi_mean REAL NOT NULL,
    roi_ci_low REAL NOT NULL,
    roi_ci_high REAL NOT NULL,
    mroi_current REAL NOT NULL,
    mroi_ci_low REAL NOT NULL,
    mroi_ci_high REAL NOT NULL,
    adstock_decay REAL NOT NULL,
    hill_alpha REAL NOT NULL,
    hill_gamma REAL NOT NULL,
    beta REAL NOT NULL,
    saturation_point REAL NOT NULL,
    saturation_pct REAL NOT NULL,
    response_curve_json TEXT NOT NULL,
    lift_calibrated INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, channel)
);

CREATE TABLE IF NOT EXISTS lift_tests (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    channel TEXT NOT NULL,
    test_name TEXT NOT NULL,
    test_type TEXT NOT NULL DEFAULT 'geo_holdout',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    spend_delta REAL NOT NULL,
    incremental_revenue REAL NOT NULL,
    measured_roi REAL NOT NULL,
    roi_std_error REAL NOT NULL,
    confidence_level REAL NOT NULL DEFAULT 0.90,
    active INTEGER NOT NULL DEFAULT 1,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS budget_plans (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    period_weeks INTEGER NOT NULL DEFAULT 4,
    total_budget REAL NOT NULL,
    objective TEXT NOT NULL,
    contribution_margin REAL NOT NULL DEFAULT 0.68,
    expected_revenue_p10 REAL NOT NULL,
    expected_revenue_p50 REAL NOT NULL,
    expected_revenue_p90 REAL NOT NULL,
    current_revenue_p50 REAL NOT NULL,
    expected_lift_revenue REAL NOT NULL,
    expected_lift_pct REAL NOT NULL,
    expected_profit_p50 REAL NOT NULL,
    allocations_json TEXT NOT NULL,
    constraints_json TEXT NOT NULL
);
"""


class Database:
    """Thin repository wrapper for MMM state."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else _resolve_sqlite_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ── Metadata ────────────────────────────────────────────────────────
    def get_meta(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ── Weekly Data ─────────────────────────────────────────────────────
    def count_weeks(self) -> int:
        with self.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM weekly_data").fetchone()
            return int(row["cnt"]) if row else 0

    def is_demo_dataset(self) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total, SUM(is_demo) AS demo_cnt FROM weekly_data"
            ).fetchone()
            if not row or int(row["total"]) == 0:
                return True
            return int(row["demo_cnt"] or 0) == int(row["total"])

    def get_weekly_data(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM weekly_data ORDER BY week_start ASC").fetchall()
            return [dict(r) for r in rows]

    def replace_weekly_data(self, rows: list[dict[str, Any]], is_demo: bool) -> int:
        with self.connect() as conn:
            conn.execute("DELETE FROM weekly_data")
            if not is_demo:
                conn.execute("DELETE FROM ground_truth")
            conn.executemany(
                """
                INSERT INTO weekly_data (
                    week_start, revenue, new_customer_revenue, orders,
                    spend_meta_prospecting, spend_meta_retargeting, spend_tiktok,
                    spend_google_brand, spend_google_nonbrand_pmax, spend_youtube,
                    spend_email_sms, email_sms_sends, promo_flag, promo_name,
                    holiday_bfcm, holiday_valentines, holiday_mothers_day,
                    holiday_gifting, price_index, is_demo
                ) VALUES (
                    :week_start, :revenue, :new_customer_revenue, :orders,
                    :spend_meta_prospecting, :spend_meta_retargeting, :spend_tiktok,
                    :spend_google_brand, :spend_google_nonbrand_pmax, :spend_youtube,
                    :spend_email_sms, :email_sms_sends, :promo_flag, :promo_name,
                    :holiday_bfcm, :holiday_valentines, :holiday_mothers_day,
                    :holiday_gifting, :price_index, :is_demo
                )
                """,
                [{**r, "is_demo": 1 if is_demo else 0} for r in rows],
            )
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES ('dataset_source', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("demo" if is_demo else "uploaded",),
            )
        return len(rows)

    def upsert_weekly_rows(self, rows: list[dict[str, Any]], source: str = "live_sync") -> int:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO weekly_data (
                    week_start, revenue, new_customer_revenue, orders,
                    spend_meta_prospecting, spend_meta_retargeting, spend_tiktok,
                    spend_google_brand, spend_google_nonbrand_pmax, spend_youtube,
                    spend_email_sms, email_sms_sends, promo_flag, promo_name,
                    holiday_bfcm, holiday_valentines, holiday_mothers_day,
                    holiday_gifting, price_index, is_demo
                ) VALUES (
                    :week_start, :revenue, :new_customer_revenue, :orders,
                    :spend_meta_prospecting, :spend_meta_retargeting, :spend_tiktok,
                    :spend_google_brand, :spend_google_nonbrand_pmax, :spend_youtube,
                    :spend_email_sms, :email_sms_sends, :promo_flag, :promo_name,
                    :holiday_bfcm, :holiday_valentines, :holiday_mothers_day,
                    :holiday_gifting, :price_index, 0
                )
                ON CONFLICT(week_start) DO UPDATE SET
                    revenue = excluded.revenue,
                    new_customer_revenue = excluded.new_customer_revenue,
                    orders = excluded.orders,
                    spend_meta_prospecting = excluded.spend_meta_prospecting,
                    spend_meta_retargeting = excluded.spend_meta_retargeting,
                    spend_tiktok = excluded.spend_tiktok,
                    spend_google_brand = excluded.spend_google_brand,
                    spend_google_nonbrand_pmax = excluded.spend_google_nonbrand_pmax,
                    spend_youtube = excluded.spend_youtube,
                    spend_email_sms = excluded.spend_email_sms,
                    email_sms_sends = excluded.email_sms_sends,
                    promo_flag = excluded.promo_flag,
                    promo_name = excluded.promo_name,
                    holiday_bfcm = excluded.holiday_bfcm,
                    holiday_valentines = excluded.holiday_valentines,
                    holiday_mothers_day = excluded.holiday_mothers_day,
                    holiday_gifting = excluded.holiday_gifting,
                    price_index = excluded.price_index,
                    is_demo = 0
                """,
                rows,
            )
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES ('dataset_source', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (source,),
            )
        return len(rows)

    # ── Ground Truth (Demo Calibration Audit) ───────────────────────────
    def save_ground_truth(self, rows: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM ground_truth")
            conn.executemany(
                """
                INSERT INTO ground_truth (
                    channel, true_adstock, true_hill_alpha, true_hill_gamma,
                    true_beta, true_total_contribution, true_roi, true_mroi
                ) VALUES (
                    :channel, :true_adstock, :true_hill_alpha, :true_hill_gamma,
                    :true_beta, :true_total_contribution, :true_roi, :true_mroi
                )
                """,
                rows,
            )

    def get_ground_truth(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM ground_truth ORDER BY channel ASC").fetchall()
            return [dict(r) for r in rows]

    # ── Model Runs & Channel Results ────────────────────────────────────
    def save_model_run(self, run: dict[str, Any], channels: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO model_runs (
                    id, created_at, engine, status, target_metric,
                    weeks_total, weeks_train, weeks_holdout,
                    r2_train, r2_holdout, mape, nrmse, rssd, durbin_watson,
                    baseline_share, paid_share, total_revenue, total_spend,
                    blended_roas, incremental_roas, lift_tests_used,
                    config_json, weekly_decomp_json, notes
                ) VALUES (
                    :id, :created_at, :engine, :status, :target_metric,
                    :weeks_total, :weeks_train, :weeks_holdout,
                    :r2_train, :r2_holdout, :mape, :nrmse, :rssd, :durbin_watson,
                    :baseline_share, :paid_share, :total_revenue, :total_spend,
                    :blended_roas, :incremental_roas, :lift_tests_used,
                    :config_json, :weekly_decomp_json, :notes
                )
                """,
                {
                    **run,
                    "config_json": json.dumps(run["config"]),
                    "weekly_decomp_json": json.dumps(run["weekly_decomposition"]),
                },
            )
            conn.executemany(
                """
                INSERT INTO channel_results (
                    run_id, channel, label, total_spend, avg_weekly_spend,
                    current_weekly_spend, contribution_revenue, contribution_pct,
                    roi_mean, roi_ci_low, roi_ci_high, mroi_current,
                    mroi_ci_low, mroi_ci_high, adstock_decay, hill_alpha,
                    hill_gamma, beta, saturation_point, saturation_pct,
                    response_curve_json, lift_calibrated
                ) VALUES (
                    :run_id, :channel, :label, :total_spend, :avg_weekly_spend,
                    :current_weekly_spend, :contribution_revenue, :contribution_pct,
                    :roi_mean, :roi_ci_low, :roi_ci_high, :mroi_current,
                    :mroi_ci_low, :mroi_ci_high, :adstock_decay, :hill_alpha,
                    :hill_gamma, :beta, :saturation_point, :saturation_pct,
                    :response_curve_json, :lift_calibrated
                )
                """,
                [
                    {
                        **ch,
                        "run_id": run["id"],
                        "response_curve_json": json.dumps(ch["response_curve"]),
                        "lift_calibrated": 1 if ch.get("lift_calibrated") else 0,
                    }
                    for ch in channels
                ],
            )
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES ('active_run_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (run["id"],),
            )

    def get_latest_model_run(self, run_id: str | None = None) -> dict[str, Any] | None:
        with self.connect() as conn:
            if run_id:
                row = conn.execute("SELECT * FROM model_runs WHERE id = ?", (run_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM model_runs ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
            if not row:
                return None
            run = dict(row)
            run["config"] = json.loads(run.pop("config_json"))
            run["weekly_decomposition"] = json.loads(run.pop("weekly_decomp_json"))

            ch_rows = conn.execute(
                "SELECT * FROM channel_results WHERE run_id = ? ORDER BY contribution_revenue DESC",
                (run["id"],),
            ).fetchall()
            channels = []
            for cr in ch_rows:
                item = dict(cr)
                item["response_curve"] = json.loads(item.pop("response_curve_json"))
                item["lift_calibrated"] = bool(item["lift_calibrated"])
                channels.append(item)
            run["channels"] = channels
            return run

    def list_model_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, engine, status, target_metric, weeks_total,
                       r2_train, r2_holdout, mape, nrmse, rssd, incremental_roas,
                       blended_roas, lift_tests_used, notes
                FROM model_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Lift Tests ──────────────────────────────────────────────────────
    def list_lift_tests(self, active_only: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            sql = "SELECT * FROM lift_tests"
            if active_only:
                sql += " WHERE active = 1"
            sql += " ORDER BY created_at DESC"
            rows = conn.execute(sql).fetchall()
            return [{**dict(r), "active": bool(r["active"])} for r in rows]

    def create_lift_test(self, item: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lift_tests (
                    id, created_at, channel, test_name, test_type,
                    start_date, end_date, spend_delta, incremental_revenue,
                    measured_roi, roi_std_error, confidence_level, active, notes
                ) VALUES (
                    :id, :created_at, :channel, :test_name, :test_type,
                    :start_date, :end_date, :spend_delta, :incremental_revenue,
                    :measured_roi, :roi_std_error, :confidence_level, :active, :notes
                )
                """,
                {**item, "active": 1 if item.get("active", True) else 0},
            )
        return item

    def toggle_lift_test(self, test_id: str, active: bool) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE lift_tests SET active = ? WHERE id = ?",
                (1 if active else 0, test_id),
            )
            return cur.rowcount > 0

    def delete_lift_test(self, test_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM lift_tests WHERE id = ?", (test_id,))
            return cur.rowcount > 0

    def clear_lift_tests(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM lift_tests")

    # ── Budget Plans ────────────────────────────────────────────────────
    def save_budget_plan(self, plan: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO budget_plans (
                    id, name, created_at, run_id, period_weeks, total_budget,
                    objective, contribution_margin, expected_revenue_p10,
                    expected_revenue_p50, expected_revenue_p90, current_revenue_p50,
                    expected_lift_revenue, expected_lift_pct, expected_profit_p50,
                    allocations_json, constraints_json
                ) VALUES (
                    :id, :name, :created_at, :run_id, :period_weeks, :total_budget,
                    :objective, :contribution_margin, :expected_revenue_p10,
                    :expected_revenue_p50, :expected_revenue_p90, :current_revenue_p50,
                    :expected_lift_revenue, :expected_lift_pct, :expected_profit_p50,
                    :allocations_json, :constraints_json
                )
                """,
                {
                    **plan,
                    "allocations_json": json.dumps(plan["allocations"]),
                    "constraints_json": json.dumps(plan["constraints"]),
                },
            )
        return plan

    def list_budget_plans(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM budget_plans ORDER BY created_at DESC"
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                allocations = json.loads(item.pop("allocations_json"))
                constraints = json.loads(item.pop("constraints_json"))
                allocated = round(sum(float(a.get("recommended_spend", 0.0)) for a in allocations), 2)
                total_budget = float(item["total_budget"])
                rev_p50 = float(item["expected_revenue_p50"])
                cur_rev_p50 = float(item["current_revenue_p50"])
                margin = float(item["contribution_margin"])
                item["allocations"] = allocations
                item["constraints"] = constraints
                item["allocated_budget"] = allocated
                item["unallocated_savings"] = round(max(total_budget - allocated, 0.0), 2)
                item["expected_roas"] = round(rev_p50 / max(allocated, 1.0), 4)
                item["current_profit_p50"] = round(margin * cur_rev_p50 - total_budget, 2)
                out.append(item)
            return out

    def delete_budget_plan(self, plan_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM budget_plans WHERE id = ?", (plan_id,))
            return cur.rowcount > 0

    def clear_all_for_reset(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM budget_plans")
            conn.execute("DELETE FROM channel_results")
            conn.execute("DELETE FROM model_runs")
            conn.execute("DELETE FROM lift_tests")
            conn.execute("DELETE FROM ground_truth")
            conn.execute("DELETE FROM weekly_data")
