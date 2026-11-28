import React from 'react';
import { BarChart3 } from 'lucide-react';

const BAR_PALETTE = [
  'bg-brand-500',
  'bg-emerald-500',
  'bg-purple-500',
  'bg-sky-500',
  'bg-amber-500',
  'bg-rose-500',
  'bg-indigo-400',
  'bg-slate-400',
];

export function HorizontalBarChart({
  items = [],
  emptyMessage = 'No data available for this period.',
  valueFormatter = (v) => v,
}) {
  if (!items || items.length === 0) {
    return (
      <div className="py-8 text-center text-xs text-slate-400 flex flex-col items-center gap-2">
        <BarChart3 className="w-5 h-5 text-slate-500" />
        <span>{emptyMessage}</span>
      </div>
    );
  }

  const maxVal = Math.max(...items.map((item) => item.value || 0), 1);
  const totalVal = items.reduce((acc, item) => acc + (item.value || 0), 0);

  return (
    <div className="space-y-3">
      {items.map((item, idx) => {
        const val = item.value || 0;
        const barPct = Math.round((val / maxVal) * 100);
        const sharePct = totalVal > 0 ? Math.round((val / totalVal) * 100) : 0;
        const barColor = item.colorClass || BAR_PALETTE[idx % BAR_PALETTE.length];

        return (
          <div key={item.label} className="space-y-1">
            <div className="flex items-center justify-between text-xs gap-2">
              <span className="text-slate-200 font-medium truncate" title={item.label}>
                {item.label}
              </span>
              <div className="flex items-center gap-2 shrink-0 font-mono text-[11px]">
                {item.secondary && <span className="text-slate-400">{item.secondary}</span>}
                <span className="text-white font-semibold">{valueFormatter(val)}</span>
                <span className="text-slate-500 w-9 text-right">({sharePct}%)</span>
              </div>
            </div>
            <div className="w-full h-2 bg-surface-950 rounded-full overflow-hidden border border-slate-800/80">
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
    { key: 'processing_completed', label: 'Completed', color: '#10b981' },
    { key: 'processing_failed', label: 'Failed', color: '#f43f5e' },
  ],
  emptyMessage = 'No trend activity recorded in this date range.',
}) {
  if (!data || data.length === 0) {
    return (
      <div className="py-10 text-center text-xs text-slate-400 flex flex-col items-center gap-2">
        <BarChart3 className="w-5 h-5 text-slate-500" />
        <span>{emptyMessage}</span>
      </div>
    );
  }

  const visibleData = data.slice(-14);
  const maxTotal = Math.max(
    ...visibleData.map((row) =>
      Math.max(...series.map((s) => Number(row[s.key] || 0)), 1)
    ),
    1
  );

  return (
    <div className="space-y-3">
      {/* Legend */}
      <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-300">
        {series.map((s) => (
          <div key={s.key} className="flex items-center gap-1.5">
            <span
              className="w-2.5 h-2.5 rounded-sm inline-block"
              style={{ backgroundColor: s.color }}
            />
            <span>{s.label}</span>
          </div>
        ))}
      </div>

      {/* Responsive SVG Bar Columns */}
      <div className="w-full overflow-x-auto">
        <div className="min-w-[360px] h-44 flex items-end gap-2 pt-4 pb-1 border-b border-slate-800/80">
          {visibleData.map((row) => {
            const shortDate = row.date ? row.date.slice(5) : '';
            return (
              <div
                key={row.date}
                className="flex-1 flex flex-col items-center gap-1.5 h-full justify-end min-w-[26px]"
              >
                <div className="w-full flex items-end justify-center gap-1 flex-1">
                  {series.map((s) => {
                    const val = Number(row[s.key] || 0);
                    const heightPct = maxTotal > 0 ? Math.round((val / maxTotal) * 100) : 0;
                    return (
                      <div
                        key={s.key}
                        title={`${row.date} • ${s.label}: ${val}`}
                        className="w-2.5 sm:w-3 rounded-t transition-all duration-300"
                        style={{
                          height: `${val > 0 ? Math.max(8, heightPct) : 2}%`,
                          backgroundColor: val > 0 ? s.color : '#1e293b',
                          opacity: val > 0 ? 0.95 : 0.4,
                        }}
                      />
                    );
                  })}
                </div>
                <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap">
                  {shortDate}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

