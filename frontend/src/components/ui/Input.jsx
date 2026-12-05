import React, { forwardRef, useId } from 'react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export const Input = forwardRef(function Input(
  {
    label,
    error,
    helperText,
    leftIcon,
    rightIcon,
    className = '',
    id,
    type = 'text',
    ...props
  },
  ref
) {
  const generatedId = useId();
  const inputId = id || (label ? `${label.toLowerCase().replace(/\s+/g, '-')}-${generatedId}` : generatedId);
  const messageId = error || helperText ? `${inputId}-msg` : undefined;

  return (
    <div className="w-full space-y-1.5">
      {label && (
        <label htmlFor={inputId} className="block text-xs font-medium text-ink-secondary">
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        {leftIcon && (
          <div className="absolute left-3 text-ink-muted pointer-events-none shrink-0 flex items-center" aria-hidden="true">
            {leftIcon}
          </div>
        )}
        <input
          ref={ref}
          id={inputId}
          type={type}
          aria-invalid={error ? 'true' : undefined}
          aria-describedby={messageId}
          className={twMerge(
            clsx(
              'w-full bg-panel border rounded-md px-3 py-2 text-sm text-ink placeholder:text-ink-muted transition-colors duration-150',
              'focus:outline-none focus:ring-2 focus:ring-accent-secondary/35 focus:border-accent-secondary',
              'disabled:opacity-50 disabled:bg-subtle disabled:cursor-not-allowed',
              leftIcon ? 'pl-9' : '',
              rightIcon ? 'pr-9' : '',
              error
                ? 'border-status-danger focus:border-status-danger focus:ring-status-danger/35'
                : 'border-edge-strong/75 hover:border-edge-strong',
              className
            )
          )}
          {...props}
        />
        {rightIcon && (
          <div className="absolute right-3 text-ink-muted flex items-center">
            {rightIcon}
          </div>
        )}
      </div>
      {error && (
        <p id={messageId} role="alert" className="text-xs text-status-danger font-medium">
          {error}
        </p>
      )}
      {!error && helperText && (
        <p id={messageId} className="text-xs text-ink-muted">
          {helperText}
        </p>
      )}
    </div>
  );
});
