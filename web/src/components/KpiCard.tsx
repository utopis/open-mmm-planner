import type { ReactNode } from 'react';

interface KpiCardProps {
  label: string;
  value: string;
  sub?: string;
  badge?: { text: string; tone: 'emerald' | 'indigo' | 'amber' | 'rose' };
  icon?: ReactNode;
}

const TONES = {
  emerald: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border-emerald-500/30',
  indigo: 'bg-indigo-500/15 text-indigo-700 dark:text-indigo-400 border-indigo-500/30',
  amber: 'bg-amber-500/15 text-amber-700 dark:text-amber-400 border-amber-500/30',
  rose: 'bg-rose-500/15 text-rose-700 dark:text-rose-400 border-rose-500/30',
};

export function KpiCard({ label, value, sub, badge, icon }: KpiCardProps) {
  return (
    <div className="card p-4 flex flex-col justify-between gap-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-obsidian-muted uppercase tracking-wider">{label}</span>
        {icon && <span className="text-obsidian-muted">{icon}</span>}
      </div>
      <div className="flex items-baseline justify-between gap-2">
        <div className="text-2xl font-semibold tracking-tight text-obsidian-text font-mono">{value}</div>
        {badge && (
          <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${TONES[badge.tone]}`}>
            {badge.text}
          </span>
        )}
      </div>
      {sub && <div className="text-xs text-obsidian-muted">{sub}</div>}
    </div>
  );
}
