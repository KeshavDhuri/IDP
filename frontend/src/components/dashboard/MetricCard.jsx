import React from 'react';
import { Card } from '../ui/Card';

export function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  variant = 'brand',
  trend,
}) {
  const iconColors = {
    brand: 'bg-brand-500/10 text-brand-400 border-brand-500/30',
    emerald: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
    amber: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
    purple: 'bg-purple-500/10 text-purple-400 border-purple-500/30',
    sky: 'bg-sky-500/10 text-sky-400 border-sky-500/30',
  };

  return (
    <Card hover className="p-4 sm:p-5">
      <div className="flex items-start justify-between">
        <div className="space-y-1">
          <p className="text-xs font-medium text-slate-400">{title}</p>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl sm:text-3xl font-bold tracking-tight text-white font-mono">
              {value}
            </span>
            {trend && (
              <span className="text-xs font-semibold text-emerald-400">{trend}</span>
            )}
          </div>
          {subtitle && <p className="text-[11px] text-slate-400">{subtitle}</p>}
        </div>
        {Icon && (
          <div className={`p-2.5 rounded-xl border shrink-0 ${iconColors[variant] || iconColors.brand}`}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>
    </Card>
  );
}
