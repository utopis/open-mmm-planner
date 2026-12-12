import { useEffect, useState } from 'react';
import {
  Area,
  ComposedChart,
  CartesianGrid,
  Line,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, fmtPct, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import { LimitsBanner } from '../components/LimitsBanner';
import type { CurveChannel, CurvesResponse } from '../types';

export function CurvesPage() {
  const [data, setData] = useState<CurvesResponse | null>(null);
  const [selectedKey, setSelectedKey] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.curves();
      setData(res);
      if (res.curves.length > 0) {
        setSelectedKey((prev) => (prev && res.curves.some((c) => c.channel === prev) ? prev : res.curves[0].channel));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load response curves');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (loading && !data) {
    return (
      <div className="card p-10 text-center text-sm text-obsidian-muted">
        Loading Hill response curves...
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="card p-6 border-rose-500/40 bg-rose-500/5 flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-rose-700 dark:text-rose-300">{error}</div>
        <button type="button" onClick={() => void load()} className="btn-secondary text-xs">
          Retry
        </button>
      </div>
    );
  }
  if (!data || data.curves.length === 0) {
    return (
      <div className="card p-8 text-center text-sm text-obsidian-muted">
        No response curve data available yet. Fit a model from Overview or Diagnostics first.
      </div>
    );
  }

  const activeCurve: CurveChannel =
    data.curves.find((c) => c.channel === selectedKey) ?? data.curves[0];

  const columns: ColumnDef<CurveChannel>[] = [
    {
      key: 'label',
      label: 'Channel',
      render: (r) => (
        <button
          type="button"
          onClick={() => setSelectedKey(r.channel)}
          className="flex items-center gap-2 text-left hover:text-indigo-400 font-medium"
        >
          <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: r.color }} />
          <span>{r.label}</span>
        </button>
      ),
    },
    {
      key: 'current_weekly_spend',
      label: 'Current Spend / Wk',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.current_weekly_spend)}</span>,
    },
    {
      key: 'roi_mean',
      label: 'Avg ROI',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtRoas(r.roi_mean)}</span>,
    },
    {
      key: 'mroi_current',
      label: 'mROI at Current Spend',
      align: 'right',
      render: (r) => (
        <span
          className={`font-mono font-semibold ${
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
      key: 'hill_gamma',
      label: 'Half-Sat (Gamma)',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{fmtUsd(r.hill_gamma)}/wk</span>,
    },
    {
      key: 'saturation_point',
      label: '80% Sat. Point',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.saturation_point)}/wk</span>,
    },
    {
      key: 'headroom_dollars',
      label: 'Weekly Headroom',
      align: 'right',
      render: (r) => (
        <span className={`font-mono ${r.headroom_dollars > 5000 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-700 dark:text-amber-300'}`}>
          +{fmtUsd(r.headroom_dollars)}
        </span>
      ),
    },
    {
      key: 'saturation_pct',
      label: 'Curve Saturation',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtPct(r.saturation_pct * 100, 0)}</span>,
      csvValue: (r) => Number((r.saturation_pct * 100).toFixed(1)),
    },
  ];

  return (
    <div className="space-y-5">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">Response Curves &amp; Saturation</h1>
          <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400 bg-indigo-500/10 border border-indigo-500/25 px-2 py-0.5 rounded">
            /mmm/curves
          </span>
        </div>
        <p className="text-xs text-obsidian-muted mt-0.5">
          Hill diminishing-returns response curves with current weekly spend markers, 80% saturation thresholds, and marginal ROI.
        </p>
      </div>

      <LimitsBanner />

      {/* Channel selector pills */}
      <div className="flex flex-wrap gap-2">
        {data.curves.map((c) => {
          const active = c.channel === activeCurve.channel;
          return (
            <button
              key={c.channel}
              type="button"
              onClick={() => setSelectedKey(c.channel)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border flex items-center gap-2 transition-colors ${
                active
                  ? 'bg-indigo-500/15 border-indigo-500/50 text-obsidian-text'
                  : 'bg-obsidian-surface border-obsidian-border text-obsidian-muted hover:text-obsidian-text'
              }`}
            >
              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: c.color }} />
              <span>{c.label}</span>
              <span className="font-mono text-[11px] opacity-80">mROI {c.mroi_current.toFixed(2)}x</span>
            </button>
          );
        })}
      </div>

      {/* Active Curve Detail */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="card p-4 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold text-obsidian-text">
                {activeCurve.label} — Weekly Spend vs Incremental Revenue
              </h2>
              <p className="text-xs text-obsidian-muted">
                Shaded band = P10–P90 curve uncertainty · Dashed green = current weekly spend · Dashed amber = 80% saturation
              </p>
            </div>
            <span className="text-xs font-mono text-obsidian-muted">
              α={activeCurve.hill_alpha.toFixed(2)} · γ={fmtUsd(activeCurve.hill_gamma)} · θ={activeCurve.adstock_decay.toFixed(2)}
            </span>
          </div>

          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={activeCurve.points} margin={{ top: 12, right: 20, left: 8, bottom: 8 }}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis
                  dataKey="spend"
                  type="number"
                  domain={[0, 'dataMax']}
                  tick={{ fill: 'var(--chart-axis)', fontSize: 11 }}
                  tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
                />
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
                  labelFormatter={(v) => `Weekly Spend: ${fmtUsd(Number(v))}`}
                  formatter={(v: number, name: string) => {
                    if (name === 'mroi') return [`${v.toFixed(2)}x`, 'Marginal ROI'];
                    return [fmtUsd(v), name === 'revenue' ? 'Expected Rev (P50)' : name];
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="revenue_high"
                  stroke="none"
                  fill={activeCurve.color}
                  fillOpacity={0.14}
                  name="Upper (P90)"
                />
                <Area
                  type="monotone"
                  dataKey="revenue_low"
                  stroke="none"
                  fill="var(--bg-surface)"
                  fillOpacity={0.85}
                  name="Lower (P10)"
                />
                <Line
                  type="monotone"
                  dataKey="revenue"
                  stroke={activeCurve.color}
                  strokeWidth={2.5}
                  dot={false}
                  name="revenue"
                />
                <ReferenceLine
                  x={activeCurve.current_weekly_spend}
                  stroke="#10b981"
                  strokeDasharray="4 4"
                  label={{ value: 'Current', fill: '#10b981', fontSize: 11, position: 'top' }}
                />
                <ReferenceLine
                  x={activeCurve.saturation_point}
                  stroke="#f59e0b"
                  strokeDasharray="4 4"
                  label={{ value: '80% Sat', fill: '#f59e0b', fontSize: 11, position: 'top' }}
                />
                <ReferenceDot
                  x={activeCurve.current_weekly_spend}
                  y={activeCurve.current_expected_revenue}
                  r={6}
                  fill="#10b981"
                  stroke="var(--bg-surface)"
                  strokeWidth={2}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Side Readout Card */}
        <div className="card p-5 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-obsidian-muted">
                Channel Diagnostics
              </span>
              <span className="text-xs px-2 py-0.5 rounded bg-obsidian-elevated text-obsidian-muted">
                {activeCurve.category}
              </span>
            </div>

            <div className="p-3.5 rounded-lg bg-obsidian-elevated border border-obsidian-border">
              <div className="text-xs text-obsidian-muted">Marginal ROI at Current Spend</div>
              <div className="text-3xl font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-1">
                {fmtRoas(activeCurve.mroi_current)}
              </div>
              <div className="text-[11px] text-obsidian-muted mt-1">
                90% CI: {activeCurve.mroi_ci_low.toFixed(2)}x – {activeCurve.mroi_ci_high.toFixed(2)}x per next $1 spent
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-obsidian-elevated/60 border border-obsidian-border">
                <div className="text-obsidian-muted">Current Spend</div>
                <div className="font-mono font-semibold text-sm mt-0.5">
                  {fmtUsd(activeCurve.current_weekly_spend)}/wk
                </div>
              </div>
              <div className="p-3 rounded-lg bg-obsidian-elevated/60 border border-obsidian-border">
                <div className="text-obsidian-muted">80% Saturation</div>
                <div className="font-mono font-semibold text-sm mt-0.5">
                  {fmtUsd(activeCurve.saturation_point)}/wk
                </div>
              </div>
              <div className="p-3 rounded-lg bg-obsidian-elevated/60 border border-obsidian-border">
                <div className="text-obsidian-muted">Scaling Headroom</div>
                <div className="font-mono font-semibold text-sm text-emerald-600 dark:text-emerald-400 mt-0.5">
                  +{fmtUsd(activeCurve.headroom_dollars)}/wk
                </div>
              </div>
              <div className="p-3 rounded-lg bg-obsidian-elevated/60 border border-obsidian-border">
                <div className="text-obsidian-muted">Adstock Carryover</div>
                <div className="font-mono font-semibold text-sm mt-0.5">
                  {Math.round(activeCurve.adstock_decay * 100)}% / wk
                </div>
              </div>
            </div>
          </div>

          <div className="text-xs text-obsidian-muted border-t border-obsidian-border pt-3 leading-relaxed">
            {activeCurve.mroi_current >= 1.8
              ? 'Strong marginal efficiency: this channel still has meaningful headroom before hitting steep diminishing returns.'
              : activeCurve.mroi_current >= 1.25
                ? 'Moderate marginal efficiency: near the sweet spot — scale carefully or pair with fresh creative to lift the curve.'
                : 'Approaching saturation: marginal dollars here yield less than higher-mROI channels. Consider reallocating excess spend.'}
          </div>
        </div>
      </div>

      {/* All Channels Table */}
      <DataTable
        title="All Channels — Saturation & Marginal ROI Ranking"
        subtitle="Click any channel name to inspect its Hill curve above."
        rows={data.curves}
        columns={columns}
        csvFilename={`mmm_curves_summary_${data.run_id}.csv`}
        defaultSortKey="mroi_current"
        defaultSortDir="desc"
      />
    </div>
  );
}
