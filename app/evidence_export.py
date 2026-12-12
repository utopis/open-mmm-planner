"""Export latest MMM run as Evidence.dev-compatible static Markdown pages with SQL blocks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.config import EVIDENCE_DIR, PROJECT_ROOT, get_brand_name


def _fmt_usd(val: float) -> str:
    return f"${val:,.0f}"


def _rel_or_abs(p: Path) -> str:
    try:
        return str(p.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(p)


def export_evidence_pages(
    model_run: dict[str, Any],
    budget_plans: list[dict[str, Any]] | None = None,
    ground_truth: list[dict[str, Any]] | None = None,
    output_dir: Path | None = None,
) -> list[str]:
    """Write Evidence.dev config + Markdown pages under ./evidence/pages/."""
    pages_dir = output_dir or EVIDENCE_DIR
    mmm_dir = pages_dir / "mmm"
    evidence_root = pages_dir.parent
    sources_dir = evidence_root / "sources" / "mmm"

    mmm_dir.mkdir(parents=True, exist_ok=True)
    sources_dir.mkdir(parents=True, exist_ok=True)

    brand = get_brand_name()
    run_id = model_run["id"]
    channels = model_run["channels"]
    plans = budget_plans or []
    gt_map = {g["channel"]: g for g in (ground_truth or [])}
    demo_tag = " *(Demo Data)*" if gt_map else ""

    # Evidence config & SQLite source connection
    (evidence_root / "evidence.config.yaml").write_text(
        "plugins:\n"
        "  components:\n"
        "    '@evidence-dev/core-components': {}\n"
        "  datasources:\n"
        "    '@evidence-dev/sqlite': {}\n",
        encoding="utf-8",
    )
    (sources_dir / "connection.yaml").write_text(
        "name: mmm\n"
        "type: sqlite\n"
        "options:\n"
        "  filename: ../../../data/mmm.db\n",
        encoding="utf-8",
    )

    written: list[str] = []

    # 1. Overview page (evidence/pages/index.md)
    ch_rows_md = "\n".join(
        f"| {c['label']} | {_fmt_usd(c['total_spend'])} | {_fmt_usd(c['contribution_revenue'])} "
        f"| {c['contribution_pct']*100:.1f}% | {c['roi_mean']:.2f}x ({c['roi_ci_low']:.2f}–{c['roi_ci_high']:.2f}x) "
        f"| {c['mroi_current']:.2f}x | {c['saturation_pct']*100:.0f}% |"
        for c in channels
    )

    index_md = f"""---
title: {brand} — Open MMM Planner Overview
---

# {brand} — Marketing Mix Model Report{demo_tag}

> Generated from run `{run_id}` (`{model_run['engine']}` engine) · {model_run['weeks_total']} weekly observations · R² (holdout) = **{model_run['r2_holdout']:.3f}** · Incremental ROAS = **{model_run['incremental_roas']:.2f}x**

```sql latest_run
SELECT * FROM mmm.model_runs WHERE id = '{run_id}';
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
WHERE run_id = '{run_id}'
ORDER BY contribution_revenue DESC;
```

## Channel Contribution & ROI Snapshot

| Channel | Total Spend | Incremental Revenue | Share of Rev | ROI (90% CI) | Current mROI | Saturation |
|---|---:|---:|---:|---:|---:|---:|
{ch_rows_md}

<BarChart data={{channel_summary}} x=label y=roi_mean title="Channel Incremental ROI" />

## Report Sections
- [Response Curves & Saturation](/mmm/curves)
- [Budget Planner & Scenarios](/mmm/plan)
- [Model Diagnostics & Audit](/mmm/diagnostics)
"""
    p_index = pages_dir / "index.md"
    p_index.write_text(index_md, encoding="utf-8")
    written.append(_rel_or_abs(p_index))

    # 2. Response curves page (evidence/pages/mmm/curves.md)
    curve_rows_md = "\n".join(
        f"| {c['label']} | {_fmt_usd(c['current_weekly_spend'])}/wk | {c['mroi_current']:.2f}x "
        f"| {_fmt_usd(c['hill_gamma'])}/wk | {_fmt_usd(c['saturation_point'])}/wk | {c['saturation_pct']*100:.0f}% | {c['adstock_decay']:.2f} |"
        for c in channels
    )
    curves_md = f"""---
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
WHERE run_id = '{run_id}'
ORDER BY mroi_current DESC;
```

| Channel | Current Spend | Marginal ROI (mROI) | Half-Sat (Gamma) | 80% Saturation Point | Current Saturation | Adstock Decay |
|---|---:|---:|---:|---:|---:|---:|
{curve_rows_md}

<BarChart data={{curves_query}} x=label y=mroi_current title="Marginal ROI at Current Weekly Spend" />
"""
    p_curves = mmm_dir / "curves.md"
    p_curves.write_text(curves_md, encoding="utf-8")
    written.append(_rel_or_abs(p_curves))

    # 3. Budget Plan page (evidence/pages/mmm/plan.md)
    plan_section = "_No saved budget plans yet._"
    if plans:
        top_plan = plans[0]
        alloc_md = "\n".join(
            f"| {a['label']} | {_fmt_usd(a['current_spend'])} | {_fmt_usd(a['recommended_spend'])} "
            f"| {a['delta_pct']:+.1f}% | {_fmt_usd(a['expected_revenue'])} | {a['expected_mroi']:.2f}x |"
            for a in top_plan["allocations"]
        )
        plan_section = f"""## Latest Saved Plan: {top_plan['name']}

- **Budget ({top_plan['period_weeks']} weeks):** {_fmt_usd(top_plan['total_budget'])} ({top_plan['objective']} objective)
- **Expected Incremental Revenue (P10 / P50 / P90):** {_fmt_usd(top_plan['expected_revenue_p10'])} / **{_fmt_usd(top_plan['expected_revenue_p50'])}** / {_fmt_usd(top_plan['expected_revenue_p90'])}
- **Reallocation Lift vs Current Mix:** {_fmt_usd(top_plan['expected_lift_revenue'])} ({top_plan['expected_lift_pct']:+.1f}%)

| Channel | Current Spend | Recommended Spend | Shift | Expected Rev (P50) | Post-Opt mROI |
|---|---:|---:|---:|---:|---:|
{alloc_md}
"""

    plan_md = f"""---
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

{plan_section}

<DataTable data={{saved_plans}} />
"""
    p_plan = mmm_dir / "plan.md"
    p_plan.write_text(plan_md, encoding="utf-8")
    written.append(_rel_or_abs(p_plan))

    # 4. Diagnostics page (evidence/pages/mmm/diagnostics.md)
    gt_section = ""
    if gt_map:
        gt_lines = []
        for c in channels:
            g = gt_map.get(c["channel"])
            if g:
                gt_lines.append(
                    f"| {c['label']} | {g['true_roi']:.2f}x | {c['roi_mean']:.2f}x "
                    f"| {g['true_adstock']:.2f} | {c['adstock_decay']:.2f} |"
                )
        gt_section = (
            "\n## Demo Ground-Truth Recovery Check\n\n"
            "| Channel | True ROI | Fitted ROI | True Adstock | Fitted Adstock |\n"
            "|---|---:|---:|---:|---:|\n"
            + "\n".join(gt_lines)
            + "\n"
        )

    diag_md = f"""---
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
| Train R² | {model_run['r2_train']:.4f} | > 0.85 |
| Holdout R² (last {model_run['weeks_holdout']}w) | {model_run['r2_holdout']:.4f} | > 0.75 |
| MAPE | {model_run['mape']:.2f}% | < 10% |
| NRMSE | {model_run['nrmse']:.4f} | < 0.12 |
| Decomposition RSSD | {model_run['rssd']:.4f} | < 0.25 |
| Durbin-Watson | {model_run['durbin_watson']:.3f} | 1.5 – 2.5 |
{gt_section}
> **Honest Limits:** MMM requires 2+ years of weekly data with real spend variation. Treat outputs as directional monthly/quarterly budget guidance — keep ad-platform reporting for day-to-day creative & bidding optimization.
"""
    p_diag = mmm_dir / "diagnostics.md"
    p_diag.write_text(diag_md, encoding="utf-8")
    written.append(_rel_or_abs(p_diag))

    return written
