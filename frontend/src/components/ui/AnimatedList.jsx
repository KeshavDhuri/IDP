import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { FadeContent } from './FadeContent';

/**
 * Lightweight list transition wrapper (0 external deps).
 */
export function AnimatedList({
  items = [],
  renderItem,
  keyExtractor = (item, idx) => item?.id ?? idx,
  staggerMs = 30,
  className = '',
}) {
  return (
    <div className={twMerge(clsx('divide-y divide-edge', className))}>
      {items.map((item, idx) => (
        <FadeContent
          key={keyExtractor(item, idx)}
          delay={Math.min(idx * staggerMs, 180)}
          duration={160}
        >
          {renderItem(item, idx)}
        </FadeContent>
      ))}
    </div>
  );
}
