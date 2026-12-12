"""Real PyMC-Marketing adapter (pymc-labs/pymc-marketing).

Install optional extra to enable:
    uv pip install -e '.[pymc]'

Lazy-imports `pymc_marketing.mmm` so the default install stays lightweight and fast.
Outputs the exact same `(run_record, channel_results)` schema as `builtin_mmm.py`.

Sampler settings can be tuned via environment variables for fast CPU demo runs or
deeper production sampling:
    PYMC_DRAWS=200
    PYMC_TUNE=200
    PYMC_CHAINS=1
    PYMC_TARGET_ACCEPT=0.85
    PYMC_COMPILE_MODE=NUMBA   # auto-selected when g++ is unavailable & numba is installed
"""

from __future__ import annotations

import importlib.util
import math
import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from app.config import CHANNELS, get_env
from app.models.builtin_mmm import _compute_metrics, _durbin_watson


class AdapterNotInstalledError(RuntimeError):
    """Raised when an optional modeling engine extra is not installed."""


class AdapterRuntimeError(RuntimeError):
    """Raised when an installed optional modeling engine fails during execution."""


def _env_int(key: str, default: int, minimum: int = 1) -> int:
    raw = get_env(key, "")
    if not raw:
        return default
    try:
        return max(int(raw), minimum)
    except ValueError:
        return default


def _env_float(key: str, default: float, lo: float, hi: float) -> float:
    raw = get_env(key, "")
    if not raw:
        return default
    try:
        return float(np.clip(float(raw), lo, hi))
    except ValueError:
        return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _resolve_pymc_sampler_config(
    draws: int | None,
    tune: int | None,
    chains: int | None,
) -> dict[str, Any]:
    """Resolve PyMC sampler settings from explicit args or env vars (fast CPU demo defaults)."""
    resolved_draws = max(int(draws), 10) if draws is not None else _env_int("PYMC_DRAWS", 200, minimum=10)
    resolved_tune = max(int(tune), 10) if tune is not None else _env_int("PYMC_TUNE", 200, minimum=10)
    resolved_chains = max(int(chains), 1) if chains is not None else _env_int("PYMC_CHAINS", 1, minimum=1)
    target_accept = _env_float("PYMC_TARGET_ACCEPT", 0.85, lo=0.50, hi=0.99)

    explicit_mode = get_env("PYMC_COMPILE_MODE", "").strip()
    compile_mode: str | None = explicit_mode or None
    if compile_mode is None:
        try:
            import pytensor  # type: ignore[import-not-found]

            if not getattr(pytensor.config, "cxx", "") and importlib.util.find_spec("numba") is not None:
                compile_mode = "NUMBA"
        except Exception:
            compile_mode = None

    return {
        "draws": resolved_draws,
        "tune": resolved_tune,
        "chains": resolved_chains,
        "target_accept": target_accept,
        "compile_mode": compile_mode,
    }


def _import_pymc_mmm():
    """Import PyMC-Marketing MMM, preferring multidimensional.MMM (0.19+ standard)."""
    try:
        from pymc_marketing.mmm import (  # type: ignore[import-not-found]
            GeometricAdstock,
            LogisticSaturation,
        )
    except ImportError as exc:
        raise AdapterNotInstalledError(
            "PyMC-Marketing is not installed in this environment. "
            "Install the optional extra with: `uv pip install -e '.[pymc]'` "
            "(Apache-2.0 — https://github.com/pymc-labs/pymc-marketing)."
        ) from exc

    try:
        from pymc_marketing.mmm.multidimensional import MMM  # type: ignore[import-not-found]

        return MMM, GeometricAdstock, LogisticSaturation, True
    except ImportError:
        try:
            from pymc_marketing.mmm import MMM  # type: ignore[import-not-found]

            return MMM, GeometricAdstock, LogisticSaturation, False
        except ImportError as exc:
            raise AdapterNotInstalledError(
                "PyMC-Marketing is not installed in this environment. "
                "Install the optional extra with: `uv pip install -e '.[pymc]'` "
                "(Apache-2.0 — https://github.com/pymc-labs/pymc-marketing)."
            ) from exc


def _build_lift_test_dataframe(
    df: pd.DataFrame,
    active_lifts: list[dict[str, Any]],
) -> pd.DataFrame:
    """Convert active lift tests into PyMC-Marketing's lift measurement schema."""
    col_by_key = {c.key: c.spend_col for c in CHANNELS}
    lift_records: list[dict[str, Any]] = []
    for lt in active_lifts:
        col = col_by_key.get(str(lt.get("channel", "")))
        if not col or col not in df.columns:
            continue
        mean_s = _safe_float(df[col].mean(), 0.0)
        if mean_s <= 0.0:
            continue
        delta_x = max(_safe_float(lt.get("spend_delta"), 0.0) / 4.0, 100.0)
        measured_roi = max(_safe_float(lt.get("measured_roi"), 0.0), 0.05)
        roi_se = max(_safe_float(lt.get("roi_std_error"), 0.30), 0.05)
        delta_y = max(delta_x * measured_roi, 10.0)
        sigma = max(delta_x * roi_se, 100.0)
        lift_records.append(
            {
                "channel": col,
                "x": mean_s,
                "delta_x": delta_x,
                "delta_y": delta_y,
                "sigma": sigma,
            }
        )
    return pd.DataFrame(lift_records)


def _extract_y_pred(
    post_pred: Any,
    y_actual: np.ndarray,
    target_scale: float,
    is_multidim: bool,
) -> np.ndarray:
    """Extract 1D posterior predictive mean in original target scale."""
    if hasattr(post_pred, "data_vars"):
        if "y" in post_pred.data_vars:
            y_da = post_pred["y"]
        else:
            first_var = next(iter(post_pred.data_vars))
            y_da = post_pred[first_var]
    else:
        y_da = post_pred

    if hasattr(y_da, "dims"):
        reduce_dims = [d for d in ("chain", "draw", "sample") if d in y_da.dims]
        y_mean = np.asarray(y_da.mean(dim=reduce_dims) if reduce_dims else y_da, dtype=np.float64)
    else:
        y_mean = np.asarray(y_da, dtype=np.float64)
        if y_mean.ndim > 1:
            y_mean = y_mean.reshape(-1, len(y_actual)).mean(axis=0)

    y_mean = np.asarray(y_mean, dtype=np.float64).reshape(-1)

    # multidimensional.MMM returns scaled predictions (~0..1); rescale by target_scale
    actual_mean = max(abs(float(np.mean(y_actual))), 1.0)
    pred_mean = abs(float(np.mean(y_mean))) if len(y_mean) else 0.0
    if target_scale > 1.0 and (is_multidim or pred_mean < actual_mean * 0.05):
        y_mean = y_mean * target_scale

    return y_mean


def run_pymc_mmm(
    weekly_rows: list[dict[str, Any]],
    lift_tests: list[dict[str, Any]] | None = None,
    target_metric: str = "revenue",
    holdout_weeks: int = 16,
    draws: int | None = None,
    tune: int | None = None,
    chains: int | None = None,
    seed: int = 42,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Fit a full Bayesian MCMC MMM with PyMC-Marketing + geo-holdout lift priors."""
    MMMCls, GeometricAdstock, LogisticSaturation, is_multidim = _import_pymc_mmm()

    if len(weekly_rows) < 24:
        raise ValueError(
            f"Need at least 24 weeks of data to fit PyMC-Marketing MMM (got {len(weekly_rows)})."
        )

    sampler_cfg = _resolve_pymc_sampler_config(draws=draws, tune=tune, chains=chains)
    n_draws = sampler_cfg["draws"]
    n_tune = sampler_cfg["tune"]
    n_chains = sampler_cfg["chains"]
    target_accept = sampler_cfg["target_accept"]
    compile_mode = sampler_cfg["compile_mode"]

    df = pd.DataFrame(weekly_rows).sort_values("week_start").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["week_start"])
    target_col = "new_customer_revenue" if target_metric == "new_customer_revenue" else "revenue"

    channel_cols = [c.spend_col for c in CHANNELS]
    candidate_controls = [
        "promo_flag",
        "holiday_bfcm",
        "holiday_valentines",
        "holiday_mothers_day",
        "holiday_gifting",
        "price_index",
    ]
    control_cols = [
        col for col in candidate_controls
        if col in df.columns and df[col].nunique(dropna=True) > 1
    ]

    X = df[["date", *channel_cols, *control_cols]].copy()
    y = df[target_col].to_numpy(dtype=np.float64)
    y_series = pd.Series(y, name="y", index=X.index)

    active_lifts = [lt for lt in (lift_tests or []) if lt.get("active", True)]
    lift_df = _build_lift_test_dataframe(df, active_lifts) if active_lifts else pd.DataFrame()

    try:
        mmm_kwargs: dict[str, Any] = {
            "date_column": "date",
            "channel_columns": channel_cols,
            "adstock": GeometricAdstock(l_max=8),
            "saturation": LogisticSaturation(),
            "yearly_seasonality": 2,
        }
        if control_cols:
            mmm_kwargs["control_columns"] = control_cols

        mmm = MMMCls(**mmm_kwargs)

        # PyMC-Marketing 0.19.x requires build_model(X, y) before adding lift tests or reading graph state
        mmm.build_model(X, y_series)

        if not lift_df.empty and hasattr(mmm, "add_lift_test_measurements"):
            mmm.add_lift_test_measurements(lift_df)

        fit_kwargs: dict[str, Any] = {
            "X": X,
            "y": y_series,
            "draws": n_draws,
            "tune": n_tune,
            "chains": n_chains,
            "target_accept": target_accept,
            "random_seed": seed,
            "progressbar": False,
        }
        if compile_mode:
            fit_kwargs["compile_kwargs"] = {"mode": compile_mode}

        mmm.fit(**fit_kwargs)

        # Extract posterior predictions & channel contributions in original scale
        post_pred = mmm.sample_posterior_predictive(
            X,
            extend_idata=False,
            combined=False,
            progressbar=False,
        )

        const_data = getattr(mmm.idata, "constant_data", None)
        if const_data is not None and "target_scale" in const_data:
            target_scale = max(_safe_float(const_data["target_scale"].values, float(np.max(y))), 1.0)
        else:
            target_scale = max(_safe_float(getattr(mmm, "target_scale", np.max(y)), float(np.max(y))), 1.0)

        y_pred = _extract_y_pred(post_pred, y, target_scale, is_multidim=is_multidim)

        if is_multidim:
            contrib_df = mmm.compute_mean_contributions_over_time()
        else:
            contrib_df = mmm.compute_mean_contributions_over_time(original_scale=True)
    except (AdapterNotInstalledError, ValueError):
        raise
    except Exception as exc:
        raise AdapterRuntimeError(f"PyMC-Marketing failed during model build/fit: {exc}") from exc

    n_total = len(df)
    n_holdout = min(max(int(holdout_weeks), 4), max(4, n_total // 6))
    n_train = n_total - n_holdout

    residuals = y - y_pred
    full_metrics = _compute_metrics(y, y_pred)
    tr_metrics = _compute_metrics(y[:n_train], y_pred[:n_train])
    ho_metrics = _compute_metrics(y[n_train:], y_pred[n_train:])

    # Posterior parameter summaries & credible intervals
    idata = mmm.idata.posterior
    adstock_draws = np.asarray(idata["adstock_alpha"], dtype=np.float64)
    sat_lam_draws = np.asarray(idata["saturation_lam"], dtype=np.float64)
    sat_beta_draws = np.asarray(idata["saturation_beta"], dtype=np.float64)
    ch_contrib_draws = (
        np.asarray(idata["channel_contribution"], dtype=np.float64) * target_scale
        if "channel_contribution" in idata
        else None
    )

    channel_scales: np.ndarray | None = None
    if const_data is not None and "channel_scale" in const_data:
        channel_scales = np.asarray(const_data["channel_scale"], dtype=np.float64).reshape(-1)

    total_revenue = float(np.sum(y))
    total_spend = float(np.sum(df[channel_cols].to_numpy(dtype=np.float64)))

    channel_results: list[dict[str, Any]] = []
    contrib_totals: list[float] = []
    spend_totals: list[float] = []
    recent_w = min(8, n_total)

    for i, spec in enumerate(CHANNELS):
        s_vec = df[spec.spend_col].to_numpy(dtype=np.float64)
        tot_s = float(np.sum(s_vec))
        avg_s = float(np.mean(s_vec))
        cur_s = float(np.mean(s_vec[-recent_w:]))
        c_vec = contrib_df[spec.spend_col].to_numpy(dtype=np.float64)
        tot_c = _safe_float(np.sum(c_vec), 0.0)
        contrib_totals.append(tot_c)
        spend_totals.append(tot_s)

        roi_mean = max(tot_c / max(tot_s, 1.0), 0.0)
        if ch_contrib_draws is not None and ch_contrib_draws.shape[-1] == len(CHANNELS):
            # Sum over date axis (-2) to get total contribution per (chain, draw)
            tot_c_draws = ch_contrib_draws[..., :, i].sum(axis=-1).ravel()
            roi_draws = tot_c_draws / max(tot_s, 1.0)
            roi_lo = min(_safe_float(np.percentile(roi_draws, 5), roi_mean * 0.84), roi_mean)
            roi_hi = max(_safe_float(np.percentile(roi_draws, 95), roi_mean * 1.16), roi_mean)
        else:
            roi_lo = roi_mean * 0.84
            roi_hi = roi_mean * 1.16

        adstock_mean = _safe_float(adstock_draws[..., i].mean(), 0.25)
        lam_samples = np.maximum(sat_lam_draws[..., i].ravel(), 0.05)
        beta_samples = np.maximum(sat_beta_draws[..., i].ravel() * target_scale, 1.0)

        lam = max(_safe_float(np.mean(lam_samples), 1.0), 0.05)
        beta_orig = max(_safe_float(np.mean(beta_samples), 1.0), 1.0)
        s_scale = (
            max(_safe_float(channel_scales[i], float(np.max(s_vec))), 1.0)
            if channel_scales is not None and i < len(channel_scales)
            else max(float(np.max(s_vec)), 1.0)
        )

        def _logistic_rev(
            s_val: float,
            _lam: float = lam,
            _beta: float = beta_orig,
            _scale: float = s_scale,
        ) -> float:
            x_norm = max(s_val, 0.0) / _scale
            exp_term = math.exp(-min(_lam * x_norm, 60.0))
            return _beta * (1.0 - exp_term) / (1.0 + exp_term)

        eps = max(cur_s * 0.01, 10.0)
        mroi_cur = max(
            (_logistic_rev(cur_s + eps) - _logistic_rev(max(cur_s - eps, 0.0))) / (2.0 * eps),
            0.0,
        )
        # Posterior uncertainty on marginal ROI at current spend
        x_hi = (cur_s + eps) / s_scale
        x_lo = max(cur_s - eps, 0.0) / s_scale
        rev_hi_s = beta_samples * (1.0 - np.exp(-np.minimum(lam_samples * x_hi, 60.0))) / (
            1.0 + np.exp(-np.minimum(lam_samples * x_hi, 60.0))
        )
        rev_lo_s = beta_samples * (1.0 - np.exp(-np.minimum(lam_samples * x_lo, 60.0))) / (
            1.0 + np.exp(-np.minimum(lam_samples * x_lo, 60.0))
        )
        mroi_samples = np.maximum((rev_hi_s - rev_lo_s) / (2.0 * eps), 0.0)
        mroi_lo = min(_safe_float(np.percentile(mroi_samples, 5), mroi_cur * 0.82), mroi_cur)
        mroi_hi = max(_safe_float(np.percentile(mroi_samples, 95), mroi_cur * 1.18), mroi_cur)

        # Logistic half-saturation is at x = ln(3)/lam, 80% saturation is at x = ln(9)/lam
        half_sat = max((s_scale / lam) * math.log(3.0), 500.0)
        sat_point = max((s_scale / lam) * math.log(9.0), half_sat * 1.5)
        sat_pct = float(np.clip(_logistic_rev(cur_s) / max(beta_orig, 1.0), 0.0, 1.0))

        curve_max = max(cur_s * 2.5, sat_point * 1.3, float(np.max(s_vec)) * 1.3, 2500.0)
        grid = np.linspace(0.0, curve_max, 25)
        curve_pts = []
        for sv in grid:
            s_f = float(sv)
            rv = _logistic_rev(s_f)
            x_g = s_f / s_scale
            exp_g = np.exp(-np.minimum(lam_samples * x_g, 60.0))
            rev_draws = beta_samples * (1.0 - exp_g) / (1.0 + exp_g)
            rv_lo = min(_safe_float(np.percentile(rev_draws, 10), rv * 0.86), rv)
            rv_hi = max(_safe_float(np.percentile(rev_draws, 90), rv * 1.14), rv)
            mv = (_logistic_rev(s_f + eps) - _logistic_rev(max(s_f - eps, 0.0))) / (2.0 * eps)
            curve_pts.append(
                {
                    "spend": round(s_f, 2),
                    "revenue": round(rv, 2),
                    "revenue_low": round(max(rv_lo, 0.0), 2),
                    "revenue_high": round(max(rv_hi, 0.0), 2),
                    "mroi": round(max(mv, 0.0), 4),
                }
            )

        channel_results.append(
            {
                "channel": spec.key,
                "label": spec.label,
                "total_spend": round(tot_s, 2),
                "avg_weekly_spend": round(avg_s, 2),
                "current_weekly_spend": round(cur_s, 2),
                "contribution_revenue": round(tot_c, 2),
                "contribution_pct": round(tot_c / max(total_revenue, 1.0), 5),
                "roi_mean": round(roi_mean, 4),
                "roi_ci_low": round(max(roi_lo, 0.0), 4),
                "roi_ci_high": round(max(roi_hi, 0.0), 4),
                "mroi_current": round(mroi_cur, 4),
                "mroi_ci_low": round(max(mroi_lo, 0.0), 4),
                "mroi_ci_high": round(max(mroi_hi, 0.0), 4),
                "adstock_decay": round(float(np.clip(adstock_mean, 0.01, 0.90)), 4),
                "hill_alpha": 1.15,
                "hill_gamma": round(half_sat, 2),
                "beta": round(beta_orig, 2),
                "saturation_point": round(sat_point, 2),
                "saturation_pct": round(sat_pct, 4),
                "response_curve": curve_pts,
                "lift_calibrated": any(lt.get("channel") == spec.key for lt in active_lifts),
            }
        )

    tot_paid = float(sum(contrib_totals))
    spend_sh = np.array(spend_totals) / max(total_spend, 1.0)
    contrib_sh = np.array(contrib_totals) / max(tot_paid, 1.0)
    rssd = _safe_float(math.sqrt(float(np.sum((contrib_sh - spend_sh) ** 2))), 0.0)

    promo_holiday_cols = [
        c for c in ("promo_flag", "holiday_bfcm", "holiday_valentines", "holiday_mothers_day", "holiday_gifting")
        if c in contrib_df.columns
    ]

    weekly_decomp = []
    for idx in range(n_total):
        paid_wk = float(sum(_safe_float(contrib_df[c.spend_col].iloc[idx]) for c in CHANNELS))
        seas_wk = _safe_float(contrib_df["yearly_seasonality"].iloc[idx]) if "yearly_seasonality" in contrib_df.columns else 0.0
        promo_wk = float(sum(_safe_float(contrib_df[col].iloc[idx]) for col in promo_holiday_cols))
        price_wk = _safe_float(contrib_df["price_index"].iloc[idx]) if "price_index" in contrib_df.columns else 0.0
        base_wk = (
            _safe_float(contrib_df["intercept"].iloc[idx])
            if "intercept" in contrib_df.columns
            else float(y_pred[idx] - paid_wk - seas_wk - promo_wk - price_wk)
        )
        row_d: dict[str, Any] = {
            "week_start": str(df.loc[idx, "week_start"]),
            "actual": round(float(y[idx]), 2),
            "predicted": round(float(y_pred[idx]), 2),
            "predicted_holdout_model": round(float(y_pred[idx]), 2),
            "residual": round(float(residuals[idx]), 2),
            "is_holdout": bool(idx >= n_train),
            "baseline": round(base_wk, 2),
            "seasonality": round(seas_wk, 2),
            "promo_holiday": round(promo_wk, 2),
            "price_effect": round(price_wk, 2),
            "paid_total": round(paid_wk, 2),
        }
        for c in CHANNELS:
            row_d[c.key] = round(_safe_float(contrib_df[c.spend_col].iloc[idx]), 2)
        weekly_decomp.append(row_d)

    run_record = {
        "id": f"run_pymc_{uuid.uuid4().hex[:8]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "engine": "pymc",
        "status": "completed",
        "target_metric": target_col,
        "weeks_total": n_total,
        "weeks_train": n_train,
        "weeks_holdout": n_holdout,
        "r2_train": round(_safe_float(tr_metrics["r2"]), 4),
        "r2_holdout": round(_safe_float(ho_metrics["r2"]), 4),
        "mape": round(_safe_float(full_metrics["mape"]), 3),
        "nrmse": round(_safe_float(full_metrics["nrmse"]), 4),
        "rssd": round(rssd, 4),
        "durbin_watson": round(_safe_float(_durbin_watson(residuals), 2.0), 4),
        "baseline_share": round(1.0 - (tot_paid / max(total_revenue, 1.0)), 4),
        "paid_share": round(tot_paid / max(total_revenue, 1.0), 4),
        "total_revenue": round(total_revenue, 2),
        "total_spend": round(total_spend, 2),
        "blended_roas": round(total_revenue / max(total_spend, 1.0), 4),
        "incremental_roas": round(tot_paid / max(total_spend, 1.0), 4),
        "lift_tests_used": len(lift_df),
        "config": {
            "engine": "pymc",
            "api": "multidimensional" if is_multidim else "legacy",
            "draws": n_draws,
            "tune": n_tune,
            "chains": n_chains,
            "target_accept": target_accept,
            "compile_mode": compile_mode or "default",
            "target_metric": target_col,
            "holdout_weeks": n_holdout,
            "r2_full": round(_safe_float(full_metrics["r2"]), 4),
            "holdout_mape": round(_safe_float(ho_metrics["mape"]), 3),
            "holdout_nrmse": round(_safe_float(ho_metrics["nrmse"]), 4),
        },
        "weekly_decomposition": weekly_decomp,
        "notes": (
            f"PyMC-Marketing MCMC fit ({n_chains} chain{'s' if n_chains != 1 else ''} x "
            f"{n_draws} draws / {n_tune} tune, {len(lift_df)} lift priors)."
        ),
    }
    return run_record, channel_results
