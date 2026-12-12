import { AlertTriangle } from 'lucide-react';

export function LimitsBanner() {
  return (
    <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 dark:bg-amber-500/5 px-4 py-2.5 flex items-start gap-2.5 text-xs text-obsidian-muted">
      <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
      <p className="leading-relaxed">
        <span className="font-semibold text-amber-700 dark:text-amber-300">Honest MMM Limits:</span> Requires{' '}
        <span className="text-obsidian-text font-medium">2+ years (104+ weeks)</span> of weekly data with real spend variation —
        flat budgets produce unreliable saturation curves. Use MMM for{' '}
        <span className="text-obsidian-text font-medium">directional monthly/quarterly budget allocation</span>, not daily
        ad-set bidding. Always sanity-check diagnostics and calibrate with geo-holdout lift tests.
      </p>
    </div>
  );
}
