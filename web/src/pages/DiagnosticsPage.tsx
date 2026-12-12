import { useCallback, useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, CheckCircle2, FileText, Play } from 'lucide-react';
import { api, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import { LimitsBanner } from '../components/LimitsBanner';
import type { DiagnosticsResponse, EvidenceFile, GroundTruthRow } from '../types';

export function DiagnosticsPage({ onRefreshGlobal }: { onRefreshGlobal: () => void }) {
  const [data, setData] = useState<DiagnosticsResponse | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [engine, setEngine] = useState<'builtin' | 'pymc' | 'meridian'>('builtin');
  const [targetMetric, setTargetMetric] = useState<'revenue' | 'new_customer_revenue'>('revenue');
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [evidenceFiles, setEvidenceFiles] = useState<EvidenceFile[]>([]);
  const [activeMd, setActiveMd] = useState<string | null>(null);
  const [exportMsg, setExportMsg] = useState<string | null>(null);

  const load = useCallback(async (runId?: string) => {
    setLoading(true);
    setError(null);
    try {
      const [diag, ev] = await Promise.all([api.diagnostics(runId), api.evidenceFiles()]);
      setData(diag);
      setSelectedRunId(diag.run_id);
      setEvidenceFiles(ev.files);
      if (ev.files.length > 0) {
        setActiveMd((prev) => (prev && ev.files.some((f) => f.path === prev) ? prev : ev.files[0].path));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load model diagnostics');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRunEngine = async () => {
    setRunning(true);
    setError(null);
    setExportMsg(null);
    try {
      const res = await api.runModel({ engine, target_metric: targetMetric, holdout_weeks: 16 });
      await load(res.run.id);
      onRefreshGlobal();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Model run failed');
    } finally {
      setRunning(false);
    }
  };

  const handleExportEvidence = async () => {
    setExporting(true);
    setExportMsg(null);
    setError(null);
    try {
      const res = await api.exportEvidence();
      const ev = await api.evidenceFiles();
      setEvidenceFiles(ev.files);
      setExportMsg(`Exported ${res.files.length} Evidence.dev Markdown files to ./evidence/pages/`);
      if (ev.files.length > 0) setActiveMd(ev.files[0].path);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to export Evidence Markdown pages');
    } finally {
      setExporting(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="card p-10 text-center text-sm text-obsidian-muted">
        Loading model diagnostics...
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
  if (!data) return null;

  const holdoutBoundary = data.series.find((s) => s.is_holdout)?.week_start;
  const gtColumns: ColumnDef<GroundTruthRow>[] = [
    { key: 'label', label: 'Channel', render: (r) => <span className="font-medium text-obsidian-text">{r.label}</span> },
    { key: 'true_roi', label: 'True ROI', align: 'right', render: (r) => <span className="font-mono text-obsidian-muted">{fmtRoas(r.true_roi)}</span> },
    {
      key: 'fitted_roi',
      label: 'Fitted ROI (90% CI)',
      align: 'right',
      render: (r) => (
        <span className="font-mono">
          <strong className="text-indigo-600 dark:text-indigo-300">{fmtRoas(r.fitted_roi)}</strong>{' '}
          <span className="text-[11px] text-obsidian-muted">({r.roi_ci_low.toFixed(2)}–{r.roi_ci_high.toFixed(2)})</span>
        </span>
      ),
    },
    {
      key: 'true_in_90_ci',
      label: 'In 90% CI',
      align: 'center',
      render: (r) =>
        r.true_in_90_ci ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 text-[11px]">
            <CheckCircle2 className="w-3 h-3" /> Covered
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-400 text-[11px]">
            <AlertCircle className="w-3 h-3" /> Shifted
          </span>
        ),
    },
    {
      key: 'true_adstock',
      label: 'True Adstock',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{r.true_adstock.toFixed(2)}</span>,
    },
    {
      key: 'fitted_adstock',
      label: 'Fitted Adstock',
      align: 'right',
      render: (r) => <span className="font-mono">{r.fitted_adstock.toFixed(2)}</span>,
    },
    {
      key: 'true_mroi',
      label: 'True mROI',
      align: 'right',
      render: (r) => <span className="font-mono text-obsidian-muted">{fmtRoas(r.true_mroi)}</span>,
    },
    {
      key: 'fitted_mroi',
      label: 'Fitted mROI',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtRoas(r.fitted_mroi)}</span>,
    },
  ];

  const selectedEvidence = evidenceFiles.find((f) => f.path === activeMd) ?? evidenceFiles[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">Model Diagnostics &amp; Validation</h1>
            <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400 bg-indigo-500/10 border border-indigo-500/25 px-2 py-0.5 rounded">
              /mmm/diagnostics
            </span>
          </div>
          <p className="text-xs text-obsidian-muted mt-0.5">
            Run <span className="font-mono text-obsidian-text">{data.run_id}</span> ({data.engine}) ·{' '}
            {data.weeks_train} train / {data.weeks_holdout} holdout weeks
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
          {data.history.length > 1 && (
            <select
              value={selectedRunId}
              onChange={(e) => void load(e.target.value)}
              className="input-field text-xs flex-1 sm:flex-initial"
              aria-label="Inspect model run"
            >
              {data.history.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.id} ({h.engine}, R² {h.r2_holdout.toFixed(2)})
                </option>
              ))}
            </select>
          )}
          <select
            value={engine}
            onChange={(e) => setEngine(e.target.value as 'builtin' | 'pymc' | 'meridian')}
            className="input-field text-xs flex-1 sm:flex-initial"
            aria-label="Modeling engine"
          >
            <option value="builtin">Engine: Built-in MMM (Fast)</option>
            <option value="pymc">Engine: PyMC-Marketing (MCMC extra)</option>
            <option value="meridian">Engine: Google Meridian (extra)</option>
          </select>
          <select
            value={targetMetric}
            onChange={(e) => setTargetMetric(e.target.value as 'revenue' | 'new_customer_revenue')}
            className="input-field text-xs flex-1 sm:flex-initial"
            aria-label="Target metric"
          >
            <option value="revenue">Target: Total Revenue</option>
            <option value="new_customer_revenue">Target: New-Customer Revenue</option>
          </select>
          <button
            type="button"
            onClick={() => void handleRunEngine()}
            disabled={running}
            className="btn-primary flex items-center gap-1.5 text-xs"
          >
            <Play className="w-3.5 h-3.5" />
            {running ? 'Running...' : 'Run Model'}
          </button>
        </div>
      </div>

      {error && (
        <div className="card p-3.5 border-amber-500/40 bg-amber-500/10 dark:bg-amber-500/5 text-xs text-amber-800 dark:text-amber-300">
          {error}
        </div>
      )}

      <LimitsBanner />

      {/* Health Check Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        {data.checks.map((chk) => (
          <div key={chk.metric} className="card p-3.5 space-y-1">
            <div className="flex items-center justify-between gap-1">
              <span className="text-[11px] text-obsidian-muted font-medium truncate">{chk.metric}</span>
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase shrink-0 ${
                  chk.status === 'pass'
                    ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
                    : chk.status === 'warn'
                      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-400'
                      : 'bg-rose-500/15 text-rose-700 dark:text-rose-400'
                }`}
              >
                {chk.status}
              </span>
            </div>
            <div className="text-lg font-mono font-semibold text-obsidian-text">
              {chk.metric.includes('%') ? `${chk.value.toFixed(2)}%` : chk.value.toFixed(3)}
            </div>
            <div className="text-[10px] text-obsidian-muted">Target: {chk.threshold}</div>
          </div>
        ))}
      </div>

      {/* Actual vs Predicted & Residuals */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <div className="card p-4">
          <div className="mb-3">
            <h2 className="text-sm font-semibold text-obsidian-text">Actual vs Predicted Weekly Revenue</h2>
            <p className="text-xs text-obsidian-muted">
              Vertical marker separates training window from out-of-sample {data.weeks_holdout}-week holdout
            </p>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.series} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="week_start" tick={{ fill: 'var(--chart-axis)', fontSize: 10 }} minTickGap={24} />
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
                {holdoutBoundary && (
                  <ReferenceLine
                    x={holdoutBoundary}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    label={{ value: 'Holdout →', fill: '#f59e0b', fontSize: 11, position: 'top' }}
                  />
                )}
                <Line type="monotone" dataKey="actual" stroke="var(--chart-actual)" strokeWidth={1.8} dot={false} name="Actual" />
                <Line
                  type="monotone"
                  dataKey="predicted_holdout_model"
                  stroke="#6366f1"
                  strokeWidth={2}
                  dot={false}
                  name="Predicted (Train-Only)"
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card p-4">
          <div className="mb-3">
            <h2 className="text-sm font-semibold text-obsidian-text">Weekly Residuals (Actual − Predicted)</h2>
            <p className="text-xs text-obsidian-muted">
              Random scatter centered near $0 indicates no missing seasonal or promotional confounders
            </p>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.series} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="week_start" tick={{ fill: 'var(--chart-axis)', fontSize: 10 }} minTickGap={24} />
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
                <ReferenceLine y={0} stroke="#71717a" />
                <Bar dataKey="residual" name="Residual">
                  {data.series.map((s) => (
                    <Cell key={s.week_start} fill={s.is_holdout ? '#f59e0b' : s.residual >= 0 ? '#10b981' : '#f43f5e'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Ground Truth Recovery Table (Demo Mode) */}
      {data.ground_truth_compare.length > 0 && (
        <DataTable
          title="Demo Mode — Ground Truth vs Fitted Parameter Recovery"
          subtitle="Verifies how closely the model recovers synthetic adstock, ROI, and marginal ROI parameters on demo data."
          rows={data.ground_truth_compare}
          columns={gtColumns}
          csvFilename={`mmm_ground_truth_recovery_${data.run_id}.csv`}
          defaultSortKey="true_roi"
          defaultSortDir="desc"
        />
      )}

      {/* Evidence.dev Static Report Export & Preview */}
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-obsidian-text flex items-center gap-2">
              <FileText className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
              Evidence.dev Static Markdown Report Export
            </h2>
            <p className="text-xs text-obsidian-muted mt-0.5">
              Exports SQL-backed Markdown pages under <span className="font-mono">evidence/pages/</span> ready for static hosting or review.
            </p>
          </div>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExportEvidence()}
            className="btn-secondary text-xs disabled:opacity-50"
          >
            {exporting ? 'Exporting...' : 'Re-Export Evidence Pages'}
          </button>
        </div>

        {exportMsg && <div className="text-xs text-emerald-700 dark:text-emerald-400">{exportMsg}</div>}

        {evidenceFiles.length === 0 ? (
          <div className="p-4 rounded-lg bg-obsidian-elevated border border-obsidian-border text-xs text-obsidian-muted text-center">
            No Evidence.dev Markdown files exported yet. Click &ldquo;Re-Export Evidence Pages&rdquo; to generate them.
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-2">
              {evidenceFiles.map((f) => (
                <button
                  key={f.path}
                  type="button"
                  onClick={() => setActiveMd(f.path)}
                  className={`px-2.5 py-1 rounded text-xs font-mono border ${
                    selectedEvidence?.path === f.path
                      ? 'bg-indigo-500/15 border-indigo-500/40 text-indigo-700 dark:text-indigo-300'
                      : 'bg-obsidian-elevated border-obsidian-border text-obsidian-muted'
                  }`}
                >
                  {f.path}
                </button>
              ))}
            </div>
            {selectedEvidence && (
              <pre className="p-3.5 rounded-lg bg-obsidian-elevated border border-obsidian-border text-[11px] font-mono text-obsidian-muted overflow-x-auto max-h-64 whitespace-pre-wrap">
                {selectedEvidence.content}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
