import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { FlaskConical, Plus, Trash2 } from 'lucide-react';
import { api, fmtRoas, fmtUsd } from '../api';
import { DataTable, type ColumnDef } from '../components/DataTable';
import type { LiftTest } from '../types';

const CHANNEL_OPTIONS = [
  { key: 'meta_prospecting', label: 'Meta Prospecting' },
  { key: 'meta_retargeting', label: 'Meta Retargeting' },
  { key: 'tiktok', label: 'TikTok Ads' },
  { key: 'google_brand', label: 'Google Brand Search' },
  { key: 'google_nonbrand_pmax', label: 'Google Non-Brand / PMax' },
  { key: 'youtube', label: 'YouTube' },
  { key: 'email_sms', label: 'Email & SMS' },
];

export function LiftTestsPage({ onRefreshGlobal }: { onRefreshGlobal: () => void }) {
  const [tests, setTests] = useState<LiftTest[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Form state
  const [channel, setChannel] = useState('tiktok');
  const [testName, setTestName] = useState('');
  const [testType, setTestType] = useState<'geo_holdout' | 'conversion_lift' | 'switchback'>('geo_holdout');
  const [startDate, setStartDate] = useState('2026-09-07');
  const [endDate, setEndDate] = useState('2026-10-05');
  const [spendDelta, setSpendDelta] = useState(45000);
  const [incRevenue, setIncRevenue] = useState(117000);
  const [roiSe, setRoiSe] = useState(0.28);
  const [notes, setNotes] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.liftTests();
      setTests(res.lift_tests);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load lift tests');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setMessage(null);
    setError(null);
    if (testName.trim().length < 2) {
      setError('Experiment name must be at least 2 characters.');
      return;
    }
    if (endDate < startDate) {
      setError('End date cannot be earlier than start date.');
      return;
    }
    if (!Number.isFinite(spendDelta) || spendDelta <= 0) {
      setError('Spend delta must be greater than $0.');
      return;
    }
    if (!Number.isFinite(incRevenue) || incRevenue < 0) {
      setError('Incremental revenue cannot be negative.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.createLiftTest({
        channel,
        test_name: testName.trim(),
        test_type: testType,
        start_date: startDate,
        end_date: endDate,
        spend_delta: spendDelta,
        incremental_revenue: incRevenue,
        roi_std_error: roiSe,
        active: true,
        notes: notes.trim(),
        recalibrate: true,
      });
      setTestName('');
      setNotes('');
      setMessage(
        `Saved lift test and recalibrated MMM (${res.recalibrated_run_id ?? 'updated'}). Active lift priors also pass directly into PyMC-Marketing.`,
      );
      await load();
      onRefreshGlobal();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save lift test');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggle = async (t: LiftTest) => {
    setBusyId(t.id);
    setError(null);
    setMessage(null);
    try {
      await api.toggleLiftTest(t.id, !t.active, true);
      setMessage(
        `${!t.active ? 'Activated' : 'Paused'} "${t.test_name}" and recalibrated MMM.`,
      );
      await load();
      onRefreshGlobal();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update lift test');
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (t: LiftTest) => {
    setBusyId(t.id);
    setError(null);
    setMessage(null);
    try {
      await api.deleteLiftTest(t.id);
      setMessage(`Deleted "${t.test_name}" and recalibrated MMM.`);
      await load();
      onRefreshGlobal();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete lift test');
    } finally {
      setBusyId(null);
    }
  };

  const columns: ColumnDef<LiftTest>[] = [
    {
      key: 'test_name',
      label: 'Experiment Name',
      render: (r) => (
        <div>
          <div className="font-medium text-obsidian-text">{r.test_name}</div>
          {r.notes && <div className="text-[11px] text-obsidian-muted truncate max-w-xs">{r.notes}</div>}
        </div>
      ),
    },
    {
      key: 'channel',
      label: 'Channel',
      render: (r) => (
        <span className="font-mono text-xs text-indigo-600 dark:text-indigo-300">
          {CHANNEL_OPTIONS.find((c) => c.key === r.channel)?.label ?? r.channel}
        </span>
      ),
    },
    {
      key: 'test_type',
      label: 'Design',
      render: (r) => <span className="px-2 py-0.5 rounded bg-obsidian-elevated text-[11px]">{r.test_type}</span>,
    },
    {
      key: 'start_date',
      label: 'Window',
      render: (r) => <span className="font-mono text-obsidian-muted">{r.start_date} → {r.end_date}</span>,
      csvValue: (r) => `${r.start_date} to ${r.end_date}`,
    },
    {
      key: 'spend_delta',
      label: 'Spend Delta',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.spend_delta)}</span>,
    },
    {
      key: 'incremental_revenue',
      label: 'Incr. Revenue',
      align: 'right',
      render: (r) => <span className="font-mono">{fmtUsd(r.incremental_revenue)}</span>,
    },
    {
      key: 'measured_roi',
      label: 'Measured ROI (±SE)',
      align: 'right',
      render: (r) => (
        <span className="font-mono text-emerald-600 dark:text-emerald-400 font-semibold">
          {fmtRoas(r.measured_roi)}{' '}
          <span className="text-obsidian-muted font-normal text-[11px]">±{r.roi_std_error.toFixed(2)}</span>
        </span>
      ),
    },
    {
      key: 'active',
      label: 'Calibration Prior',
      align: 'center',
      render: (r) => (
        <button
          type="button"
          disabled={busyId !== null}
          onClick={() => void handleToggle(r)}
          className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium border disabled:opacity-50 ${
            r.active
              ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-700 dark:text-emerald-400'
              : 'bg-obsidian-elevated border-obsidian-border text-obsidian-muted'
          }`}
        >
          {busyId === r.id ? 'Updating...' : r.active ? 'Active' : 'Paused'}
        </button>
      ),
      csvValue: (r) => (r.active ? 'active' : 'paused'),
    },
    {
      key: 'id',
      label: '',
      align: 'center',
      sortable: false,
      exportable: false,
      render: (r) => (
        <button
          type="button"
          disabled={busyId !== null}
          onClick={() => void handleDelete(r)}
          className="text-obsidian-muted hover:text-rose-600 dark:hover:text-rose-400 disabled:opacity-40"
          title="Delete lift test"
          aria-label={`Delete ${r.test_name}`}
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      ),
    },
  ];

  const impliedRoi = spendDelta > 0 ? incRevenue / spendDelta : 0;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">
          Incrementality Lift Tests (Calibration Priors)
        </h1>
        <p className="text-xs text-obsidian-muted mt-0.5">
          Anchor your MMM to ground-truth geo-holdout or conversion-lift experiments. Active tests calibrate channel ROI priors automatically and feed into PyMC-Marketing.
        </p>
      </div>

      {error && (
        <div className="card p-3 border-rose-500/40 bg-rose-500/10 text-xs text-rose-700 dark:text-rose-300 flex flex-wrap items-center justify-between gap-2">
          <span>{error}</span>
          {tests.length === 0 && (
            <button type="button" onClick={() => void load()} className="btn-secondary py-1 px-2.5 text-xs">
              Retry
            </button>
          )}
        </div>
      )}

      {message && (
        <div className="card p-3 border-emerald-500/35 bg-emerald-500/10 dark:bg-emerald-500/5 text-xs text-emerald-700 dark:text-emerald-300">
          {message}
        </div>
      )}

      {/* Add Lift Test Form */}
      <form onSubmit={handleCreate} className="card p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-obsidian-text flex items-center gap-2">
            <FlaskConical className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
            Log Geo-Holdout / Incrementality Experiment
          </h2>
          <span className="text-xs font-mono text-emerald-600 dark:text-emerald-400">
            Implied ROI: {fmtRoas(impliedRoi)} ± {roiSe.toFixed(2)}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Channel</label>
            <select value={channel} onChange={(e) => setChannel(e.target.value)} className="input-field w-full text-xs">
              {CHANNEL_OPTIONS.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Experiment Name</label>
            <input
              type="text"
              required
              minLength={2}
              maxLength={140}
              value={testName}
              onChange={(e) => setTestName(e.target.value)}
              placeholder="e.g. Q4 10-DMA Geo Holdout — TikTok"
              className="input-field w-full text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Test Design</label>
            <select
              value={testType}
              onChange={(e) => setTestType(e.target.value as 'geo_holdout' | 'conversion_lift' | 'switchback')}
              className="input-field w-full text-xs"
            >
              <option value="geo_holdout">Geo Holdout (Matched DMAs)</option>
              <option value="conversion_lift">Platform Conversion Lift</option>
              <option value="switchback">Time Switchback</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Start Date</label>
            <input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} className="input-field w-full text-xs" />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">End Date</label>
            <input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} className="input-field w-full text-xs" />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">ROI Std Error (Uncertainty)</label>
            <input
              type="number"
              step={0.05}
              min={0.05}
              max={5.0}
              value={roiSe}
              onChange={(e) => setRoiSe(Number(e.target.value))}
              className="input-field w-full font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Spend Delta ($)</label>
            <input
              type="number"
              min={100}
              step={1000}
              value={spendDelta}
              onChange={(e) => setSpendDelta(Number(e.target.value))}
              className="input-field w-full font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Measured Incremental Revenue ($)</label>
            <input
              type="number"
              min={0}
              step={1000}
              value={incRevenue}
              onChange={(e) => setIncRevenue(Number(e.target.value))}
              className="input-field w-full font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-obsidian-muted mb-1">Methodology Notes</label>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g. 4-week test + 1-week cooldown"
              className="input-field w-full text-xs"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button type="submit" disabled={submitting} className="btn-primary flex items-center gap-1.5 text-xs">
            <Plus className="w-3.5 h-3.5" />
            {submitting ? 'Saving & Recalibrating...' : 'Add Lift Test & Recalibrate MMM'}
          </button>
        </div>
      </form>

      {loading ? (
        <div className="card p-8 text-xs text-obsidian-muted text-center">Loading experiments...</div>
      ) : (
        <DataTable
          title="Recorded Incrementality Experiments"
          subtitle="Toggle Active/Paused to immediately re-fit the MMM with or without that prior."
          rows={tests}
          columns={columns}
          csvFilename="mmm_lift_tests.csv"
          defaultSortKey="measured_roi"
          defaultSortDir="desc"
          emptyMessage="No incrementality lift tests recorded yet. Add a geo-holdout or conversion lift experiment above to calibrate channel priors."
        />
      )}
    </div>
  );
}
