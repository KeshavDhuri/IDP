import React, { useRef } from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Tabs({ tabs, activeTab, onChange, className = '', ariaLabel = 'Sections' }) {
  const tabRefs = useRef([]);

  const handleKeyDown = (e, index) => {
    if (!tabs || tabs.length === 0) return;
    let nextIndex = null;
    if (e.key === 'ArrowRight') {
      nextIndex = (index + 1) % tabs.length;
    } else if (e.key === 'ArrowLeft') {
      nextIndex = (index - 1 + tabs.length) % tabs.length;
    } else if (e.key === 'Home') {
      nextIndex = 0;
    } else if (e.key === 'End') {
      nextIndex = tabs.length - 1;
    }
    if (nextIndex !== null) {
      e.preventDefault();
      const targetTab = tabs[nextIndex];
      if (targetTab) {
        onChange(targetTab.id);
        tabRefs.current[nextIndex]?.focus();
      }
    }
  };

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={twMerge(
        clsx(
          'flex items-center gap-1 w-full max-w-full overflow-x-auto border-b border-edge',
          className
        )
      )}
    >
      {tabs.map((tab, index) => {
        const isActive = activeTab === tab.id;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              tabRefs.current[index] = el;
            }}
            type="button"
            role="tab"
            aria-selected={isActive}
            tabIndex={isActive ? 0 : -1}
            onClick={() => onChange(tab.id)}
            onKeyDown={(e) => handleKeyDown(e, index)}
            className={clsx(
              'shrink-0 whitespace-nowrap flex items-center gap-1.5 px-3 py-2 min-h-[38px] text-xs rounded-t-md transition-colors duration-150 relative focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary focus-visible:ring-inset',
              isActive
                ? 'font-semibold text-ink bg-panel border-t border-x border-edge'
                : 'font-medium text-ink-muted hover:text-ink hover:bg-hover'
            )}
          >
            {tab.icon && (
              <span className="w-3.5 h-3.5 shrink-0" aria-hidden="true">
                {tab.icon}
              </span>
            )}
            <span>{tab.label}</span>
            {tab.badge !== undefined && (
              <span
                className={clsx(
                  'text-[11px] leading-tight px-1.5 py-0.5 rounded-md font-semibold tabular-nums',
                  isActive
                    ? 'bg-status-info-bg text-accent-secondary'
                    : 'bg-subtle text-ink-secondary border border-edge'
                )}
              >
                {tab.badge}
              </span>
            )}
            {isActive && (
              <span
                aria-hidden="true"
                className="absolute bottom-0 left-0 right-0 h-0.5 bg-accent-secondary"
              />
            )}
          </button>
        );
      })}
    </div>
  );
}
