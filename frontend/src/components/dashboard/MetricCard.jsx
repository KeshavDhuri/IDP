import React from 'react';
import { clsx } from 'clsx';
import { CountUp } from '../ui/CountUp';

/**
 * Integrated Concept 4 KPI ledger cell (flat, no icon-tile-stack, optional CountUp).
 */
export function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  variant = 'brand',
  trend,
  animate = true,
  className = '',
}) {
  const accentMap = {
    brand: 'text-ink',
    emerald: 'text-status-success',
    amber: 'text-accent',
    purple: 'text-status-info',
    sky: 'text-status-info',
  };

  const renderValue = () => {
    if (animate && typeof value === 'number' && Number.isFinite(value)) {
      return <CountUp to={value} />;
    }
    if (animate && typeof value === 'string' && /^\d+(\.\d+)?%$/.test(value.trim())) {
      const num = parseFloat(value);
      return <CountUp to={num} suffix="%" decimals={value.includes('.') ? 1 : 0} />;
    }
    return <span>{value}</span>;
  };

  return (
    <div className={clsx('min-w-0 px-3 py-3 sm:px-5 sm:py-4 bg-panel flex flex-col justify-between gap-1.5', className)}>
      <div className="flex items-start gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted leading-tight">
        {Icon && <Icon className="w-3.5 h-3.5 shrink-0 mt-0.5" aria-hidden="true" />}
        <span className="break-words min-w-0">{title}</span>
      </div>
      <div className="flex items-baseline gap-2">
        <span className={clsx('text-2xl font-bold tracking-tight font-mono tabular-nums', accentMap[variant] || 'text-ink')}>
          {renderValue()}
        </span>
        {trend && (
          <span className="text-xs font-semibold text-status-success">{trend}</span>
        )}
      </div>
      {subtitle && <p className="text-xs text-ink-muted">{subtitle}</p>}
    </div>
  );
}
