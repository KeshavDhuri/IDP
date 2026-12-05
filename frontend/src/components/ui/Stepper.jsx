import React from 'react';
import { Check, AlertCircle, Circle } from 'lucide-react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Accessible horizontal/scrollable pipeline stepper (Lucide icons, 0 external deps).
 */
export function Stepper({
  steps = [],
  activeStepId,
  onSelectStep,
  ariaLabel = 'Pipeline stages',
  className = '',
}) {
  return (
    <nav
      aria-label={ariaLabel}
      className={twMerge(
        clsx(
          'flex items-center gap-1.5 w-full max-w-full overflow-x-auto bg-panel border border-edge rounded-md px-3 py-2',
          className
        )
      )}
    >
      {steps.map((step, index) => {
        const isSelected = activeStepId === step.id;
        const isDone = step.status === 'done' || step.status === 'completed' || step.status === 'succeeded';
        const isError = step.status === 'failed' || step.status === 'error';
        const isActive = step.status === 'active' || step.status === 'running';

        const statusClasses = isDone
          ? 'text-status-success bg-status-success-bg border-status-success/30'
          : isError
            ? 'text-status-danger bg-status-danger-bg border-status-danger/30'
            : isActive
              ? 'text-status-info bg-status-info-bg border-status-info/30'
              : 'text-ink-secondary bg-subtle border-edge';

        return (
          <React.Fragment key={step.id}>
            <button
              type="button"
              onClick={() => onSelectStep?.(step)}
              aria-current={isSelected || isActive ? 'step' : undefined}
              className={clsx(
                'shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1.5 min-h-[32px] rounded border text-xs font-medium transition-colors duration-150 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary',
                statusClasses,
                isSelected && 'ring-1 ring-accent-secondary border-accent-secondary font-semibold'
              )}
            >
              {isDone ? (
                <Check className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              ) : isError ? (
                <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <Circle className="w-3 h-3 shrink-0" aria-hidden="true" />
              )}
              <span>{step.label}</span>
            </button>
            {index < steps.length - 1 && (
              <span
                aria-hidden="true"
                className="h-px min-w-[12px] flex-1 bg-edge"
              />
            )}
          </React.Fragment>
        );
      })}
    </nav>
  );
}
