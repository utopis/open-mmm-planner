---
title: Response Curves & Marginal ROI
---

# Channel Response Curves & Saturation (`/mmm/curves`)

```sql curves_query
SELECT
    channel,
    label,
    current_weekly_spend,
    mroi_current,
    hill_alpha,
    hill_gamma,
    saturation_point,
    saturation_pct,
    adstock_decay
FROM mmm.channel_results
WHERE run_id = 'run_94d1a0e44c'
ORDER BY mroi_current DESC;
```

| Channel | Current Spend | Marginal ROI (mROI) | Half-Sat (Gamma) | 80% Saturation Point | Current Saturation | Adstock Decay |
|---|---:|---:|---:|---:|---:|---:|
| Meta Prospecting | $59,244/wk | 1.62x | $52,219/wk | $125,248/wk | 55% | 0.37 |
| Google Non-Brand / PMax | $20,250/wk | 2.17x | $23,338/wk | $57,222/wk | 45% | 0.29 |
| TikTok Ads | $32,434/wk | 0.93x | $18,867/wk | $46,409/wk | 70% | 0.30 |
| Google Brand Search | $10,654/wk | 2.75x | $8,998/wk | $22,070/wk | 56% | 0.11 |
| Meta Retargeting | $15,124/wk | 1.73x | $12,347/wk | $30,134/wk | 58% | 0.20 |
| Email & SMS | $6,488/wk | 2.78x | $4,914/wk | $12,028/wk | 61% | 0.15 |
| YouTube | $16,145/wk | 1.06x | $11,141/wk | $26,792/wk | 64% | 0.49 |

<BarChart data={curves_query} x=label y=mroi_current title="Marginal ROI at Current Weekly Spend" />
