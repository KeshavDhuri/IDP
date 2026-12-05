import React, { useEffect, useRef, useState } from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Lightweight reduced-motion-safe reveal container (0 external deps).
 */
export function FadeContent({
  children,
  delay = 0,
  duration = 180,
  className = '',
}) {
  const ref = useRef(null);
  const [visible, setVisible] = useState(() => {
    if (typeof window === 'undefined') return true;
    return window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches || false;
  });

  useEffect(() => {
    if (visible) return undefined;
    if (typeof window === 'undefined' || !('IntersectionObserver' in window)) {
      setVisible(true);
      return undefined;
    }

    const node = ref.current;
    if (!node) {
      setVisible(true);
      return undefined;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.05 }
    );
    observer.observe(node);

    // Fallback ensure visibility even if observer does not trigger quickly
    const fallback = window.setTimeout(() => setVisible(true), delay + 250);
    return () => {
      observer.disconnect();
      window.clearTimeout(fallback);
    };
  }, [delay, visible]);

  return (
    <div
      ref={ref}
      style={{
        transitionProperty: 'opacity, transform',
        transitionDuration: `${duration}ms`,
        transitionDelay: `${delay}ms`,
        transitionTimingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)',
      }}
      className={twMerge(
        clsx(
          'motion-reduce:transition-none motion-reduce:transform-none motion-reduce:opacity-100',
          visible ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-1',
          className
        )
      )}
    >
      {children}
    </div>
  );
}
