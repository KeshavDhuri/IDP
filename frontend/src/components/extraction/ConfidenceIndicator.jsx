import React from 'react';

export function ConfidenceIndicator({ score }) {
  if (score === null || score === undefined) {
    return <span className="text-xs text-ink-muted font-mono">N/A</span>;
  }

  const percent = Math.round(score * 100);

  let textClass = 'text-status-success';
  let barClass = 'bg-status-success';
  let boxClass = 'border-status-success/30 bg-status-success-bg';

  if (score < 0.70) {
    textClass = 'text-status-warning';
    barClass = 'bg-status-warning';
    boxClass = 'border-status-warning/30 bg-status-warning-bg';
  } else if (score < 0.85) {
    textClass = 'text-status-info';
    barClass = 'bg-status-info';
    boxClass = 'border-status-info/30 bg-status-info-bg';
  }

  return (
    <div className="inline-flex items-center gap-2" title={`Confidence: ${percent}%`}>
      <div className="w-10 bg-subtle border border-edge rounded-full h-1.5 overflow-hidden shrink-0 hidden sm:block" aria-hidden="true">
        <div
          className={`h-full rounded-full ${barClass}`}
          style={{ width: `${percent}%` }}
        />
      </div>
      <span
        className={`text-[11px] leading-tight font-mono tabular-nums font-semibold px-1.5 py-0.5 rounded border ${boxClass} ${textClass}`}
      >
        {percent}%
      </span>
    </div>
  );
}
