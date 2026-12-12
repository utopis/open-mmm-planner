---
title: Budget Planner & Recommended Split
---

# Budget Planner (`/mmm/plan`)

```sql saved_plans
SELECT
    name,
    period_weeks,
    total_budget,
    objective,
    expected_revenue_p10,
    expected_revenue_p50,
    expected_revenue_p90,
    expected_lift_pct
FROM mmm.budget_plans
ORDER BY created_at DESC;
```

## Latest Saved Plan: Q1 Growth Push (+20% Profit-Optimized)

- **Budget (4 weeks):** $769,600 (profit objective)
- **Expected Incremental Revenue (P10 / P50 / P90):** $1,563,338 / **$1,699,530** / $1,823,041
- **Reallocation Lift vs Current Mix:** $-64,403 (-3.6%)

| Channel | Current Spend | Recommended Spend | Shift | Expected Rev (P50) | Post-Opt mROI |
|---|---:|---:|---:|---:|---:|
| Meta Prospecting | $236,978 | $257,112 | -9.6% | $570,258 | 1.47x |
| Google Non-Brand / PMax | $80,999 | $117,336 | +20.7% | $270,597 | 1.47x |
| TikTok Ads | $129,736 | $94,545 | -39.3% | $218,007 | 1.47x |
| Google Brand Search | $42,616 | $63,925 | +25.0% | $218,676 | 1.54x |
| Meta Retargeting | $60,496 | $68,504 | -5.6% | $172,640 | 1.47x |
| Email & SMS | $25,951 | $39,167 | +25.8% | $145,376 | 1.47x |
| YouTube | $64,579 | $50,421 | -34.9% | $103,976 | 1.47x |


<DataTable data={saved_plans} />
