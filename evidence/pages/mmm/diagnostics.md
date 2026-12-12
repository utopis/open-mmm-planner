---
title: Model Diagnostics & Sanity Checks
---

# Model Diagnostics (`/mmm/diagnostics`)

```sql diagnostics_history
SELECT
    id,
    created_at,
    engine,
    r2_train,
    r2_holdout,
    mape,
    nrmse,
    rssd,
    durbin_watson,
    lift_tests_used
FROM mmm.model_runs
ORDER BY created_at DESC;
```

| Metric | Value | Target Guideline |
|---|---:|---|
| Train R² | 0.9675 | > 0.85 |
| Holdout R² (last 16w) | 0.9516 | > 0.75 |
| MAPE | 2.36% | < 10% |
| NRMSE | 0.0282 | < 0.12 |
| Decomposition RSSD | 0.0743 | < 0.25 |
| Durbin-Watson | 1.762 | 1.5 – 2.5 |

## Demo Ground-Truth Recovery Check

| Channel | True ROI | Fitted ROI | True Adstock | Fitted Adstock |
|---|---:|---:|---:|---:|
| Meta Prospecting | 2.20x | 2.34x | 0.38 | 0.37 |
| Google Non-Brand / PMax | 2.17x | 2.44x | 0.26 | 0.29 |
| TikTok Ads | 2.34x | 2.34x | 0.30 | 0.30 |
| Google Brand Search | 3.55x | 4.23x | 0.12 | 0.11 |
| Meta Retargeting | 2.94x | 2.79x | 0.22 | 0.20 |
| Email & SMS | 5.79x | 4.97x | 0.14 | 0.15 |
| YouTube | 1.86x | 1.92x | 0.50 | 0.49 |

> **Honest Limits:** MMM requires 2+ years of weekly data with real spend variation. Treat outputs as directional monthly/quarterly budget guidance — keep ad-platform reporting for day-to-day creative & bidding optimization.
