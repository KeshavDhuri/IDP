import React from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function Tabs({ tabs, activeTab, onChange, className = '' }) {
  return (
    <div
      role="tablist"
      className={twMerge(
        clsx(
          'flex items-center gap-1 w-full max-w-full overflow-x-auto border-b border-slate-800/80',
          className
        )
      )}
    >
      {tabs.map((tab) => {
        const isActive = activeTab === tab.id;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChange(tab.id)}
            className={clsx(
              'shrink-0 whitespace-nowrap flex items-center gap-1.5 px-2.5 py-2 text-xs font-medium rounded-t-lg transition-colors relative',
              isActive
                ? 'text-brand-400 bg-surface-900 border-t border-x border-slate-800'
                : 'text-slate-400 hover:text-slate-200 hover:bg-surface-850/50'
            )}
          >
            {tab.icon && <span className="w-3.5 h-3.5 shrink-0">{tab.icon}</span>}
            <span>{tab.label}</span>
            {tab.badge !== undefined && (
              <span
                className={clsx(
                  'text-[10px] px-1.5 py-0.2 rounded-full font-semibold',
                  isActive ? 'bg-brand-500/20 text-brand-300' : 'bg-slate-800 text-slate-400'
                )}
              >
                {tab.badge}
              </span>
            )}
            {isActive && (
              <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-brand-500 rounded-t" />
            )}
          </button>
        );
      })}
    </div>
  );
}
