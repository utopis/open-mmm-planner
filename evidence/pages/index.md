---
title: AuraGlow Jewelry — Open MMM Planner Overview
---

# AuraGlow Jewelry — Marketing Mix Model Report *(Demo Data)*

> Generated from run `run_58971e55bf` (`builtin` engine) · 134 weekly observations · R² (holdout) = **0.952** · Incremental ROAS = **2.60x**

```sql latest_run
SELECT * FROM mmm.model_runs WHERE id = 'run_58971e55bf';
```

```sql channel_summary
SELECT
    label,
    total_spend,
    contribution_revenue,
    contribution_pct,
    roi_mean,
    roi_ci_low,
    roi_ci_high,
    mroi_current,
    saturation_pct
FROM mmm.channel_results
WHERE run_id = 'run_58971e55bf'
ORDER BY contribution_revenue DESC;
```

## Channel Contribution & ROI Snapshot

| Channel | Total Spend | Incremental Revenue | Share of Rev | ROI (90% CI) | Current mROI | Saturation |
|---|---:|---:|---:|---:|---:|---:|
| Meta Prospecting | $5,677,398 | $13,296,513 | 21.9% | 2.34x (2.07–2.50x) | 1.62x | 55% |
| Google Non-Brand / PMax | $2,745,183 | $6,699,973 | 11.0% | 2.44x (2.05–2.99x) | 2.17x | 45% |
| TikTok Ads | $2,265,609 | $5,302,505 | 8.7% | 2.34x (1.64–2.96x) | 0.93x | 70% |
| Google Brand Search | $1,077,372 | $4,558,871 | 7.5% | 4.23x (2.68–5.37x) | 2.75x | 56% |
| Meta Retargeting | $1,440,563 | $4,025,945 | 6.6% | 2.79x (2.11–3.63x) | 1.73x | 58% |
| Email & SMS | $572,240 | $2,844,377 | 4.7% | 4.97x (2.29–7.52x) | 2.78x | 61% |
| YouTube | $1,308,442 | $2,518,667 | 4.2% | 1.92x (1.69–2.04x) | 1.06x | 64% |

<BarChart data={channel_summary} x=label y=roi_mean title="Channel Incremental ROI" />

## Report Sections
- [Response Curves & Saturation](/mmm/curves)
- [Budget Planner & Scenarios](/mmm/plan)
- [Model Diagnostics & Audit](/mmm/diagnostics)
