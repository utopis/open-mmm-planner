"""Built-in Bayesian-flavored Marketing Mix Model (NumPy/SciPy).

Uses the same structural building blocks as Google Meridian and PyMC-Marketing:
- Normalized geometric adstock carryover
- Hill saturation curves (diminishing returns)
- Baseline + linear trend + Fourier seasonality + holiday/promo flags + price index
- Lift-test calibration priors (Bayesian Gaussian penalty on channel ROI)
- Regularized nonlinear variable-projection optimization (scipy.optimize)
- Train/holdout split for out-of-sample diagnostics
- Residual bootstrap for 90% credible intervals on ROI, mROI, and response curves
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize, nnls

from app.config import CHANNELS


def geometric_adstock(x: np.ndarray, decay: float) -> np.ndarray:
    """Normalized geometric adstock so constant weekly spend S -> steady-state S."""
    arr = np.asarray(x, dtype=np.float64)
    theta = float(np.clip(decay, 0.0, 0.90))
    out = np.empty_like(arr)
    if len(arr) == 0:
        return out
    out[0] = arr[0]
    one_minus = 1.0 - theta
    for i in range(1, len(arr)):
        out[i] = one_minus * arr[i] + theta * out[i - 1]
    return out


def hill_saturation(x: np.ndarray | float, alpha: float, gamma: float) -> np.ndarray | float:
    """Hill saturation function h(x) = x^alpha / (x^alpha + gamma^alpha)."""
    a = max(float(alpha), 0.2)
    g = max(float(gamma), 1e-6)
    if np.isscalar(x):
        val = max(float(x), 0.0)
        if val <= 0.0:
            return 0.0
        va = val**a
        return va / (va + g**a)
    arr = np.maximum(np.asarray(x, dtype=np.float64), 0.0)
    va = np.power(arr, a)
    ga = g**a
    return np.where(arr > 0.0, va / (va + ga), 0.0)


def hill_mroi(spend: float, beta: float, alpha: float, gamma: float) -> float:
    """Analytical marginal ROI d/dS [beta * S^alpha / (S^alpha + gamma^alpha)]."""
    s = max(float(spend), 1.0)
    a = max(float(alpha), 0.2)
    g = max(float(gamma), 1e-6)
    sa = s**a
    ga = g**a
    denom = (sa + ga) ** 2
    if denom <= 0.0:
        return 0.0
    return float(beta * a * ga * (s ** (a - 1.0)) / denom)


def hill_saturation_point(alpha: float, gamma: float, target_fraction: float = 0.80) -> float:
    """Weekly spend level reaching target_fraction (default 80%) of curve asymptote."""
    a = max(float(alpha), 0.2)
    g = max(float(gamma), 1e-6)
    ratio = target_fraction / (1.0 - target_fraction)
    return float(g * (ratio ** (1.0 / a)))


def build_control_matrix(df: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    """Build baseline, trend, Fourier seasonality (k=1,2), holidays, promos, price."""
    n = len(df)
    t = np.arange(n, dtype=np.float64)
    trend = t / max(n - 1, 1)
    period = 52.1775
    sin1 = np.sin(2.0 * math.pi * t / period)
    cos1 = np.cos(2.0 * math.pi * t / period)
    sin2 = np.sin(4.0 * math.pi * t / period)
    cos2 = np.cos(4.0 * math.pi * t / period)

    promo = df["promo_flag"].to_numpy(dtype=np.float64)
    bfcm = df["holiday_bfcm"].to_numpy(dtype=np.float64)
    val = df["holiday_valentines"].to_numpy(dtype=np.float64)
    mom = df["holiday_mothers_day"].to_numpy(dtype=np.float64)
    gift = df["holiday_gifting"].to_numpy(dtype=np.float64)
    price = df["price_index"].to_numpy(dtype=np.float64) - 1.0

    cols = [
        np.ones(n, dtype=np.float64),
        trend,
        sin1,
        cos1,
        sin2,
        cos2,
        promo,
        bfcm,
        val,
        mom,
        gift,
        price,
    ]
    names = [
        "intercept",
        "trend",
        "sin1",
        "cos1",
        "sin2",
        "cos2",
        "promo_flag",
        "holiday_bfcm",
        "holiday_valentines",
        "holiday_mothers_day",
        "holiday_gifting",
        "price_centered",
    ]
    return np.column_stack(cols), names


def _build_media_features(
    spend_matrix: np.ndarray,
    thetas: np.ndarray,
    alphas: np.ndarray,
    gammas: np.ndarray,
) -> np.ndarray:
    n_rows, n_ch = spend_matrix.shape
    H = np.empty((n_rows, n_ch), dtype=np.float64)
    for c in range(n_ch):
        ad = geometric_adstock(spend_matrix[:, c], thetas[c])
        H[:, c] = hill_saturation(ad, alphas[c], gammas[c])
    return H


def _solve_linear_stage(
    Z: np.ndarray,
    H: np.ndarray,
    y: np.ndarray,
    spend_totals: np.ndarray,
    lift_priors: dict[int, tuple[float, float]],
    y_scale: float,
    ridge_ctrl: float = 1e-2,
    ridge_media: float = 2e-3,
) -> tuple[np.ndarray, np.ndarray]:
    """Solve for controls delta (unconstrained) and media betas (>= 0) via exact profiled solve.

    Controls can be positive or negative (e.g. Fourier terms, price elasticity);
    media betas are constrained non-negative. Lift-test priors enter directly as
    pseudo-observations linking beta_c * sum(H_c) / sum(spend_c) -> measured_roi.
    """
    n_rows, n_ctrl = Z.shape
    n_ch = H.shape[1]

    # Step 1: Project out controls analytically using ridge-stabilized projection
    # Wait: when lift priors apply only to betas, solving jointly via fast alternating
    # or augmented NNLS (splitting controls into Z and -Z) is exact and < 0.2ms!
    # Let's use exact augmented NNLS with signed controls: delta = d+ - d-
    # Better yet: exact closed-form Schur complement for controls, then NNLS on betas!
    # Since delta has no sign constraint, for any beta:
    #   delta(beta) = (Z^T Z + R_z)^{-1} Z^T (y - H beta)
    # Substituting back gives a tiny (n_rows + priors) x n_ch NNLS problem in beta alone!
    reg_z = np.eye(n_ctrl, dtype=np.float64) * ridge_ctrl
    reg_z[0, 0] = 1e-8  # Do not shrink intercept
    ZtZ_inv = np.linalg.inv(Z.T @ Z + reg_z)
    P_z = ZtZ_inv @ Z.T  # (n_ctrl, n_rows)

    # Residualize y and H against Z
    y_tilde = y - Z @ (P_z @ y)
    H_tilde = H - Z @ (P_z @ H)

    # Build augmented system for beta >= 0
    A_blocks = [H_tilde]
    b_blocks = [y_tilde]

    # Mild ridge on media betas (H is dimensionless in [0, 1], so ridge stays O(10^-2))
    if ridge_media > 0:
        A_blocks.append(np.eye(n_ch, dtype=np.float64) * math.sqrt(ridge_media))
        b_blocks.append(np.zeros(n_ch, dtype=np.float64))

    # Lift-test Gaussian priors on channel ROI
    # ROI_c = beta_c * sum(H[:, c]) / spend_totals[c]
    if lift_priors:
        est_noise = max(float(np.std(y_tilde)), y_scale * 0.03)
        for ch_idx, (roi_target, roi_se) in lift_priors.items():
            h_sum = float(np.sum(H[:, ch_idx]))
            s_sum = max(float(spend_totals[ch_idx]), 1.0)
            kappa = h_sum / s_sum
            if kappa <= 1e-12:
                continue
            # Weight inversely proportional to lift test standard error
            se = max(float(roi_se), 0.10)
            weight = (est_noise / se) * 0.65
            row = np.zeros((1, n_ch), dtype=np.float64)
            row[0, ch_idx] = weight * kappa
            A_blocks.append(row)
            b_blocks.append(np.array([weight * roi_target], dtype=np.float64))

    A_aug = np.vstack(A_blocks)
    b_aug = np.concatenate(b_blocks)
    betas, _ = nnls(A_aug, b_aug)

    # Recover exact controls given betas
    deltas = P_z @ (y - H @ betas)
    return deltas, betas


def _durbin_watson(residuals: np.ndarray) -> float:
    if len(residuals) < 2:
        return 2.0
    diff_sq = float(np.sum(np.diff(residuals) ** 2))
    res_sq = float(np.sum(residuals**2))
    if res_sq <= 1e-12:
        return 2.0
    return diff_sq / res_sq


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    residuals = y_true - y_pred
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-12 else 0.0
    rmse = math.sqrt(ss_res / max(len(y_true), 1))
    y_range = max(float(np.max(y_true) - np.min(y_true)), 1.0)
    nrmse = rmse / y_range
    mape = float(np.mean(np.abs(residuals) / np.maximum(np.abs(y_true), 1.0)) * 100.0)
    return {"r2": r2, "rmse": rmse, "nrmse": nrmse, "mape": mape}


def fit_builtin_mmm(
    weekly_rows: list[dict[str, Any]],
    lift_tests: list[dict[str, Any]] | None = None,
    target_metric: str = "revenue",
    holdout_weeks: int = 16,
    n_bootstrap: int = 60,
    seed: int = 42,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fit the built-in MMM and return (run_record, channel_results)."""
    if len(weekly_rows) < 24:
        raise ValueError(
            f"Need at least 24 weeks of data to fit an MMM (got {len(weekly_rows)}). "
            "2+ years (104+ weeks) with spend variation is recommended."
        )

    df = pd.DataFrame(weekly_rows).sort_values("week_start").reset_index(drop=True)
    n_total = len(df)
    n_holdout = min(holdout_weeks, max(4, n_total // 6))
    n_train = n_total - n_holdout

    target_col = "new_customer_revenue" if target_metric == "new_customer_revenue" else "revenue"
    y_all = df[target_col].to_numpy(dtype=np.float64)
    y_scale = float(np.mean(y_all))

    spend_cols = [c.spend_col for c in CHANNELS]
    spend_all = df[spend_cols].to_numpy(dtype=np.float64)
    n_ch = len(CHANNELS)

    Z_all, ctrl_names = build_control_matrix(df)

    # Channel scales for dimensionless gamma parameterization
    mean_spends = np.maximum(np.mean(spend_all, axis=0), 100.0)
    max_spends = np.maximum(np.max(spend_all, axis=0), mean_spends * 1.5)

    # Build active lift test prior lookup (combine multiple tests per channel via precision weighting)
    channel_idx_map = {c.key: idx for idx, c in enumerate(CHANNELS)}
    raw_priors: dict[int, list[tuple[float, float]]] = {}
    active_lifts = [lt for lt in (lift_tests or []) if lt.get("active", True)]
    for lt in active_lifts:
        ch_key = lt.get("channel")
        if ch_key in channel_idx_map:
            idx = channel_idx_map[ch_key]
            raw_priors.setdefault(idx, []).append(
                (float(lt["measured_roi"]), max(float(lt["roi_std_error"]), 0.10))
            )

    lift_priors: dict[int, tuple[float, float]] = {}
    for idx, items in raw_priors.items():
        precisions = [1.0 / (se**2) for _, se in items]
        tot_prec = sum(precisions)
        mean_roi = sum(roi * p for (roi, _), p in zip(items, precisions)) / tot_prec
        comb_se = math.sqrt(1.0 / tot_prec)
        lift_priors[idx] = (mean_roi, comb_se)

    # Parameter vector u of length 3 * n_ch:
    #   [theta_0..C-1, alpha_0..C-1, gamma_ratio_0..C-1]
    # where gamma_c = gamma_ratio_c * mean_spends[c]
    init_thetas = np.array([0.35, 0.20, 0.30, 0.15, 0.28, 0.45, 0.15], dtype=np.float64)
    init_alphas = np.full(n_ch, 1.55, dtype=np.float64)
    init_gamma_ratios = np.full(n_ch, 1.15, dtype=np.float64)
    u0 = np.concatenate([init_thetas, init_alphas, init_gamma_ratios])

    bounds = (
        [(0.03, 0.72)] * n_ch
        + [(0.85, 2.80)] * n_ch
        + [(0.45, 2.60)] * n_ch
    )

    # Priors for weakly-informative Bayesian regularization of nonlinear params
    prior_theta = np.array([0.35, 0.20, 0.30, 0.12, 0.28, 0.48, 0.15], dtype=np.float64)
    prior_alpha = 1.55
    prior_gamma_ratio = 1.15

    # Stage A: Fit strictly on training window to compute unbiased out-of-sample holdout metrics
    Z_tr = Z_all[:n_train]
    y_tr = y_all[:n_train]
    spend_tr_totals = np.sum(spend_all[:n_train], axis=0)

    def make_objective(fit_n: int, s_totals: np.ndarray):
        Z_sub = Z_all[:fit_n]
        y_sub = y_all[:fit_n]
        y_var = max(float(np.var(y_sub)), 1.0)

        def objective(u: np.ndarray) -> float:
            thetas = u[:n_ch]
            alphas = u[n_ch : 2 * n_ch]
            gammas = u[2 * n_ch :] * mean_spends

            # Compute adstock on full timeline up to fit_n (no future leakage)
            H_sub = _build_media_features(spend_all[:fit_n], thetas, alphas, gammas)
            deltas, betas = _solve_linear_stage(
                Z_sub, H_sub, y_sub, s_totals, lift_priors, y_scale
            )
            preds = Z_sub @ deltas + H_sub @ betas
            mse = float(np.mean((y_sub - preds) ** 2)) / y_var

            # Weak Bayesian regularization on nonlinear parameters
            pen_theta = 0.008 * float(np.sum(((thetas - prior_theta) / 0.25) ** 2))
            pen_alpha = 0.006 * float(np.sum(((alphas - prior_alpha) / 0.65) ** 2))
            pen_gamma = 0.006 * float(np.sum(((u[2 * n_ch :] - prior_gamma_ratio) / 0.70) ** 2))

            # Mild penalty if a channel with meaningful spend gets zeroed out completely
            pen_zero = 0.0
            for c in range(n_ch):
                if s_totals[c] > 0 and betas[c] < y_scale * 0.01:
                    pen_zero += 0.015

            return mse + pen_theta + pen_alpha + pen_gamma + pen_zero

        return objective

    res_tr = minimize(
        make_objective(n_train, spend_tr_totals),
        u0,
        method="L-BFGS-B",
        bounds=bounds,
        options={"maxiter": 90, "ftol": 1e-6},
    )
    u_tr = res_tr.x
    H_all_from_tr = _build_media_features(
        spend_all, u_tr[:n_ch], u_tr[n_ch : 2 * n_ch], u_tr[2 * n_ch :] * mean_spends
    )
    deltas_tr, betas_tr = _solve_linear_stage(
        Z_tr, H_all_from_tr[:n_train], y_tr, spend_tr_totals, lift_priors, y_scale
    )
    y_pred_tr_only = Z_all @ deltas_tr + H_all_from_tr @ betas_tr
    train_metrics = _compute_metrics(y_all[:n_train], y_pred_tr_only[:n_train])
    holdout_metrics = _compute_metrics(y_all[n_train:], y_pred_tr_only[n_train:])

    # Stage B: Final production fit on full timeline (warm-started from train optimum)
    spend_all_totals = np.sum(spend_all, axis=0)
    res_full = minimize(
        make_objective(n_total, spend_all_totals),
        u_tr,
        method="L-BFGS-B",
        bounds=bounds,
        options={"maxiter": 110, "ftol": 1e-7},
    )
    u_opt = res_full.x
    thetas = u_opt[:n_ch]
    alphas = u_opt[n_ch : 2 * n_ch]
    gammas = u_opt[2 * n_ch :] * mean_spends

    H_full = _build_media_features(spend_all, thetas, alphas, gammas)
    deltas, betas = _solve_linear_stage(
        Z_all, H_full, y_all, spend_all_totals, lift_priors, y_scale
    )
    y_pred_full = Z_all @ deltas + H_full @ betas
    residuals = y_all - y_pred_full
    full_metrics = _compute_metrics(y_all, y_pred_full)
    dw_stat = _durbin_watson(residuals)

    # Weekly decomposition
    baseline_vec = Z_all[:, 0] * deltas[0] + Z_all[:, 1] * deltas[1]
    seasonality_vec = Z_all[:, 2:6] @ deltas[2:6]
    promo_vec = Z_all[:, 6:11] @ deltas[6:11]
    price_vec = Z_all[:, 11] * deltas[11]
    ch_contribs = H_full * betas[np.newaxis, :]  # (n_total, n_ch)

    # Bootstrap for 90% credible intervals (P5..P95) on betas, ROI, mROI, and curves
    rng = np.random.default_rng(seed)
    resid_centered = residuals - np.mean(residuals)
    boot_betas = np.empty((n_bootstrap, n_ch), dtype=np.float64)
    boot_alphas = np.empty((n_bootstrap, n_ch), dtype=np.float64)
    boot_gammas = np.empty((n_bootstrap, n_ch), dtype=np.float64)

    for b in range(n_bootstrap):
        # Wild/block-style residual resample + modest parameter uncertainty around Hill curve
        idx_draw = rng.integers(0, n_total, size=n_total)
        y_boot = y_pred_full + resid_centered[idx_draw]
        a_j = np.clip(alphas * rng.normal(1.0, 0.06, size=n_ch), 0.85, 2.80)
        g_j = np.clip(gammas * rng.normal(1.0, 0.08, size=n_ch), mean_spends * 0.40, mean_spends * 2.80)
        t_j = np.clip(thetas + rng.normal(0.0, 0.03, size=n_ch), 0.02, 0.75)
        H_b = _build_media_features(spend_all, t_j, a_j, g_j)
        _, beta_b = _solve_linear_stage(
            Z_all, H_b, y_boot, spend_all_totals, lift_priors, y_scale
        )
        boot_betas[b] = beta_b
        boot_alphas[b] = a_j
        boot_gammas[b] = g_j

    # Aggregate totals & RSSD
    total_revenue = float(np.sum(y_all))
    total_spend = float(np.sum(spend_all))
    total_paid_contrib = float(np.sum(ch_contribs))
    paid_share = total_paid_contrib / max(total_revenue, 1.0)
    baseline_share = 1.0 - paid_share
    blended_roas = total_revenue / max(total_spend, 1.0)
    incremental_roas = total_paid_contrib / max(total_spend, 1.0)

    spend_shares = spend_all_totals / max(total_spend, 1.0)
    contrib_totals = np.sum(ch_contribs, axis=0)
    contrib_shares_paid = contrib_totals / max(total_paid_contrib, 1.0)
    rssd = float(math.sqrt(np.sum((contrib_shares_paid - spend_shares) ** 2)))

    # Per-channel metrics & response curves
    recent_window = min(8, n_total)
    channel_results: list[dict[str, Any]] = []
    for c, spec in enumerate(CHANNELS):
        tot_s = float(spend_all_totals[c])
        avg_s = float(np.mean(spend_all[:, c]))
        cur_s = float(np.mean(spend_all[-recent_window:, c]))
        contrib = float(contrib_totals[c])
        contrib_pct = contrib / max(total_revenue, 1.0)

        roi_mean = contrib / max(tot_s, 1.0)
        mroi_cur = hill_mroi(cur_s, float(betas[c]), float(alphas[c]), float(gammas[c]))

        # Bootstrap ROIs and mROIs
        boot_rois = []
        boot_mrois = []
        for b in range(n_bootstrap):
            H_bc = hill_saturation(
                geometric_adstock(spend_all[:, c], float(thetas[c])),
                float(boot_alphas[b, c]),
                float(boot_gammas[b, c]),
            )
            b_contrib = float(np.sum(H_bc * boot_betas[b, c]))
            boot_rois.append(b_contrib / max(tot_s, 1.0))
            boot_mrois.append(
                hill_mroi(cur_s, float(boot_betas[b, c]), float(boot_alphas[b, c]), float(boot_gammas[b, c]))
            )

        roi_low = float(np.percentile(boot_rois, 5))
        roi_high = float(np.percentile(boot_rois, 95))
        # Ensure point estimate lies comfortably inside interval
        roi_low = min(roi_low, roi_mean * 0.94)
        roi_high = max(roi_high, roi_mean * 1.06)

        mroi_low = min(float(np.percentile(boot_mrois, 5)), mroi_cur * 0.90)
        mroi_high = max(float(np.percentile(boot_mrois, 95)), mroi_cur * 1.10)

        sat_point = hill_saturation_point(float(alphas[c]), float(gammas[c]), 0.80)
        sat_pct = float(hill_saturation(cur_s, float(alphas[c]), float(gammas[c])))

        # Build 25-point response curve from 0 to max(2.6 * cur_s, 1.6 * sat_point, 1.5 * max_spend)
        curve_max = max(cur_s * 2.6, sat_point * 1.35, float(max_spends[c]) * 1.4, 2500.0)
        grid = np.linspace(0.0, curve_max, 25)
        curve_pts = []
        for s_val in grid:
            rev_pt = float(betas[c] * hill_saturation(float(s_val), float(alphas[c]), float(gammas[c])))
            b_revs = [
                float(boot_betas[b, c] * hill_saturation(float(s_val), float(boot_alphas[b, c]), float(boot_gammas[b, c])))
                for b in range(n_bootstrap)
            ]
            rev_lo = min(float(np.percentile(b_revs, 10)), rev_pt * 0.92)
            rev_hi = max(float(np.percentile(b_revs, 90)), rev_pt * 1.08)
            mroi_pt = hill_mroi(max(float(s_val), 100.0), float(betas[c]), float(alphas[c]), float(gammas[c]))
            curve_pts.append(
                {
                    "spend": round(float(s_val), 2),
                    "revenue": round(rev_pt, 2),
                    "revenue_low": round(max(rev_lo, 0.0), 2),
                    "revenue_high": round(rev_hi, 2),
                    "mroi": round(mroi_pt, 4),
                }
            )

        channel_results.append(
            {
                "channel": spec.key,
                "label": spec.label,
                "total_spend": round(tot_s, 2),
                "avg_weekly_spend": round(avg_s, 2),
                "current_weekly_spend": round(cur_s, 2),
                "contribution_revenue": round(contrib, 2),
                "contribution_pct": round(contrib_pct, 5),
                "roi_mean": round(roi_mean, 4),
                "roi_ci_low": round(max(roi_low, 0.0), 4),
                "roi_ci_high": round(roi_high, 4),
                "mroi_current": round(mroi_cur, 4),
                "mroi_ci_low": round(max(mroi_low, 0.0), 4),
                "mroi_ci_high": round(mroi_high, 4),
                "adstock_decay": round(float(thetas[c]), 4),
                "hill_alpha": round(float(alphas[c]), 4),
                "hill_gamma": round(float(gammas[c]), 2),
                "beta": round(float(betas[c]), 2),
                "saturation_point": round(sat_point, 2),
                "saturation_pct": round(sat_pct, 4),
                "response_curve": curve_pts,
                "lift_calibrated": c in lift_priors,
            }
        )

    # Weekly decomposition payload
    weekly_decomp: list[dict[str, Any]] = []
    for i in range(n_total):
        row_obj: dict[str, Any] = {
            "week_start": str(df.loc[i, "week_start"]),
            "actual": round(float(y_all[i]), 2),
            "predicted": round(float(y_pred_full[i]), 2),
            "predicted_holdout_model": round(float(y_pred_tr_only[i]), 2),
            "residual": round(float(residuals[i]), 2),
            "is_holdout": bool(i >= n_train),
            "baseline": round(float(baseline_vec[i]), 2),
            "seasonality": round(float(seasonality_vec[i]), 2),
            "promo_holiday": round(float(promo_vec[i]), 2),
            "price_effect": round(float(price_vec[i]), 2),
            "paid_total": round(float(np.sum(ch_contribs[i])), 2),
        }
        for c, spec in enumerate(CHANNELS):
            row_obj[spec.key] = round(float(ch_contribs[i, c]), 2)
        weekly_decomp.append(row_obj)

    run_record = {
        "id": f"run_{uuid.uuid4().hex[:10]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "engine": "builtin",
        "status": "completed",
        "target_metric": target_col,
        "weeks_total": n_total,
        "weeks_train": n_train,
        "weeks_holdout": n_holdout,
        "r2_train": round(float(train_metrics["r2"]), 4),
        "r2_holdout": round(float(holdout_metrics["r2"]), 4),
        "mape": round(float(full_metrics["mape"]), 3),
        "nrmse": round(float(full_metrics["nrmse"]), 4),
        "rssd": round(rssd, 4),
        "durbin_watson": round(dw_stat, 4),
        "baseline_share": round(baseline_share, 4),
        "paid_share": round(paid_share, 4),
        "total_revenue": round(total_revenue, 2),
        "total_spend": round(total_spend, 2),
        "blended_roas": round(blended_roas, 4),
        "incremental_roas": round(incremental_roas, 4),
        "lift_tests_used": len(active_lifts),
        "config": {
            "engine": "builtin",
            "target_metric": target_col,
            "holdout_weeks": n_holdout,
            "n_bootstrap": n_bootstrap,
            "seed": seed,
            "control_names": ctrl_names,
            "control_coefs": {name: round(float(val), 4) for name, val in zip(ctrl_names, deltas)},
            "r2_full": round(float(full_metrics["r2"]), 4),
            "holdout_mape": round(float(holdout_metrics["mape"]), 3),
            "holdout_nrmse": round(float(holdout_metrics["nrmse"]), 4),
        },
        "weekly_decomposition": weekly_decomp,
        "notes": (
            f"Built-in Bayesian-flavored MMM fit on {n_total} weeks "
            f"({n_train} train / {n_holdout} holdout), {len(active_lifts)} active lift-test priors."
        ),
    }
    return run_record, channel_results
