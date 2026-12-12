"""API endpoint tests for Open MMM Planner."""

from __future__ import annotations

import io
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app.main as app_main
from app.config import CHANNELS
from app.db import Database
from app.models.run_meridian import _resolve_meridian_sampler_config
from app.models.run_pymc import (
    AdapterRuntimeError,
    _resolve_pymc_sampler_config,
    run_pymc_mmm,
)
from app.seed import DEMO_SEED, generate_demo_dataset, seed_demo_database


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db_path = tmp_path / "test_mmm.db"
    test_evidence_dir = tmp_path / "evidence" / "pages"
    db = Database(db_path=test_db_path)

    monkeypatch.setattr(app_main, "get_db", lambda: db)
    monkeypatch.setattr(app_main, "EVIDENCE_DIR", test_evidence_dir)
    monkeypatch.setattr("app.evidence_export.EVIDENCE_DIR", test_evidence_dir)
    # Ensure no external keys are picked up during test runs
    for env_key in [
        "SHOPIFY_STORE_DOMAIN",
        "SHOPIFY_ACCESS_TOKEN",
        "META_ACCESS_TOKEN",
        "META_AD_ACCOUNT_ID",
        "GOOGLE_ADS_DEVELOPER_TOKEN",
        "TIKTOK_ACCESS_TOKEN",
    ]:
        monkeypatch.delenv(env_key, raising=False)

    seed_demo_database(db)
    with TestClient(app_main.app) as c:
        yield c


def test_health_returns_demo_mode_and_integrations(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["mode"] == "demo"
    assert body["is_demo_data"] is True
    assert body["weeks_loaded"] == 134
    assert isinstance(body["integrations"], list)
    assert len(body["integrations"]) >= 8


def test_dataset_json_csv_and_template(client: TestClient):
    res = client.get("/api/dataset")
    assert res.status_code == 200
    body = res.json()
    assert body["weeks_count"] == 134
    assert len(body["rows"]) == 134

    csv_res = client.get("/api/dataset?format=csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    lines = csv_res.text.strip().splitlines()
    assert len(lines) == 135  # header + 134 rows

    tpl = client.get("/api/dataset/template")
    assert tpl.status_code == 200
    assert "spend_meta_prospecting" in tpl.text


def test_model_results_curves_and_diagnostics(client: TestClient):
    res = client.get("/api/model/results")
    assert res.status_code == 200
    run = res.json()["run"]
    assert run["engine"] == "builtin"
    assert len(run["channels"]) == 7
    assert run["r2_holdout"] > 0.80

    csv_res = client.get("/api/model/results?format=csv")
    assert csv_res.status_code == 200
    assert "roi_mean" in csv_res.text

    curves = client.get("/api/curves")
    assert curves.status_code == 200
    assert len(curves.json()["curves"]) == 7
    assert len(curves.json()["curves"][0]["points"]) == 25

    diag = client.get("/api/diagnostics")
    assert diag.status_code == 200
    d_body = diag.json()
    assert len(d_body["ground_truth_compare"]) == 7
    assert len(d_body["checks"]) == 6


def test_model_run_builtin_and_optional_extra_fallback(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    res = client.post(
        "/api/model/run",
        json={"engine": "builtin", "target_metric": "new_customer_revenue", "holdout_weeks": 12},
    )
    assert res.status_code == 200
    assert res.json()["run"]["target_metric"] == "new_customer_revenue"

    # Simulate missing optional packages so this fallback test passes both
    # with and without optional extras installed in the environment.
    for mod_name in (
        "pymc_marketing",
        "pymc_marketing.mmm",
        "pymc_marketing.mmm.multidimensional",
        "meridian",
        "meridian.analysis",
        "meridian.analysis.analyzer",
        "meridian.data",
        "meridian.data.input_data",
        "meridian.model",
        "meridian.model.model",
        "meridian.model.spec",
    ):
        monkeypatch.setitem(sys.modules, mod_name, None)

    for optional_engine in ("pymc", "meridian"):
        opt_res = client.post("/api/model/run", json={"engine": optional_engine})
        assert opt_res.status_code == 400
        assert "uv pip install" in opt_res.json()["detail"]


def test_optional_engine_runtime_error_returns_clear_error_never_500(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    def _fail_pymc(*args, **kwargs):
        raise AdapterRuntimeError("Simulated PyMC sampling failure")

    def _fail_meridian(*args, **kwargs):
        raise RuntimeError("Simulated Meridian runtime crash")

    monkeypatch.setattr(app_main, "run_pymc_mmm", _fail_pymc)
    monkeypatch.setattr(app_main, "run_meridian_mmm", _fail_meridian)

    pymc_res = client.post("/api/model/run", json={"engine": "pymc"})
    assert pymc_res.status_code == 422
    assert "pymc" in pymc_res.json()["detail"].lower()
    assert "Simulated PyMC sampling failure" in pymc_res.json()["detail"]
    assert "builtin" in pymc_res.json()["detail"]

    mer_res = client.post("/api/model/run", json={"engine": "meridian"})
    assert mer_res.status_code == 422
    assert "meridian" in mer_res.json()["detail"].lower()
    assert "Simulated Meridian runtime crash" in mer_res.json()["detail"]
    assert "builtin" in mer_res.json()["detail"]


def test_optional_adapter_env_config_and_pymc_build_order(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PYMC_DRAWS", "120")
    monkeypatch.setenv("PYMC_TUNE", "110")
    monkeypatch.setenv("PYMC_CHAINS", "2")
    monkeypatch.setenv("PYMC_TARGET_ACCEPT", "0.9")
    monkeypatch.setenv("PYMC_COMPILE_MODE", "NUMBA")
    pymc_cfg = _resolve_pymc_sampler_config(draws=None, tune=None, chains=None)
    assert pymc_cfg == {
        "draws": 120,
        "tune": 110,
        "chains": 2,
        "target_accept": 0.9,
        "compile_mode": "NUMBA",
    }

    monkeypatch.setenv("MERIDIAN_CHAINS", "2")
    monkeypatch.setenv("MERIDIAN_ADAPT", "180")
    monkeypatch.setenv("MERIDIAN_BURNIN", "90")
    monkeypatch.setenv("MERIDIAN_KEEP", "160")
    monkeypatch.setenv("MERIDIAN_PRIOR_DRAWS", "80")
    mer_cfg = _resolve_meridian_sampler_config(
        n_chains=None,
        n_adapt=None,
        n_burnin=None,
        n_keep=None,
        n_prior_draws=None,
    )
    assert mer_cfg == {
        "n_chains": 2,
        "n_adapt": 180,
        "n_burnin": 90,
        "n_keep": 160,
        "n_prior_draws": 80,
    }

    # Verify run_pymc_mmm strictly calls build_model BEFORE add_lift_test_measurements and fit
    call_order: list[str] = []
    weekly_rows, _ = generate_demo_dataset(n_weeks=40, seed=DEMO_SEED)
    n_weeks = len(weekly_rows)
    n_ch = len(CHANNELS)

    class _FakeMMM:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self._built = False
            self.idata = None

        def build_model(self, X, y):
            call_order.append("build_model")
            self._built = True

        def add_lift_test_measurements(self, df_lift):
            if not self._built:
                raise RuntimeError("The model has not been built yet. Please, build the model first.")
            call_order.append("add_lift_test_measurements")
            assert len(df_lift) == 1

        def fit(self, **kwargs):
            call_order.append("fit")
            assert kwargs["draws"] == 120
            assert kwargs["tune"] == 110
            assert kwargs["chains"] == 2
            self.idata = SimpleNamespace(
                posterior={
                    "adstock_alpha": np.full((2, 10, n_ch), 0.30),
                    "saturation_lam": np.full((2, 10, n_ch), 2.0),
                    "saturation_beta": np.full((2, 10, n_ch), 0.12),
                    "channel_contribution": np.full((2, 10, n_weeks, n_ch), 0.05),
                },
                constant_data={
                    "target_scale": SimpleNamespace(values=500000.0),
                    "channel_scale": np.full((n_ch,), 40000.0),
                },
            )
            return self.idata

        def sample_posterior_predictive(self, X, **kwargs):
            call_order.append("sample_posterior_predictive")
            return np.full((2, 10, n_weeks), 0.70)

        def compute_mean_contributions_over_time(self):
            call_order.append("compute_mean_contributions_over_time")
            data = {c.spend_col: np.full(n_weeks, 25000.0) for c in CHANNELS}
            data["intercept"] = np.full(n_weeks, 175000.0)
            data["yearly_seasonality"] = np.zeros(n_weeks)
            return pd.DataFrame(data)

    monkeypatch.setattr(
        "app.models.run_pymc._import_pymc_mmm",
        lambda: (_FakeMMM, lambda **kw: kw, lambda **kw: kw, True),
    )

    run_rec, ch_res = run_pymc_mmm(
        weekly_rows=weekly_rows,
        lift_tests=[
            {
                "channel": "meta_prospecting",
                "spend_delta": 20000.0,
                "measured_roi": 2.8,
                "roi_std_error": 0.25,
                "active": True,
            }
        ],
    )
    assert call_order == [
        "build_model",
        "add_lift_test_measurements",
        "fit",
        "sample_posterior_predictive",
        "compute_mean_contributions_over_time",
    ]
    assert run_rec["engine"] == "pymc"
    assert run_rec["lift_tests_used"] == 1
    assert len(ch_res) == n_ch
    assert all(math.isfinite(c["roi_mean"]) for c in ch_res)


@pytest.mark.slow
def test_pymc_engine_end_to_end_sampling(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    pytest.importorskip("pymc_marketing")
    monkeypatch.setenv("PYMC_DRAWS", "200")
    monkeypatch.setenv("PYMC_TUNE", "200")
    monkeypatch.setenv("PYMC_CHAINS", "1")

    res = client.post(
        "/api/model/run",
        json={"engine": "pymc", "target_metric": "revenue", "holdout_weeks": 16},
    )
    assert res.status_code == 200, res.text
    run = res.json()["run"]
    assert run["engine"] == "pymc"
    assert run["status"] == "completed"
    assert run["lift_tests_used"] >= 1
    assert len(run["channels"]) == 7
    assert math.isfinite(run["r2_train"])
    assert math.isfinite(run["mape"])
    for ch in run["channels"]:
        assert ch["roi_ci_low"] <= ch["roi_mean"] <= ch["roi_ci_high"]
        assert len(ch["response_curve"]) == 25

    assert client.get(f"/api/curves?run_id={run['id']}").status_code == 200
    assert client.get(f"/api/diagnostics?run_id={run['id']}").status_code == 200
    plan_res = client.post(
        "/api/plan",
        json={"total_budget": 500000, "period_weeks": 4, "objective": "revenue", "save": False},
    )
    assert plan_res.status_code == 200


@pytest.mark.slow
def test_meridian_engine_end_to_end_sampling(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    pytest.importorskip("meridian")
    monkeypatch.setenv("MERIDIAN_CHAINS", "1")
    monkeypatch.setenv("MERIDIAN_ADAPT", "150")
    monkeypatch.setenv("MERIDIAN_BURNIN", "100")
    monkeypatch.setenv("MERIDIAN_KEEP", "150")
    monkeypatch.setenv("MERIDIAN_PRIOR_DRAWS", "100")

    res = client.post(
        "/api/model/run",
        json={"engine": "meridian", "target_metric": "revenue", "holdout_weeks": 16},
    )
    assert res.status_code == 200, res.text
    run = res.json()["run"]
    assert run["engine"] == "meridian"
    assert run["status"] == "completed"
    assert len(run["channels"]) == 7
    assert math.isfinite(run["r2_train"])
    assert math.isfinite(run["mape"])
    for ch in run["channels"]:
        assert ch["roi_ci_low"] <= ch["roi_mean"] <= ch["roi_ci_high"]
        assert len(ch["response_curve"]) == 25

    assert client.get(f"/api/curves?run_id={run['id']}").status_code == 200
    assert client.get(f"/api/diagnostics?run_id={run['id']}").status_code == 200
    plan_res = client.post(
        "/api/plan",
        json={"total_budget": 500000, "period_weeks": 4, "objective": "profit", "save": False},
    )
    assert plan_res.status_code == 200


def test_budget_plan_create_list_csv_and_delete(client: TestClient):
    res = client.post(
        "/api/plan",
        json={
            "total_budget": 560000,
            "period_weeks": 4,
            "objective": "profit",
            "contribution_margin": 0.65,
            "save": True,
            "name": "Test Profit Scenario",
        },
    )
    assert res.status_code == 200
    plan = res.json()["plan"]
    assert plan["name"] == "Test Profit Scenario"
    assert plan["expected_revenue_p10"] <= plan["expected_revenue_p50"] <= plan["expected_revenue_p90"]

    plans_res = client.get("/api/plans")
    assert plans_res.status_code == 200
    ids = [p["id"] for p in plans_res.json()["plans"]]
    assert plan["id"] in ids

    csv_res = client.get("/api/plans?format=csv")
    assert csv_res.status_code == 200
    assert "Test Profit Scenario" in csv_res.text

    del_res = client.delete(f"/api/plans/{plan['id']}")
    assert del_res.status_code == 200


def test_lift_tests_crud_and_recalibration(client: TestClient):
    res = client.post(
        "/api/lift-tests",
        json={
            "channel": "tiktok",
            "test_name": "Q4 TikTok Geo Holdout",
            "test_type": "geo_holdout",
            "start_date": "2026-10-05",
            "end_date": "2026-11-02",
            "spend_delta": 40000,
            "incremental_revenue": 112000,
            "roi_std_error": 0.25,
            "active": True,
            "recalibrate": True,
        },
    )
    assert res.status_code == 200
    lt = res.json()["lift_test"]
    assert lt["measured_roi"] == pytest.approx(2.8, rel=1e-2)
    assert res.json()["recalibrated_run_id"] is not None

    list_csv = client.get("/api/lift-tests?format=csv")
    assert list_csv.status_code == 200
    assert "Q4 TikTok Geo Holdout" in list_csv.text

    toggle = client.patch(f"/api/lift-tests/{lt['id']}", json={"active": False, "recalibrate": False})
    assert toggle.status_code == 200

    delete = client.delete(f"/api/lift-tests/{lt['id']}?recalibrate=false")
    assert delete.status_code == 200


def test_csv_upload_and_reset_demo(client: TestClient):
    csv_text = client.get("/api/dataset?format=csv").text
    upload_res = client.post(
        "/api/dataset/upload",
        files={"file": ("custom.csv", io.BytesIO(csv_text.encode("utf-8")), "text/csv")},
    )
    assert upload_res.status_code == 200
    assert upload_res.json()["weeks_imported"] == 134

    health_after = client.get("/api/health").json()
    assert health_after["is_demo_data"] is False

    reset_res = client.post("/api/dataset/reset-demo")
    assert reset_res.status_code == 200
    assert client.get("/api/health").json()["is_demo_data"] is True


def test_settings_sync_skip_and_evidence_export(client: TestClient):
    sync_res = client.post("/api/dataset/sync")
    assert sync_res.status_code == 200
    assert sync_res.json()["status"] == "skipped"

    ev_res = client.post("/api/evidence/export")
    assert ev_res.status_code == 200
    assert len(ev_res.json()["files"]) == 4

    settings_res = client.get("/api/settings")
    assert settings_res.status_code == 200
    assert len(settings_res.json()["settings"]) >= 10

    spa = client.get("/")
    assert spa.status_code == 200
    assert "Open MMM Planner" in spa.text


def test_bad_csv_uploads_return_400_and_preserve_existing_data(client: TestClient):
    # Empty file
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
    )
    assert res.status_code == 400

    # Missing required columns
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("bad_cols.csv", io.BytesIO(b"week_start,revenue\n2025-01-06,1000\n"), "text/csv")},
    )
    assert res.status_code == 400
    assert "missing required columns" in res.json()["detail"].lower()

    # Duplicate week_start (must return 400, not 500 IntegrityError)
    csv_text = client.get("/api/dataset?format=csv").text
    lines = csv_text.strip().splitlines()
    dup_csv = "\n".join([lines[0], lines[1], lines[1], *lines[2:30]]) + "\n"
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("dup.csv", io.BytesIO(dup_csv.encode("utf-8")), "text/csv")},
    )
    assert res.status_code == 400
    assert "duplicate" in res.json()["detail"].lower()

    # Non-numeric revenue cell
    bad_num_lines = [lines[0]] + lines[1:26]
    parts = bad_num_lines[2].split(",")
    parts[1] = "not_a_number"
    bad_num_lines[2] = ",".join(parts)
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("bad_num.csv", io.BytesIO(("\n".join(bad_num_lines) + "\n").encode("utf-8")), "text/csv")},
    )
    assert res.status_code == 400
    assert "invalid number" in res.json()["detail"].lower()

    # Invalid date format
    bad_date_lines = [lines[0]] + lines[1:26]
    dparts = bad_date_lines[2].split(",")
    dparts[0] = "not-a-date"
    bad_date_lines[2] = ",".join(dparts)
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("bad_date.csv", io.BytesIO(("\n".join(bad_date_lines) + "\n").encode("utf-8")), "text/csv")},
    )
    assert res.status_code == 400
    assert "week_start" in res.json()["detail"].lower()

    # Negative spend
    neg_lines = [lines[0]] + lines[1:26]
    nparts = neg_lines[2].split(",")
    nparts[4] = "-500"
    neg_lines[2] = ",".join(nparts)
    res = client.post(
        "/api/dataset/upload",
        files={"file": ("neg.csv", io.BytesIO(("\n".join(neg_lines) + "\n").encode("utf-8")), "text/csv")},
    )
    assert res.status_code == 400

    # Existing demo dataset must still be intact (134 weeks)
    assert client.get("/api/dataset").json()["weeks_count"] == 134


def test_plan_validation_and_saved_plan_rehydration(client: TestClient):
    # Invalid budget <= 0
    assert client.post("/api/plan", json={"total_budget": -100, "period_weeks": 4}).status_code == 422

    # Invalid constraint min > max
    res = client.post(
        "/api/plan",
        json={
            "total_budget": 400000,
            "period_weeks": 4,
            "constraints": {"meta_prospecting": {"min": 200000, "max": 100000}},
        },
    )
    assert res.status_code == 422

    # Unknown channel in constraints
    res = client.post(
        "/api/plan",
        json={
            "total_budget": 400000,
            "period_weeks": 4,
            "constraints": {"fake_channel": {"min": 1000, "max": 5000}},
        },
    )
    assert res.status_code == 422

    # Save a plan and ensure rehydrated fields exist when listed back
    create_res = client.post(
        "/api/plan",
        json={
            "total_budget": 520000,
            "period_weeks": 4,
            "objective": "profit",
            "contribution_margin": 0.65,
            "save": True,
            "name": "Rehydration Check",
        },
    )
    assert create_res.status_code == 200
    created = create_res.json()["plan"]

    listed = client.get("/api/plans").json()["plans"]
    loaded = next(p for p in listed if p["id"] == created["id"])
    assert loaded["expected_roas"] > 0
    assert loaded["allocated_budget"] > 0
    assert "unallocated_savings" in loaded
    assert "current_profit_p50" in loaded

    # Delete non-existent plan returns 404
    assert client.delete("/api/plans/plan_does_not_exist").status_code == 404


def test_lift_test_validation_and_404s(client: TestClient):
    base_payload = {
        "channel": "tiktok",
        "test_name": "Valid Test Name",
        "test_type": "geo_holdout",
        "start_date": "2026-10-01",
        "end_date": "2026-10-29",
        "spend_delta": 30000,
        "incremental_revenue": 75000,
        "roi_std_error": 0.25,
        "recalibrate": False,
    }

    # end_date earlier than start_date -> 422
    assert client.post("/api/lift-tests", json={**base_payload, "end_date": "2026-09-01"}).status_code == 422
    # Bad date string -> 422
    assert client.post("/api/lift-tests", json={**base_payload, "start_date": "not-a-date"}).status_code == 422
    # Whitespace-only test_name -> 422
    assert client.post("/api/lift-tests", json={**base_payload, "test_name": "   "}).status_code == 422
    # Unknown channel -> 400
    assert client.post("/api/lift-tests", json={**base_payload, "channel": "snapchat"}).status_code == 400
    # Non-existent IDs -> 404
    assert client.patch("/api/lift-tests/missing_id", json={"active": False, "recalibrate": False}).status_code == 404
    assert client.delete("/api/lift-tests/missing_id?recalibrate=false").status_code == 404


def test_settings_validation_and_sanitization(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import app.config as app_config

    temp_env = tmp_path / ".env"
    monkeypatch.setattr(app_config, "ENV_PATH", temp_env)

    # Newline injection rejected -> 400
    assert client.post("/api/settings", json={"values": {"BRAND_NAME": "Evil\nPORT=9999"}}).status_code == 400
    # Out-of-range margin -> 400
    assert client.post("/api/settings", json={"values": {"DEFAULT_CONTRIBUTION_MARGIN": "2.5"}}).status_code == 400
    # Non-numeric margin -> 400
    assert client.post("/api/settings", json={"values": {"DEFAULT_CONTRIBUTION_MARGIN": "abc"}}).status_code == 400
    # Invalid regex -> 400
    assert client.post("/api/settings", json={"values": {"META_RETARGETING_CAMPAIGN_PATTERN": "[unclosed"}}).status_code == 400
    # Invalid DATABASE_URL scheme -> 400
    assert client.post("/api/settings", json={"values": {"DATABASE_URL": "mysql://bad"}}).status_code == 400

    # Valid update succeeds
    ok = client.post(
        "/api/settings",
        json={"values": {"BRAND_NAME": "Test Brand Co", "DEFAULT_CONTRIBUTION_MARGIN": "0.72"}},
    )
    assert ok.status_code == 200
    assert "BRAND_NAME" in ok.json()["updated_keys"]
    assert "Test Brand Co" in temp_env.read_text(encoding="utf-8")


def test_unknown_run_id_and_api_404_and_empty_csv_headers(client: TestClient):
    assert client.get("/api/model/results?run_id=run_missing").status_code == 404
    assert client.get("/api/curves?run_id=run_missing").status_code == 404
    assert client.get("/api/diagnostics?run_id=run_missing").status_code == 404
    assert client.get("/api/does-not-exist").status_code == 404
    assert client.get("/api").status_code == 404

    # Delete all saved plans and verify CSV export still returns header row
    for p in client.get("/api/plans").json()["plans"]:
        assert client.delete(f"/api/plans/{p['id']}").status_code == 200
    empty_plans_csv = client.get("/api/plans?format=csv")
    assert empty_plans_csv.status_code == 200
    assert "expected_revenue_p50" in empty_plans_csv.text


def test_live_sync_network_error_returns_502_not_500(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    import httpx

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(app_main, "run_dlt_sync", _boom)
    res = client.post("/api/dataset/sync")
    assert res.status_code == 502
    assert "network error" in res.json()["detail"].lower()
