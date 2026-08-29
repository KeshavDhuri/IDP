import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Card({ children, className = '', hover = false, ...props }) {
  return (
    <div
      className={twMerge(
        clsx(
          'bg-surface-900/90 border border-slate-800/80 rounded-xl p-5 shadow-sm text-slate-100',
          hover && 'transition-all duration-200 hover:border-slate-700/80 hover:bg-surface-850/90',
          className
        )
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export function CardHeader({ children, className = '' }) {
  return <div className={twMerge(clsx('flex flex-col space-y-1.5 pb-4', className))}>{children}</div>;
}

export function CardTitle({ children, className = '' }) {
  return <h3 className={twMerge(clsx('text-base font-semibold text-white tracking-tight', className))}>{children}</h3>;
}

export function CardDescription({ children, className = '' }) {
  return <p className={twMerge(clsx('text-xs text-slate-400', className))}>{children}</p>;
}

export function CardContent({ children, className = '' }) {
  return <div className={twMerge(clsx('space-y-4', className))}>{children}</div>;
}

export function CardFooter({ children, className = '' }) {
  return <div className={twMerge(clsx('flex items-center pt-4 border-t border-slate-800/70', className))}>{children}</div>;
}
