import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { CheckCircle2, KeyRound, Save, ShieldCheck } from 'lucide-react';
import { api } from '../api';
import type { SettingsResponse } from '../types';

const GROUP_LABELS: Record<string, string> = {
  general: 'Brand & Margin Defaults',
  database: 'Warehouse Storage (SQLite / Postgres)',
  shopify: 'Shopify Admin API (Revenue)',
  meta_ads: 'Meta Marketing API (Prospecting & Retargeting)',
  google_ads: 'Google Ads API (Brand, PMax & YouTube)',
  tiktok_ads: 'TikTok Marketing API',
  klaviyo: 'Klaviyo (Email & SMS)',
};

export function SettingsPage({ onRefreshGlobal }: { onRefreshGlobal: () => void }) {
  const [data, setData] = useState<SettingsResponse | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.settings();
      setData(res);
      const init: Record<string, string> = {};
      for (const s of res.settings) {
        init[s.key] = s.masked_value;
      }
      setDraft(init);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      const res = await api.saveSettings(draft);
      setSavedMsg(
        res.updated_keys.length > 0
          ? `Saved ${res.updated_keys.length} setting(s) to local .env (${res.updated_keys.join(', ')}).`
          : 'No new changes to save (masked secrets were left untouched).',
      );
      await load();
      onRefreshGlobal();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  if (loading && !data) {
    return (
      <div className="card p-10 text-center text-sm text-obsidian-muted">
        Loading integrations &amp; settings...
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

  const grouped = data.settings.reduce<Record<string, typeof data.settings>>((acc, item) => {
    (acc[item.group] ??= []).push(item);
    return acc;
  }, {});

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-obsidian-text">Settings &amp; Integrations</h1>
        <p className="text-xs text-obsidian-muted mt-0.5">
          Keys are saved locally to <span className="font-mono">.env</span> and masked on read. External accounts are never contacted unless you add keys and click Sync.
        </p>
      </div>

      {/* Integration Status Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {data.integrations.map((intg) => {
          const isGood = intg.status === 'connected' || intg.status === 'ready';
          return (
            <div key={intg.id} className="card p-4 flex flex-col justify-between gap-2">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-xs text-obsidian-muted">{intg.category}</div>
                  <div className="text-sm font-semibold text-obsidian-text mt-0.5">{intg.name}</div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase border shrink-0 ${
                    isGood
                      ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border-emerald-500/30'
                      : 'bg-obsidian-elevated text-obsidian-muted border-obsidian-border'
                  }`}
                >
                  {intg.status.replace('_', ' ')}
                </span>
              </div>
              <p className="text-xs text-obsidian-muted leading-relaxed">{intg.detail}</p>
              <div className="text-[11px] font-mono text-indigo-600 dark:text-indigo-300/90 pt-1 border-t border-obsidian-border break-all">
                {intg.docs_hint}
              </div>
            </div>
          );
        })}
      </div>

      {/* Local .env Form */}
      <form onSubmit={handleSave} className="card p-4 sm:p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-obsidian-border pb-3">
          <div>
            <h2 className="text-sm font-semibold text-obsidian-text flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
              Local Environment Configuration (.env)
            </h2>
            <p className="text-xs text-obsidian-muted mt-0.5">
              Leave blank to keep using deterministic Demo Mode or CSV uploads.
            </p>
          </div>
          <button type="submit" disabled={saving} className="btn-primary flex items-center gap-1.5 text-xs">
            <Save className="w-3.5 h-3.5" />
            {saving ? 'Saving...' : 'Save to Local .env'}
          </button>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}

        {savedMsg && (
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{savedMsg}</span>
          </div>
        )}

        <div className="space-y-6">
          {Object.entries(grouped).map(([group, items]) => (
            <div key={group} className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                {GROUP_LABELS[group] ?? group}
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {items.map((item) => (
                  <div key={item.key} className="space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1">
                      <label className="text-xs font-medium text-obsidian-text">{item.label}</label>
                      <span className="text-[10px] font-mono text-obsidian-muted break-all">{item.key}</span>
                    </div>
                    <input
                      type="text"
                      value={draft[item.key] ?? ''}
                      onChange={(e) => setDraft((prev) => ({ ...prev, [item.key]: e.target.value }))}
                      placeholder={item.placeholder}
                      className="input-field w-full font-mono text-xs"
                    />
                    <p className="text-[11px] text-obsidian-muted">{item.help}</p>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-obsidian-border text-xs text-obsidian-muted">
          <span className="flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            Secrets are stored strictly in your local .env file and never leave this machine.
          </span>
          <button type="submit" disabled={saving} className="btn-primary flex items-center gap-1.5 text-xs">
            <Save className="w-3.5 h-3.5" />
            {saving ? 'Saving...' : 'Save Changes'}
          </button>
        </div>
      </form>
    </div>
  );
}
