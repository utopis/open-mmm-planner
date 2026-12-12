import { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ErrorBar,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Activity, DollarSign, Layers, Percent, RefreshCw } from 'lucide-react';
import { api, CHANNEL_COLORS, fmtPct, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import { KpiCard } from '../components/KpiCard';
import { LimitsBanner } from '../components/LimitsBanner';
import type { ChannelResult, ModelResultsResponse } from '../types';

export function OverviewPage({ onRefreshGlobal }: { onRefreshGlobal: () => void }) {
  const [data, setData] = useState<ModelResultsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.modelResults();
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load model results');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleRerun = async () => {
    setRunning(true);
    setError(null);
    try {
      await api.runModel({ engine: 'builtin', target_metric: 'revenue', holdout_weeks: 16 });
      await load();
      onRefreshGlobal();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Model run failed');
    } finally {
      setRunning(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="card p-10 text-center space-y-2">
        <div className="text-sm text-obsidian-muted">Loading MMM decomposition...</div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="card p-6 border-rose-500/40 bg-rose-500/5 flex flex-wrap items-center justify-between gap-3">
        <div className="text-rose-700 dark:text-rose-300 text-sm">{error}</div>
        <button type="button" onClick={() => void load()} className="btn-secondary text-xs">
          Retry
        </button>
      </div>
    );
  }
  if (!data) return null;

  const { run } = data;
  const roiChartData = run.channels.map((ch) => ({
    name: ch.label,
    channel: ch.channel,
    roi: Number(ch.roi_mean.toFixed(2)),
    mroi: Number(ch.mroi_current.toFixed(2)),
    errorY: [
      Number(Math.max(ch.roi_mean - ch.roi_ci_low, 0).toFixed(2)),
      Number(Math.max(ch.roi_ci_high - ch.roi_mean, 0).toFixed(2)),
    ],
    color: CHANNEL_COLORS[ch.channel] || '#6366f1',
  }));

  // Last 52 weeks for clean stacked contribution area chart
  const decompSeries = run.weekly_decomposition.slice(-52).map((w) => ({
    week: w.week_start.slice(2),
    Baseline: Math.max(0, Math.round(Number(w.baseline) + Number(w.seasonality))),
    'Promo / Holiday': Math.max(0, Math.round(Number(w.promo_holiday))),
    'Meta Prosp.': Math.max(0, Math.round(Number(w.meta_prospecting ?? 0))),
    'Google PMax': Math.max(0, Math.round(Number(w.google_nonbrand_pmax ?? 0))),
    TikTok: Math.max(0, Math.round(Number(w.tiktok ?? 0))),
    'Meta Retarg.': Math.max(0, Math.round(Number(w.meta_retargeting ?? 0))),
    YouTube: Math.max(0, Math.round(Number(w.youtube ?? 0))),
    'Google Brand': Math.max(0, Math.round(Number(w.google_brand ?? 0))),
    'Email & SMS': Math.max(0, Math.round(Number(w.email_sms ?? 0))),
  }));

  const columns: ColumnDef<ChannelResult>[] = [
    {
      key: 'label',
      label: 'Channel',
      render: (r) => (
        <div className="flex items-center gap-2">
          <span
            className="w-2.5 h-2.5 rounded-full shrink-0"
            style={{ backgroundColor: CHANNEL_COLORS[r.channel] || '#6366f1' }}
          />
          <span className="font-medium text-obsidian-text">{r.label}</span>
          {r.lift_calibrated && (
            <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30">
              Lift Calibrated
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'total_spend',
      label: 'Total Spend',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.total_spend)}</span>,
    },
    {
      key: 'current_weekly_spend',
      label: 'Current / Wk',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{fmtUsd(r.current_weekly_spend)}</span>,
    },
    {
      key: 'contribution_revenue',
      label: 'Incr. Revenue',
      align: 'right',
      render: (r) => <span className="font-mono font-medium text-obsidian-text">{fmtUsd(r.contribution_revenue)}</span>,
    },
    {
      key: 'contribution_pct',
      label: 'Rev Share',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtPct(r.contribution_pct * 100)}</span>,
      csvValue: (r) => Number((r.contribution_pct * 100).toFixed(2)),
    },
    {
      key: 'roi_mean',
      label: 'Incr. ROI (90% CI)',
      align: 'right',
      render: (r) => (
        <span className="font-mono">
          <strong className="text-emerald-600 dark:text-emerald-400">{fmtRoas(r.roi_mean)}</strong>{' '}
          <span className="text-obsidian-muted text-[11px]">
            ({r.roi_ci_low.toFixed(2)}–{r.roi_ci_high.toFixed(2)})
          </span>
        </span>
      ),
    },
    {
      key: 'mroi_current',
      label: 'Current mROI',
      align: 'right',
      render: (r) => (
        <span
          className={`font-mono font-medium ${
            r.mroi_current >= 1.8
              ? 'text-emerald-600 dark:text-emerald-400'
              : r.mroi_current >= 1.2
                ? 'text-amber-700 dark:text-amber-300'
                : 'text-rose-600 dark:text-rose-400'
          }`}
        >
          {fmtRoas(r.mroi_current)}
        </span>
      ),
    },
    {
      key: 'adstock_decay',
      label: 'Adstock',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{r.adstock_decay.toFixed(2)}</span>,
    },
    {
      key: 'saturation_pct',
      label: 'Saturation',
      align: 'right',
      render: (r) => (
        <div className="flex items-center justify-end gap-2">
          <div className="w-16 h-1.5 rounded-full bg-obsidian-elevated overflow-hidden">
            <div
              className="h-full rounded-full"
              style={{
                width: `${Math.min(100, Math.round(r.saturation_pct * 100))}%`,
                backgroundColor: r.saturation_pct > 0.72 ? '#f59e0b' : '#6366f1',
              }}
            />
          </div>
          <span className="font-mono w-9 text-right">{fmtPct(r.saturation_pct * 100, 0)}</span>
        </div>
      ),
      csvValue: (r) => Number((r.saturation_pct * 100).toFixed(1)),
    },
  ];

  const paidRevenue = run.channels.reduce((acc, c) => acc + c.contribution_revenue, 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">
            Marketing Mix Overview
          </h1>
          <p className="text-xs text-obsidian-muted mt-0.5">
            Run <span className="font-mono text-obsidian-text">{run.id}</span> · {run.engine} engine ·{' '}
            {run.weeks_total} weekly observations · {run.lift_tests_used} active lift-test priors
          </p>
        </div>
        <button
          type="button"
          onClick={handleRerun}
          disabled={running}
          className="btn-primary flex items-center gap-2 text-xs"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${running ? 'animate-spin' : ''}`} />
          {running ? 'Fitting Model...' : 'Re-fit MMM'}
        </button>
      </div>

      <LimitsBanner />

      {error && (
        <div className="card p-3 border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300 text-xs">
          {error}
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          label="Incremental Paid ROAS"
          value={fmtRoas(run.incremental_roas)}
          sub={`Blended MER: ${fmtRoas(run.blended_roas)} across ${fmtUsd(run.total_spend, true)} spend`}
          badge={{ text: 'Incremental', tone: 'emerald' }}
          icon={<DollarSign className="w-4 h-4" />}
        />
        <KpiCard
          label="Paid Media Attribution"
          value={fmtUsd(paidRevenue, true)}
          sub={`${fmtPct(run.paid_share * 100)} of ${fmtUsd(run.total_revenue, true)} modeled revenue`}
          badge={{ text: `Base ${fmtPct(run.baseline_share * 100, 0)}`, tone: 'indigo' }}
          icon={<Layers className="w-4 h-4" />}
        />
        <KpiCard
          label="Out-of-Sample Holdout R²"
          value={run.r2_holdout.toFixed(3)}
          sub={`Train R²: ${run.r2_train.toFixed(3)} · MAPE: ${run.mape.toFixed(1)}%`}
          badge={{
            text: run.r2_holdout >= 0.8 ? 'Strong Fit' : 'Review',
            tone: run.r2_holdout >= 0.8 ? 'emerald' : 'amber',
          }}
          icon={<Activity className="w-4 h-4" />}
        />
        <KpiCard
          label="Decomposition RSSD"
          value={run.rssd.toFixed(3)}
          sub={`NRMSE: ${run.nrmse.toFixed(3)} · Durbin-Watson: ${run.durbin_watson.toFixed(2)}`}
          badge={{
            text: run.rssd < 0.25 ? 'Balanced' : 'Check Priors',
            tone: run.rssd < 0.25 ? 'emerald' : 'amber',
          }}
          icon={<Percent className="w-4 h-4" />}
        />
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-5 gap-4">
        {/* Stacked Area Decomposition */}
        <div className="card p-4 xl:col-span-3">
          <div className="mb-3">
            <h2 className="text-sm font-semibold text-obsidian-text">
              Weekly Revenue Decomposition (Last 52 Weeks)
            </h2>
            <p className="text-xs text-obsidian-muted">
              Organic baseline + seasonality, promo/holiday lifts, and incremental paid channel contributions
            </p>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={decompSeries} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="week" tick={{ fill: 'var(--chart-axis)', fontSize: 11 }} minTickGap={24} />
                <YAxis
                  tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                  tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
                />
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
                <Area type="monotone" dataKey="Baseline" stackId="1" stroke="#52525b" fill="#3f3f46" fillOpacity={0.65} />
                <Area type="monotone" dataKey="Promo / Holiday" stackId="1" stroke="#eab308" fill="#eab308" fillOpacity={0.55} />
                <Area type="monotone" dataKey="Meta Prosp." stackId="1" stroke="#6366f1" fill="#6366f1" fillOpacity={0.75} />
                <Area type="monotone" dataKey="Google PMax" stackId="1" stroke="#3b82f6" fill="#3b82f6" fillOpacity={0.75} />
                <Area type="monotone" dataKey="TikTok" stackId="1" stroke="#ec4899" fill="#ec4899" fillOpacity={0.75} />
                <Area type="monotone" dataKey="Meta Retarg." stackId="1" stroke="#a855f7" fill="#a855f7" fillOpacity={0.75} />
                <Area type="monotone" dataKey="YouTube" stackId="1" stroke="#f59e0b" fill="#f59e0b" fillOpacity={0.75} />
                <Area type="monotone" dataKey="Google Brand" stackId="1" stroke="#10b981" fill="#10b981" fillOpacity={0.75} />
                <Area type="monotone" dataKey="Email & SMS" stackId="1" stroke="#06b6d4" fill="#06b6d4" fillOpacity={0.75} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Channel ROI with 90% CI Error Bars */}
        <div className="card p-4 xl:col-span-2">
          <div className="mb-3">
            <h2 className="text-sm font-semibold text-obsidian-text">
              Channel Incremental ROI (90% CI)
            </h2>
            <p className="text-xs text-obsidian-muted">
              Bootstrap credible intervals (5th–95th percentile) vs marginal ROI
            </p>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={roiChartData} layout="vertical" margin={{ top: 8, right: 20, left: 10, bottom: 0 }}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" horizontal={false} />
                <XAxis
                  type="number"
                  tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                  tickFormatter={(v) => `${v}x`}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={126}
                  tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: 'var(--tooltip-bg)',
                    borderColor: 'var(--tooltip-border)',
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                  formatter={(v: number, name: string) => [`${v.toFixed(2)}x`, name === 'roi' ? 'Incr. ROI' : 'mROI']}
                />
                <Bar dataKey="roi" radius={[0, 4, 4, 0]} barSize={16}>
                  {roiChartData.map((entry) => (
                    <Cell key={entry.channel} fill={entry.color} />
                  ))}
                  <ErrorBar dataKey="errorY" width={4} strokeWidth={1.6} stroke="var(--chart-errorbar)" direction="x" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Sortable & Filterable Channel Table with CSV Export */}
      <DataTable
        title="Channel Incrementality, Adstock & Saturation Summary"
        subtitle="Click any column header to sort; export directly for board decks or media buyer reviews."
        rows={run.channels}
        columns={columns}
        csvFilename={`mmm_channel_summary_${run.id}.csv`}
        defaultSortKey="contribution_revenue"
        defaultSortDir="desc"
        emptyMessage="No channel attribution results available for this model run."
      />
    </div>
  );
}
