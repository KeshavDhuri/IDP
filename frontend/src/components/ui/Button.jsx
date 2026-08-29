import React from 'react';
import { Loader2 } from 'lucide-react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  isLoading = false,
  disabled = false,
  className = '',
  leftIcon,
  rightIcon,
  ...props
}) {
  const baseStyles = 'inline-flex items-center justify-center font-medium rounded-lg transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-surface-950 disabled:opacity-50 disabled:cursor-not-allowed select-none active:scale-[0.98]';

  const variants = {
    primary: 'bg-brand-600 hover:bg-brand-500 text-white shadow-sm hover:shadow-brand-500/20 focus:ring-brand-500 border border-brand-500/30',
    secondary: 'bg-surface-800 hover:bg-surface-850 text-slate-200 border border-slate-700/70 hover:border-slate-600 focus:ring-slate-500',
    outline: 'bg-transparent hover:bg-surface-800/60 text-slate-300 border border-slate-700/80 hover:text-white focus:ring-slate-500',
    ghost: 'bg-transparent hover:bg-surface-800/50 text-slate-400 hover:text-slate-200 focus:ring-slate-500',
    danger: 'bg-rose-600/90 hover:bg-rose-500 text-white border border-rose-500/30 shadow-sm focus:ring-rose-500',
    success: 'bg-emerald-600/90 hover:bg-emerald-500 text-white border border-emerald-500/30 focus:ring-emerald-500',
  };

  const sizes = {
    xs: 'text-xs px-2.5 py-1 gap-1.5',
    sm: 'text-xs px-3 py-1.5 gap-2',
    md: 'text-sm px-4 py-2 gap-2',
    lg: 'text-base px-5 py-2.5 gap-2.5',
  };

  return (
    <button
      disabled={disabled || isLoading}
      className={twMerge(clsx(baseStyles, variants[variant], sizes[size], className))}
      {...props}
    >
      {isLoading ? (
        <>
          <Loader2 className="w-4 h-4 animate-spin shrink-0" />
          <span>{children}</span>
        </>
      ) : (
        <>
          {leftIcon && <span className="shrink-0">{leftIcon}</span>}
          <span>{children}</span>
          {rightIcon && <span className="shrink-0">{rightIcon}</span>}
        </>
      )}
    </button>
  );
}
