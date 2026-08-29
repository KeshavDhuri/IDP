import React from 'react';

export function ConfidenceIndicator({ score, size = 'sm' }) {
  if (score === null || score === undefined) {
    return <span className="text-[10px] text-slate-400 font-mono">N/A</span>;
  }

  const percent = Math.round(score * 100);
  
  let colorClass = 'text-emerald-400 bg-emerald-500';
  let badgeBorder = 'border-emerald-500/30 bg-emerald-500/10';

  if (score < 0.70) {
    colorClass = 'text-amber-400 bg-amber-500';
    badgeBorder = 'border-amber-500/30 bg-amber-500/10';
  } else if (score < 0.85) {
    colorClass = 'text-brand-400 bg-brand-500';
    badgeBorder = 'border-brand-500/30 bg-brand-500/10';
  }

  return (
    <div className="flex items-center gap-2" title={`Confidence: ${percent}%`}>
      <div className="w-12 bg-slate-800 rounded-full h-1.5 overflow-hidden shrink-0 hidden sm:block">
        <div
          className={`h-full rounded-full ${colorClass.split(' ')[1]}`}
          style={{ width: `${percent}%` }}
        />
      </div>
      <span
        className={`text-[11px] font-mono font-semibold px-2 py-0.5 rounded border ${badgeBorder} ${colorClass.split(' ')[0]}`}
      >
        {percent}%
      </span>
    </div>
  );
}
