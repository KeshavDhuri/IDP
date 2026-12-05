import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Badge({
  children,
  variant = 'default',
  size = 'sm',
  dot = false,
  className = '',
}) {
  const baseStyles = 'inline-flex items-center font-medium rounded-md border shrink-0 leading-tight';

  const variants = {
    default: 'bg-subtle text-ink-secondary border-edge',
    brand: 'bg-subtle text-accent-secondary border-accent-secondary/30',
    success: 'bg-status-success-bg text-status-success border-status-success/30',
    warning: 'bg-status-warning-bg text-status-warning border-status-warning/30',
    danger: 'bg-status-danger-bg text-status-danger border-status-danger/30',
    info: 'bg-status-info-bg text-status-info border-status-info/30',
    purple: 'bg-purple-500/10 text-purple-700 dark:text-purple-300 border-purple-500/30',
  };

  const sizes = {
    xs: 'text-[11px] px-2 py-0.5 gap-1',
    sm: 'text-xs px-2 py-0.5 gap-1.5',
    md: 'text-xs px-2.5 py-1 gap-1.5 font-semibold',
  };

  const dotColors = {
    default: 'bg-ink-muted',
    brand: 'bg-accent-secondary',
    success: 'bg-status-success',
    warning: 'bg-status-warning',
    danger: 'bg-status-danger',
    info: 'bg-status-info',
    purple: 'bg-purple-600 dark:bg-purple-400',
  };

  return (
    <span className={twMerge(clsx(baseStyles, variants[variant] || variants.default, sizes[size] || sizes.sm, className))}>
      {dot && <span className={clsx('w-1.5 h-1.5 rounded-full shrink-0', dotColors[variant] || dotColors.default)} aria-hidden="true" />}
      {children}
    </span>
  );
}
