import { useCallback, useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BookmarkPlus, Play, RotateCcw, Trash2 } from 'lucide-react';
import { api, fmtPct, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import { KpiCard } from '../components/KpiCard';
import { LimitsBanner } from '../components/LimitsBanner';
import type { BudgetPlan, ChannelResult, PlanAllocation } from '../types';

function buildDefaultBounds(chs: ChannelResult[], weeks: number): Record<string, { min: number; max: number }> {
  const out: Record<string, { min: number; max: number }> = {};
  for (const c of chs) {
    const cur = c.current_weekly_spend * weeks;
    out[c.channel] = {
      min: Math.round((cur * 0.4) / 100) * 100,
      max: Math.max(Math.round((cur * 2.1) / 100) * 100, 1000),
    };
  }
  return out;
}

export function PlannerPage() {
  const [channels, setChannels] = useState<ChannelResult[]>([]);
  const [totalBudget, setTotalBudget] = useState<number>(520000);
  const [periodWeeks, setPeriodWeeks] = useState<number>(4);
  const [objective, setObjective] = useState<'revenue' | 'profit'>('revenue');
  const [margin, setMargin] = useState<number>(0.68);
  const [planName, setPlanName] = useState<string>('');
  const [bounds, setBounds] = useState<Record<string, { min: number; max: number }>>({});
  const [activePlan, setActivePlan] = useState<BudgetPlan | null>(null);
  const [savedPlans, setSavedPlans] = useState<BudgetPlan[]>([]);
  const [loading, setLoading] = useState(true);
  const [optimizing, setOptimizing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const initialize = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [modelRes, plansRes, healthRes] = await Promise.all([
        api.modelResults(),
        api.plans(),
        api.health(),
      ]);
      const chs = modelRes.run.channels;
      const defaultMargin = healthRes.default_contribution_margin || 0.68;
      setChannels(chs);
      setSavedPlans(plansRes.plans);
      setMargin(defaultMargin);

      const cur4w = Math.max(
        10000,
        Math.round((chs.reduce((s, c) => s + c.current_weekly_spend, 0) * 4) / 1000) * 1000,
      );
      setTotalBudget(cur4w);

      const initBounds = buildDefaultBounds(chs, 4);
      setBounds(initBounds);

      const opt = await api.optimizePlan({
        total_budget: cur4w,
        period_weeks: 4,
        objective: 'revenue',
        contribution_margin: defaultMargin,
        constraints: initBounds,
        save: false,
      });
      setActivePlan(opt.plan);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to initialize budget planner');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void initialize();
  }, [initialize]);

  const handlePeriodChange = (nextWeeks: number) => {
    const ratio = nextWeeks / Math.max(periodWeeks, 1);
    setPeriodWeeks(nextWeeks);
    setTotalBudget((prev) => Math.max(10000, Math.round((prev * ratio) / 1000) * 1000));
    setBounds((prev) => {
      const scaled: Record<string, { min: number; max: number }> = {};
      for (const [k, v] of Object.entries(prev)) {
        const nextMin = Math.max(0, Math.round((v.min * ratio) / 100) * 100);
        const nextMax = Math.max(nextMin + 100, Math.round((v.max * ratio) / 100) * 100);
        scaled[k] = { min: nextMin, max: nextMax };
      }
      return scaled;
    });
  };

  const handleResetGuardrails = () => {
    setBounds(buildDefaultBounds(channels, periodWeeks));
    const curPeriod = Math.max(
      10000,
      Math.round((channels.reduce((s, c) => s + c.current_weekly_spend, 0) * periodWeeks) / 1000) * 1000,
    );
    setTotalBudget(curPeriod);
  };

  const handleLoadScenario = (plan: BudgetPlan) => {
    setActivePlan(plan);
    setTotalBudget(Math.round(plan.total_budget));
    setPeriodWeeks(plan.period_weeks);
    setObjective(plan.objective);
    setMargin(plan.contribution_margin);
    if (plan.constraints && Object.keys(plan.constraints).length > 0) {
      setBounds(plan.constraints);
    }
    setNotice(`Loaded saved scenario "${plan.name}".`);
    setError(null);
  };

  const runOptimize = async (save = false) => {
    setError(null);
    setNotice(null);
    if (!Number.isFinite(totalBudget) || totalBudget <= 0) {
      setError('Total budget must be greater than $0.');
      return;
    }
    for (const [chKey, b] of Object.entries(bounds)) {
      if (b.min > b.max) {
        const label = channels.find((c) => c.channel === chKey)?.label ?? chKey;
        setError(`Invalid guardrail for ${label}: minimum spend cannot exceed maximum spend.`);
        return;
      }
    }
    if (save) setSaving(true);
    else setOptimizing(true);
    try {
      const res = await api.optimizePlan({
        total_budget: totalBudget,
        period_weeks: periodWeeks,
        objective,
        contribution_margin: margin,
        constraints: bounds,
        save,
        name: save && planName.trim() ? planName.trim() : undefined,
      });
      setActivePlan(res.plan);
      if (save) {
        setPlanName('');
        const list = await api.plans();
        setSavedPlans(list.plans);
        setNotice(`Saved scenario "${res.plan.name}".`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Optimization failed');
    } finally {
      setOptimizing(false);
      setSaving(false);
    }
  };

  const handleDeletePlan = async (id: string) => {
    setDeletingId(id);
    setError(null);
    setNotice(null);
    try {
      await api.deletePlan(id);
      setSavedPlans((prev) => prev.filter((p) => p.id !== id));
      setNotice('Deleted saved scenario.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete scenario');
    } finally {
      setDeletingId(null);
    }
  };

  if (loading && !activePlan) {
    return (
      <div className="card p-10 text-center text-sm text-obsidian-muted">
        Initializing budget optimizer &amp; scenarios...
      </div>
    );
  }
  if (error && !activePlan && channels.length === 0) {
    return (
      <div className="card p-6 border-rose-500/40 bg-rose-500/5 flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-rose-700 dark:text-rose-300">{error}</div>
        <button type="button" onClick={() => void initialize()} className="btn-secondary text-xs">
          Retry
        </button>
      </div>
    );
  }

  const baseWeeklySum = channels.reduce((s, c) => s + c.current_weekly_spend, 0) || 120000;
  const sliderMin = Math.max(10000, Math.round((baseWeeklySum * periodWeeks * 0.25) / 10000) * 10000);
  const sliderMax = Math.max(
    totalBudget,
    Math.round((baseWeeklySum * periodWeeks * 2.5) / 10000) * 10000,
    500000,
  );

  const chartData = (activePlan?.allocations ?? []).map((a) => ({
    name: a.label.replace('Google Non-Brand / ', 'Google ').replace('Google Brand Search', 'G. Brand'),
    'Current Mix': Math.round(a.proportional_spend),
    'Recommended Split': Math.round(a.recommended_spend),
  }));

  const allocColumns: ColumnDef<PlanAllocation>[] = [
    { key: 'label', label: 'Channel', render: (r) => <span className="font-medium text-obsidian-text">{r.label}</span> },
    {
      key: 'proportional_spend',
      label: 'Current Split',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{fmtUsd(r.proportional_spend)}</span>,
    },
    {
      key: 'recommended_spend',
      label: 'Recommended',
      align: 'right',
      render: (r) => <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-300">{fmtUsd(r.recommended_spend)}</span>,
    },
    {
      key: 'delta_pct',
      label: 'Shift',
      align: 'right',
      render: (r) => (
        <span
          className={`font-mono font-medium ${
            r.delta_pct > 2
              ? 'text-emerald-600 dark:text-emerald-400'
              : r.delta_pct < -2
                ? 'text-rose-600 dark:text-rose-400'
                : 'text-obsidian-muted'
          }`}
        >
          {r.delta_pct > 0 ? '+' : ''}
          {r.delta_pct.toFixed(1)}%
        </span>
      ),
    },
    {
      key: 'expected_revenue',
      label: 'Expected Rev (P50)',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.expected_revenue)}</span>,
    },
    {
      key: 'expected_roi',
      label: 'Plan ROI',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtRoas(r.expected_roi)}</span>,
    },
    {
      key: 'expected_mroi',
      label: 'Post-Opt mROI',
      align: 'right',
      render: (r) => <span className="font-mono text-emerald-600 dark:text-emerald-400">{fmtRoas(r.expected_mroi)}</span>,
    },
    {
      key: 'expected_profit',
      label: 'Contrib. Profit',
      align: 'right',
      render: (r) => (
        <span className={`font-mono ${r.expected_profit >= 0 ? 'text-obsidian-text' : 'text-rose-600 dark:text-rose-400'}`}>
          {fmtUsd(r.expected_profit)}
        </span>
      ),
    },
  ];

  const scenarioColumns: ColumnDef<BudgetPlan>[] = [
    { key: 'name', label: 'Scenario Name', render: (r) => <span className="font-medium text-obsidian-text">{r.name}</span> },
    {
      key: 'objective',
      label: 'Objective',
      render: (r) => (
        <span className="px-2 py-0.5 rounded bg-obsidian-elevated border border-obsidian-border uppercase text-[10px] font-mono">
          {r.objective}
        </span>
      ),
    },
    {
      key: 'total_budget',
      label: 'Budget',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.total_budget)} ({r.period_weeks}w)</span>,
    },
    {
      key: 'expected_revenue_p10',
      label: 'Rev P10',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{fmtUsd(r.expected_revenue_p10)}</span>,
    },
    {
      key: 'expected_revenue_p50',
      label: 'Rev P50',
      align: 'right',
      render: (r) => <span className="font-mono font-semibold text-obsidian-text">{fmtUsd(r.expected_revenue_p50)}</span>,
    },
    {
      key: 'expected_revenue_p90',
      label: 'Rev P90',
      align: 'right',
      render: (r) => <span className="font-mono text-emerald-600 dark:text-emerald-400">{fmtUsd(r.expected_revenue_p90)}</span>,
    },
    {
      key: 'expected_lift_pct',
      label: 'Lift vs Current',
      align: 'right',
      render: (r) => (
        <span className="font-mono text-emerald-600 dark:text-emerald-400">
          {r.expected_lift_pct >= 0 ? '+' : ''}
          {fmtPct(r.expected_lift_pct)}
        </span>
      ),
    },
    {
      key: 'expected_profit_p50',
      label: 'Contrib. Profit',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.expected_profit_p50)}</span>,
    },
    {
      key: 'id',
      label: 'Action',
      align: 'center',
      sortable: false,
      exportable: false,
      render: (r) => (
        <div className="flex items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => handleLoadScenario(r)}
            className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
          >
            Load
          </button>
          <button
            type="button"
            disabled={deletingId === r.id}
            onClick={() => void handleDeletePlan(r.id)}
            className="text-obsidian-muted hover:text-rose-600 dark:hover:text-rose-400 disabled:opacity-40"
            title="Delete scenario"
            aria-label={`Delete ${r.name}`}
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">Budget Optimizer &amp; Scenario Planner</h1>
          <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400 bg-indigo-500/10 border border-indigo-500/25 px-2 py-0.5 rounded">
            /mmm/plan
          </span>
        </div>
        <p className="text-xs text-obsidian-muted mt-0.5">
          SciPy SLSQP constrained optimizer across fitted Hill curves — compare Revenue vs Contribution Profit splits with P10/P50/P90 uncertainty.
        </p>
      </div>

      <LimitsBanner />

      {error && (
        <div className="card p-3 border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300 text-xs">
          {error}
        </div>
      )}
      {notice && (
        <div className="card p-3 border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 text-xs">
          {notice}
        </div>
      )}

      {/* Controls + Results Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* Optimizer Controls */}
        <div className="card p-4 sm:p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-obsidian-text">Planning Constraints</h2>
            <button
              type="button"
              onClick={handleResetGuardrails}
              className="text-[11px] text-obsidian-muted hover:text-indigo-600 dark:hover:text-indigo-400 inline-flex items-center gap-1"
              title="Reset budget and channel bounds to defaults"
            >
              <RotateCcw className="w-3 h-3" />
              Reset
            </button>
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <span className="text-obsidian-muted">Total Period Budget</span>
              <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-300">{fmtUsd(totalBudget)}</span>
            </div>
            <input
              type="range"
              min={sliderMin}
              max={sliderMax}
              step={10000}
              value={Math.min(Math.max(totalBudget, sliderMin), sliderMax)}
              onChange={(e) => setTotalBudget(Number(e.target.value))}
              className="w-full"
            />
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 mt-2">
              <input
                type="number"
                min={1000}
                value={totalBudget}
                step={5000}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  setTotalBudget(Number.isFinite(n) && n >= 0 ? n : 0);
                }}
                className="input-field w-full font-mono text-xs"
                aria-label="Total period budget"
              />
              <select
                value={periodWeeks}
                onChange={(e) => handlePeriodChange(Number(e.target.value))}
                className="input-field text-xs shrink-0"
                aria-label="Planning horizon"
              >
                <option value={4}>4 Weeks (1 Mo)</option>
                <option value={8}>8 Weeks (2 Mo)</option>
                <option value={13}>13 Weeks (1 Qtr)</option>
              </select>
            </div>
          </div>

          {/* Objective & Margin */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setObjective('revenue')}
              className={`py-2 px-3 rounded-lg text-xs font-medium border transition-colors ${
                objective === 'revenue'
                  ? 'bg-indigo-500/20 border-indigo-500/60 text-obsidian-text'
                  : 'bg-obsidian-elevated border-obsidian-border text-obsidian-muted'
              }`}
            >
              Maximize Revenue
            </button>
            <button
              type="button"
              onClick={() => setObjective('profit')}
              className={`py-2 px-3 rounded-lg text-xs font-medium border transition-colors ${
                objective === 'profit'
                  ? 'bg-emerald-500/20 border-emerald-500/60 text-obsidian-text'
                  : 'bg-obsidian-elevated border-obsidian-border text-obsidian-muted'
              }`}
            >
              Maximize Profit
            </button>
          </div>

          <div>
            <div className="flex justify-between text-xs mb-1">
              <span className="text-obsidian-muted">Contribution Margin (CM%)</span>
              <span className="font-mono text-obsidian-text">{Math.round(margin * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.30}
              max={0.88}
              step={0.01}
              value={margin}
              onChange={(e) => setMargin(Number(e.target.value))}
              className="w-full"
            />
          </div>

          {/* Per-channel guardrails */}
          <div className="border-t border-obsidian-border pt-3 space-y-2.5 max-h-64 overflow-y-auto pr-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-obsidian-muted">
              Channel Min / Max Guardrails ({periodWeeks}w $)
            </div>
            {channels.map((ch) => {
              const b = bounds[ch.channel] ?? { min: 0, max: 300000 };
              return (
                <div key={ch.channel} className="grid grid-cols-12 items-center gap-1.5 text-xs">
                  <span className="col-span-5 truncate text-obsidian-muted" title={ch.label}>
                    {ch.label}
                  </span>
                  <input
                    type="number"
                    min={0}
                    value={b.min}
                    step={1000}
                    onChange={(e) =>
                      setBounds((prev) => ({
                        ...prev,
                        [ch.channel]: { ...b, min: Math.max(0, Number(e.target.value) || 0) },
                      }))
                    }
                    className="col-span-3 input-field py-1 px-1.5 text-[11px] font-mono"
                    title="Min spend"
                    aria-label={`${ch.label} minimum spend`}
                  />
                  <span className="col-span-1 text-center text-obsidian-muted">–</span>
                  <input
                    type="number"
                    min={0}
                    value={b.max}
                    step={1000}
                    onChange={(e) =>
                      setBounds((prev) => ({
                        ...prev,
                        [ch.channel]: { ...b, max: Math.max(0, Number(e.target.value) || 0) },
                      }))
                    }
                    className="col-span-3 input-field py-1 px-1.5 text-[11px] font-mono"
                    title="Max spend"
                    aria-label={`${ch.label} maximum spend`}
                  />
                </div>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => void runOptimize(false)}
            disabled={optimizing || saving}
            className="btn-primary w-full flex items-center justify-center gap-2"
          >
            <Play className="w-3.5 h-3.5" />
            {optimizing ? 'Optimizing...' : 'Optimize Budget Split'}
          </button>

          <div className="flex gap-2 pt-1">
            <input
              type="text"
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              placeholder="Scenario name (e.g. Q2 Scale)"
              className="input-field w-full text-xs"
            />
            <button
              type="button"
              onClick={() => void runOptimize(true)}
              disabled={saving || optimizing}
              className="btn-secondary shrink-0 flex items-center gap-1.5 text-xs"
            >
              <BookmarkPlus className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
              {saving ? 'Saving...' : 'Save'}
            </button>
          </div>
        </div>

        {/* Optimizer Output */}
        <div className="xl:col-span-2 space-y-4">
          {activePlan ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <KpiCard
                  label="Expected Incremental Rev (P50)"
                  value={fmtUsd(activePlan.expected_revenue_p50)}
                  sub={`P10: ${fmtUsd(activePlan.expected_revenue_p10)} · P90: ${fmtUsd(activePlan.expected_revenue_p90)}`}
                  badge={{
                    text: `${activePlan.expected_lift_pct >= 0 ? '+' : ''}${activePlan.expected_lift_pct.toFixed(1)}% Lift`,
                    tone: activePlan.expected_lift_pct >= 0 ? 'emerald' : 'amber',
                  }}
                />
                <KpiCard
                  label="Reallocation Upside"
                  value={`${activePlan.expected_lift_revenue >= 0 ? '+' : ''}${fmtUsd(activePlan.expected_lift_revenue)}`}
                  sub={`vs proportional current mix (${fmtUsd(activePlan.current_revenue_p50)})`}
                  badge={{ text: `${activePlan.period_weeks}w Period`, tone: 'indigo' }}
                />
                <KpiCard
                  label="Expected Contrib. Profit"
                  value={fmtUsd(activePlan.expected_profit_p50)}
                  sub={
                    activePlan.unallocated_savings && activePlan.unallocated_savings > 100
                      ? `Holds back ${fmtUsd(activePlan.unallocated_savings)} unprofitable spend`
                      : `At ${Math.round(activePlan.contribution_margin * 100)}% CM · ${fmtRoas(activePlan.expected_roas ?? 0)} iROAS`
                  }
                  badge={{ text: activePlan.objective.toUpperCase(), tone: activePlan.objective === 'profit' ? 'emerald' : 'indigo' }}
                />
              </div>

              <div className="card p-4">
                <div className="mb-3">
                  <h3 className="text-sm font-semibold text-obsidian-text">
                    Current Mix vs Recommended Optimal Split ({activePlan.period_weeks} Weeks)
                  </h3>
                  <p className="text-xs text-obsidian-muted">
                    Equalizes marginal ROI across unconstrained channels to capture diminishing-returns headroom
                  </p>
                </div>
                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 8, right: 12, left: 4, bottom: 16 }}>
                      <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                      <XAxis dataKey="name" tick={{ fill: 'var(--chart-axis)', fontSize: 10 }} interval={0} angle={-15} textAnchor="end" height={45} />
                      <YAxis tick={{ fill: 'var(--chart-axis)', fontSize: 11 }} tickFormatter={(v) => `$${Math.round(v / 1000)}k`} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'var(--tooltip-bg)',
                          borderColor: 'var(--tooltip-border)',
                          borderRadius: 8,
                          fontSize: 12,
                        }}
                        formatter={(v: number) => fmtUsd(v)}
                      />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="Current Mix" fill="#64748b" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="Recommended Split" fill="#6366f1" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </>
          ) : (
            <div className="card p-8 text-center text-sm text-obsidian-muted">
              Click &ldquo;Optimize Budget Split&rdquo; to generate a recommended channel allocation.
            </div>
          )}
        </div>
      </div>

      {/* Allocation Table */}
      {activePlan && (
        <DataTable
          title={`Recommended Allocation Breakdown — ${activePlan.name}`}
          rows={activePlan.allocations}
          columns={allocColumns}
          csvFilename={`budget_plan_${activePlan.id}.csv`}
          defaultSortKey="recommended_spend"
          defaultSortDir="desc"
          emptyMessage="No channel allocations computed."
        />
      )}

      {/* Saved Scenarios Comparison */}
      <DataTable
        title="Saved Scenarios Comparison"
        subtitle="Compare multiple budget tiers or Revenue vs Profit plans side by side."
        rows={savedPlans}
        columns={scenarioColumns}
        csvFilename="saved_budget_scenarios.csv"
        defaultSortKey="expected_revenue_p50"
        defaultSortDir="desc"
        emptyMessage="No saved budget scenarios yet. Enter a scenario name above and click Save to compare plans."
      />
    </div>
  );
}
