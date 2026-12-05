import React, { useEffect, useRef } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import {
  LayoutDashboard,
  Files,
  UploadCloud,
  Cpu,
  Settings2,
  FileText,
  LogOut,
  X,
  BarChart3,
  CheckCircle2,
  AlertCircle,
  Sun,
  Moon,
} from 'lucide-react';
import { clsx } from 'clsx';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';
import { Button } from '../ui/Button';

const DRAWER_NAV_ITEMS = [
  { label: 'Dashboard', path: '/dashboard', icon: LayoutDashboard },
  { label: 'Documents', path: '/documents', icon: Files },
  { label: 'Upload Document', path: '/upload', icon: UploadCloud },
  { label: 'Processing & Queue', path: '/processing', icon: Cpu },
  { label: 'Analytics & Reports', path: '/analytics', icon: BarChart3 },
  { label: 'System & Settings', path: '/settings', icon: Settings2 },
];

const DRAWER_FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'textarea:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

/**
 * Responsive mobile/tablet slide-over navigation drawer (<lg).
 * Provides accessible Engine Health, theme switcher, workspace links, and Sign Out.
 */
export function Sidebar({ isOpen, onClose, backendHealthy, returnFocusRef }) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!isOpen) return undefined;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const getFocusable = (container) =>
      Array.from(container.querySelectorAll(DRAWER_FOCUSABLE_SELECTOR)).filter(
        (el) => el.offsetParent !== null || el.getClientRects().length > 0
      );

    const timerId = window.setTimeout(() => {
      if (closeButtonRef.current) {
        closeButtonRef.current.focus();
      } else {
        drawerRef.current?.focus();
      }
    }, 0);

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onCloseRef.current?.();
        return;
      }

      if (e.key === 'Tab') {
        const container = drawerRef.current;
        if (!container) return;
        const focusable = getFocusable(container);
        if (focusable.length === 0) {
          e.preventDefault();
          container.focus();
          return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const inside = container.contains(document.activeElement);
        if (!inside || document.activeElement === container) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        } else if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(timerId);
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', handleKeyDown);
      returnFocusRef?.current?.focus?.();
    };
  }, [isOpen, returnFocusRef]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex lg:hidden">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/55 dark:bg-black/75 transition-opacity duration-150"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer Panel */}
      <aside
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-label="Workspace navigation"
        tabIndex={-1}
        className="relative z-10 w-72 max-w-[85vw] bg-shell border-r border-edge flex flex-col h-full focus:outline-none"
      >
        {/* Header */}
        <div className="h-14 px-4 border-b border-edge flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
            <span className="font-serif font-bold text-base text-ink truncate">IDP System</span>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="inline-flex items-center justify-center min-w-[36px] min-h-[36px] p-1.5 text-ink-secondary hover:text-ink hover:bg-hover rounded-md transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
          >
            <X className="w-5 h-5" aria-hidden="true" />
          </button>
        </div>

        {/* Engine Health & Theme Switcher */}
        <div className="px-4 py-3 border-b border-edge bg-subtle flex items-center justify-between gap-2">
          <div
            className={clsx(
              'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-medium',
              backendHealthy
                ? 'bg-status-success-bg text-status-success border-status-success/30'
                : 'bg-status-warning-bg text-status-warning border-status-warning/30'
            )}
          >
            {backendHealthy ? (
              <>
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Engine Ready</span>
              </>
            ) : (
              <>
                <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Connecting...</span>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 min-h-[32px] rounded-md border border-edge bg-panel text-xs font-medium text-ink-secondary hover:text-ink hover:bg-hover transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
          >
            {theme === 'dark' ? (
              <>
                <Sun className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Light</span>
              </>
            ) : (
              <>
                <Moon className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Dark</span>
              </>
            )}
          </button>
        </div>

        {/* Navigation Links */}
        <nav aria-label="Mobile workspace links" className="flex-1 overflow-y-auto px-3 py-3 space-y-1">
          {DRAWER_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive =
              location.pathname === item.path ||
              (item.path === '/dashboard' && location.pathname === '/') ||
              (item.path === '/documents' && location.pathname.startsWith('/documents'));
            return (
              <NavLink
                key={item.path}
                to={item.path}
                onClick={onClose}
                className={clsx(
                  'flex items-center gap-3 px-3 py-2.5 min-h-[42px] rounded-md text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary',
                  isActive
                    ? 'bg-panel text-ink border border-edge font-semibold'
                    : 'text-ink-secondary hover:text-ink hover:bg-hover font-medium border border-transparent'
                )}
              >
                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        {/* User Footer & Sign Out */}
        <div className="p-4 border-t border-edge bg-subtle space-y-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold text-ink truncate">
              {user?.full_name || 'Operations Reviewer'}
            </p>
            <p className="text-xs text-ink-muted truncate font-mono">
              {user?.email || ''}
            </p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              onClose();
              logout();
            }}
            className="w-full"
            leftIcon={<LogOut className="w-4 h-4" />}
            aria-label="Sign out"
          >
            Sign Out
          </Button>
        </div>
      </aside>
    </div>
  );
}
