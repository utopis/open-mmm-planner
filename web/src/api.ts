import type {
  BudgetPlan,
  CurvesResponse,
  DatasetResponse,
  DiagnosticsResponse,
  EvidenceFile,
  HealthResponse,
  LiftTest,
  ModelResultsResponse,
  SettingsResponse,
} from './types';

async function apiFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: options?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) msg = String(err.detail);
    } catch {
      // ignore non-json error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<HealthResponse>('/api/health'),
  dataset: () => apiFetch<DatasetResponse>('/api/dataset'),
  modelResults: (runId?: string) =>
    apiFetch<ModelResultsResponse>(runId ? `/api/model/results?run_id=${encodeURIComponent(runId)}` : '/api/model/results'),
  runModel: (body: { engine: 'builtin' | 'pymc' | 'meridian'; target_metric: 'revenue' | 'new_customer_revenue'; holdout_weeks?: number }) =>
    apiFetch<{ status: string; run: ModelResultsResponse['run'] }>('/api/model/run', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  curves: (runId?: string) =>
    apiFetch<CurvesResponse>(runId ? `/api/curves?run_id=${encodeURIComponent(runId)}` : '/api/curves'),
  optimizePlan: (body: {
    total_budget: number;
    period_weeks: number;
    objective: 'revenue' | 'profit';
    contribution_margin: number;
    constraints?: Record<string, { min?: number; max?: number }>;
    save?: boolean;
    name?: string;
  }) =>
    apiFetch<{ status: string; saved: boolean; plan: BudgetPlan }>('/api/plan', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  plans: () => apiFetch<{ plans: BudgetPlan[] }>('/api/plans'),
  deletePlan: (id: string) => apiFetch<{ status: string }>(`/api/plans/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  liftTests: () => apiFetch<{ lift_tests: LiftTest[] }>('/api/lift-tests'),
  createLiftTest: (body: {
    channel: string;
    test_name: string;
    test_type: 'geo_holdout' | 'conversion_lift' | 'switchback';
    start_date: string;
    end_date: string;
    spend_delta: number;
    incremental_revenue: number;
    roi_std_error: number;
    active: boolean;
    notes: string;
    recalibrate: boolean;
  }) =>
    apiFetch<{ status: string; lift_test: LiftTest; recalibrated_run_id: string | null }>('/api/lift-tests', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  toggleLiftTest: (id: string, active: boolean, recalibrate = true) =>
    apiFetch<{ status: string }>(`/api/lift-tests/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ active, recalibrate }),
    }),
  deleteLiftTest: (id: string) =>
    apiFetch<{ status: string }>(`/api/lift-tests/${encodeURIComponent(id)}?recalibrate=true`, {
      method: 'DELETE',
    }),
  diagnostics: (runId?: string) =>
    apiFetch<DiagnosticsResponse>(runId ? `/api/diagnostics?run_id=${encodeURIComponent(runId)}` : '/api/diagnostics'),
  uploadDataset: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ status: string; weeks_imported: number; run_id: string }>('/api/dataset/upload', {
      method: 'POST',
      body: fd,
    });
  },
  resetDemo: () => apiFetch<{ status: string; weeks_seeded: number; run_id: string }>('/api/dataset/reset-demo', { method: 'POST' }),
  syncPipeline: () => apiFetch<{ status: string; reason?: string; weeks_loaded?: number }>('/api/dataset/sync', { method: 'POST' }),
  exportEvidence: () => apiFetch<{ status: string; files: string[] }>('/api/evidence/export', { method: 'POST' }),
  evidenceFiles: () => apiFetch<{ files: EvidenceFile[] }>('/api/evidence/files'),
  settings: () => apiFetch<SettingsResponse>('/api/settings'),
  saveSettings: (values: Record<string, string>) =>
    apiFetch<{ status: string; updated_keys: string[]; settings: SettingsResponse['settings']; integrations: SettingsResponse['integrations'] }>(
      '/api/settings',
      {
        method: 'POST',
        body: JSON.stringify({ values }),
      },
    ),
};

export const CHANNEL_COLORS: Record<string, string> = {
  meta_prospecting: '#6366f1',
  meta_retargeting: '#a855f7',
  tiktok: '#ec4899',
  google_brand: '#10b981',
  google_nonbrand_pmax: '#3b82f6',
  youtube: '#f59e0b',
  email_sms: '#06b6d4',
};

export function fmtUsd(val: number, compact = false): string {
  if (!Number.isFinite(val)) return '$0';
  if (compact) {
    const abs = Math.abs(val);
    if (abs >= 1_000_000) return `${val < 0 ? '-' : ''}$${(abs / 1_000_000).toFixed(2)}M`;
    if (abs >= 1_000) return `${val < 0 ? '-' : ''}$${(abs / 1_000).toFixed(1)}k`;
  }
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 0,
  }).format(val);
}

export function fmtPct(val: number, digits = 1): string {
  if (!Number.isFinite(val)) return '0%';
  return `${val.toFixed(digits)}%`;
}

export function fmtRoas(val: number): string {
  if (!Number.isFinite(val)) return '0.00x';
  return `${val.toFixed(2)}x`;
}

export function downloadCsvFromRows(filename: string, headers: { key: string; label: string }[], rows: Record<string, unknown>[]): void {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? '' : String(v);
    if (/[",\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };
  const lines = [
    headers.map((h) => esc(h.label)).join(','),
    ...rows.map((r) => headers.map((h) => esc(r[h.key])).join(',')),
  ];
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
