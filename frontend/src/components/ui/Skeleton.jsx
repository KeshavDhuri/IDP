import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Skeleton({ className = '', ...props }) {
  return (
    <div
      aria-hidden="true"
      className={twMerge(clsx('animate-pulse bg-hover border border-edge/60 rounded-md', className))}
      {...props}
    />
  );
}

export function SkeletonText({ lines = 3, className = '' }) {
  return (
    <div aria-hidden="true" className={twMerge(clsx('space-y-2', className))}>
      {Array.from({ length: lines }).map((_, idx) => (
        <Skeleton
          key={idx}
          className={clsx('h-3.5', idx === lines - 1 ? 'w-2/3' : 'w-full')}
        />
      ))}
    </div>
  );
}

export function SkeletonCard({ className = '' }) {
  return (
    <div
      aria-hidden="true"
      className={twMerge(clsx('bg-panel border border-edge rounded-lg p-5 space-y-3', className))}
    >
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-7 w-1/2" />
      <Skeleton className="h-3 w-2/3" />
    </div>
  );
}

export function SkeletonTableRow({ columns = 5, className = '' }) {
  return (
    <tr aria-hidden="true" className={twMerge(clsx('border-b border-edge', className))}>
      {Array.from({ length: columns }).map((_, idx) => (
        <td key={idx} className="px-3 py-3">
          <Skeleton className={clsx('h-4', idx === 0 ? 'w-3/4' : 'w-2/3')} />
        </td>
      ))}
    </tr>
  );
}
