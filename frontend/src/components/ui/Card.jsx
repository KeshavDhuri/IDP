import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Card({ children, className = '', hover = false, ...props }) {
  return (
    <div
      className={twMerge(
        clsx(
          'bg-panel border border-edge rounded-lg p-5 text-ink',
          hover && 'transition-colors duration-150 hover:border-edge-strong hover:bg-subtle',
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
  return <h3 className={twMerge(clsx('text-sm font-semibold text-ink tracking-tight', className))}>{children}</h3>;
}

export function CardDescription({ children, className = '' }) {
  return <p className={twMerge(clsx('text-xs text-ink-muted', className))}>{children}</p>;
}

export function CardContent({ children, className = '' }) {
  return <div className={twMerge(clsx('space-y-4', className))}>{children}</div>;
}

export function CardFooter({ children, className = '' }) {
  return <div className={twMerge(clsx('flex items-center pt-4 border-t border-edge', className))}>{children}</div>;
}
