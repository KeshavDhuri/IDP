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
  const baseStyles =
    'inline-flex items-center justify-center font-medium rounded-md transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary focus-visible:ring-offset-2 focus-visible:ring-offset-canvas disabled:opacity-50 disabled:cursor-not-allowed select-none';

  const variants = {
    primary:
      'bg-accent hover:bg-accent-hover text-on-accent border border-accent hover:border-accent-hover',
    secondary:
      'bg-subtle hover:bg-hover text-ink border border-edge-strong/70 hover:border-edge-strong',
    outline:
      'bg-panel hover:bg-hover text-ink border border-edge-strong/70 hover:border-edge-strong',
    ghost:
      'bg-transparent hover:bg-hover text-ink-secondary hover:text-ink border border-transparent',
    danger:
      'bg-[#B91C1C] hover:bg-[#991B1B] text-white border border-[#991B1B]',
    success:
      'bg-[#15803D] hover:bg-[#166534] text-white border border-[#166534]',
  };

  const sizes = {
    xs: 'text-xs px-2.5 py-1.5 gap-1.5 min-h-[28px]',
    sm: 'text-xs px-3 py-1.5 gap-1.5 min-h-[34px]',
    md: 'text-sm px-4 py-2 gap-2 min-h-[38px]',
    lg: 'text-sm px-5 py-2.5 gap-2 min-h-[44px]',
  };

  const hasChildren = children !== undefined && children !== null && children !== '';

  return (
    <button
      disabled={disabled || isLoading}
      className={twMerge(clsx(baseStyles, variants[variant] || variants.primary, sizes[size] || sizes.md, className))}
      {...props}
    >
      {isLoading ? (
        <>
          <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
          {hasChildren && <span>{children}</span>}
        </>
      ) : (
        <>
          {leftIcon && <span className="shrink-0" aria-hidden="true">{leftIcon}</span>}
          {hasChildren && <span>{children}</span>}
          {rightIcon && <span className="shrink-0" aria-hidden="true">{rightIcon}</span>}
        </>
      )}
    </button>
  );
}
