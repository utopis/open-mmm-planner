import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react';
import { Download, RefreshCw, RotateCcw, Upload } from 'lucide-react';
import { api, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import { KpiCard } from '../components/KpiCard';
import type { DatasetResponse, WeeklyDataRow } from '../types';

export function DataPage({ onRefreshGlobal }: { onRefreshGlobal: () => void }) {
  const [data, setData] = useState<DatasetResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: 'emerald' | 'amber' | 'rose'; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.dataset();
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load weekly dataset');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy('upload');
    setNotice(null);
    try {
      const res = await api.uploadDataset(file);
      setNotice({
        tone: 'emerald',
        text: `Imported ${res.weeks_imported} weeks from ${file.name} and re-fitted MMM (${res.run_id}).`,
      });
      await load();
      onRefreshGlobal();
    } catch (err) {
      setNotice({ tone: 'rose', text: err instanceof Error ? err.message : 'Upload failed' });
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const handleResetDemo = async () => {
    setBusy('reset');
    setNotice(null);
    try {
      const res = await api.resetDemo();
      setNotice({
        tone: 'emerald',
        text: `Reset to deterministic demo dataset (${res.weeks_seeded} weeks) and re-fitted model (${res.run_id}).`,
      });
      await load();
      onRefreshGlobal();
    } catch (err) {
      setNotice({ tone: 'rose', text: err instanceof Error ? err.message : 'Reset failed' });
    } finally {
      setBusy(null);
    }
  };

  const handleSync = async () => {
    setBusy('sync');
    setNotice(null);
    try {
      const res = await api.syncPipeline();
      if (res.status === 'skipped') {
        setNotice({ tone: 'amber', text: res.reason || 'Configure live API keys in Settings first.' });
      } else {
        setNotice({ tone: 'emerald', text: `Synced ${res.weeks_loaded ?? 0} weeks from live connectors.` });
        await load();
        onRefreshGlobal();
      }
    } catch (err) {
      setNotice({ tone: 'rose', text: err instanceof Error ? err.message : 'Sync failed' });
    } finally {
      setBusy(null);
    }
  };

  const columns: ColumnDef<WeeklyDataRow>[] = [
    { key: 'week_start', label: 'Week Start', render: (r) => <span className="font-mono text-obsidian-text">{r.week_start}</span> },
    { key: 'revenue', label: 'Revenue', align: 'right', render: (r) => <span className="font-mono font-semibold">{fmtUsd(r.revenue)}</span> },
    { key: 'new_customer_revenue', label: 'New Cust. Rev', align: 'right', render: (r) => <span className="font-mono text-obsidian-muted">{fmtUsd(r.new_customer_revenue)}</span> },
    { key: 'spend_meta_prospecting', label: 'Meta Prosp.', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_meta_prospecting)}</span> },
    { key: 'spend_meta_retargeting', label: 'Meta Retarg.', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_meta_retargeting)}</span> },
    { key: 'spend_tiktok', label: 'TikTok', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_tiktok)}</span> },
    { key: 'spend_google_brand', label: 'G. Brand', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_google_brand)}</span> },
    { key: 'spend_google_nonbrand_pmax', label: 'G. PMax', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_google_nonbrand_pmax)}</span> },
    { key: 'spend_youtube', label: 'YouTube', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_youtube)}</span> },
    { key: 'spend_email_sms', label: 'Email/SMS', align: 'right', render: (r) => <span className="font-mono">{fmtUsd(r.spend_email_sms)}</span> },
    { key: 'price_index', label: 'Price Idx', align: 'right', render: (r) => <span className="font-mono text-obsidian-muted">{r.price_index.toFixed(2)}</span> },
    {
      key: 'promo_name',
      label: 'Promo / Holiday',
      render: (r) =>
        r.promo_name ? (
          <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30 text-[10px]">
            {r.promo_name}
          </span>
        ) : (
          <span className="text-obsidian-muted/40">—</span>
        ),
    },
  ];

  if (loading && !data) {
    return (
      <div className="card p-10 text-center text-sm text-obsidian-muted">
        Loading weekly dataset...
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

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">Weekly MMM Dataset</h1>
          <p className="text-xs text-obsidian-muted mt-0.5">
            {data.weeks_count} weeks ({data.date_range.start ?? '—'} to {data.date_range.end ?? '—'}) ·{' '}
            {data.is_demo_data ? 'Synthetic Demo Data' : 'Custom Uploaded / Synced Data'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={handleUpload} className="hidden" />
          <a href="/api/dataset/template" className="btn-secondary flex items-center gap-1.5 text-xs">
            <Download className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
            CSV Template
          </a>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={busy !== null}
            className="btn-primary flex items-center gap-1.5 text-xs"
          >
            <Upload className="w-3.5 h-3.5" />
            {busy === 'upload' ? 'Importing...' : 'Upload Weekly CSV'}
          </button>
          <button
            type="button"
            onClick={() => void handleSync()}
            disabled={busy !== null}
            className="btn-secondary flex items-center gap-1.5 text-xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy === 'sync' ? 'animate-spin' : ''}`} />
            Sync Live APIs
          </button>
          <button
            type="button"
            onClick={() => void handleResetDemo()}
            disabled={busy !== null}
            className="btn-secondary flex items-center gap-1.5 text-xs"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            {busy === 'reset' ? 'Resetting...' : 'Reset Demo'}
          </button>
        </div>
      </div>

      {notice && (
        <div
          className={`card p-3 text-xs ${
            notice.tone === 'emerald'
              ? 'border-emerald-500/40 text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 dark:bg-emerald-500/5'
              : notice.tone === 'amber'
                ? 'border-amber-500/40 text-amber-800 dark:text-amber-300 bg-amber-500/10 dark:bg-amber-500/5'
                : 'border-rose-500/40 text-rose-700 dark:text-rose-300 bg-rose-500/10 dark:bg-rose-500/5'
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          label="Weeks Loaded"
          value={String(data.weeks_count)}
          sub={data.weeks_count >= 104 ? 'Meets 2+ year MMM guideline' : 'Below 104-week recommendation'}
          badge={{ text: data.weeks_count >= 104 ? 'Ready' : 'Short', tone: data.weeks_count >= 104 ? 'emerald' : 'amber' }}
        />
        <KpiCard
          label="Annualized Run-Rate"
          value={fmtUsd(data.summary.annualized_revenue, true)}
          sub={`Avg weekly revenue: ${fmtUsd(data.summary.avg_weekly_revenue)}`}
        />
        <KpiCard
          label="Total Tracked Spend"
          value={fmtUsd(data.summary.total_spend, true)}
          sub="Across 7 paid & owned channels"
        />
        <KpiCard
          label="Blended MER (ROAS)"
          value={fmtRoas(data.summary.blended_roas)}
          sub="Total Rev / Total Channel Spend"
        />
      </div>

      <DataTable
        title="Weekly Spend, Revenue & Event Calendar"
        subtitle="Sorted newest week first by default. Search by date or promo name (e.g. BFCM, Valentine)."
        rows={data.rows}
        columns={columns}
        csvFilename="open_mmm_weekly_dataset.csv"
        defaultSortKey="week_start"
        defaultSortDir="desc"
        pageSize={20}
        emptyMessage="No weekly data rows loaded yet. Upload a weekly CSV or click Reset Demo to load the synthetic demo dataset."
      />
    </div>
  );
}
