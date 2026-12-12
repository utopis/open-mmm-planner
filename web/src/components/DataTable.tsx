import { useMemo, useState, type ReactNode } from 'react';
import { ArrowDown, ArrowUp, ArrowUpDown, Download, Search } from 'lucide-react';
import { downloadCsvFromRows } from '../api';

export interface ColumnDef<T> {
  key: keyof T & string;
  label: string;
  align?: 'left' | 'right' | 'center';
  sortable?: boolean;
  exportable?: boolean;
  render?: (row: T) => ReactNode;
  csvValue?: (row: T) => string | number;
}

interface DataTableProps<T extends object> {
  title?: string;
  subtitle?: string;
  rows: T[];
  columns: ColumnDef<T>[];
  csvFilename: string;
  defaultSortKey?: keyof T & string;
  defaultSortDir?: 'asc' | 'desc';
  searchable?: boolean;
  pageSize?: number;
  headerRight?: ReactNode;
  emptyMessage?: string;
}

export function DataTable<T extends object>({
  title,
  subtitle,
  rows,
  columns,
  csvFilename,
  defaultSortKey,
  defaultSortDir = 'desc',
  searchable = true,
  pageSize,
  headerRight,
  emptyMessage = 'No records available yet.',
}: DataTableProps<T>) {
  const [query, setQuery] = useState('');
  const [sortKey, setSortKey] = useState<string | null>(defaultSortKey ?? null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>(defaultSortDir);
  const [page, setPage] = useState(0);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) =>
      columns.some((col) => {
        if (col.exportable === false) return false;
        const val = (row as Record<string, unknown>)[col.key];
        return val !== null && val !== undefined && String(val).toLowerCase().includes(q);
      }),
    );
  }, [rows, columns, query]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    return [...filtered].sort((a, b) => {
      const av = (a as Record<string, unknown>)[sortKey];
      const bv = (b as Record<string, unknown>)[sortKey];
      if (typeof av === 'number' && typeof bv === 'number') {
        return sortDir === 'asc' ? av - bv : bv - av;
      }
      if (typeof av === 'boolean' && typeof bv === 'boolean') {
        return sortDir === 'asc' ? Number(av) - Number(bv) : Number(bv) - Number(av);
      }
      const as = String(av ?? '');
      const bs = String(bv ?? '');
      return sortDir === 'asc' ? as.localeCompare(bs) : bs.localeCompare(as);
    });
  }, [filtered, sortKey, sortDir]);

  const totalPages = pageSize ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
  const safePage = Math.min(page, totalPages - 1);
  const visible = pageSize ? sorted.slice(safePage * pageSize, (safePage + 1) * pageSize) : sorted;

  const handleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
    setPage(0);
  };

  const handleExportCsv = () => {
    const exportCols = columns.filter((c) => c.exportable !== false);
    const headers = exportCols.map((c) => ({ key: c.key, label: c.label || c.key }));
    const exportRows = sorted.map((row) => {
      const out: Record<string, unknown> = {};
      for (const col of exportCols) {
        out[col.key] = col.csvValue ? col.csvValue(row) : (row as Record<string, unknown>)[col.key];
      }
      return out;
    });
    downloadCsvFromRows(csvFilename, headers, exportRows);
  };

  return (
    <div className="card overflow-hidden">
      <div className="px-4 py-3.5 border-b border-obsidian-border flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          {title && <h3 className="text-sm font-semibold text-obsidian-text">{title}</h3>}
          {subtitle && <p className="text-xs text-obsidian-muted mt-0.5">{subtitle}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
          {searchable && (
            <div className="relative flex-1 sm:flex-initial">
              <Search className="w-3.5 h-3.5 text-obsidian-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
                placeholder="Filter rows..."
                className="input-field pl-8 py-1.5 text-xs w-full sm:w-44"
              />
            </div>
          )}
          {headerRight}
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={sorted.length === 0}
            className="btn-secondary flex items-center gap-1.5 py-1.5 px-3 text-xs disabled:opacity-40"
          >
            <Download className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
            Export CSV
          </button>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-obsidian-border bg-obsidian-elevated/50">
              {columns.map((col) => {
                const canSort = col.sortable !== false;
                const alignCls =
                  col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left';
                return (
                  <th
                    key={col.key}
                    className={`px-3.5 py-2.5 font-medium text-obsidian-muted uppercase tracking-wider text-[11px] whitespace-nowrap ${alignCls}`}
                  >
                    {canSort ? (
                      <button
                        type="button"
                        onClick={() => handleSort(col.key)}
                        className={`inline-flex items-center gap-1 hover:text-obsidian-text ${
                          col.align === 'right' ? 'flex-row-reverse' : ''
                        }`}
                      >
                        <span>{col.label}</span>
                        {sortKey === col.key ? (
                          sortDir === 'asc' ? (
                            <ArrowUp className="w-3 h-3 text-indigo-600 dark:text-indigo-400" />
                          ) : (
                            <ArrowDown className="w-3 h-3 text-indigo-600 dark:text-indigo-400" />
                          )
                        ) : (
                          <ArrowUpDown className="w-3 h-3 opacity-40" />
                        )}
                      </button>
                    ) : (
                      col.label
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-obsidian-border">
            {visible.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-4 py-8 text-center text-obsidian-muted">
                  {rows.length === 0 ? (
                    <span>{emptyMessage}</span>
                  ) : (
                    <div className="flex flex-col items-center gap-2">
                      <span>No rows match &ldquo;{query.trim()}&rdquo;.</span>
                      <button
                        type="button"
                        onClick={() => {
                          setQuery('');
                          setPage(0);
                        }}
                        className="text-indigo-600 dark:text-indigo-400 hover:underline text-xs font-medium"
                      >
                        Clear filter
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ) : (
              visible.map((row, idx) => (
                <tr key={idx} className="hover:bg-obsidian-elevated/40 transition-colors">
                  {columns.map((col) => {
                    const alignCls =
                      col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left';
                    const raw = (row as Record<string, unknown>)[col.key];
                    return (
                      <td key={col.key} className={`px-3.5 py-2.5 whitespace-nowrap ${alignCls}`}>
                        {col.render ? col.render(row) : String(raw ?? '')}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {pageSize && totalPages > 1 && (
        <div className="px-4 py-2.5 border-t border-obsidian-border flex flex-wrap items-center justify-between gap-2 text-xs text-obsidian-muted">
          <span>
            Showing {safePage * pageSize + 1}–{Math.min((safePage + 1) * pageSize, sorted.length)} of {sorted.length} rows
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={safePage === 0}
              onClick={() => setPage((p) => Math.max(0, Math.min(p, totalPages - 1) - 1))}
              className="btn-secondary py-1 px-2.5 text-xs disabled:opacity-40"
            >
              Prev
            </button>
            <span className="font-mono">
              {safePage + 1} / {totalPages}
            </span>
            <button
              type="button"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="btn-secondary py-1 px-2.5 text-xs disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
