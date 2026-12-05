import React, { createContext, useContext, useState, useCallback } from 'react';
import { CheckCircle2, AlertTriangle, AlertCircle, Info, X } from 'lucide-react';

const ToastContext = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const addToast = useCallback((message, type = 'info', duration = 4000) => {
    const id = Date.now() + Math.random().toString(36).substring(2, 9);
    setToasts((prev) => [...prev, { id, message, type }]);

    if (duration > 0) {
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, duration);
    }
  }, []);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const toast = {
    success: (msg, duration) => addToast(msg, 'success', duration),
    error: (msg, duration) => addToast(msg, 'error', duration),
    warning: (msg, duration) => addToast(msg, 'warning', duration),
    info: (msg, duration) => addToast(msg, 'info', duration),
  };

  return (
    <ToastContext.Provider value={toast}>
      {children}
      {/* Toast Notification Container */}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-md w-full pointer-events-none px-4"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role={t.type === 'error' ? 'alert' : 'status'}
            className={`pointer-events-auto flex items-start gap-3 p-3.5 rounded-lg border bg-panel text-ink shadow-md transition-opacity duration-150 motion-reduce:transition-none ${
              t.type === 'success'
                ? 'border-status-success/40'
                : t.type === 'error'
                  ? 'border-status-danger/40'
                  : t.type === 'warning'
                    ? 'border-status-warning/40'
                    : 'border-edge-strong'
            }`}
          >
            <div className="mt-0.5 shrink-0">
              {t.type === 'success' && <CheckCircle2 className="w-4 h-4 text-status-success" aria-hidden="true" />}
              {t.type === 'error' && <AlertCircle className="w-4 h-4 text-status-danger" aria-hidden="true" />}
              {t.type === 'warning' && <AlertTriangle className="w-4 h-4 text-status-warning" aria-hidden="true" />}
              {t.type === 'info' && <Info className="w-4 h-4 text-accent" aria-hidden="true" />}
            </div>
            <div className="flex-1 text-xs font-medium leading-snug text-ink">{t.message}</div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => removeToast(t.id)}
              className="text-ink-muted hover:text-ink transition-colors shrink-0 p-1 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
}
