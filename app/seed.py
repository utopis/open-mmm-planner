"""Deterministic demo dataset generator for an 8-figure DTC waterproof jewelry brand.

Run directly via:
    uv run python -m app.seed
"""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np

from app.config import CHANNELS, get_default_margin
from app.db import Database
from app.models.builtin_mmm import (
    fit_builtin_mmm,
    geometric_adstock,
    hill_mroi,
    hill_saturation,
)

DEMO_SEED = 42
DEMO_WEEKS = 134  # ~2.57 years of weekly data (May 2024 - Dec 2026)

# Ground-truth adstock & Hill saturation parameters for AuraGlow Waterproof Jewelry (~$21M/yr run-rate)
GROUND_TRUTH_PARAMS: dict[str, dict[str, float]] = {
    "meta_prospecting": {
        "adstock": 0.38,
        "alpha": 1.65,
        "gamma": 56000.0,
        "beta": 248000.0,
    },
    "meta_retargeting": {
        "adstock": 0.22,
        "alpha": 1.90,
        "gamma": 10500.0,
        "beta": 64000.0,
    },
    "tiktok": {
        "adstock": 0.30,
        "alpha": 1.45,
        "gamma": 26500.0,
        "beta": 122000.0,
    },
    "google_brand": {
        "adstock": 0.12,
        "alpha": 2.05,
        "gamma": 7800.0,
        "beta": 58000.0,
    },
    "google_nonbrand_pmax": {
        "adstock": 0.26,
        "alpha": 1.55,
        "gamma": 28000.0,
        "beta": 120000.0,
    },
    "youtube": {
        "adstock": 0.50,
        "alpha": 1.35,
        "gamma": 18500.0,
        "beta": 66000.0,
    },
    "email_sms": {
        "adstock": 0.14,
        "alpha": 1.85,
        "gamma": 5200.0,
        "beta": 62000.0,
    },
}


def _holiday_flags(week_start: date) -> tuple[int, int, int, int, int, str]:
    """Return (promo_flag, bfcm, valentines, mothers_day, holiday_gifting, promo_name)."""
    m, d = week_start.month, week_start.day
    bfcm = 1 if (m == 11 and 20 <= d <= 30) else 0
    valentines = 1 if (m == 2 and 1 <= d <= 14) else 0
    mothers_day = 1 if (m == 5 and 1 <= d <= 12) else 0
    gifting = 1 if (m == 12 and 1 <= d <= 18) else 0

    promo_flag = 0
    promo_name = ""
    if bfcm:
        promo_flag = 1
        promo_name = "BFCM Sitewide 25% Off"
    elif valentines:
        promo_flag = 1
        promo_name = "Valentine's Waterproof Gift Set"
    elif mothers_day:
        promo_flag = 1
        promo_name = "Mother's Day Bundle Drop"
    elif gifting:
        promo_flag = 1
        promo_name = "Holiday Gifting Cut-Off"
    elif m == 7 and 8 <= d <= 20:
        promo_flag = 1
        promo_name = "Summer Waterproof Flash Sale"
    elif m == 9 and 1 <= d <= 7:
        promo_flag = 1
        promo_name = "Labor Day Vault Event"

    return promo_flag, bfcm, valentines, mothers_day, gifting, promo_name


def generate_demo_dataset(
    n_weeks: int = DEMO_WEEKS, seed: int = DEMO_SEED
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate deterministic weekly dataset + ground truth recovery targets."""
    rng = np.random.default_rng(seed)
    # 134 Mondays ending 2026-12-07
    end_monday = date(2026, 12, 7)
    start_monday = end_monday - timedelta(weeks=n_weeks - 1)
    dates = [start_monday + timedelta(weeks=i) for i in range(n_weeks)]

    t = np.arange(n_weeks, dtype=np.float64)
    year_phase = 2.0 * math.pi * t / 52.1775
    growth = np.linspace(0.84, 1.18, n_weeks)

    # Generate realistic, varied channel spend with flighting, tests, and Q4 ramps
    # Strong spend variation is essential for real-world MMM identifiability.
    q4_boost = np.array([1.55 if d.month == 11 and d.day >= 18 else (1.28 if d.month == 12 and d.day <= 18 else 1.0) for d in dates])
    vday_boost = np.array([1.22 if d.month == 2 and d.day <= 14 else 1.0 for d in dates])
    mom_boost = np.array([1.20 if d.month == 5 and d.day <= 12 else 1.0 for d in dates])
    event_mult = q4_boost * vday_boost * mom_boost

    # Independent wave/flighting patterns per channel so channels are NOT collinear
    meta_prosp = (
        39000.0
        * growth
        * event_mult
        * (1.0 + 0.28 * np.sin(0.21 * t + 0.3) + 0.16 * np.cos(0.47 * t))
        * rng.lognormal(0.0, 0.14, n_weeks)
    )
    # Deliberate holdout / scale-up tests on Meta Prospecting
    meta_prosp[32:36] *= 0.55
    meta_prosp[88:94] *= 1.38

    meta_retarg = (
        10500.0
        * growth
        * (0.7 + 0.3 * event_mult)
        * (1.0 + 0.32 * np.cos(0.29 * t + 1.1))
        * rng.lognormal(0.0, 0.18, n_weeks)
    )
    meta_retarg[50:55] *= 1.55  # Over-spending retargeting test
    meta_retarg[102:107] *= 0.48

    tiktok = (
        15500.0
        * np.linspace(0.55, 1.45, n_weeks)
        * event_mult
        * (1.0 + 0.38 * np.sin(0.33 * t + 2.0))
        * rng.lognormal(0.0, 0.22, n_weeks)
    )
    tiktok[18:22] *= 0.30  # Creative pause
    tiktok[96:101] *= 1.45

    google_brand = (
        7600.0
        * growth
        * (0.65 + 0.35 * event_mult)
        * (1.0 + 0.25 * np.sin(0.39 * t + 0.7))
        * rng.lognormal(0.0, 0.16, n_weeks)
    )
    google_brand[60:64] *= 0.45
    google_brand[112:116] *= 1.50

    google_pmax = (
        19500.0
        * growth
        * event_mult
        * (1.0 + 0.26 * np.cos(0.19 * t + 2.4) + 0.15 * np.sin(0.52 * t))
        * rng.lognormal(0.0, 0.15, n_weeks)
    )
    google_pmax[40:45] *= 0.58
    google_pmax[76:81] *= 1.42

    # YouTube is pulsed (flighting on/off like a real 8-figure DTC brand testing upper funnel)
    yt_flights = np.where((np.sin(0.16 * t - 0.4) > -0.35), 1.0, 0.18)
    youtube = (
        12500.0
        * growth
        * yt_flights
        * (0.75 + 0.25 * event_mult)
        * rng.lognormal(0.0, 0.20, n_weeks)
    )
    youtube[82:88] *= 1.65

    email_sms = (
        5000.0
        * growth
        * (0.80 + 0.45 * (q4_boost > 1.0))
        * (1.0 + 0.22 * np.sin(0.43 * t + 1.5))
        * rng.lognormal(0.0, 0.14, n_weeks)
    )

    spend_dict = {
        "meta_prospecting": np.round(np.maximum(meta_prosp, 4000.0), 2),
        "meta_retargeting": np.round(np.maximum(meta_retarg, 1500.0), 2),
        "tiktok": np.round(np.maximum(tiktok, 1200.0), 2),
        "google_brand": np.round(np.maximum(google_brand, 1200.0), 2),
        "google_nonbrand_pmax": np.round(np.maximum(google_pmax, 3000.0), 2),
        "youtube": np.round(np.maximum(youtube, 600.0), 2),
        "email_sms": np.round(np.maximum(email_sms, 1400.0), 2),
    }

    # Price index (minor MSRP increase mid-2025, promotional dips during BFCM/flash sales)
    price_index = np.ones(n_weeks, dtype=np.float64)
    price_index[62:] = 1.035  # 3.5% MSRP adjustment on hero waterproof cuffs & chains
    promo_flags = np.zeros(n_weeks, dtype=int)
    bfcm_flags = np.zeros(n_weeks, dtype=int)
    val_flags = np.zeros(n_weeks, dtype=int)
    mom_flags = np.zeros(n_weeks, dtype=int)
    gift_flags = np.zeros(n_weeks, dtype=int)
    promo_names: list[str] = []

    for i, d in enumerate(dates):
        pf, bf, vf, mf, gf, pname = _holiday_flags(d)
        promo_flags[i] = pf
        bfcm_flags[i] = bf
        val_flags[i] = vf
        mom_flags[i] = mf
        gift_flags[i] = gf
        promo_names.append(pname)
        if bf:
            price_index[i] *= 0.88
        elif pf:
            price_index[i] *= 0.94
        else:
            price_index[i] *= float(rng.normal(1.0, 0.008))
    price_index = np.round(price_index, 4)

    # True baseline + seasonality + holidays + price elasticity
    baseline = 138000.0 + 36000.0 * (t / (n_weeks - 1))
    seasonality = (
        18000.0 * np.sin(year_phase - 0.6)
        + 14000.0 * np.cos(year_phase - 0.4)
        + 7500.0 * np.sin(2.0 * year_phase + 0.3)
        - 5500.0 * np.cos(2.0 * year_phase)
    )
    event_lift = (
        28000.0 * promo_flags
        + 148000.0 * bfcm_flags
        + 52000.0 * val_flags
        + 46000.0 * mom_flags
        + 41000.0 * gift_flags
    )
    price_effect = -115000.0 * (price_index - 1.0)

    # True channel incremental contributions via geometric adstock + Hill saturation
    true_contribs: dict[str, np.ndarray] = {}
    media_total = np.zeros(n_weeks, dtype=np.float64)
    ground_truth_rows: list[dict[str, Any]] = []

    for spec in CHANNELS:
        params = GROUND_TRUTH_PARAMS[spec.key]
        s_vec = spend_dict[spec.key]
        ad = geometric_adstock(s_vec, params["adstock"])
        sat = hill_saturation(ad, params["alpha"], params["gamma"])
        contrib = params["beta"] * sat
        true_contribs[spec.key] = contrib
        media_total += contrib

        tot_s = float(np.sum(s_vec))
        tot_c = float(np.sum(contrib))
        cur_s = float(np.mean(s_vec[-8:]))
        true_mroi = hill_mroi(cur_s, params["beta"], params["alpha"], params["gamma"])
        ground_truth_rows.append(
            {
                "channel": spec.key,
                "true_adstock": params["adstock"],
                "true_hill_alpha": params["alpha"],
                "true_hill_gamma": params["gamma"],
                "true_beta": params["beta"],
                "true_total_contribution": round(tot_c, 2),
                "true_roi": round(tot_c / max(tot_s, 1.0), 4),
                "true_mroi": round(true_mroi, 4),
            }
        )

    signal = baseline + seasonality + event_lift + price_effect + media_total
    # Realistic ~3.2% observation noise
    noise = rng.normal(0.0, 0.032 * signal)
    revenue = np.round(np.maximum(signal + noise, 50000.0), 2)

    # New-customer revenue (~54-62% of total, higher during prospecting pushes & BFCM)
    nc_share = np.clip(
        0.56
        + 0.05 * (bfcm_flags | val_flags)
        + rng.normal(0.0, 0.018, n_weeks),
        0.46,
        0.72,
    )
    new_customer_revenue = np.round(revenue * nc_share, 2)

    # Average order value ~$84 adjusted by price index
    aov = 84.0 * price_index * rng.normal(1.0, 0.02, n_weeks)
    orders = np.maximum(np.round(revenue / aov).astype(int), 100)
    email_sends = np.round(spend_dict["email_sms"] * rng.uniform(105.0, 130.0, n_weeks)).astype(int)

    weekly_rows: list[dict[str, Any]] = []
    for i, d in enumerate(dates):
        weekly_rows.append(
            {
                "week_start": d.isoformat(),
                "revenue": float(revenue[i]),
                "new_customer_revenue": float(new_customer_revenue[i]),
                "orders": int(orders[i]),
                "spend_meta_prospecting": float(spend_dict["meta_prospecting"][i]),
                "spend_meta_retargeting": float(spend_dict["meta_retargeting"][i]),
                "spend_tiktok": float(spend_dict["tiktok"][i]),
                "spend_google_brand": float(spend_dict["google_brand"][i]),
                "spend_google_nonbrand_pmax": float(spend_dict["google_nonbrand_pmax"][i]),
                "spend_youtube": float(spend_dict["youtube"][i]),
                "spend_email_sms": float(spend_dict["email_sms"][i]),
                "email_sms_sends": int(email_sends[i]),
                "promo_flag": int(promo_flags[i]),
                "promo_name": promo_names[i],
                "holiday_bfcm": int(bfcm_flags[i]),
                "holiday_valentines": int(val_flags[i]),
                "holiday_mothers_day": int(mom_flags[i]),
                "holiday_gifting": int(gift_flags[i]),
                "price_index": float(price_index[i]),
                "is_demo": 1,
            }
        )

    return weekly_rows, ground_truth_rows


def seed_demo_database(db: Database | None = None) -> dict[str, Any]:
    """Reset database to deterministic demo data, seed lift tests, fit MMM, and seed plans."""
    from app.evidence_export import export_evidence_pages
    from app.optimizer import optimize_budget

    database = db or Database()
    database.clear_all_for_reset()

    weekly_rows, gt_rows = generate_demo_dataset()
    database.replace_weekly_data(weekly_rows, is_demo=True)
    database.save_ground_truth(gt_rows)
    database.set_meta("brand_name", "AuraGlow Jewelry")
    database.set_meta("last_seeded_at", datetime.now(timezone.utc).isoformat())

    gt_map = {g["channel"]: g for g in gt_rows}

    # Seed 2 realistic geo-holdout incrementality tests calibrated close to true lift
    now_iso = datetime.now(timezone.utc).isoformat()
    seed_lifts = [
        {
            "id": "lift_meta_geo_q3",
            "created_at": now_iso,
            "channel": "meta_prospecting",
            "test_name": "Q3 12-DMA Geo Holdout — Meta Prospecting",
            "test_type": "geo_holdout",
            "start_date": "2026-07-06",
            "end_date": "2026-08-03",
            "spend_delta": 64000.0,
            "incremental_revenue": round(64000.0 * gt_map["meta_prospecting"]["true_roi"] * 1.02, 2),
            "measured_roi": round(gt_map["meta_prospecting"]["true_roi"] * 1.02, 2),
            "roi_std_error": 0.24,
            "confidence_level": 0.90,
            "active": True,
            "notes": "Matched-market geo holdout across 12 treatment vs 12 control DMAs (4 weeks).",
        },
        {
            "id": "lift_yt_geo_q2",
            "created_at": now_iso,
            "channel": "youtube",
            "test_name": "Spring Upper-Funnel Geo Lift — YouTube",
            "test_type": "geo_holdout",
            "start_date": "2026-04-06",
            "end_date": "2026-05-04",
            "spend_delta": 38000.0,
            "incremental_revenue": round(38000.0 * gt_map["youtube"]["true_roi"] * 0.98, 2),
            "measured_roi": round(gt_map["youtube"]["true_roi"] * 0.98, 2),
            "roi_std_error": 0.28,
            "confidence_level": 0.90,
            "active": True,
            "notes": "Geo-lift test verifying upper-funnel YouTube halo effect with 2-week cooldown.",
        },
    ]
    for lt in seed_lifts:
        database.create_lift_test(lt)

    # Run built-in MMM on seeded data
    run_record, channel_results = fit_builtin_mmm(
        weekly_rows=weekly_rows,
        lift_tests=seed_lifts,
        target_metric="revenue",
        holdout_weeks=16,
        n_bootstrap=60,
        seed=DEMO_SEED,
    )
    database.save_model_run(run_record, channel_results)
    full_run = database.get_latest_model_run(run_record["id"])
    assert full_run is not None

    # Seed 2 saved budget plans for instant scenario comparison
    margin = get_default_margin()
    cur_monthly = sum(c["current_weekly_spend"] for c in full_run["channels"]) * 4.0
    for plan_name, budget_mult, obj in [
        ("Current Budget Reallocation (4-Wk Efficiency)", 1.0, "revenue"),
        ("Q1 Growth Push (+20% Profit-Optimized)", 1.20, "profit"),
    ]:
        plan_res = optimize_budget(
            model_run=full_run,
            total_budget=round(cur_monthly * budget_mult, -2),
            period_weeks=4,
            objective=obj,
            contribution_margin=margin,
            constraints=None,
            name=plan_name,
        )
        plan_res["id"] = f"plan_{uuid.uuid4().hex[:8]}"
        database.save_budget_plan(plan_res)

    # Export static Evidence.dev Markdown report pages
    export_evidence_pages(full_run, database.list_budget_plans(), gt_rows)

    return {
        "weeks_seeded": len(weekly_rows),
        "run_id": run_record["id"],
        "r2_train": run_record["r2_train"],
        "r2_holdout": run_record["r2_holdout"],
        "incremental_roas": run_record["incremental_roas"],
    }


if __name__ == "__main__":
    summary = seed_demo_database()
    print(
        f"Seeded {summary['weeks_seeded']} weeks of demo data | "
        f"run={summary['run_id']} | R2(train)={summary['r2_train']} | "
        f"R2(holdout)={summary['r2_holdout']} | iROAS={summary['incremental_roas']}x"
    )
