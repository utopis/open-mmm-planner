"""Budget optimizer using SciPy SLSQP on fitted Hill response curves."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np
from scipy.optimize import minimize

from app.config import CHANNEL_MAP
from app.models.builtin_mmm import hill_mroi, hill_saturation


def _channel_rev(spend_week: float, ch: dict[str, Any]) -> float:
    return float(
        ch["beta"] * hill_saturation(spend_week, ch["hill_alpha"], ch["hill_gamma"])
    )


def _channel_uncertainty_ratio(ch: dict[str, Any]) -> tuple[float, float]:
    """Derive lower/upper P10/P90 multiplier ratios from fitted ROI credible interval."""
    roi = max(float(ch["roi_mean"]), 1e-4)
    lo_ratio = float(np.clip(ch["roi_ci_low"] / roi, 0.55, 0.96))
    hi_ratio = float(np.clip(ch["roi_ci_high"] / roi, 1.04, 1.45))
    # Convert 90% CI (P5-P95, z=1.645) -> P10-P90 (z=1.282)
    scale = 1.282 / 1.645
    p10_ratio = 1.0 - (1.0 - lo_ratio) * scale
    p90_ratio = 1.0 + (hi_ratio - 1.0) * scale
    return p10_ratio, p90_ratio


def optimize_budget(
    model_run: dict[str, Any],
    total_budget: float,
    period_weeks: int = 4,
    objective: str = "revenue",
    contribution_margin: float = 0.68,
    constraints: dict[str, dict[str, float]] | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Optimize channel budget split over `period_weeks` using fitted Hill curves.

    Parameters
    ----------
    model_run:
        Full model run dictionary containing `channels`.
    total_budget:
        Total spend budget for the planning period (in dollars).
    period_weeks:
        Number of weeks in the planning period (default 4 = 1 month).
    objective:
        'revenue' (allocate full budget to maximize incremental revenue) or
        'profit' (maximize contribution profit = margin * revenue - spend, up to total_budget).
    contribution_margin:
        DTC contribution margin (gross margin minus variable pick/pack/shipping/payment fees).
    constraints:
        Optional per-channel `{min, max}` in total period dollars.
    """
    channels = model_run["channels"]
    if not channels:
        raise ValueError("Model run has no channel results.")

    weeks = max(int(period_weeks), 1)
    budget = float(total_budget)
    if not math.isfinite(budget) or budget <= 0.0:
        raise ValueError("total_budget must be a positive finite number.")
    weekly_budget = budget / weeks
    margin = float(np.clip(contribution_margin, 0.10, 0.95))
    obj_mode = "profit" if objective == "profit" else "revenue"

    n_ch = len(channels)
    cur_weekly = np.array([max(float(c["current_weekly_spend"]), 100.0) for c in channels], dtype=np.float64)
    cur_total_weekly = float(np.sum(cur_weekly))
    # Proportional baseline at the exact requested budget for fair reallocation lift
    prop_weekly = cur_weekly * (weekly_budget / max(cur_total_weekly, 1.0))

    # Build feasible weekly bounds [lb, ub]
    lb = np.empty(n_ch, dtype=np.float64)
    ub = np.empty(n_ch, dtype=np.float64)
    user_constraints = constraints or {}
    for i, ch in enumerate(channels):
        spec = CHANNEL_MAP.get(ch["channel"])
        default_lo = cur_weekly[i] * (spec.default_min_ratio if spec else 0.4)
        default_hi = cur_weekly[i] * (spec.default_max_ratio if spec else 2.2)

        uc = user_constraints.get(ch["channel"], {})
        lo_val = float(uc["min"]) / weeks if uc.get("min") is not None else default_lo
        hi_val = float(uc["max"]) / weeks if uc.get("max") is not None else default_hi

        lo_val = max(0.0, lo_val)
        hi_val = max(lo_val + 10.0, hi_val)
        lb[i] = lo_val
        ub[i] = hi_val

    # Ensure total budget is feasible inside [sum(lb), sum(ub)]
    sum_lb = float(np.sum(lb))
    sum_ub = float(np.sum(ub))
    if sum_lb > weekly_budget:
        scale_down = (weekly_budget * 0.95) / sum_lb
        lb = lb * scale_down
    if sum_ub < weekly_budget:
        scale_up = (weekly_budget * 1.05) / max(sum_ub, 1.0)
        ub = np.maximum(ub * scale_up, lb + 50.0)

    # Initial feasible point
    x0 = np.clip(prop_weekly, lb, ub)
    if float(np.sum(x0)) > 0:
        # Project softly toward weekly_budget
        for _ in range(10):
            diff = weekly_budget - float(np.sum(x0))
            if abs(diff) < 1e-2:
                break
            free = (x0 < ub - 1e-6) if diff > 0 else (x0 > lb + 1e-6)
            if not np.any(free):
                break
            x0[free] = np.clip(x0[free] + diff / float(np.sum(free)), lb[free], ub[free])

    betas = np.array([float(c["beta"]) for c in channels], dtype=np.float64)
    alphas = np.array([float(c["hill_alpha"]) for c in channels], dtype=np.float64)
    gammas = np.array([float(c["hill_gamma"]) for c in channels], dtype=np.float64)

    # Optimize in normalized budget-share coordinates u = w / weekly_budget so
    # variables, constraints, and gradients are all O(1) for crisp SLSQP convergence.
    u0 = x0 / weekly_budget
    u_bounds = list(zip(lb / weekly_budget, ub / weekly_budget))
    scale_f = max(weekly_budget, 1.0)

    def neg_objective(u: np.ndarray) -> float:
        w = u * weekly_budget
        revs = np.array(
            [betas[i] * hill_saturation(float(w[i]), alphas[i], gammas[i]) for i in range(n_ch)]
        )
        if obj_mode == "profit":
            val = float(np.sum(margin * revs - w))
        else:
            val = float(np.sum(revs))
        return -val / scale_f

    def neg_grad(u: np.ndarray) -> np.ndarray:
        w = u * weekly_budget
        grad = np.empty(n_ch, dtype=np.float64)
        for i in range(n_ch):
            m = hill_mroi(max(float(w[i]), 1.0), betas[i], alphas[i], gammas[i])
            if obj_mode == "profit":
                grad[i] = -(margin * m - 1.0) * (weekly_budget / scale_f)
            else:
                grad[i] = -m * (weekly_budget / scale_f)
        return grad

    if obj_mode == "revenue":
        slsqp_constraints = [
            {
                "type": "eq",
                "fun": lambda u: float(np.sum(u)) - 1.0,
                "jac": lambda u: np.ones(n_ch, dtype=np.float64),
            }
        ]
    else:
        # Profit mode: spend up to total_budget (never forces money-losing spend above min bounds)
        slsqp_constraints = [
            {
                "type": "ineq",
                "fun": lambda u: 1.0 - float(np.sum(u)),
                "jac": lambda u: -np.ones(n_ch, dtype=np.float64),
            }
        ]

    res = minimize(
        neg_objective,
        u0,
        jac=neg_grad,
        method="SLSQP",
        bounds=u_bounds,
        constraints=slsqp_constraints,
        options={"maxiter": 300, "ftol": 1e-10},
    )
    w_opt = np.clip(res.x * weekly_budget, lb, ub)

    # Evaluate optimized vs current proportional split
    allocations: list[dict[str, Any]] = []
    opt_rev_p50_tot = 0.0
    opt_var_low = 0.0
    opt_var_high = 0.0
    cur_prop_rev_p50_tot = 0.0
    cur_actual_rev_p50_tot = 0.0
    opt_spend_tot = 0.0

    for i, ch in enumerate(channels):
        w_rec = float(w_opt[i])
        w_cur = float(cur_weekly[i])
        w_prop = float(prop_weekly[i])

        rev_rec_wk = _channel_rev(w_rec, ch)
        rev_prop_wk = _channel_rev(w_prop, ch)
        rev_cur_wk = _channel_rev(w_cur, ch)

        p10_r, p90_r = _channel_uncertainty_ratio(ch)
        rev_rec_period = rev_rec_wk * weeks
        rev_rec_p10 = rev_rec_period * p10_r
        rev_rec_p90 = rev_rec_period * p90_r

        # Combine independent channel uncertainties in quadrature (with 0.35 common macro correlation)
        half_lo = rev_rec_period - rev_rec_p10
        half_hi = rev_rec_p90 - rev_rec_period
        opt_var_low += half_lo**2
        opt_var_high += half_hi**2

        opt_rev_p50_tot += rev_rec_period
        cur_prop_rev_p50_tot += rev_prop_wk * weeks
        cur_actual_rev_p50_tot += rev_cur_wk * weeks

        rec_period = w_rec * weeks
        cur_period = w_cur * weeks
        prop_period = w_prop * weeks
        opt_spend_tot += rec_period

        mroi_rec = hill_mroi(max(w_rec, 1.0), betas[i], alphas[i], gammas[i])
        sat_rec = float(hill_saturation(w_rec, alphas[i], gammas[i]))
        profit_rec = margin * rev_rec_period - rec_period

        allocations.append(
            {
                "channel": ch["channel"],
                "label": ch["label"],
                "current_spend": round(cur_period, 2),
                "proportional_spend": round(prop_period, 2),
                "recommended_spend": round(rec_period, 2),
                "delta_vs_current": round(rec_period - cur_period, 2),
                "delta_vs_proportional": round(rec_period - prop_period, 2),
                "delta_pct": round(((rec_period - prop_period) / max(prop_period, 1.0)) * 100.0, 2),
                "min_spend": round(float(lb[i]) * weeks, 2),
                "max_spend": round(float(ub[i]) * weeks, 2),
                "expected_revenue": round(rev_rec_period, 2),
                "expected_revenue_p10": round(rev_rec_p10, 2),
                "expected_revenue_p90": round(rev_rec_p90, 2),
                "expected_roi": round(rev_rec_period / max(rec_period, 1.0), 4),
                "expected_mroi": round(mroi_rec, 4),
                "expected_profit": round(profit_rec, 2),
                "saturation_pct": round(sat_rec, 4),
            }
        )

    # Portfolio-level P10/P90 uncertainty
    port_lo = math.sqrt(opt_var_low) * 1.15
    port_hi = math.sqrt(opt_var_high) * 1.15
    exp_rev_p10 = max(opt_rev_p50_tot - port_lo, 0.0)
    exp_rev_p90 = opt_rev_p50_tot + port_hi

    lift_rev = opt_rev_p50_tot - cur_prop_rev_p50_tot
    lift_pct = (lift_rev / max(cur_prop_rev_p50_tot, 1.0)) * 100.0
    exp_profit_p50 = margin * opt_rev_p50_tot - opt_spend_tot
    cur_profit_p50 = margin * cur_prop_rev_p50_tot - budget

    return {
        "id": f"plan_{uuid.uuid4().hex[:8]}",
        "name": name or f"{obj_mode.title()} Plan (${budget:,.0f} / {weeks}w)",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "run_id": model_run["id"],
        "period_weeks": weeks,
        "total_budget": round(budget, 2),
        "allocated_budget": round(opt_spend_tot, 2),
        "unallocated_savings": round(max(budget - opt_spend_tot, 0.0), 2),
        "objective": obj_mode,
        "contribution_margin": round(margin, 4),
        "expected_revenue_p10": round(exp_rev_p10, 2),
        "expected_revenue_p50": round(opt_rev_p50_tot, 2),
        "expected_revenue_p90": round(exp_rev_p90, 2),
        "current_revenue_p50": round(cur_prop_rev_p50_tot, 2),
        "baseline_current_spend_revenue": round(cur_actual_rev_p50_tot, 2),
        "expected_lift_revenue": round(lift_rev, 2),
        "expected_lift_pct": round(lift_pct, 2),
        "expected_profit_p50": round(exp_profit_p50, 2),
        "current_profit_p50": round(cur_profit_p50, 2),
        "expected_roas": round(opt_rev_p50_tot / max(opt_spend_tot, 1.0), 4),
        "allocations": allocations,
        "constraints": {
            c["channel"]: {"min": c["min_spend"], "max": c["max_spend"]}
            for c in allocations
        },
    }
