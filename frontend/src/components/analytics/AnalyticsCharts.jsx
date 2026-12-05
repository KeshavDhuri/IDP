import React from 'react';
import { BarChart3 } from 'lucide-react';

const BAR_PALETTE = [
  'bg-accent',
  'bg-status-success',
  'bg-status-info',
  'bg-status-warning',
  'bg-purple-600 dark:bg-purple-400',
  'bg-status-danger',
  'bg-ink-secondary',
];

export function HorizontalBarChart({
  items = [],
  emptyMessage = 'No data available for this period.',
  valueFormatter = (v) => v,
}) {
  if (!items || items.length === 0) {
    return (
      <div className="py-8 text-center text-xs text-ink-muted flex flex-col items-center gap-2">
        <BarChart3 className="w-5 h-5 text-ink-muted" aria-hidden="true" />
        <span>{emptyMessage}</span>
      </div>
    );
  }

  const maxVal = Math.max(...items.map((item) => item.value || 0), 1);
  const totalVal = items.reduce((acc, item) => acc + (item.value || 0), 0);

  return (
    <div className="space-y-3" role="list" aria-label="Distribution bars">
      {items.map((item, idx) => {
        const val = item.value || 0;
        const barPct = Math.round((val / maxVal) * 100);
        const sharePct = totalVal > 0 ? Math.round((val / totalVal) * 100) : 0;
        const barColor = item.colorClass || BAR_PALETTE[idx % BAR_PALETTE.length];

        return (
          <div key={item.label} role="listitem" className="space-y-1">
            <div className="flex items-center justify-between text-xs gap-2">
              <span className="text-ink-secondary font-medium truncate" title={item.label}>
                {item.label}
              </span>
              <div className="flex items-center gap-2 shrink-0 font-mono tabular-nums text-xs">
                {item.secondary && <span className="text-ink-muted">{item.secondary}</span>}
                <span className="text-ink font-semibold">{valueFormatter(val)}</span>
                <span className="text-ink-muted w-10 text-right">({sharePct}%)</span>
              </div>
            </div>
            <div
              className="w-full h-2 bg-subtle rounded-full overflow-hidden border border-edge"
              aria-hidden="true"
            >
              <div
                className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                style={{ width: `${Math.max(val > 0 ? 4 : 0, barPct)}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TrendBarChart({
  data = [],
  series = [
    { key: 'processing_completed', label: 'Completed', color: 'var(--status-success)' },
    { key: 'processing_failed', label: 'Failed', color: 'var(--status-danger)' },
  ],
  emptyMessage = 'No trend activity recorded in this date range.',
  ariaLabel = 'Daily document processing activity chart',
}) {
  if (!data || data.length === 0) {
    return (
      <div className="py-10 text-center text-xs text-ink-muted flex flex-col items-center gap-2">
        <BarChart3 className="w-5 h-5 text-ink-muted" aria-hidden="true" />
        <span>{emptyMessage}</span>
      </div>
    );
  }

  const visibleData = data.slice(-14);
  const rawMax = Math.max(
    ...visibleData.map((row) =>
      Math.max(...series.map((s) => Number(row[s.key] || 0)), 0)
    ),
    1
  );
  const midTick = Math.ceil(rawMax / 2);
  const isSparse = visibleData.length <= 5;

  return (
    <div className="space-y-3" role="region" aria-label={ariaLabel}>
      {/* Legend + Active Days Count */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-4 text-xs text-ink-secondary">
          {series.map((s) => (
            <div key={s.key} className="flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-sm inline-block shrink-0"
                style={{ backgroundColor: s.color }}
                aria-hidden="true"
              />
              <span>{s.label}</span>
            </div>
          ))}
        </div>
        <span className="text-[11px] font-mono tabular-nums text-ink-muted">
          {visibleData.length} active {visibleData.length === 1 ? 'day' : 'days'} · Max {rawMax}/day
        </span>
      </div>

      {/* Y-Axis Scale + Responsive Bar Columns */}
      <div className="flex items-stretch gap-2.5">
        {/* Y-Axis Ticks */}
        <div
          aria-hidden="true"
          className="flex flex-col justify-between text-[11px] font-mono tabular-nums text-ink-muted py-1 pb-6 select-none shrink-0 w-7 text-right"
        >
          <span>{rawMax}</span>
          <span>{midTick}</span>
          <span>0</span>
        </div>

        <div className="flex-1 min-w-0 overflow-x-auto">
          <div className="relative h-44 flex items-end gap-3 pt-3 pb-1 border-b border-edge">
            {/* Subtle horizontal scale rules */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 top-3 bottom-6 flex flex-col justify-between"
            >
              <div className="border-t border-dashed border-edge/70 w-full" />
              <div className="border-t border-dashed border-edge/70 w-full" />
              <div className="w-full" />
            </div>

            {visibleData.map((row) => {
              const shortDate = row.date ? row.date.slice(5) : '';
              const dayTotal = series.reduce((acc, s) => acc + Number(row[s.key] || 0), 0);
              return (
                <div
                  key={row.date}
                  className={`relative z-10 flex flex-col items-center gap-1.5 h-full justify-end ${
                    isSparse ? 'flex-1 max-w-[96px] min-w-[48px]' : 'flex-1 min-w-[28px]'
                  }`}
                >
                  <div className="w-full flex items-end justify-center gap-1 flex-1">
                    {series.map((s) => {
                      const val = Number(row[s.key] || 0);
                      const heightPct = rawMax > 0 ? Math.round((val / rawMax) * 100) : 0;
                      return (
                        <div
                          key={s.key}
                          title={`${row.date} · ${s.label}: ${val}`}
                          className={`${isSparse ? 'w-3.5 sm:w-4' : 'w-2.5 sm:w-3'} rounded-t transition-all duration-200`}
                          style={{
                            height: `${val > 0 ? Math.max(8, heightPct) : 2}%`,
                            backgroundColor: val > 0 ? s.color : 'var(--border-default)',
                            opacity: val > 0 ? 0.92 : 0.45,
                          }}
                        />
                      );
                    })}
                  </div>
                  <span className="text-[11px] font-mono tabular-nums text-ink-muted whitespace-nowrap">
                    {shortDate}
                  </span>
                  {isSparse && (
                    <span className="sr-only">
                      {row.date}: total {dayTotal}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Screen-reader data table summary */}
      <div className="sr-only">
        <table>
          <caption>{ariaLabel}</caption>
          <thead>
            <tr>
              <th>Date</th>
              {series.map((s) => (
                <th key={s.key}>{s.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibleData.map((row) => (
              <tr key={row.date}>
                <td>{row.date}</td>
                {series.map((s) => (
                  <td key={s.key}>{Number(row[s.key] || 0)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
