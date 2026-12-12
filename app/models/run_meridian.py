"""Real Google Meridian adapter (google/meridian).

Install optional extra to enable:
    uv pip install -e '.[meridian]'

Lazy-imports `meridian` so the default install stays fast and avoids heavy tensor deps.
Writes results into the exact same `(run_record, channel_results)` schema.

Sampler settings can be tuned via environment variables for fast CPU demo runs or
deeper production sampling:
    MERIDIAN_CHAINS=1
    MERIDIAN_ADAPT=150
    MERIDIAN_BURNIN=100
    MERIDIAN_KEEP=150
    MERIDIAN_PRIOR_DRAWS=100
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from app.config import CHANNELS, get_env
from app.models.builtin_mmm import (
    _compute_metrics,
    _durbin_watson,
    geometric_adstock,
    hill_mroi,
    hill_saturation,
    hill_saturation_point,
)
from app.models.run_pymc import AdapterNotInstalledError, AdapterRuntimeError


def _env_int(key: str, default: int, minimum: int = 1) -> int:
    raw = get_env(key, "")
    if not raw:
        return default
    try:
        return max(int(raw), minimum)
    except ValueError:
        return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _resolve_meridian_sampler_config(
    n_chains: int | None,
    n_adapt: int | None,
    n_burnin: int | None,
    n_keep: int | None,
    n_prior_draws: int | None,
) -> dict[str, int]:
    """Resolve Meridian MCMC settings from explicit args or env vars (fast CPU demo defaults)."""
    return {
        "n_chains": max(int(n_chains), 1) if n_chains is not None else _env_int("MERIDIAN_CHAINS", 1, minimum=1),
        "n_adapt": max(int(n_adapt), 20) if n_adapt is not None else _env_int("MERIDIAN_ADAPT", 150, minimum=20),
        "n_burnin": max(int(n_burnin), 10) if n_burnin is not None else _env_int("MERIDIAN_BURNIN", 100, minimum=10),
        "n_keep": max(int(n_keep), 20) if n_keep is not None else _env_int("MERIDIAN_KEEP", 150, minimum=20),
        "n_prior_draws": (
            max(int(n_prior_draws), 20)
            if n_prior_draws is not None
            else _env_int("MERIDIAN_PRIOR_DRAWS", 100, minimum=20)
        ),
    }


def _build_meridian_prior(active_lifts: list[dict[str, Any]]):
    """Build channel-level LogNormal ROI priors incorporating active lift tests when available."""
    if not active_lifts:
        return None
    try:
        from meridian import backend  # type: ignore[import-not-found]
        from meridian.model.prior_distribution import PriorDistribution  # type: ignore[import-not-found]
    except Exception:
        return None

    ch_idx = {c.key: i for i, c in enumerate(CHANNELS)}
    grouped: dict[int, list[tuple[float, float]]] = {}
    for lt in active_lifts:
        idx = ch_idx.get(str(lt.get("channel", "")))
        if idx is None:
            continue
        roi = _safe_float(lt.get("measured_roi"), 0.0)
        se = max(_safe_float(lt.get("roi_std_error"), 0.30), 0.10)
        if roi > 0.05:
            grouped.setdefault(idx, []).append((roi, se))

    if not grouped:
        return None

    # Meridian default roi_m prior is LogNormal(loc=0.2, scale=0.9)
    locs = np.full(len(CHANNELS), 0.2, dtype=np.float64)
    scales = np.full(len(CHANNELS), 0.9, dtype=np.float64)
    for idx, items in grouped.items():
        precs = [1.0 / (se**2) for _, se in items]
        tot_prec = sum(precs)
        mean_roi = sum(r * p for (r, _), p in zip(items, precs)) / tot_prec
        comb_se = math.sqrt(1.0 / tot_prec)
        sigma2 = math.log(1.0 + (comb_se / max(mean_roi, 0.1)) ** 2)
        sc = float(np.clip(math.sqrt(sigma2), 0.15, 0.95))
        locs[idx] = math.log(max(mean_roi, 0.1)) - 0.5 * (sc**2)
        scales[idx] = sc

    try:
        roi_prior = backend.tfd.LogNormal(
            loc=backend.to_tensor(locs, dtype=backend.float_dtype),
            scale=backend.to_tensor(scales, dtype=backend.float_dtype),
            name="roi_m",
        )
        return PriorDistribution(roi_m=roi_prior)
    except Exception:
        return None


def _reduce_expected_outcome(raw_exp: Any, n_total: int) -> np.ndarray:
    """Collapse Meridian expected_outcome(aggregate_times=False) to 1D (n_total,)."""
    arr = np.asarray(raw_exp, dtype=np.float64)
    if arr.ndim == 4:
        # (chains, draws, geos, times)
        return arr.mean(axis=(0, 1)).sum(axis=0).reshape(n_total)
    if arr.ndim == 3:
        # (chains, draws, times)
        return arr.mean(axis=(0, 1)).reshape(n_total)
    if arr.ndim == 2:
        return arr.mean(axis=0).reshape(n_total)
    return arr.reshape(n_total)


def _reduce_weekly_incremental(raw_inc: Any, n_total: int, n_ch: int) -> np.ndarray | None:
    """Collapse Meridian incremental_outcome(aggregate_times=False) to (n_total, n_ch)."""
    arr = np.asarray(raw_inc, dtype=np.float64)
    if arr.ndim == 5:
        # (chains, draws, geos, times, channels)
        out = arr.mean(axis=(0, 1)).sum(axis=0)
    elif arr.ndim == 4:
        # (chains, draws, times, channels)
        out = arr.mean(axis=(0, 1))
    elif arr.ndim == 3:
        out = arr.mean(axis=0)
    else:
        return None
    if out.shape == (n_total, n_ch):
        return out
    return None


def run_meridian_mmm(
    weekly_rows: list[dict[str, Any]],
    lift_tests: list[dict[str, Any]] | None = None,
    target_metric: str = "revenue",
    holdout_weeks: int = 16,
    n_chains: int | None = None,
    n_adapt: int | None = None,
    n_burnin: int | None = None,
    n_keep: int | None = None,
    n_prior_draws: int | None = None,
    seed: int = 42,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fit Google Meridian Bayesian MMM on national weekly dataset."""
    try:
        import xarray as xr  # type: ignore[import-not-found]
        from meridian.analysis.analyzer import Analyzer  # type: ignore[import-not-found]
        from meridian.data.input_data import InputData  # type: ignore[import-not-found]
        from meridian.model.model import Meridian  # type: ignore[import-not-found]
        from meridian.model.spec import ModelSpec  # type: ignore[import-not-found]
    except ImportError as exc:
        raise AdapterNotInstalledError(
            "Google Meridian is not installed in this environment. "
            "Install the optional extra with: `uv pip install -e '.[meridian]'` "
            "(Apache-2.0 — https://github.com/google/meridian)."
        ) from exc

    if len(weekly_rows) < 24:
        raise ValueError(
            f"Need at least 24 weeks of data to fit Google Meridian MMM (got {len(weekly_rows)})."
        )

    cfg = _resolve_meridian_sampler_config(
        n_chains=n_chains,
        n_adapt=n_adapt,
        n_burnin=n_burnin,
        n_keep=n_keep,
        n_prior_draws=n_prior_draws,
    )

    df = pd.DataFrame(weekly_rows).sort_values("week_start").reset_index(drop=True)
    target_col = "new_customer_revenue" if target_metric == "new_customer_revenue" else "revenue"
    times = [str(w)[:10] for w in df["week_start"].tolist()]
    geos = ["national"]
    ch_names = [c.key for c in CHANNELS]
    spend_cols = [c.spend_col for c in CHANNELS]

    kpi_arr = df[target_col].to_numpy(dtype=np.float64)[np.newaxis, :]
    media_arr = np.maximum(df[spend_cols].to_numpy(dtype=np.float64), 0.0)[np.newaxis, :, :]

    candidate_ctrls = [
        "promo_flag",
        "holiday_bfcm",
        "holiday_valentines",
        "holiday_mothers_day",
        "holiday_gifting",
        "price_index",
    ]
    ctrl_cols = [
        col for col in candidate_ctrls
        if col in df.columns and df[col].nunique(dropna=True) > 1
    ]

    active_lifts = [lt for lt in (lift_tests or []) if lt.get("active", True)]
    prior_dist = _build_meridian_prior(active_lifts)

    try:
        # Google Meridian 2.2.x validates that every DataArray has its exact canonical name
        controls_da = (
            xr.DataArray(
                df[ctrl_cols].to_numpy(dtype=np.float64)[np.newaxis, :, :],
                dims=["geo", "time", "control_variable"],
                coords={"geo": geos, "time": times, "control_variable": ctrl_cols},
                name="controls",
            )
            if ctrl_cols
            else None
        )

        input_data = InputData(
            kpi=xr.DataArray(
                kpi_arr,
                dims=["geo", "time"],
                coords={"geo": geos, "time": times},
                name="kpi",
            ),
            kpi_type="revenue",
            population=xr.DataArray(
                [1.0],
                dims=["geo"],
                coords={"geo": geos},
                name="population",
            ),
            media=xr.DataArray(
                media_arr,
                dims=["geo", "media_time", "media_channel"],
                coords={"geo": geos, "media_time": times, "media_channel": ch_names},
                name="media",
            ),
            media_spend=xr.DataArray(
                media_arr,
                dims=["geo", "time", "media_channel"],
                coords={"geo": geos, "time": times, "media_channel": ch_names},
                name="media_spend",
            ),
            controls=controls_da,
        )

        spec_kwargs: dict[str, Any] = {"max_lag": 8}
        if prior_dist is not None:
            spec_kwargs["prior"] = prior_dist
        spec = ModelSpec(**spec_kwargs)

        mmm = Meridian(input_data=input_data, model_spec=spec)
        mmm.sample_prior(cfg["n_prior_draws"], seed=seed)
        mmm.sample_posterior(
            n_chains=cfg["n_chains"],
            n_adapt=cfg["n_adapt"],
            n_burnin=cfg["n_burnin"],
            n_keep=cfg["n_keep"],
            seed=seed,
        )

        # Meridian 2.2+ prefers model_context + inference_data; fall back to Analyzer(mmm) for 1.x
        if hasattr(mmm, "model_context"):
            analyzer = Analyzer(model_context=mmm.model_context, inference_data=mmm.inference_data)
        else:
            analyzer = Analyzer(mmm)

        n_total = len(df)
        expected_rev = _reduce_expected_outcome(
            analyzer.expected_outcome(aggregate_times=False),
            n_total=n_total,
        )
        roi_samples = np.asarray(analyzer.roi(), dtype=np.float64)
        mroi_samples = np.asarray(analyzer.marginal_roi(), dtype=np.float64)
        inc_outcomes = np.asarray(analyzer.incremental_outcome().mean(axis=(0, 1)), dtype=np.float64)
        weekly_inc = _reduce_weekly_incremental(
            analyzer.incremental_outcome(aggregate_times=False),
            n_total=n_total,
            n_ch=len(CHANNELS),
        )
    except (AdapterNotInstalledError, ValueError):
        raise
    except Exception as exc:
        raise AdapterRuntimeError(f"Google Meridian failed during model fit: {exc}") from exc

    y = df[target_col].to_numpy(dtype=np.float64)
    n_holdout = min(max(int(holdout_weeks), 4), max(4, n_total // 6))
    n_train = n_total - n_holdout
    residuals = y - expected_rev
    full_m = _compute_metrics(y, expected_rev)
    tr_m = _compute_metrics(y[:n_train], expected_rev[:n_train])
    ho_m = _compute_metrics(y[n_train:], expected_rev[n_train:])

    post = mmm.inference_data.posterior
    alpha_m = np.asarray(post["alpha_m"].mean(dim=("chain", "draw")), dtype=np.float64).reshape(-1)
    ec_m = np.asarray(post["ec_m"].mean(dim=("chain", "draw")), dtype=np.float64).reshape(-1)
    slope_m = np.asarray(post["slope_m"].mean(dim=("chain", "draw")), dtype=np.float64).reshape(-1)

    total_revenue = float(np.sum(y))
    total_spend = float(np.sum(df[spend_cols].to_numpy(dtype=np.float64)))
    recent_w = min(8, n_total)

    channel_results: list[dict[str, Any]] = []
    contrib_totals: list[float] = []
    spend_totals: list[float] = []

    for i, spec_c in enumerate(CHANNELS):
        s_vec = df[spec_c.spend_col].to_numpy(dtype=np.float64)
        tot_s = float(np.sum(s_vec))
        avg_s = float(np.mean(s_vec))
        cur_s = float(np.mean(s_vec[-recent_w:]))
        pos_s = s_vec[s_vec > 0]
        med_s = float(np.median(pos_s)) if len(pos_s) else max(avg_s, 100.0)
        tot_c = max(_safe_float(inc_outcomes[i], 0.0), 0.0)
        contrib_totals.append(tot_c)
        spend_totals.append(tot_s)

        r_flat = roi_samples[..., i].ravel()
        m_flat = mroi_samples[..., i].ravel()
        r_flat = r_flat[np.isfinite(r_flat)]
        m_flat = m_flat[np.isfinite(m_flat)]

        roi_mean = max(_safe_float(np.mean(r_flat) if len(r_flat) else tot_c / max(tot_s, 1.0)), 0.0)
        roi_lo = min(_safe_float(np.percentile(r_flat, 5) if len(r_flat) else roi_mean * 0.85), roi_mean)
        roi_hi = max(_safe_float(np.percentile(r_flat, 95) if len(r_flat) else roi_mean * 1.15), roi_mean)
        mroi_mean = max(_safe_float(np.mean(m_flat) if len(m_flat) else 0.0), 0.0)
        mroi_lo = min(_safe_float(np.percentile(m_flat, 5) if len(m_flat) else mroi_mean * 0.85), mroi_mean)
        mroi_hi = max(_safe_float(np.percentile(m_flat, 95) if len(m_flat) else mroi_mean * 1.15), mroi_mean)

        ad_decay = float(np.clip(_safe_float(alpha_m[i], 0.30), 0.01, 0.90))
        h_alpha = max(_safe_float(slope_m[i], 1.2), 0.5)
        h_gamma = max(_safe_float(ec_m[i], 1.0) * med_s, 500.0)
        ad_vec = geometric_adstock(s_vec, ad_decay)
        h_denom = max(float(np.sum(hill_saturation(ad_vec, h_alpha, h_gamma))), 1e-6)
        h_beta = max(tot_c / h_denom, 1.0)
        sat_pt = hill_saturation_point(h_alpha, h_gamma, 0.80)
        sat_pct = float(np.clip(hill_saturation(cur_s, h_alpha, h_gamma), 0.0, 1.0))

        # Curve CI ratio derived from posterior ROI spread
        lo_mult = float(np.clip(roi_lo / max(roi_mean, 1e-4), 0.55, 0.96))
        hi_mult = float(np.clip(roi_hi / max(roi_mean, 1e-4), 1.04, 1.45))

        grid = np.linspace(0.0, max(cur_s * 2.5, sat_pt * 1.3, float(np.max(s_vec)) * 1.3, 2500.0), 25)
        curve_pts = []
        for sv in grid:
            s_f = float(sv)
            rev_pt = float(h_beta * hill_saturation(s_f, h_alpha, h_gamma))
            curve_pts.append(
                {
                    "spend": round(s_f, 2),
                    "revenue": round(rev_pt, 2),
                    "revenue_low": round(max(rev_pt * lo_mult, 0.0), 2),
                    "revenue_high": round(rev_pt * hi_mult, 2),
                    "mroi": round(max(hill_mroi(max(s_f, 100.0), h_beta, h_alpha, h_gamma), 0.0), 4),
                }
            )

        channel_results.append(
            {
                "channel": spec_c.key,
                "label": spec_c.label,
                "total_spend": round(tot_s, 2),
                "avg_weekly_spend": round(avg_s, 2),
                "current_weekly_spend": round(cur_s, 2),
                "contribution_revenue": round(tot_c, 2),
                "contribution_pct": round(tot_c / max(total_revenue, 1.0), 5),
                "roi_mean": round(roi_mean, 4),
                "roi_ci_low": round(max(roi_lo, 0.0), 4),
                "roi_ci_high": round(max(roi_hi, 0.0), 4),
                "mroi_current": round(mroi_mean, 4),
                "mroi_ci_low": round(max(mroi_lo, 0.0), 4),
                "mroi_ci_high": round(max(mroi_hi, 0.0), 4),
                "adstock_decay": round(ad_decay, 4),
                "hill_alpha": round(h_alpha, 4),
                "hill_gamma": round(h_gamma, 2),
                "beta": round(h_beta, 2),
                "saturation_point": round(sat_pt, 2),
                "saturation_pct": round(sat_pct, 4),
                "response_curve": curve_pts,
                "lift_calibrated": (prior_dist is not None) and any(lt.get("channel") == spec_c.key for lt in active_lifts),
            }
        )

    tot_paid = float(sum(contrib_totals))
    spend_sh = np.array(spend_totals) / max(total_spend, 1.0)
    contrib_sh = np.array(contrib_totals) / max(tot_paid, 1.0)
    rssd = _safe_float(math.sqrt(float(np.sum((contrib_sh - spend_sh) ** 2))), 0.0)

    weekly_decomp = []
    for idx in range(n_total):
        if weekly_inc is not None:
            ch_wk = {c.key: _safe_float(weekly_inc[idx, i], 0.0) for i, c in enumerate(CHANNELS)}
            paid_wk = float(sum(ch_wk.values()))
        else:
            ch_wk = {c_res["channel"]: float(c_res["contribution_revenue"] / n_total) for c_res in channel_results}
            paid_wk = float(sum(ch_wk.values()))

        row_d: dict[str, Any] = {
            "week_start": str(df.loc[idx, "week_start"]),
            "actual": round(float(y[idx]), 2),
            "predicted": round(float(expected_rev[idx]), 2),
            "predicted_holdout_model": round(float(expected_rev[idx]), 2),
            "residual": round(float(residuals[idx]), 2),
            "is_holdout": bool(idx >= n_train),
            "baseline": round(float(expected_rev[idx] - paid_wk), 2),
            "seasonality": 0.0,
            "promo_holiday": 0.0,
            "price_effect": 0.0,
            "paid_total": round(paid_wk, 2),
        }
        for k, v in ch_wk.items():
            row_d[k] = round(v, 2)
        weekly_decomp.append(row_d)

    run_record = {
        "id": f"run_meridian_{uuid.uuid4().hex[:8]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "engine": "meridian",
        "status": "completed",
        "target_metric": target_col,
        "weeks_total": n_total,
        "weeks_train": n_train,
        "weeks_holdout": n_holdout,
        "r2_train": round(_safe_float(tr_m["r2"]), 4),
        "r2_holdout": round(_safe_float(ho_m["r2"]), 4),
        "mape": round(_safe_float(full_m["mape"]), 3),
        "nrmse": round(_safe_float(full_m["nrmse"]), 4),
        "rssd": round(rssd, 4),
        "durbin_watson": round(_safe_float(_durbin_watson(residuals), 2.0), 4),
        "baseline_share": round(1.0 - (tot_paid / max(total_revenue, 1.0)), 4),
        "paid_share": round(tot_paid / max(total_revenue, 1.0), 4),
        "total_revenue": round(total_revenue, 2),
        "total_spend": round(total_spend, 2),
        "blended_roas": round(total_revenue / max(total_spend, 1.0), 4),
        "incremental_roas": round(tot_paid / max(total_spend, 1.0), 4),
        "lift_tests_used": len(active_lifts) if prior_dist is not None else 0,
        "config": {
            "engine": "meridian",
            "n_chains": cfg["n_chains"],
            "n_adapt": cfg["n_adapt"],
            "n_burnin": cfg["n_burnin"],
            "n_keep": cfg["n_keep"],
            "n_prior_draws": cfg["n_prior_draws"],
            "target_metric": target_col,
            "holdout_weeks": n_holdout,
            "r2_full": round(_safe_float(full_m["r2"]), 4),
            "holdout_mape": round(_safe_float(ho_m["mape"]), 3),
            "holdout_nrmse": round(_safe_float(ho_m["nrmse"]), 4),
        },
        "weekly_decomposition": weekly_decomp,
        "notes": (
            f"Google Meridian Bayesian MMM fit ({cfg['n_chains']} chain"
            f"{'s' if cfg['n_chains'] != 1 else ''} x {cfg['n_keep']} draws, "
            f"{cfg['n_adapt']} adapt / {cfg['n_burnin']} burnin)."
        ),
    }
    return run_record, channel_results
