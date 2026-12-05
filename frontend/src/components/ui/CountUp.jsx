import React, { useEffect, useState } from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Lightweight tabular numeric counter (0 external deps).
 * Snaps immediately to target under prefers-reduced-motion: reduce.
 */
export function CountUp({
  to = 0,
  from = 0,
  duration = 350,
  prefix = '',
  suffix = '',
  decimals = 0,
  className = '',
}) {
  const target = Number.isFinite(Number(to)) ? Number(to) : 0;
  const startVal = Number.isFinite(Number(from)) ? Number(from) : 0;
  const [value, setValue] = useState(() => {
    if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
      return target;
    }
    return startVal;
  });

  useEffect(() => {
    if (typeof window === 'undefined') {
      setValue(target);
      return undefined;
    }
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    if (reduced || duration <= 0 || startVal === target) {
      setValue(target);
      return undefined;
    }

    let rafId = 0;
    const startTime = performance.now();

    const tick = (now) => {
      const progress = Math.min(1, (now - startTime) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = startVal + (target - startVal) * eased;
      setValue(next);
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        setValue(target);
      }
    };

    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [target, startVal, duration]);

  const formatted = decimals > 0 ? value.toFixed(decimals) : Math.round(value).toLocaleString();

  return (
    <span className={twMerge(clsx('tabular-nums font-mono', className))}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}
