"""Unit tests for MMM core math, ground truth recovery, and budget optimization."""

from __future__ import annotations

import numpy as np

from app.models.builtin_mmm import (
    fit_builtin_mmm,
    geometric_adstock,
    hill_mroi,
    hill_saturation,
    hill_saturation_point,
)
from app.optimizer import optimize_budget
from app.seed import DEMO_SEED, generate_demo_dataset


def test_geometric_adstock_steady_state_identity():
    const_spend = np.full(40, 25000.0)
    ad = geometric_adstock(const_spend, decay=0.45)
    assert np.allclose(ad, 25000.0, rtol=1e-6)


def test_hill_saturation_and_analytical_mroi_derivative():
    alpha, gamma, beta = 1.6, 30000.0, 180000.0
    spend = 22000.0
    eps = 1e-2
    num_deriv = (
        beta * hill_saturation(spend + eps, alpha, gamma)
        - beta * hill_saturation(spend - eps, alpha, gamma)
    ) / (2.0 * eps)
    ana_deriv = hill_mroi(spend, beta, alpha, gamma)
    assert abs(num_deriv - ana_deriv) < 1e-4

    sat80 = hill_saturation_point(alpha, gamma, 0.80)
    assert abs(float(hill_saturation(sat80, alpha, gamma)) - 0.80) < 1e-6


def test_builtin_mmm_recovers_demo_ground_truth():
    weekly_rows, gt_rows = generate_demo_dataset(n_weeks=134, seed=DEMO_SEED)
    assert len(weekly_rows) == 134
    assert len(gt_rows) == 7

    run, channels = fit_builtin_mmm(
        weekly_rows=weekly_rows,
        lift_tests=[],
        target_metric="revenue",
        holdout_weeks=16,
        n_bootstrap=30,
        seed=DEMO_SEED,
    )
    assert run["r2_train"] > 0.90
    assert run["r2_holdout"] > 0.85
    assert run["mape"] < 6.0
    assert run["rssd"] < 0.20
    assert len(channels) == 7

    gt_map = {g["channel"]: g for g in gt_rows}
    covered = 0
    for ch in channels:
        gt = gt_map[ch["channel"]]
        assert ch["roi_ci_low"] <= ch["roi_mean"] <= ch["roi_ci_high"]
        if ch["roi_ci_low"] * 0.9 <= gt["true_roi"] <= ch["roi_ci_high"] * 1.1:
            covered += 1
    assert covered >= 5


def test_lift_test_prior_pulls_channel_roi():
    weekly_rows, _ = generate_demo_dataset(n_weeks=134, seed=DEMO_SEED)
    _, base_ch = fit_builtin_mmm(weekly_rows, lift_tests=[], n_bootstrap=20, seed=DEMO_SEED)
    base_yt = next(c for c in base_ch if c["channel"] == "youtube")["roi_mean"]

    high_lift = [
        {
            "channel": "youtube",
            "measured_roi": base_yt + 1.4,
            "roi_std_error": 0.15,
            "active": True,
        }
    ]
    _, cal_ch = fit_builtin_mmm(weekly_rows, lift_tests=high_lift, n_bootstrap=20, seed=DEMO_SEED)
    cal_yt = next(c for c in cal_ch if c["channel"] == "youtube")
    assert cal_yt["lift_calibrated"] is True
    assert cal_yt["roi_mean"] > base_yt + 0.35


def test_budget_optimizer_revenue_and_profit_objectives():
    weekly_rows, _ = generate_demo_dataset(n_weeks=134, seed=DEMO_SEED)
    run, channels = fit_builtin_mmm(weekly_rows, lift_tests=[], n_bootstrap=25, seed=DEMO_SEED)
    run["channels"] = channels

    total_budget = 500_000.0
    rev_plan = optimize_budget(
        model_run=run,
        total_budget=total_budget,
        period_weeks=4,
        objective="revenue",
        contribution_margin=0.68,
    )
    allocated = sum(a["recommended_spend"] for a in rev_plan["allocations"])
    assert abs(allocated - total_budget) < 100.0
    assert rev_plan["expected_revenue_p10"] <= rev_plan["expected_revenue_p50"] <= rev_plan["expected_revenue_p90"]
    assert rev_plan["expected_lift_revenue"] > 1000.0
    assert rev_plan["expected_lift_pct"] > 0.1

    profit_plan = optimize_budget(
        model_run=run,
        total_budget=total_budget,
        period_weeks=4,
        objective="profit",
        contribution_margin=0.68,
    )
    assert profit_plan["allocated_budget"] <= total_budget + 100.0
    assert profit_plan["expected_profit_p50"] >= profit_plan["current_profit_p50"] - 1.0
