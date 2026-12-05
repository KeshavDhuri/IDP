import React from 'react';
import { NavLink, Link, useLocation } from 'react-router-dom';
import {
  Menu,
  UploadCloud,
  CheckCircle2,
  AlertCircle,
  FileText,
  LogOut,
  Sun,
  Moon,
} from 'lucide-react';
import { clsx } from 'clsx';
import { Button } from '../ui/Button';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';

const NAV_ITEMS = [
  { label: 'Dashboard', path: '/dashboard' },
  { label: 'Documents', path: '/documents' },
  { label: 'Upload', path: '/upload', ariaLabel: 'Upload Document' },
  { label: 'Queue', path: '/processing', ariaLabel: 'Processing & Queue' },
  { label: 'Analytics', path: '/analytics', ariaLabel: 'Analytics & Reports' },
  { label: 'Settings', path: '/settings', ariaLabel: 'System & Settings' },
];

export function Topbar({ onOpenSidebar, menuButtonRef, backendHealthy }) {
  const location = useLocation();
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();

  return (
    <header className="h-14 px-3 sm:px-4 lg:px-6 border-b border-edge bg-shell sticky top-0 z-30 flex items-center justify-between gap-2">
      {/* Left: Mobile Drawer Trigger, Brand Mark & Horizontal Nav */}
      <div className="flex items-center gap-2.5 lg:gap-5 min-w-0">
        <button
          ref={menuButtonRef}
          type="button"
          onClick={onOpenSidebar}
          aria-label="Open navigation menu"
          className="inline-flex items-center justify-center min-w-[36px] min-h-[36px] p-1.5 text-ink-secondary hover:text-ink rounded-md hover:bg-hover transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary lg:hidden shrink-0"
        >
          <Menu className="w-5 h-5" aria-hidden="true" />
        </button>

        <Link
          to="/dashboard"
          className="inline-flex items-center gap-2 text-ink hover:opacity-90 transition-opacity focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary rounded-md px-1 py-0.5 shrink-0"
        >
          <FileText className="w-4 h-4 text-accent shrink-0" aria-hidden="true" />
          <span className="font-serif font-bold text-sm sm:text-base tracking-tight whitespace-nowrap">
            IDP System
          </span>
        </Link>

        <nav aria-label="Primary navigation" className="hidden lg:flex items-center gap-1">
          {NAV_ITEMS.map((item) => {
            const isActive =
              location.pathname === item.path ||
              (item.path === '/dashboard' && location.pathname === '/') ||
              (item.path === '/documents' && location.pathname.startsWith('/documents'));
            return (
              <NavLink
                key={item.path}
                to={item.path}
                aria-label={item.ariaLabel || item.label}
                className={clsx(
                  'px-2.5 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary',
                  isActive
                    ? 'bg-panel text-ink border border-edge font-semibold'
                    : 'text-ink-secondary hover:text-ink hover:bg-hover border border-transparent'
                )}
              >
                {item.label}
              </NavLink>
            );
          })}
        </nav>
      </div>

      {/* Right: Engine Health, Theme Toggle, Quick Upload & Sign Out */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Engine Health (hidden on <sm to prevent narrow-viewport overlap; accessible in mobile drawer) */}
        <div
          className={clsx(
            'hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-medium whitespace-nowrap',
            backendHealthy
              ? 'bg-status-success-bg text-status-success border-status-success/30'
              : 'bg-status-warning-bg text-status-warning border-status-warning/30'
          )}
          title={backendHealthy ? 'Backend API is healthy' : 'Checking backend connectivity'}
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

        {/* Theme Switcher (desktop/tablet inline; also inside mobile drawer) */}
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="hidden sm:inline-flex items-center justify-center min-w-[34px] min-h-[34px] p-1.5 rounded-md border border-edge bg-panel text-ink-secondary hover:text-ink hover:bg-hover transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
        >
          {theme === 'dark' ? (
            <Sun className="w-4 h-4" aria-hidden="true" />
          ) : (
            <Moon className="w-4 h-4" aria-hidden="true" />
          )}
        </button>

        {/* Quick Upload CTA */}
        {location.pathname !== '/upload' && (
          <Link to="/upload">
            <Button
              size="xs"
              variant="primary"
              className="min-h-[34px]"
              leftIcon={<UploadCloud className="w-3.5 h-3.5" />}
            >
              Upload
            </Button>
          </Link>
        )}

        {/* Active User & Sign Out (desktop) */}
        <div className="hidden lg:flex items-center gap-2 pl-2 ml-1 border-l border-edge">
          {user?.full_name && (
            <span className="hidden xl:inline text-xs font-medium text-ink-secondary max-w-[140px] truncate" title={user.email || user.full_name}>
              {user.full_name}
            </span>
          )}
          <Button
            type="button"
            size="xs"
            variant="outline"
            onClick={logout}
            className="min-h-[34px]"
            leftIcon={<LogOut className="w-3.5 h-3.5" />}
            aria-label="Sign out"
          >
            Sign Out
          </Button>
        </div>
      </div>
    </header>
  );
}
